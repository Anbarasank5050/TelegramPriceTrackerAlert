"""Store-routing tests; the browser-specific scraper functions are mocked."""

import unittest
from unittest.mock import patch

from price_tracker.scrapers import _amazon_product_url, scrape_item


class ScraperRoutingTests(unittest.TestCase):
    @patch("price_tracker.scrapers.resolve_url")
    def test_canonical_amazon_url_skips_network_resolution(self, resolve_url):
        asin = "B012345678"

        result = _amazon_product_url(f"https://www.amazon.in/dp/{asin}")

        self.assertEqual(result, f"https://www.amazon.in/dp/{asin}")
        resolve_url.assert_not_called()

    @patch("price_tracker.scrapers.resolve_url")
    def test_amazon_short_url_is_resolved_to_a_canonical_product_url(
        self, resolve_url
    ):
        asin = "B012345678"
        resolve_url.return_value = f"https://www.amazon.in/dp/{asin}?ref=short"

        result = _amazon_product_url("https://amzn.in/d/short")

        self.assertEqual(result, f"https://www.amazon.in/dp/{asin}")
        resolve_url.assert_called_once_with("https://amzn.in/d/short")

    @patch("price_tracker.scrapers.scrape_amazon")
    @patch("price_tracker.scrapers.scrape_flipkart")
    def test_flipkart_urls_use_the_flipkart_scraper(
        self, scrape_flipkart, scrape_amazon
    ):
        scrape_flipkart.return_value = (
            "Cooktop",
            1000.0,
            [],
            True,
            "https://www.flipkart.com/item",
        )

        result = scrape_item(None, "https://www.flipkart.com/item")

        self.assertEqual(result[0], "Flipkart")
        scrape_flipkart.assert_called_once()
        scrape_amazon.assert_not_called()

    @patch("price_tracker.scrapers.scrape_amazon")
    @patch("price_tracker.scrapers.scrape_flipkart")
    def test_amazon_urls_use_the_amazon_scraper(
        self, scrape_flipkart, scrape_amazon
    ):
        scrape_amazon.return_value = (
            "Watch",
            1000.0,
            [],
            True,
            "https://www.amazon.in/dp/B012345678",
        )

        result = scrape_item(None, "https://www.amazon.in/dp/B012345678")

        self.assertEqual(result[0], "Amazon")
        scrape_amazon.assert_called_once()
        scrape_flipkart.assert_not_called()


if __name__ == "__main__":
    unittest.main()
