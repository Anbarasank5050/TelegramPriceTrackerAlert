def extract_asin(url: str) -> str:
    """Extracts standard 10-digit Amazon ASIN from any URL format."""
    match = re.search(r"/(?:dp|gp/product|d)/([A-Z0-9]{10})", url)
    if match:
        return match.group(1)
    match = re.search(r"[?&]asin=([A-Z0-9]{10})", url)
    return match.group(1) if match else None

def scrape_amazon(page, url):
    title = "Amazon Product"
    price = 0.0
    offers = []

    # 1. Resolve short link to get canonical URL & ASIN
    resolved_url = resolve_url(url)
    asin = extract_asin(resolved_url)
    
    # Standard clean direct product URL
    target_url = f"https://www.amazon.in/dp/{asin}" if asin else resolved_url

    print(f"Scraping Amazon ASIN: {asin} at {target_url}")

    try:
        # Mask automation properties and inject India headers
        page.set_extra_http_headers({
            "Accept-Language": "en-IN,en-GB;q=0.9,en;q=0.8",
            "Referer": "https://www.google.com/",
            "device-memory": "8",
            "downlink": "10"
        })

        # Pre-set Amazon India regional cookies
        page.context.add_cookies([
            {"name": "i18n-prefs", "value": "INR", "domain": ".amazon.in", "path": "/"},
            {"name": "lc-acbin", "value": "en_IN", "domain": ".amazon.in", "path": "/"},
            {"name": "skin", "value": "noskin", "domain": ".amazon.in", "path": "/"}
        ])

        response = page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)

        html = page.content()

        # Check if CAPTCHA was triggered
        if "api-services-support@amazon.com" in html or "validateCaptcha" in html or "Robot Check" in page.title():
            print("CAPTCHA detected! Switching to mobile product view...")
            # Mobile Amazon product pages rarely serve CAPTCHA to cloud IPs
            mobile_url = f"https://www.amazon.in/gp/aw/d/{asin}" if asin else target_url
            page.goto(mobile_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            html = page.content()

        # --- A. TITLE EXTRACTION ---
        for t_sel in ["#productTitle", "#title span", "h1#title", "#title", "h1"]:
            elem = page.locator(t_sel).first
            if elem.count() > 0:
                t = elem.inner_text().strip()
                if t and "Amazon" not in t and "Robot" not in t:
                    title = t
                    break
        
        # Regex Title fallback if DOM selector was hidden
        if title == "Amazon Product":
            m_title = re.search(r'<meta name="title" content="([^"]+)"', html)
            if m_title:
                title = m_title.group(1).replace("Amazon.in:", "").strip()

        # --- B. PRICE EXTRACTION (Multiple Fallback Tiers) ---
        # 1. Desktop & Mobile Offscreen / Apex Price
        for p_sel in [
            ".priceToPay span.a-offscreen",
            "#corePriceDisplay_desktop_feature_div .priceToPay span.a-offscreen",
            ".apexPriceToPay span.a-offscreen",
            "#corePrice_desktop .priceToPay span.a-offscreen",
            "#corePriceDisplay_mobile_feature_div .a-price .a-offscreen",
            "#corePrice_mobile .a-price .a-offscreen",
            ".a-price-whole",
            "#priceblock_ourprice",
            "#priceblock_dealprice",
            "#tp_price_block_total_price_ww .a-offscreen"
        ]:
            elem = page.locator(p_sel).first
            if elem.count() > 0:
                val = clean_price(elem.inner_text())
                if val > 0:
                    price = val
                    break

        # 2. JSON Embedded Fallback in Page Source
        if price == 0.0:
            patterns = [
                r'"priceAmount":\s*([0-9.]+)',
                r'"buyingPrice":\s*([0-9.]+)',
                r'"price":\s*"₹?([0-9,.]+)"',
                r'"displayPrice":\s*"₹?([0-9,.]+)"',
                r'id="attach-base-product-price"\s+value="([0-9.]+)"'
            ]
            for pat in patterns:
                m = re.search(pat, html)
                if m:
                    val = clean_price(m.group(1))
                    if val > 0:
                        price = val
                        break

        # 3. Clean Regex Price extraction as last resort
        if price == 0.0:
            rupee_matches = re.findall(r'₹\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{2})?)', html)
            valid_nums = [clean_price(r) for r in rupee_matches if clean_price(r) > 100]
            if valid_nums:
                price = valid_nums[0]

        # --- C. BANK OFFERS ---
        offer_boxes = page.locator("#itembox-InstantBankDiscount, .offers-items, #sopp_feature_div")
        for i in range(min(offer_boxes.count(), 2)):
            t = offer_boxes.nth(i).inner_text().strip()
            if t:
                offers.append(" ".join(t.split()))

    except Exception as e:
        print(f"Scrape error (Amazon): {e}")

    return title, price, offers, target_url
