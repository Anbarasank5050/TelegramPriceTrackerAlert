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
        print("Missing Telegram credentials!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    try:
        res = requests.post(url, json=payload, timeout=20)
        print(f"Telegram status: {res.status_code}")
        if res.status_code != 200:
            print(f"Telegram error: {res.text}")
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")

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
    if not text:
        return 0.0
    cleaned = re.sub(r"[^\d.]", "", text).rstrip(".")
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = f"{parts[0]}.{parts[1]}"
    try:
        return float(cleaned)
    except Exception:
        return 0.0

def resolve_url(url: str) -> str:
    """Follows amzn.in and fkrt.it redirects to the final canonical URL."""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        }
        res = requests.head(url, allow_redirects=True, timeout=15, headers=headers)
        return res.url if res.url else url
    except Exception:
        return url

def scrape_flipkart(page, url):
    title = "Flipkart Product"
    price = 0.0
    offers = []
    clean_url = url.split("?")[0] if "?" in url else url

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        for close_sel in ["button._2KpZ6l._2doB4z", "span._30XB9F", "button.QqFHMw"]:
            if page.locator(close_sel).count() > 0:
                try:
                    page.locator(close_sel).first.click(timeout=1500)
                    break
                except Exception:
                    pass

        for t_sel in ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0 and elem.inner_text().strip():
                title = elem.inner_text().strip()
                break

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

        offer_elements = page.locator("li._16e7Wv, div._27r9r0, span.row._2pd1vg")
        for i in range(min(offer_elements.count(), 2)):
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

    # Resolve any short links first
    resolved_url = resolve_url(url)
    clean_url = resolved_url.split("?")[0] if "?" in resolved_url else resolved_url

    try:
        # Pre-set Amazon India regional cookies so prices always show in INR
        page.context.add_cookies([
            {"name": "i18n-prefs", "value": "INR", "domain": ".amazon.in", "path": "/"},
            {"name": "lc-acbin", "value": "en_IN", "domain": ".amazon.in", "path": "/"},
            {"name": "sp-cdn", "value": '"L5Z9:IN"', "domain": ".amazon.in", "path": "/"}
        ])

        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        # Detect robot challenge
        if "captcha" in page.url.lower() or "Robot Check" in page.title():
            print("Amazon CAPTCHA hit, reloading...")
            page.wait_for_timeout(2500)
            page.reload(wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3500)

        # 1. Product Title
        for t_sel in ["#productTitle", "#title span", "h1#title", "#title"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0 and elem.inner_text().strip():
                title = elem.inner_text().strip()
                break

        # 2. Comprehensive Price Selectors
        price_selectors = [
            ".priceToPay span.a-offscreen",
            "#corePriceDisplay_desktop_feature_div .priceToPay span.a-offscreen",
            ".apexPriceToPay span.a-offscreen",
            "#corePrice_desktop .priceToPay span.a-offscreen",
            "#corePriceDisplay_desktop_feature_div .a-price-whole",
            "#corePrice_feature_div .a-price-whole",
            ".a-price-whole",
            "#priceblock_ourprice",
            "#priceblock_dealprice",
            "#priceblock_saleprice",
            "#tp_price_block_total_price_ww .a-offscreen",
            "#buyBoxAccordion .a-price .a-offscreen",
            ".a-price.a-color-price .a-offscreen",
            "#sns-base-price",
            "#price"
        ]

        for sel in price_selectors:
            elem = page.locator(sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 0:
                    price = val
                    break

        # 3. Fallback: Check JSON-LD and page source scripts
        if price == 0.0:
            content = page.content()
            patterns = [
                r'"priceAmount":\s*([0-9.]+)',
                r'"buyingPrice":\s*([0-9.]+)',
                r'"price":\s*"([0-9,.]+)"',
                r'"currentPrice":\s*([0-9.]+)',
                r'₹\s*([0-9,]+(?:\.[0-9]{2})?)'
            ]
            for pat in patterns:
                matches = re.findall(pat, content)
                for m in matches:
                    val = clean_price(m)
                    if val > 50.0:  # avoid picking up ₹0 or single digit counts
                        price = val
                        break
                if price > 0:
                    break

        # 4. Bank Discount Offers
        offer_boxes = page.locator("#itembox-InstantBankDiscount, .offers-items, #sopp_feature_div, .bank-offers")
        for i in range(min(offer_boxes.count(), 2)):
            t = offer_boxes.nth(i).inner_text().strip()
            if t:
                single_line = " ".join(t.split())
                offers.append(single_line)

    except Exception as e:
        print(f"Scrape error (Amazon): {e}")

    return title, price, offers, clean_url

def scrape_item(page, url):
    if "flipkart.com" in url:
        title, price, offers = scrape_flipkart(page, url)
        return "Flipkart", title, price, offers, url.split("?")[0]
    else:
        title, price, offers, final_url = scrape_amazon(page, url)
        return "Amazon", title, price, offers, final_url

def get_incoming_command():
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if not event_path or not os.path.exists(event_path):
        return None, None
    try:
        with open(event_path, "r") as f:
            data = json.load(f)
            client_payload = data.get("client_payload", {})
            return str(client_payload.get("chat_id", "")), client_payload.get("text", "")
    except Exception:
        return None, None

def process_command(page, products):
    sender_id, text = get_incoming_command()
    if not text:
        return products, False, False

    if sender_id and CHAT_ID and sender_id != CHAT_ID:
        print(f"Ignored unauthorized chat: {sender_id}")
        return products, False, False

    parts = text.strip().split()
    if not parts:
        return products, False, False
    cmd = parts[0].lower()

    if cmd == "/add" and len(parts) >= 3:
        raw_url = parts[1]
        try:
            target_p = float(parts[2])
        except ValueError:
            send_telegram("❌ Target price must be a number. Example:\n`/add https://... 1500`")
            return products, False, True

        send_telegram("🔍 Resolving link and checking price...")
        platform, title, price, offers, resolved_url = scrape_item(page, raw_url)

        new_item = {
            "id": len(products) + 1,
            "url": resolved_url,
            "platform": platform,
            "title": title[:65],
            "last_price": price,
            "target_price": target_p
        }
        products.append(new_item)
        clean_title = escape_markdown(new_item['title'])

        if 0 < price <= target_p:
            buy_advice = "\n\n🟢 *BUY RECOMMENDATION*: Current price is already below your alert target!"
        elif price > 0:
            diff = price - target_p
            buy_advice = f"\n\n⏳ *Tracking Active*: Currently ₹{diff:,.0f} above target. We will alert you on drops."
        else:
            buy_advice = "\n\n⚠️ *Price currently hidden or unlisted*: We will keep monitoring for updates."

        price_str = f"₹{price:,.0f}" if price > 0 else "Unavailable"
        offer_str = f"\n💳 *Offers:* {escape_markdown(offers[0][:80])}" if offers else ""

        send_telegram(
            f"✅ *Added to Watchlist!*\n\n"
            f"📦 *Product:* {clean_title}\n"
            f"🏷 *Current Price:* {price_str}\n"
            f"🎯 *Target Price:* ₹{target_p:,.0f}\n"
            f"🏬 *Platform:* {platform}{offer_str}{buy_advice}"
        )
        return products, True, True

    elif cmd == "/list":
        if not products:
            send_telegram("📋 *Your watchlist is empty.*\nAdd an item using:\n`/add <url> <target_price>`")
        else:
            lines = ["📋 *Current Watchlist Items:*"]
            for i, p in enumerate(products, 1):
                p["id"] = i
                safe_title = escape_markdown(p['title'])
                status_icon = "🟢" if 0 < p['last_price'] <= p['target_price'] else "⚪"
                p_display = f"₹{p['last_price']:,.0f}" if p['last_price'] > 0 else "Unavailable"
                lines.append(
                    f"{status_icon} *{i}. [{p['platform']}]* {safe_title}\n"
                    f"   • Last Price: {p_display} | Target: ₹{p['target_price']:,.0f}\n"
                    f"   • [View Product]({p['url']})"
                )
            lines.append("\n_Send `/status` for live price updates across all products._")
            send_telegram("\n\n".join(lines))
        return products, False, True

    elif cmd in ["/status", "/update", "/check"]:
        if not products:
            send_telegram("📋 Watchlist is empty. Add a product first using `/add`.")
            return products, False, True

        send_telegram("🔄 *Fetching live prices for all items in your list...*")
        lines = ["📊 *Live Watchlist Status Report:*\n"]
        db_modified = False

        for i, item in enumerate(products, 1):
            platform, title, current_price, offers, _ = scrape_item(page, item["url"])
            prev_price = item.get("last_price", 0.0)
            target = item.get("target_price", 0.0)
            clean_title = escape_markdown(title[:55])

            if current_price > 0 and current_price != prev_price:
                item["last_price"] = current_price
                db_modified = True

            price_display = f"₹{current_price:,.0f}" if current_price > 0 else "Unavailable"
            prev_display = f"₹{prev_price:,.0f}" if prev_price > 0 else "N/A"

            if 0 < current_price <= target:
                rec_box = "🟢 *BUY RECOMMENDATION*: Price is BELOW your target!"
            elif current_price > target:
                rec_box = f"⏳ Above target by ₹{abs(current_price - target):,.0f}"
            else:
                rec_box = "⚠️ Status: Price Unavailable"

            entry = (
                f"*{i}. [{platform}]* {clean_title}\n"
                f"   • Current Price: *{price_display}*\n"
                f"   • Previous Price: {prev_display}\n"
                f"   • Target Price: ₹{target:,.0f}\n"
                f"   • {rec_box}\n"
                f"   • [Open Deal]({item['url']})"
            )
            lines.append(entry)

        send_telegram("\n\n".join(lines))
        return products, db_modified, True

    elif cmd == "/remove" and len(parts) >= 2:
        try:
            idx = int(parts[1]) - 1
            if 0 <= idx < len(products):
                removed = products.pop(idx)
                safe_title = escape_markdown(removed['title'])
                send_telegram(f"🗑 Removed *{safe_title}* from alert list.")
                return products, True, True
            else:
                send_telegram("❌ Item index not found. Send `/list` to view item numbers.")
        except ValueError:
            send_telegram("❌ Please provide a valid index number. Example: `/remove 1`")
        return products, False, True

    elif cmd in ["/help", "/start"]:
        send_telegram(
            "🤖 *Deal Tracker Bot Commands:*\n\n"
            "• `/add <url> <target>` - Track a product with target price\n"
            "• `/status` - Live check all items, current vs previous vs target\n"
            "• `/list` - View saved watchlist\n"
            "• `/remove <num>` - Delete an item\n\n"
            "_Automated checks run every 4 hours._"
        )
        return products, False, True

    return products, False, False

def check_routine_price_drops(page, products):
    modified = False
    alerts_triggered = 0

    for item in products:
        platform, title, current_price, offers, _ = scrape_item(page, item["url"])
        if current_price <= 0:
            continue

        prev_price = item.get("last_price", 0.0)
        target = item.get("target_price", 0.0)

        if current_price <= target and prev_price > target:
            alerts_triggered += 1
            send_telegram(
                f"🎯 *TARGET PRICE REACHED!*\n\n"
                f"*{escape_markdown(title[:60])}*\n\n"
                f"• Current Price: *₹{current_price:,.0f}*\n"
                f"• Target Price: ₹{target:,.0f}\n"
                f"• Previous Price: ₹{prev_price:,.0f}\n\n"
                f"🟢 *BUY RECOMMENDATION*: This product is at or below your target price!\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )
        elif current_price < prev_price and prev_price > 0:
            alerts_triggered += 1
            drop_diff = prev_price - current_price
            send_telegram(
                f"📉 *Price Drop Alert!*\n\n"
                f"*{escape_markdown(title[:60])}*\n\n"
                f"• Previous: ₹{prev_price:,.0f}\n"
                f"• New Price: *₹{current_price:,.0f}* (-₹{drop_diff:,.0f})\n"
                f"• Your Target: ₹{target:,.0f}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        if current_price != prev_price:
            item["last_price"] = current_price
            modified = True

    if alerts_triggered == 0 and len(products) > 0:
        send_telegram("ℹ *Routine 4-Hour Check Complete*: All tracked items checked. No price drops detected.")

    return products, modified

def main():
    products = load_products()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage"
            ]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            viewport={"width": 1366, "height": 768},
            extra_http_headers={
                "Accept-Language": "en-IN,en;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "sec-ch-ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"'
            }
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        products, mod_cmd, command_handled = process_command(page, products)

        mod_routine = False
        if not command_handled and products:
            products, mod_routine = check_routine_price_drops(page, products)

        browser.close()

    if mod_cmd or mod_routine:
        save_products(products)
        print("Updated products.json successfully.")

if __name__ == "__main__":
    main()
