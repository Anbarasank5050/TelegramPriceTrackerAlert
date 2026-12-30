"""Application entry point: initialize Chromium and run one tracker cycle."""

from playwright.sync_api import sync_playwright

from price_tracker.commands import process_command
from price_tracker.monitor import check_routine_price_drops
from price_tracker.storage import load_products, save_products


def main():
    """Run one command or scheduled check using the existing browser settings."""
    products = load_products()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
            ],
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
                "sec-ch-ua-platform": '"Windows"',
            },
        )
        page = context.new_page()
        page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        products, command_modified, command_handled = process_command(
            page, products
        )
        routine_modified = False
        if not command_handled and products:
            products, routine_modified = check_routine_price_drops(page, products)

        browser.close()

    if command_modified or routine_modified:
        save_products(products)
        print("Updated products.json successfully.")
