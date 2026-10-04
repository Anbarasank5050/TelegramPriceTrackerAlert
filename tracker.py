import os
import re
import json
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RAW_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
# Clean up any accidental spaces or newlines in the secret
CHAT_ID = str(RAW_CHAT_ID).strip().replace('"', '').replace("'", "")
DB_FILE = "products.json"

print("--- DIAGNOSTICS START ---")
print(f"Loaded Configured CHAT_ID: '{CHAT_ID}'")
print(f"BOT_TOKEN present: {bool(BOT_TOKEN)}")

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
        print(f"Send status: {res.status_code} | Response: {res.text}")
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")

def get_telegram_updates(offset=None):
    if not BOT_TOKEN:
        print("Cannot get updates: BOT_TOKEN is empty.")
        return []
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"timeout": 5}
    if offset:
        params["offset"] = offset
    try:
        res = requests.get(url, params=params, timeout=10)
        data = res.json()
        if not data.get("ok"):
            print(f"Telegram API Error: {data}")
            return []
        return data.get("result", [])
    except Exception as e:
        print(f"Error fetching updates from Telegram: {e}")
        return []

def load_products():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r") as f:
                return json.load(f)
        except Exception as e:
            print(f"Error reading {DB_FILE}: {e}")
            return []
    return []

def save_products(products):
    with open(DB_FILE, "w") as f:
        json.dump(products, f, indent=2)
    print(f"Saved {len(products)} products to {DB_FILE}")

def clean_price(text: str) -> float:
    nums = re.sub(r"[^\d.]", "", text)
    return float(nums) if nums else 0.0

def scrape_item(page, url: str):
    platform = "Flipkart" if "flipkart.com" in url else "Amazon"
    title = f"{platform} Product"
    price = 0.0
    offers = []

    print(f"Scraping ({platform}): {url}")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)

        if platform == "Amazon":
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

        elif platform == "Flipkart":
            page.wait_for_timeout(3000)
            title_elem = page.locator("span.B_NuCI, h1._6EBuvT, h1.VU-ZEz").first
            if title_elem.count() > 0:
                title = title_elem.inner_text().strip()
            selectors = ["div._30jeq3._16Jk6d", "div.Nx9bqj.CxhGGd", "div._30jeq3", "div.Nx9bqj"]
            for sel in selectors:
                elem = page.locator(sel).first
                if elem.count() > 0:
                    val = clean_price(elem.inner_text())
                    if val > 0:
                        price = val
                        break
    except Exception as e:
        print(f"Scrape error on {url}: {e}")

    print(f"Scraped Title: {title[:40]}... | Found Price: ₹{price}")
    return platform, title, price, offers

def process_incoming_commands(page, products):
    updates = get_telegram_updates()
    print(f"Total pending messages received from Telegram: {len(updates)}")
    
    if not updates:
        return products, False

    modified = False
    latest_update_id = 0

    for upd in updates:
        latest_update_id = upd["update_id"]
        msg = upd.get("message", {})
        sender_id = str(msg.get("chat", {}).get("id", "")).strip()
        text = msg.get("text", "").strip()

        print(f"Received message: '{text}' from Chat ID: '{sender_id}'")

        # Verify chat ID match
        if sender_id != CHAT_ID:
            print(f"SECURITY MISMATCH: Incoming Chat ID '{sender_id}' does not match your Secret CHAT_ID '{CHAT_ID}'. Skipping!")
            continue

        parts = text.split()
        if not parts:
            continue
        cmd = parts[0].lower()

        if cmd == "/add" and len(parts) >= 3:
            url = parts[1]
            try:
                target_p = float(parts[2])
            except ValueError:
                send_telegram("❌ Target price must be a number. Example:\n`/add https://... 15000`")
                continue

            send_telegram(f"🔍 Analyzing link and extracting details...")
            platform, title, price, offers = scrape_item(page, url)

            new_item = {
                "id": len(products) + 1,
                "url": url,
                "platform": platform,
                "title": title[:50],
                "last_price": price,
                "target_price": target_p
            }
            products.append(new_item)
            modified = True
            send_telegram(
                f"✅ *Added to Watchlist!*\n\n"
                f"📦 *{new_item['title']}*\n"
                f"🏷 *Current Price:* ₹{price:,.0f}\n"
                f"🎯 *Alert Target:* ₹{target_p:,.0f}\n"
                f"🏬 *Platform:* {platform}"
            )

        elif cmd == "/list":
            if not products:
                send_telegram("📋 *Your watchlist is empty.*\nAdd an item using:\n`/add <url> <target_price>`")
            else:
                lines = ["📋 *Current Tracked Items:*"]
                for i, p in enumerate(products, 1):
                    p["id"] = i
                    lines.append(f"*{i}. [{p['platform']}]* {p['title']}\n   • Last Price: ₹{p['last_price']:,.0f} | Target: ₹{p['target_price']:,.0f}\n   • [Link]({p['url']})")
                send_telegram("\n\n".join(lines))

        elif cmd == "/remove" and len(parts) >= 2:
            try:
                idx = int(parts[1]) - 1
                if 0 <= idx < len(products):
                    removed = products.pop(idx)
                    modified = True
                    send_telegram(f"🗑 Removed *{removed['title']}* from your alert list.")
                else:
                    send_telegram("❌ Item number not found in `/list`.")
            except ValueError:
                send_telegram("❌ Please provide a valid index number. Example: `/remove 1`")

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
    print(f"Loaded existing products from file: {len(products)}")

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

        products, modified = process_incoming_commands(page, products)
        browser.close()

    if modified:
        save_products(products)
    else:
        print("No changes to database.")
    print("--- DIAGNOSTICS END ---")

if __name__ == "__main__":
    main()
