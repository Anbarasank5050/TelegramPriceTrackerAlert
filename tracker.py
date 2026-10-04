import os
import re
import json
import time
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RAW_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
CHAT_ID = str(RAW_CHAT_ID).strip().replace('"', '').replace("'", "")
DB_FILE = "products.json"

def escape_markdown(text: str) -> str:
    escape_chars = r"_*`[]()"
    return re.sub(r"([%s])" % re.escape(escape_chars), r"\\\1", str(text))

def send_telegram(text: str):
    if not BOT_TOKEN or not CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    try:
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"Send error: {e}")

def get_telegram_updates(offset=None):
    if not BOT_TOKEN:
        return []
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"timeout": 20}  # Long polling
    if offset:
        params["offset"] = offset
    try:
        res = requests.get(url, params=params, timeout=25)
        data = res.json()
        return data.get("result", []) if data.get("ok") else []
    except Exception:
        return []

def load_products():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_products(products):
    with open(DB_FILE, "w") as f:
        json.dump(products, f, indent=2)

def clean_price(text: str) -> float:
    nums = re.sub(r"[^\d.]", "", text)
    return float(nums) if nums else 0.0

def scrape_flipkart(page, url):
    title = "Flipkart Product"
    price = 0.0
    offers = []
    clean_url = url.split("?")[0] if "?" in url else url

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)

        # Close login popup
        for close_sel in ["button._2KpZ6l._2doB4z", "span._30XB9F", "button.QqFHMw"]:
            if page.locator(close_sel).count() > 0:
                try:
                    page.locator(close_sel).first.click(timeout=1000)
                    break
                except Exception:
                    pass

        # Title
        for t_sel in ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0 and elem.inner_text().strip():
                title = elem.inner_text().strip()
                break

        # Price
        for p_sel in ["div.Nx9bqj.CxhGGd", "div.Nx9bqj", "div._30jeq3._16Jk6d", "div._30jeq3"]:
            p_elem = page.locator(p_sel).first
            if p_elem.count() > 0:
                val = clean_price(p_elem.inner_text())
                if val > 0:
                    price = val
                    break

        if price == 0.0:
            match = re.search(r'"price":\s*(\d+)', page.content())
            if match:
                price = float(match.group(1))

    except Exception as e:
        print(f"Scrape Flipkart error: {e}")

    return title, price, offers

def scrape_amazon(page, url):
    title = "Amazon Product"
    price = 0.0
    offers = []
    clean_url = url.split("?")[0] if "?" in url else url

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=45000)
        if page.locator("#productTitle").count() > 0:
            title = page.locator("#productTitle").first.inner_text().strip()

        for sel in [".a-price-whole", ".a-price .a-offscreen", "#priceblock_ourprice", "#corePriceDisplay_desktop_feature_div .a-price-whole"]:
            elem = page.locator(sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 0:
                    price = val
                    break
    except Exception as e:
        print(f"Scrape Amazon error: {e}")

    return title, price, offers

def scrape_item(page, url):
    if "flipkart.com" in url:
        return "Flipkart", *scrape_flipkart(page, url)
    return "Amazon", *scrape_amazon(page, url)

def check_all_deals(page, products):
    modified = False
    for item in products:
        platform, title, current_price, _ = scrape_item(page, item["url"])
        if current_price <= 0:
            continue

        prev_price = item.get("last_price", 0.0)
        target = item.get("target_price", 0.0)

        # Price drop alert
        if current_price < prev_price and prev_price > 0:
            drop = prev_price - current_price
            send_telegram(
                f"📉 *Price Dropped!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Previous: ₹{prev_price:,.0f}\n"
                f"• New Price: ₹{current_price:,.0f} (-₹{drop:,.0f})\n"
                f"• Target: ₹{target:,.0f}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        # Target reached alert
        if current_price <= target and prev_price > target:
            send_telegram(
                f"🎯 *Target Price Reached!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Current: ₹{current_price:,.0f}\n"
                f"• Target: ₹{target:,.0f}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        if current_price != prev_price:
            item["last_price"] = current_price
            modified = True

    if modified:
        save_products(products)

def main():
    print("Bot starting up...")
    products = load_products()
    last_update_id = 0
    last_check_time = 0
    CHECK_INTERVAL = 1800  # Check all prices every 30 minutes (in seconds)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox", "--disable-setuid-sandbox"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="en-IN"
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        send_telegram("🟢 *Bot is live and listening!* Send `/help` for options.")

        # Real-time listener loop
        while True:
            updates = get_telegram_updates(offset=last_update_id + 1)
            for upd in updates:
                last_update_id = upd["update_id"]
                msg = upd.get("message", {})
                sender = str(msg.get("chat", {}).get("id", "")).strip()
                text = msg.get("text", "").strip()

                if sender != CHAT_ID or not text:
                    continue

                parts = text.split()
                cmd = parts[0].lower()

                if cmd == "/add" and len(parts) >= 3:
                    raw_url = parts[1]
                    try:
                        target = float(parts[2])
                    except ValueError:
                        send_telegram("❌ Target must be a number. Example: `/add https://... 1500`")
                        continue

                    send_telegram("🔍 Analyzing product...")
                    platform, title, price, _ = scrape_item(page, raw_url)
                    stored_url = raw_url.split("?")[0]

                    item = {
                        "id": len(products) + 1,
                        "url": stored_url,
                        "platform": platform,
                        "title": title[:60],
                        "last_price": price,
                        "target_price": target
                    }
                    products.append(item)
                    save_products(products)
                    send_telegram(
                        f"✅ *Added to Watchlist!*\n\n"
                        f"📦 *Product:* {escape_markdown(item['title'])}\n"
                        f"🏷 *Current Price:* ₹{price:,.0f}\n"
                        f"🎯 *Target:* ₹{target:,.0f}\n"
                        f"🏬 *Platform:* {platform}"
                    )

                elif cmd == "/list":
                    if not products:
                        send_telegram("📋 Watchlist is empty. Add with `/add <url> <target>`")
                    else:
                        lines = ["📋 *Tracked Products:*"]
                        for i, itm in enumerate(products, 1):
                            itm["id"] = i
                            lines.append(f"*{i}. [{itm['platform']}]* {escape_markdown(itm['title'])}\n   • Price: ₹{itm['last_price']:,.0f} | Target: ₹{itm['target_price']:,.0f}")
                        send_telegram("\n\n".join(lines))

                elif cmd == "/remove" and len(parts) >= 2:
                    try:
                        idx = int(parts[1]) - 1
                        if 0 <= idx < len(products):
                            rm = products.pop(idx)
                            save_products(products)
                            send_telegram(f"🗑 Removed *{escape_markdown(rm['title'])}*")
                        else:
                            send_telegram("❌ Invalid item index.")
                    except ValueError:
                        send_telegram("❌ Provide an index number, e.g. `/remove 1`")

                elif cmd in ["/help", "/start"]:
                    send_telegram(
                        "🤖 *Commands:*\n"
                        "• `/add <url> <target>`\n"
                        "• `/list`\n"
                        "• `/remove <number>`\n"
                        "• `/check` - Check all prices now"
                    )

                elif cmd == "/check":
                    send_telegram("🔄 Running price checks on all products...")
                    check_all_deals(page, products)
                    send_telegram("✅ Price checks complete.")

            # Periodic price check across all items every 30 mins
            current_now = time.time()
            if current_now - last_check_time > CHECK_INTERVAL:
                if products:
                    check_all_deals(page, products)
                last_check_time = current_now

            time.sleep(1)

if __name__ == "__main__":
    main()
