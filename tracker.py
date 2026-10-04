import os
import re
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# ----------------- CONFIGURATION -----------------
TARGET_PRICE = 999999.0  # Enter your target budget in ₹
PRODUCT_URL = "https://www.amazon.in/dp/B0CX21C26S"  # Paste your Amazon product link
# -------------------------------------------------

def send_alert(message: str):
    if not BOT_TOKEN or not CHAT_ID:
        print("Missing Telegram secrets!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "Markdown"
    }
    res = requests.post(url, json=payload, timeout=15)
    print(f"Telegram dispatch status: {res.status_code}")

def clean_price(text: str) -> float:
    nums = re.sub(r"[^\d.]", "", text)
    return float(nums) if nums else 0.0

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="en-IN"
        )
        page = context.new_page()
        page.goto(PRODUCT_URL, wait_until="domcontentloaded", timeout=60000)

        # Scrape Title
        title = "Tracked Item"
        if page.locator("#productTitle").count() > 0:
            title = page.locator("#productTitle").inner_text().strip()

        # Scrape Price
        current_price = 0.0
        price_elem = page.locator(".a-price-whole").first
        if price_elem.count() > 0:
            current_price = clean_price(price_elem.inner_text())

        # Scrape Card Offers
        offers = []
        offer_box = page.locator("#itembox-InstantBankDiscount, .offers-items")
        for i in range(offer_box.count()):
            t = offer_box.nth(i).inner_text().strip()
            if t:
                offers.append(t)

        browser.close()

        print(f"Found price: ₹{current_price} | Offers detected: {len(offers)}")

        has_bank_discount = any(bank in " ".join(offers).upper() for bank in ["HDFC", "SBI", "ICICI", "AXIS"])

        # Alert if price is lower than target OR if a bank card discount exists
        if (0 < current_price <= TARGET_PRICE) or has_bank_discount:
            cards = "\n".join(f"• {o}" for o in offers[:2]) if offers else "None found"
            msg = (
                f"🚨 *Deal Alert!*\n\n"
                f"*{title[:60]}...*\n\n"
                f"💰 *Current Price:* ₹{current_price:,.0f}\n"
                f"🎯 *Target:* ₹{TARGET_PRICE:,.0f}\n\n"
                f"💳 *Card Offers:*\n{cards}\n\n"
                f"[Open Product Link]({PRODUCT_URL})"
            )
            send_alert(msg)
        else:
            print("Price above target & no card discount. No alert sent.")

if __name__ == "__main__":
    run()
