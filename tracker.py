import os
import re
import json
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()
DB_FILE = "products.json"

# --- TELEGRAM HELPER FUNCTIONS ---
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
    params = {"timeout": 5}
    if offset:
        params["offset"] = offset
    try:
        res = requests.get(url, params=params, timeout=10)
        data = res.json()
        return data.get("result", [])
    except Exception as e:
        print(f"Error fetching updates: {e}")
        return []

# --- DATABASE HELPERS ---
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

# --- SCRAPER LOGIC ---
def scrape_item(page, url: str):
    platform = "Flipkart" if "flipkart.com" in url else "Amazon"
    title = f"{platform} Product"
    price = 0.0
    offers = []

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
            offer_boxes = page.locator("#itembox-InstantBankDiscount, .offers-items")
            for i in range(min(offer_boxes.count(), 3)):
                t = offer_boxes.nth(i).inner_text().strip()
                if t:
                    offers.append(t)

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
            offer_elements = page.locator("li._16e7Wv, div._27r9r0, span.row._2pd1vg")
            for i in range(min(offer_elements.count(), 3)):
                t = offer_elements.nth(i).inner_text().strip()
                if t:
                    offers.append(t.replace("T&C", "").strip())
    except Exception as e:
        print(f"Scrape error on {url}: {e}")

    return platform, title, price, offers

# --- PROCESS INCOMING TELEGRAM COMMANDS ---
def process_incoming_commands(page, products):
    updates = get_telegram_updates()
    if not updates:
        return products, False

    modified = False
    latest_update_id = 0

    for upd in updates:
        latest_update_id = upd["update_id"]
        msg = upd.get("message", {})
        sender_id = str(msg.get("chat", {}).get("id", ""))
        text = msg.get("text", "").strip()

        # Security: only respond to your personal chat ID
        if sender_id != CHAT_ID or not text:
            continue

        parts = text.split()
        cmd = parts[0].lower()

        # /add <url> <target_price>
        if cmd == "/add" and len(parts) >= 3:
            url = parts[1]
            try:
                target_p = float(parts[2])
            except ValueError:
                send_telegram("❌ Target price must be a valid number. Example:\n`/add https://... 15000`")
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

        # /list
        elif cmd == "/list":
            if not products:
                send_telegram("📋 *Your watchlist is empty.*\nAdd an item using:\n`/add <url> <target_price>`")
            else:
                lines = ["📋 *Current Tracked Items:*"]
                for i, p in enumerate(products, 1):
                    p["id"] = i  # keep IDs sequential
                    lines.append(f"*{i}. [{p['platform']}]* {p['title']}\n   • Last Price: ₹{p['last_price']:,.0f} | Target: ₹{p['target_price']:,.0f}\n   • [Link]({p['url']})")
                send_telegram("\n\n".join(lines))

        # /remove <number>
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

        # /help
        elif cmd in ["/help", "/start"]:
            send_telegram(
                "🤖 *Price Tracker Bot Commands:*\n\n"
                "• `/add <url> <target>` - Track a new Amazon/Flipkart product\n"
                "• `/list` - View all active items & current prices\n"
                "• `/remove <num>` - Delete product from watchlist\n"
                "• `/check` - Trigger immediate deal comparison"
            )

    # Acknowledge processed Telegram messages so they don't re-trigger
    if latest_update_id > 0:
        get_telegram_updates(offset=latest_update_id + 1)

    return products, modified

# --- CHECK ACTIVE WATCHLIST PRICES ---
def check_price_drops(page, products):
    modified = False
    for item in products:
        platform, title, current_price, offers = scrape_item(page, item["url"])
        if current_price <= 0:
            continue

        prev_price = item.get("last_price", 0.0)
        target = item.get("target_price", 0.0)

        # 1. Price drop alert
        if current_price < prev_price and prev_price > 0:
            drop_diff = prev_price - current_price
            send_telegram(
                f"📉 *Price Dropped!*\n\n"
                f"*{title[:60]}...*\n\n"
                f"• Previous: ₹{prev_price:,.0f}\n"
                f"• New Price: ₹{current_price:,.0f} (-₹{drop_diff:,.0f})\n"
                f"• Target: ₹{target:,.0f}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        # 2. Target hit alert
        if current_price <= target and prev_price > target:
            send_telegram(
                f"🎯 *Target Price Reached!*\n\n"
                f"*{title[:60]}...*\n\n"
                f"• Current Price: ₹{current_price:,.0f}\n"
                f"• Target Met: ₹{target:,.0f}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        # Update saved state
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
            locale="en-IN"
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        # 1. Process any incoming Telegram commands (/add, /list, /remove)
        products, modified_cmds = process_incoming_commands(page, products)

        # 2. Check deals across all tracked items
        products, modified_prices = check_price_drops(page, products)

        browser.close()

    # Save to JSON file if anything changed
    if modified_cmds or modified_prices:
        save_products(products)
        print("Database updated with new entries/prices.")

if __name__ == "__main__":
    main()
