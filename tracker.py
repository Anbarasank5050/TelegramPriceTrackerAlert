import os
import re
import json
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RAW_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
DEFAULT_CHAT_ID = str(RAW_CHAT_ID).strip().replace('"', '').replace("'", "")
DB_FILE = "products.json"

def escape_markdown(text: str) -> str:
    escape_chars = r"_*`[]()"
    return re.sub(r"([%s])" % re.escape(escape_chars), r"\\\1", str(text))

def send_telegram(text: str, target_chat_id: str = None):
    chat = str(target_chat_id).strip() if target_chat_id else DEFAULT_CHAT_ID
    if not BOT_TOKEN or not chat:
        print("Missing Telegram bot token or chat ID!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    try:
        res = requests.post(url, json=payload, timeout=20)
        print(f"Telegram status: {res.status_code} sent to {chat}")
        if res.status_code != 200:
            print(f"Telegram error response: {res.text}")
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
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        }
        res = requests.head(url, allow_redirects=True, timeout=15, headers=headers)
        return res.url if res.url else url
    except Exception:
        return url

def clean_flipkart_url(url: str) -> str:
    if "dl.flipkart.com" in url or "fkrt.it" in url:
        return resolve_url(url)
    return url

def extract_asin(url: str) -> str:
    match = re.search(r"/(?:dp|gp/product|d)/([A-Z0-9]{10})", url)
    if match:
        return match.group(1)
    match = re.search(r"[?&]asin=([A-Z0-9]{10})", url)
    return match.group(1) if match else None

def clean_and_deduplicate_offers(raw_offers):
    blacklist = [
        "partner offers", "get gst invoice", "sign up for free", 
        "best value for you", "view plans", "terms & conditions",
        "terms and conditions", "credit card • cashback", "instant loan",
        "bank offers", "emi offers", "apply for card"
    ]
    
    cleaned_pool = []
    for off in raw_offers:
        c = re.sub(r'[\s.…]+$', '', str(off)).strip()
        c = re.sub(r'\s+', ' ', c)
        lower_c = c.lower()
        if any(bad in lower_c for bad in blacklist):
            continue
        if len(c) > 6:
            cleaned_pool.append(c)

    final_offers = []
    for item in cleaned_pool:
        is_sub = False
        for other in cleaned_pool:
            if item != other and item.lower() in other.lower():
                is_sub = True
                break
        if not is_sub and item not in final_offers:
            final_offers.append(item)

    return final_offers

def scrape_flipkart(page, url):
    title = "Flipkart Product"
    price = 0.0
    offers = []
    in_stock = True

    clean_url = clean_flipkart_url(url)

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)

        # 1. Close login popup
        for close_sel in ["button._2KpZ6l._2doB4z", "span._30XB9F", "button.QqFHMw"]:
            if page.locator(close_sel).count() > 0:
                try:
                    page.locator(close_sel).first.click(timeout=1500)
                    break
                except Exception:
                    pass

        # 2. Scroll to hydrate price and offers
        page.mouse.wheel(0, 450)
        page.wait_for_timeout(2000)

        # 3. Product Title
        for t_sel in ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0 and elem.inner_text().strip():
                title = elem.inner_text().strip()
                break

        # 4. Out of Stock Detection
        body_text = page.locator("body").inner_text()
        notify_btn = page.locator("button:has-text('Notify Me'), div:has-text('Notify Me')")
        if notify_btn.count() > 0 or "Notify Me" in body_text:
            in_stock = False
        elif "Currently Out of Stock" in body_text or "Sold Out" in body_text:
            in_stock = False

        # 5. Extract Price (Multi-stage fallback)
        price_selectors = [
            "div.Nx9bqj.CxhGGd",
            "div.Nx9bqj",
            "div._30jeq3._16Jk6d",
            "div._30jeq3",
            "div.hl05eU div.Nx9bqj",
            "div.CxhGGd",
            "div._25b18c div.Nx9bqj",
            "div._25b18c div._30jeq3"
        ]
        for p_sel in price_selectors:
            elem = page.locator(p_sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 100:
                    price = val
                    break

        # Fallback A: Search body for "₹...,... " next to MRP or Buy now
        if price == 0.0:
            m_bn = re.search(r'Buy now\s*(?:at)?\s*₹\s*([0-9,]+)', body_text, re.IGNORECASE)
            if m_bn:
                price = clean_price(m_bn.group(1))

        # Fallback B: Deep JSON-LD / Redux State search
        if price == 0.0:
            html = page.content()
            patterns = [
                r'"sellingPrice":\s*(\d+)',
                r'"finalPrice":\s*(\d+)',
                r'"specialPrice":\s*(\d+)',
                r'"price":\s*(\d+)',
                r'"value":\s*(\d+)[^}]*?"currency":\s*"INR"'
            ]
            for pat in patterns:
                m = re.search(pat, html)
                if m:
                    val = float(m.group(1))
                    if val > 100:
                        price = val
                        break

        # 6. EMI Offers
        # if "EMI offers" in body_text:
        #     emi_section = body_text.split("EMI offers", 1)[1]
        #     for stop in ["Instant loan", "Apply for Card", "Exchange offer", "Specifications", "Ratings"]:
        #         if stop in emi_section:
        #             emi_section = emi_section.split(stop, 1)[0]
        #     clean_emi = re.sub(r'\s+', ' ', emi_section)

        #     emi_matches = re.findall(
        #         r'(₹\s*[0-9,]+\s*/m)[\s\S]{1,60}?([A-Za-z0-9 ]+?Bank)[\s\S]{1,60}?(₹\s*[0-9,]+\s*off)',
        #         clean_emi,
        #         re.IGNORECASE
        #     )
        #     for rate, bank, off in emi_matches:
        #         clean_rate = rate.replace(" ", "")
        #         clean_off = off.strip()
        #         clean_bank = bank.replace("Apply", "").strip()
        #         offers.append(f"EMI: {clean_off} on {clean_bank} ({clean_rate})")

        # # 7. Standard Bank Offers
        # if "Bank offers" in body_text:
        #     bank_section = body_text.split("Bank offers", 1)[1]
        #     for stop in ["EMI offers", "Instant loan", "Apply for Card", "Exchange offer", "Specifications"]:
        #         if stop in bank_section:
        #             bank_section = bank_section.split(stop, 1)[0]
        #     clean_bank = re.sub(r'\s+', ' ', bank_section).replace("Apply", "").replace("Best value for you", "")
            
        #     bank_matches = re.findall(
        #         r'(₹\s*[0-9,]+(?:\s*off)?)\s+([A-Za-z0-9 ]+?(?:Credit Card|Debit Card|UPI|Cashback|Bank|SBI|Axis|ICICI)[^•\n\>]*)',
        #         clean_bank,
        #         re.IGNORECASE
        #     )
        #     for off, bank in bank_matches:
        #         clean_o = off.strip()
        #         if not clean_o.lower().endswith("off"):
        #             clean_o += " off"
        #         clean_b = bank.strip()
        #         if len(clean_b) > 2 and clean_b.lower() not in ["upi", "bank"]:
        #             offers.append(f"{clean_o} on {clean_b}")

    except Exception as e:
        print(f"Scrape error (Flipkart): {e}")

    filtered_offers = clean_and_deduplicate_offers(offers)
    return title, price, filtered_offers, in_stock, clean_url

def scrape_amazon(page, url):
    title = "Amazon Product"
    price = 0.0
    offers = []
    in_stock = True

    resolved_url = resolve_url(url)
    asin = extract_asin(resolved_url)
    target_url = f"https://www.amazon.in/dp/{asin}" if asin else (resolved_url.split("?")[0] if "?" in resolved_url else resolved_url)

    try:
        page.set_extra_http_headers({
            "Accept-Language": "en-IN,en-GB;q=0.9,en;q=0.8",
            "Referer": "https://www.google.com/"
        })

        page.context.add_cookies([
            {"name": "i18n-prefs", "value": "INR", "domain": ".amazon.in", "path": "/"},
            {"name": "lc-acbin", "value": "en_IN", "domain": ".amazon.in", "path": "/"},
            {"sp-cdn": "L5Z9:IN", "name": "sp-cdn", "value": '"L5Z9:IN"', "domain": ".amazon.in", "path": "/"}
        ])

        page.goto(target_url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3500)

        html = page.content()

        if "api-services-support@amazon.com" in html or "validateCaptcha" in html or "Robot Check" in page.title():
            mobile_url = f"https://www.amazon.in/gp/aw/d/{asin}" if asin else target_url
            page.goto(mobile_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            html = page.content()

        # Title
        for t_sel in ["#productTitle", "#title span", "h1#title", "#title", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0:
                t = elem.inner_text().strip()
                if t and "Amazon" not in t and "Robot" not in t:
                    title = t
                    break

        # Stock Check
        body_text = page.locator("body").inner_text()
        if "Currently unavailable" in body_text or "We don't know when or if this item will be back in stock" in body_text:
            in_stock = False

        # Price
        price_selectors = [
            ".priceToPay span.a-offscreen",
            "#corePriceDisplay_desktop_feature_div .priceToPay span.a-offscreen",
            ".apexPriceToPay span.a-offscreen",
            "#corePrice_desktop .priceToPay span.a-offscreen",
            "#corePriceDisplay_mobile_feature_div .a-price .a-offscreen",
            "#corePrice_mobile .a-price .a-offscreen",
            "#corePriceDisplay_desktop_feature_div .a-price-whole",
            ".a-price-whole",
            "#priceblock_ourprice",
            "#priceblock_dealprice"
        ]

        for sel in price_selectors:
            elem = page.locator(sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 0:
                    price = val
                    break

        if price == 0.0:
            patterns = [
                r'"priceAmount":\s*([0-9.]+)',
                r'"buyingPrice":\s*([0-9.]+)',
                r'"price":\s*"₹?([0-9,.]+)"',
                r'"displayPrice":\s*"₹?([0-9,.]+)"'
            ]
            for pat in patterns:
                m = re.search(pat, html)
                if m:
                    val = clean_price(m.group(1))
                    if val > 0:
                        price = val
                        break

        # Offers
        offer_selectors = ["#itembox-InstantBankDiscount", ".offers-items", "#sopp_feature_div", "#cardOffer_feature_div"]
        for sel in offer_selectors:
            items = page.locator(sel)
            for i in range(min(items.count(), 4)):
                txt = items.nth(i).inner_text().strip()
                lines = [re.sub(r"\s+", " ", l).strip() for l in txt.split("\n") if len(l.strip()) > 10]
                for l in lines:
                    if l not in offers and not l.startswith("See all"):
                        offers.append(l)

    except Exception as e:
        print(f"Scrape error (Amazon): {e}")

    filtered_offers = clean_and_deduplicate_offers(offers)
    return title, price, filtered_offers, in_stock, target_url

def scrape_item(page, url):
    if "flipkart.com" in url or "dl.flipkart.com" in url or "fkrt.it" in url:
        title, price, offers, in_stock, final_url = scrape_flipkart(page, url)
        return "Flipkart", title, price, offers, in_stock, final_url
    else:
        title, price, offers, in_stock, final_url = scrape_amazon(page, url)
        return "Amazon", title, price, offers, in_stock, final_url

def format_offers_block(offers):
    if not offers:
        return ""
    
    bank_pick = None
    emi_pick = None

    for off in offers:
        lower = off.lower()
        if off.startswith("EMI:") or "/m" in lower:
            if not emi_pick:
                emi_pick = off
        else:
            if not bank_pick and not any(k in lower for k in ["upi", "bhim", "gst", "partner"]):
                bank_pick = off

    if not bank_pick and offers:
        for off in offers:
            if not off.startswith("EMI:"):
                bank_pick = off
                break

    lines = []
    if bank_pick:
        clean_b = escape_markdown(bank_pick[:60].strip())
        lines.append(f"   💳 *Bank:* {clean_b}")
    if emi_pick:
        clean_e = escape_markdown(emi_pick[:60].strip())
        lines.append(f"   💳 *EMI:* {clean_e}")

    return "\n" + "\n".join(lines) if lines else ""

def get_incoming_command():
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if not event_path or not os.path.exists(event_path):
        return None, None
    try:
        with open(event_path, "r") as f:
            data = json.load(f)
            client_payload = data.get("client_payload", {})
            chat_id = str(client_payload.get("chat_id", "")).strip()
            text = client_payload.get("text", "")
            return chat_id, text
    except Exception:
        return None, None

def process_command(page, products):
    sender_id, text = get_incoming_command()
    print(f"Received text: '{text}' from sender: '{sender_id}'")

    if not text:
        return products, False, False

    # Send replies directly back to whoever issued this command
    reply_target = sender_id if sender_id else DEFAULT_CHAT_ID

    parts = text.strip().split()
    if not parts:
        return products, False, False
    cmd = parts[0].lower()

    if cmd == "/add" and len(parts) >= 3:
        raw_url = parts[1]
        try:
            target_p = float(parts[2])
        except ValueError:
            send_telegram("❌ Target price must be a number. Example:\n`/add https://... 1500`", reply_target)
            return products, False, True

        send_telegram("🔍 Resolving link, checking stock & bank offers...", reply_target)
        platform, title, price, offers, in_stock, resolved_url = scrape_item(page, raw_url)

        new_item = {
            "id": len(products) + 1,
            "url": resolved_url,
            "platform": platform,
            "title": title[:55],
            "last_price": price,
            "target_price": target_p,
            "in_stock": in_stock
        }
        products.append(new_item)
        clean_title = escape_markdown(new_item['title'])

        stock_badge = "🟢 In Stock" if in_stock else "🔴 Out of Stock"
        price_str = f"₹{price:,.0f}" if price > 0 else "Unavailable"
        offers_msg = format_offers_block(offers)

        if not in_stock:
            buy_advice = "\n\n⚠️ *Currently Out of Stock*: Monitoring for restock!"
        elif 0 < price <= target_p:
            buy_advice = "\n\n🟢 *BUY NOW*: Price is below your target!"
        else:
            diff = price - target_p if price > 0 else 0
            buy_advice = f"\n\n⏳ *Active*: Currently +₹{diff:,.0f} above target."

        send_telegram(
            f"✅ *Added to Watchlist!*\n\n"
            f"📦 *Product:* {clean_title}\n"
            f"📊 *Status:* {stock_badge}\n"
            f"💰 *Price:* {price_str} (Target: ₹{target_p:,.0f})\n"
            f"🏬 *Store:* {platform}"
            f"{offers_msg}"
            f"{buy_advice}",
            reply_target
        )
        return products, True, True

    elif cmd == "/list":
        if not products:
            send_telegram("📋 *Your watchlist is empty.*\nAdd an item using:\n`/add <url> <target_price>`", reply_target)
        else:
            lines = ["📋 *Watchlist Overview:*"]
            for i, p in enumerate(products, 1):
                p["id"] = i
                safe_title = escape_markdown(p['title'])
                stock_icon = "🟢" if p.get('in_stock', True) else "🔴"
                p_display = f"₹{p['last_price']:,.0f}" if p['last_price'] > 0 else "Unavailable"
                lines.append(
                    f"{stock_icon} *{i}. [{p['platform']}]* {safe_title}\n"
                    f"   • Price: {p_display} | Target: ₹{p['target_price']:,.0f}\n"
                    f"   • [Open Link]({p['url']})"
                )
            lines.append("\n_Send `/status` for live prices & best card deals._")
            send_telegram("\n\n".join(lines), reply_target)
        return products, False, True

    elif cmd in ["/status", "/update", "/check"]:
        if not products:
            send_telegram("📋 Watchlist is empty. Add a product first using `/add`.", reply_target)
            return products, False, True

        send_telegram("🔄 *Checking live prices & best offers...*", reply_target)
        lines = [f"📊 *Watchlist Status ({len(products)} items):*\n"]
        db_modified = False

        for i, item in enumerate(products, 1):
            platform, title, current_price, offers, in_stock, _ = scrape_item(page, item["url"])
            prev_price = item.get("last_price", 0.0)
            target = item.get("target_price", 0.0)
            clean_title = escape_markdown(title[:45])

            if current_price > 0 and current_price != prev_price:
                item["last_price"] = current_price
                db_modified = True

            item["in_stock"] = in_stock

            icon = "🔴" if not in_stock else ("🟢" if 0 < current_price <= target else "⚪")

            if current_price > 0:
                diff = current_price - target
                diff_str = f" | +₹{diff:,.0f}" if diff > 0 else " | 🎯 *BELOW TARGET!*"
                price_line = f"₹{current_price:,.0f} (Target: ₹{target:,.0f}{diff_str})"
            else:
                price_line = "Price Unavailable"

            stock_tag = " • *Out of Stock*" if not in_stock else ""
            offers_str = format_offers_block(offers)

            entry = (
                f"{icon} *{i}. [{platform}]* {clean_title}\n"
                f"   💰 {price_line}{stock_tag}"
                f"{offers_str}\n"
                f"   👉 [View Product]({item['url']})"
            )
            lines.append(entry)

        send_telegram("\n\n".join(lines), reply_target)
        return products, db_modified, True

    elif cmd == "/remove" and len(parts) >= 2:
        try:
            target_num = int(parts[1])
            remove_idx = -1
            if 1 <= target_num <= len(products):
                remove_idx = target_num - 1
            else:
                for idx, p in enumerate(products):
                    if p.get("id") == target_num:
                        remove_idx = idx
                        break

            if remove_idx != -1:
                removed = products.pop(remove_idx)
                for idx, p in enumerate(products, 1):
                    p["id"] = idx
                safe_title = escape_markdown(removed['title'])
                send_telegram(f"🗑 Removed *{safe_title}*.", reply_target)
                return products, True, True
            else:
                send_telegram(f"❌ Item number {target_num} not found. Check `/list`.", reply_target)
        except ValueError:
            send_telegram("❌ Please provide a valid number. Example: `/remove 1`", reply_target)
        return products, False, True

    elif cmd in ["/help", "/start"]:
        send_telegram(
            "🤖 *Deal Tracker Commands:*\n\n"
            "• `/add <url> <target>` - Track a product\n"
            "• `/status` - Live check prices + top offers\n"
            "• `/list` - View tracked items\n"
            "• `/remove <num>` - Delete an item\n\n"
            "_Automated checks run every 4 hours._",
            reply_target
        )
        return products, False, True

    return products, False, False

def check_routine_price_drops(page, products):
    modified = False
    alerts_triggered = 0

    for item in products:
        platform, title, current_price, offers, in_stock, _ = scrape_item(page, item["url"])
        if current_price <= 0:
            continue

        prev_price = item.get("last_price", 0.0)
        target = item.get("target_price", 0.0)
        was_in_stock = item.get("in_stock", True)
        offers_msg = format_offers_block(offers)

        # 1. Back in stock alert
        if not was_in_stock and in_stock:
            alerts_triggered += 1
            send_telegram(
                f"🔥 *BACK IN STOCK ALERT!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Current Price: *₹{current_price:,.0f}*\n"
                f"• Target Price: ₹{target:,.0f}\n\n"
                f"Item is now available!"
                f"{offers_msg}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        # 2. Target price reached
        elif in_stock and current_price <= target and prev_price > target:
            alerts_triggered += 1
            send_telegram(
                f"🎯 *TARGET PRICE REACHED!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Current Price: *₹{current_price:,.0f}*\n"
                f"• Target Price: ₹{target:,.0f}\n\n"
                f"🟢 *BELOW TARGET*: Ready to buy!"
                f"{offers_msg}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        # 3. Price drop
        elif current_price < prev_price and prev_price > 0:
            alerts_triggered += 1
            drop_diff = prev_price - current_price
            send_telegram(
                f"📉 *Price Drop Alert!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• New Price: *₹{current_price:,.0f}* (-₹{drop_diff:,.0f})\n"
                f"• Your Target: ₹{target:,.0f}"
                f"{offers_msg}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        item["in_stock"] = in_stock
        if current_price != prev_price:
            item["last_price"] = current_price
            modified = True

    if alerts_triggered == 0 and len(products) > 0:
        send_telegram("ℹ *Routine Check Complete*: All tracked items checked. No price drops detected.")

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
