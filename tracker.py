def scrape_item(page, url: str):
    platform = "Flipkart" if "flipkart.com" in url else "Amazon"
    title = f"{platform} Product"
    price = 0.0
    offers = []

    print(f"Scraping ({platform}): {url}")
    try:
        # Load page and give JS dynamic frameworks time to hydrate
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(3000)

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
            # 1. Close Flipkart's intrusive login popup if present
            close_buttons = page.locator("button._2KpZ6l._2doB4z, span._30XB9F, button.QqFHMw")
            if close_buttons.count() > 0:
                try:
                    close_buttons.first.click(timeout=2000)
                    page.wait_for_timeout(1000)
                except Exception:
                    pass

            # 2. Extract Title across modern Flipkart variants
            title_selectors = [
                "h1.VU-ZEz",
                "span.B_NuCI",
                "h1._6EBuvT",
                "span.VU-ZEz",
                "._2NKhZn"
            ]
            for t_sel in title_selectors:
                t_elem = page.locator(t_sel).first
                if t_elem.count() > 0 and t_elem.inner_text().strip():
                    title = t_elem.inner_text().strip()
                    break

            # 3. Extract Price across standard & quick-commerce Flipkart layouts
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

            # Fallback: Search all elements containing ₹ if classes are obfuscated
            if price == 0.0:
                rupee_elements = page.locator("text=/₹[0-9,]+/").all()
                for el in rupee_elements:
                    val = clean_price(el.inner_text())
                    if val > 0:
                        price = val
                        break

    except Exception as e:
        print(f"Scrape error on {url}: {e}")

    print(f"Scraped Title: {title[:40]}... | Found Price: ₹{price}")
    return platform, title, price, offers
