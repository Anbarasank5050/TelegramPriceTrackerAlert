"""Scheduled-check tests with retail scraping and Telegram mocked."""

import unittest
from unittest.mock import patch

from price_tracker.monitor import check_routine_price_drops


class RoutineCheckTests(unittest.TestCase):
    def setUp(self):
        self.products = [{
            "id": 1,
            "url": "https://amzn.in/d/short",
            "platform": "Amazon",
            "title": "Test product",
            "last_price": 100.0,
            "target_price": 90.0,
            "in_stock": True,
        }]

    @patch("price_tracker.monitor.send_telegram")
    @patch("price_tracker.monitor.scrape_item")
    def test_routine_persists_stock_only_change(
        self, scrape_item, _send_telegram
    ):
        scrape_item.return_value = (
            "Amazon",
            "Test product",
            100.0,
            [],
            False,
            "https://www.amazon.in/dp/B012345678",
        )

        products, modified = check_routine_price_drops(None, self.products)

        self.assertTrue(modified)
        self.assertFalse(products[0]["in_stock"])
        self.assertEqual(products[0]["last_price"], 100.0)
        self.assertEqual(
            products[0]["url"],
            "https://www.amazon.in/dp/B012345678",
        )


if __name__ == "__main__":
    unittest.main()
