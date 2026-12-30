"""Unit tests for parsing and formatting helpers."""

import unittest

from price_tracker.common import (
    clean_and_deduplicate_offers,
    clean_price,
    extract_asin,
    format_offers_block,
)


class PriceParsingTests(unittest.TestCase):
    def test_clean_price_parses_currency_and_thousands_separator(self):
        self.assertEqual(clean_price("₹18,000.50"), 18000.5)

    def test_clean_price_returns_zero_for_missing_or_invalid_values(self):
        self.assertEqual(clean_price(""), 0.0)
        self.assertEqual(clean_price("not available"), 0.0)

    def test_extract_asin_supports_short_and_product_urls(self):
        asin = "B012345678"
        self.assertEqual(extract_asin(f"https://www.amazon.in/dp/{asin}"), asin)
        self.assertEqual(extract_asin(f"https://amzn.in/d/{asin}"), asin)
        self.assertIsNone(extract_asin("https://example.com/product"))


class OfferFormattingTests(unittest.TestCase):
    def test_offer_cleaning_removes_blacklisted_and_shorter_duplicate_text(self):
        offers = clean_and_deduplicate_offers([
            "10% off on HDFC",
            "10% off on HDFC Credit Card",
            "Bank offers",
        ])
        self.assertEqual(offers, ["10% off on HDFC Credit Card"])

    def test_offer_formatter_selects_bank_and_emi_offers(self):
        message = format_offers_block([
            "UPI cashback available",
            "10% off Axis Bank Credit Card",
            "EMI: ₹1,000/m for 6 months",
        ])
        self.assertIn("*Bank:* 10% off Axis Bank Credit Card", message)
        self.assertIn("*EMI:* EMI: ₹1,000/m for 6 months", message)
        self.assertNotIn("UPI cashback", message)


if __name__ == "__main__":
    unittest.main()
