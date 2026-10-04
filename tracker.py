import os
import re
import json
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
    requests.post(url, json=payload, timeout=15)

def get_telegram_updates(offset=None):
    if not BOT_TOKEN:
        return []
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"timeout": 3}
    if offset:
        params["offset"] = offset
    try:
        res = requests.get(url, params=params, timeout=8)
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
        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        # Close login dialog
        for close_sel in ["button._2KpZ6l._2doB4z", "span._30XB9F", "button.QqFHMw"]:
            if page.locator(close_sel).count() > 0:
                try:
                    page.locator(close_sel).first.click(timeout=1500)
                    break
                except Exception:
                    pass

        # Extract title
        for t_sel in ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0 and elem.inner_text().strip():
                title = elem.inner_text().strip()
                break

        # Extract price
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

        # Offers
        offer_elements = page.locator("li._16e7Wv, div._27r9r0")
        for i in range(min(offer_elements.count(), 3)):
            t = offer_elements.nth(i).inner_text().strip()
            if t:
                offers.append(t.replace("T&C", "").strip())
    except Exception as e:
        print(f"Scrape error (Flipkart): {e}")

    return title, price, offers

def scrape_amazon(page, url):
    title = "Amazon Product"
    price = 0.0
    offers = []
    clean_url = url.split("?")[0] if "?" in url else url

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        if page.locator("#productTitle").count() > 0:
            title = page.locator("#productTitle").first.inner_text().strip()

        for sel in [".a-price-whole", ".a-price .a-offscreen", "#priceblock_ourprice", "#corePriceDisplay_desktop_feature_div .a-price-whole"]:
            elem = page.locator(sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 0:
                    price = val
                    break

        offer_boxes = page.locator("#itembox-InstantBankDiscount, .offers-items")
        for i in range(min(offer_boxes.count(), 3)):
            t = offer_boxes.nth(i).inner_text().strip()
            if t:
                offers.append(t)
    except Exception as e:
        print(f"Scrape error (Amazon): {e}")

    return title, price, offers

def scrape_item(page, url):
    if "flipkart.com" in url:
        return "Flipkart", *scrape_flipkart(page, url)
    return "Amazon", *scrape_amazon(page, url)

def process_telegram_commands(page, products):
    updates = get_telegram_updates()
    if not updates:
        return products, False

    modified = False
    latest_update_id = 0

    for upd in updates:
        latest_update_id = upd["update_id"]
        msg = upd.get("message", {})
        sender_id = str(msg.get("chat", {}).get("id", "")).strip()
        text = msg.get("text", "").strip()

        if sender_id != CHAT_ID or not text:
            continue

        parts = text.split()
        cmd = parts[0].lower()

        # /add <url> <target>
        if cmd == "/add" and len(parts) >= 3:
            raw_url = parts[1]
            try:
                target_p = float(parts[2])
            except ValueError:
                send_telegram("❌ Target price must be a number. Example:\n`/add https://... 1500`")
                continue

            send_telegram("🔍 Analyzing product link...")
            platform, title, price, _ = scrape_item(page, raw_url)
            clean_url = raw_url.split("?")[0]

            new_item = {
                "id": len(products) + 1,
                "url": clean_url,
                "platform": platform,
                "title": title[:60],
                "last_price": price,
                "target_price": target_p
            }
            products.append(new_item)
            modified = True

            clean_title = escape_markdown(new_item['title'])
            send_telegram(
                f"✅ *Added to Watchlist!*\n\n"
                f"📦 *Product:* {clean_title}\n"
                f"🏷 *Current Price:* ₹{price:,.0f}\n"
                f"🎯 *Alert Target:* ₹{target_p:,.0f}\n"
                f"🏬 *Platform:* {platform}"
            )

        # /list
        elif cmd == "/list":
            if not products:
                send_telegram("📋 *Your watchlist is empty.*\nAdd an item using:\n`/add <url> <target_price>`")
            else:
                lines = ["📋 *Current Tracked Items:*"]
                for i, p in enumerate(products, 1):
                    p["id"] = i
                    safe_title = escape_markdown(p['title'])
                    lines.append(
                        f"*{i}. [{p['platform']}]* {safe_title}\n"
                        f"   • Last Recorded Price: ₹{p['last_price']:,.0f}\n"
                        f"   • Target Alert: ₹{p['target_price']:,.0f}\n"
                        f"   • [View Product]({p['url']})"
                    )
                send_telegram("\n\n".join(lines))

        # /remove <number>
        elif cmd == "/remove" and len(parts) >= 2:
            try:
                idx = int(parts[1]) - 1
                if 0 <= idx < len(products):
                    removed = products.pop(idx)
                    modified = True
                    safe_title = escape_markdown(removed['title'])
                    send_telegram(f"🗑 Removed *{safe_title}* from alert list.")
                else:
                    send_telegram("❌ Item number not found in `/list`.")
            except ValueError:
                send_telegram("❌ Please provide a valid index number. Example: `/remove 1`")

        # /help or /start
        elif cmd in ["/help", "/start"]:
            send_telegram(
                "🤖 *Price Tracker Bot Commands:*\n\n"
                "• `/add <url> <target>` - Track a product\n"
                "• `/list` - View watchlist status\n"
                "• `/remove <num>` - Delete product from watchlist\n\n"
                "_Automated checks run every 4 hours._"
            )

    if latest_update_id > 0:
        get_telegram_updates(offset=latest_update_id + 1)

    return products, modified

def check_price_drops(page, products):
    modified = False
    for item in products:
        platform, title, current_price, offers = scrape_item(page, item["url"])
        if current_price <= 0:
            continue

        prev_price = item.get("last_price", 0.0)
        target = item.get("target_price", 0.0)

        # Drop detection with 'From -> To' formatting
        if current_price < prev_price and prev_price > 0:
            drop_diff = prev_price - current_price
            send_telegram(
                f"📉 *Price Drop Alert!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Previous Price: ₹{prev_price:,.0f}\n"
                f"• New Price: ₹{current_price:,.0f} (Dropped by ₹{drop_diff:,.0f})\n"
                f"• Your Target: ₹{target:,.0f}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        # Target hit notification
        if current_price <= target and prev_price > target:
            send_telegram(
                f"🎯 *Target Price Reached!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Dropped to: ₹{current_price:,.0f}\n"
                f"• Target was: ₹{target:,.0f}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        if current_price != prev_price:
            item["last_price"] = current_price
            modified = True

    return products, modified

def main():
    products = load_products()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox", "--disable-setuid-sandbox"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            viewport={"width": 1366, "height": 768}
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        # 1. Process instant Telegram messages
        products, modified_cmds = process_telegram_commands(page, products)

        # 2. Check price updates on all items
        products, modified_prices = check_price_drops(page, products)

        browser.close()

    if modified_cmds or modified_prices:
        save_products(products)

if __name__ == "__main__":
    main()
