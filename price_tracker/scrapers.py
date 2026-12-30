"""Playwright-based product scrapers for Amazon India and Flipkart."""

import re

from price_tracker.common import (
    clean_and_deduplicate_offers,
    clean_flipkart_url,
    clean_price,
    extract_asin,
    resolve_url,
)


def scrape_flipkart(page, url):
    """Extract a Flipkart product's title, price, offers, and availability."""
    title = "Flipkart Product"
    price = 0.0
    offers = []
    in_stock = True

    clean_url = clean_flipkart_url(url)

    try:
        page.goto(clean_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)

        # Close the login prompt if it blocks the product page.
        for close_selector in [
            "button._2KpZ6l._2doB4z",
            "span._30XB9F",
            "button.QqFHMw",
        ]:
            if page.locator(close_selector).count() > 0:
                try:
                    page.locator(close_selector).first.click(timeout=1500)
                    break
                except Exception:
                    pass

        # A small scroll can hydrate price and offer details on Flipkart.
        page.mouse.wheel(0, 450)
        page.wait_for_timeout(2000)

        for title_selector in ["h1.VU-ZEz", "span.B_NuCI", "h1._6EBuvT", "h1"]:
            element = page.locator(title_selector).first
            if element.count() > 0 and element.inner_text().strip():
                title = element.inner_text().strip()
                break

        body_text = page.locator("body").inner_text()
        notify_button = page.locator(
            "button:has-text('Notify Me'), div:has-text('Notify Me')"
        )
        if (
            notify_button.count() > 0
            or "Notify Me" in body_text
            or "Currently Out of Stock" in body_text
            or "Sold Out" in body_text
        ):
            in_stock = False

        price_selectors = [
            "div.Nx9bqj.CxhGGd",
            "div.Nx9bqj",
            "div._30jeq3._16Jk6d",
            "div._30jeq3",
            "div.hl05eU div.Nx9bqj",
            "div.CxhGGd",
            "div._25b18c div.Nx9bqj",
            "div._25b18c div._30jeq3",
        ]
        for price_selector in price_selectors:
            element = page.locator(price_selector).first
            if element.count() > 0:
                value = clean_price(element.inner_text())
                if value > 100:
                    price = value
                    break

        # Use visible page text when the expected price elements are missing.
        if price == 0.0:
            match = re.search(
                r"Buy now\s*(?:at)?\s*₹\s*([0-9,]+)",
                body_text,
                re.IGNORECASE,
            )
            if match:
                price = clean_price(match.group(1))

        # Product state often contains a price even when page selectors change.
        if price == 0.0:
            html = page.content()
            patterns = [
                r'"sellingPrice":\s*(\d+)',
                r'"finalPrice":\s*(\d+)',
                r'"specialPrice":\s*(\d+)',
                r'"price":\s*(\d+)',
                r'"value":\s*(\d+)[^}]*?"currency":\s*"INR"',
            ]
            for pattern in patterns:
                match = re.search(pattern, html)
                if match:
                    value = float(match.group(1))
                    if value > 100:
                        price = value
                        break

    except Exception as error:
        print(f"Scrape error (Flipkart): {error}")

    return (
        title,
        price,
        clean_and_deduplicate_offers(offers),
        in_stock,
        clean_url,
    )


def scrape_amazon(page, url):
    """Extract an Amazon product's title, price, offers, and availability."""
    title = "Amazon Product"
    price = 0.0
    offers = []
    in_stock = True

    resolved_url = resolve_url(url)
    asin = extract_asin(resolved_url)
    target_url = (
        f"https://www.amazon.in/dp/{asin}"
        if asin
        else (resolved_url.split("?")[0] if "?" in resolved_url else resolved_url)
    )

    try:
        page.set_extra_http_headers({
            "Accept-Language": "en-IN,en-GB;q=0.9,en;q=0.8",
            "Referer": "https://www.google.com/",
        })

        page.context.add_cookies([
            {
                "name": "i18n-prefs",
                "value": "INR",
                "domain": ".amazon.in",
                "path": "/",
            },
            {
                "name": "lc-acbin",
                "value": "en_IN",
                "domain": ".amazon.in",
                "path": "/",
            },
            {
                "sp-cdn": "L5Z9:IN",
                "name": "sp-cdn",
                "value": '"L5Z9:IN"',
                "domain": ".amazon.in",
                "path": "/",
            },
        ])

        page.goto(target_url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3500)
        html = page.content()

        # Retry the mobile product page if Amazon returns a robot-check page.
        if (
            "api-services-support@amazon.com" in html
            or "validateCaptcha" in html
            or "Robot Check" in page.title()
        ):
            mobile_url = (
                f"https://www.amazon.in/gp/aw/d/{asin}" if asin else target_url
            )
            page.goto(mobile_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            html = page.content()

        for title_selector in ["#productTitle", "#title span", "h1#title", "#title", "h1"]:
            element = page.locator(title_selector).first
            if element.count() > 0:
                candidate = element.inner_text().strip()
                if candidate and "Amazon" not in candidate and "Robot" not in candidate:
                    title = candidate
                    break

        body_text = page.locator("body").inner_text()
        if (
            "Currently unavailable" in body_text
            or "We don't know when or if this item will be back in stock"
            in body_text
        ):
            in_stock = False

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
            "#priceblock_dealprice",
        ]
        for price_selector in price_selectors:
            element = page.locator(price_selector).first
            if element.count() > 0:
                value = clean_price(element.inner_text())
                if value > 0:
                    price = value
                    break

        if price == 0.0:
            patterns = [
                r'"priceAmount":\s*([0-9.]+)',
                r'"buyingPrice":\s*([0-9.]+)',
                r'"price":\s*"₹?([0-9,.]+)"',
                r'"displayPrice":\s*"₹?([0-9,.]+)"',
            ]
            for pattern in patterns:
                match = re.search(pattern, html)
                if match:
                    value = clean_price(match.group(1))
                    if value > 0:
                        price = value
                        break

        offer_selectors = [
            "#itembox-InstantBankDiscount",
            ".offers-items",
            "#sopp_feature_div",
            "#cardOffer_feature_div",
        ]
        for offer_selector in offer_selectors:
            items = page.locator(offer_selector)
            for index in range(min(items.count(), 4)):
                text = items.nth(index).inner_text().strip()
                lines = [
                    re.sub(r"\s+", " ", line).strip()
                    for line in text.split("\n")
                    if len(line.strip()) > 10
                ]
                for line in lines:
                    if line not in offers and not line.startswith("See all"):
                        offers.append(line)

    except Exception as error:
        print(f"Scrape error (Amazon): {error}")

    return (
        title,
        price,
        clean_and_deduplicate_offers(offers),
        in_stock,
        target_url,
    )


def scrape_item(page, url):
    """Select the store-specific scraper from a product URL."""
    if "flipkart.com" in url or "dl.flipkart.com" in url or "fkrt.it" in url:
        title, price, offers, in_stock, final_url = scrape_flipkart(page, url)
        return "Flipkart", title, price, offers, in_stock, final_url

    title, price, offers, in_stock, final_url = scrape_amazon(page, url)
    return "Amazon", title, price, offers, in_stock, final_url
