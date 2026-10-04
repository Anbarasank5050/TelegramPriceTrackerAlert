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
    """Escapes special characters so Telegram Markdown never crashes."""
    escape_chars = r"_*`[]()"
    return re.sub(r"([%s])" % re.escape(escape_chars), r"\\\1", str(text))

def send_telegram(text: str):
    if not BOT_TOKEN or not CHAT_ID:
        print("Cannot send alert: Missing Telegram secrets!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    try:
        res = requests.post(url, json=payload, timeout=15)
        print(f"Telegram status: {res.status_code}")
        if res.status_code != 200:
            print(f"Telegram error response: {res.text}")
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")

def get_telegram_updates(offset=None):
    if not BOT_TOKEN:
        return []
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"timeout": 5}
    if offset:
        params["offset"] = offset
    try:
        res = requests.get(url, params=params, timeout=10)
        data = res.json()
        return data.get("result", []) if data.get("ok") else []
    except Exception as e:
        print(f"Error fetching updates: {e}")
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

    # Clean tracking query parameters to avoid regional redirect issues
    clean_url = url.split("?")[0] if "?" in url else url
    print(f"Scraping Flipkart clean URL: {clean_url}")

    page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)

    # 1. Close login popup if present
    for close_sel in ["button._2KpZ6l._2doB4z", "span._30XB9F", "button.QqFHMw"]:
        if page.locator(close_sel).count() > 0:
            try:
                page.locator(close_sel).first.click(timeout=1500)
                break
            except Exception:
                pass

    # 2. Extract Title
    title_selectors = ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "span.VU-ZEz", "h1"]
    for t_sel in title_selectors:
        elem = page.locator(t_sel).first
        if elem.count() > 0 and elem.inner_text().strip():
            title = elem.inner_text().strip()
            break

    # 3. Extract Price via standard Flipkart elements
    price_selectors = [
        "div.Nx9bqj.CxhGGd",
        "div.Nx9bqj",
        "div._30jeq3._16Jk6d",
        "div._30jeq3",
        "._25b18c .Nx9bqj"
    ]
    for p_sel in price_selectors:
        p_elem = page.locator(p_sel).first
        if p_elem.count() > 0:
            val = clean_price(p_elem.inner_text())
            if val > 0:
                price = val
                break

    # 4. Fallback: Search page source for embedded JSON price
    if price == 0.0:
        html = page.content()
        match = re.search(r'"price":\s*(\d+)', html)
        if match:
            price = float(match.group(1))

    # 5. Extract top card offers
    offer_elements = page.locator("li._16e7Wv, div._27r9r0")
    for i in range(min(offer_elements.count(), 3)):
        t = offer_elements.nth(i).inner_text().strip()
        if t:
            offers.append(t.replace("T&C", "").strip())

    return title, price, offers

def scrape_amazon(page, url):
    title = "Amazon Product"
    price = 0.0
    offers = []

    clean_url = url.split("?")[0] if "?" in url else url
    print(f"Scraping Amazon clean URL: {clean_url}")

    page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)

    if page.locator("#productTitle").count() > 0:
        title = page.locator("#productTitle").first.inner_text().strip()

    selectors = [
        ".a-price-whole",
        ".a-price .a-offscreen",
        "#priceblock_ourprice",
        "#priceblock_dealprice",
        "#corePriceDisplay_desktop_feature_div .a-price-whole"
    ]
    for sel in selectors:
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

    return title, price, offers

def process_incoming_commands(page, products):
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

        # /add <url> <target_price>
        if cmd == "/add" and len(parts) >= 3:
            raw_url = parts[1]
            try:
                target_p = float(parts[2])
            except ValueError:
                send_telegram("❌ Target price must be a valid number. Example:\n`/add https://... 1500`")
                continue

            send_telegram("🔍 Analyzing product link...")

            if "flipkart.com" in raw_url:
                platform = "Flipkart"
                title, price, offers = scrape_flipkart(page, raw_url)
            else:
                platform = "Amazon"
                title, price, offers = scrape_amazon(page, raw_url)

            # Strip query string for cleaner saving
            stored_url = raw_url.split("?")[0] if "?" in raw_url else raw_url

            new_item = {
                "id": len(products) + 1,
                "url": stored_url,
                "platform": platform,
                "title": title[:60],
                "last_price": price,
                "target_price": target_p
            }
            products.append(new_item)
            modified = True

            clean_title = escape_markdown(new_item['title'])
            msg_text = (
                f"✅ *Added to Watchlist!*\n\n"
                f"📦 *Product:* {clean_title}\n"
                f"🏷 *Current Price:* ₹{price:,.0f}\n"
                f"🎯 *Alert Target:* ₹{target_p:,.0f}\n"
                f"🏬 *Platform:* {platform}"
            )
            send_telegram(msg_text)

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
                        f"   • Last Price: ₹{p['last_price']:,.0f} | Target: ₹{p['target_price']:,.0f}"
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
                    send_telegram(f"🗑 Removed *{safe_title}* from your alert list.")
                else:
                    send_telegram("❌ Item number not found. Send `/list` to view your items.")
            except ValueError:
                send_telegram("❌ Please provide a valid index number. Example: `/remove 1`")

        # /help or /start
        elif cmd in ["/help", "/start"]:
            send_telegram(
                "🤖 *Price Tracker Bot Online!*\n\n"
                "• `/add <url> <target>` - Track a product\n"
                "• `/list` - View watchlist\n"
                "• `/remove <num>` - Delete product"
            )

    if latest_update_id > 0:
        get_telegram_updates(offset=latest_update_id + 1)

    return products, modified

def main():
    products = load_products()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox"
            ]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            viewport={"width": 1366, "height": 768}
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        products, modified = process_incoming_commands(page, products)
        browser.close()

    if modified:
        save_products(products)

if __name__ == "__main__":
    main()
