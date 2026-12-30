"""Command-handler tests with retail scraping and Telegram mocked."""

import unittest
from unittest.mock import patch

from price_tracker.commands import process_command


class StatusCommandTests(unittest.TestCase):
    def setUp(self):
        self.products = [{
            "id": 1,
            "url": "https://www.amazon.in/dp/B012345678",
            "platform": "Amazon",
            "title": "Test product",
            "last_price": 100.0,
            "target_price": 90.0,
            "in_stock": True,
        }]

    @patch("price_tracker.commands.send_telegram")
    @patch("price_tracker.commands.scrape_item")
    @patch(
        "price_tracker.commands.get_incoming_command",
        return_value=("123", "/status"),
    )
    def test_status_persists_stock_only_change(
        self, _get_command, scrape_item, _send_telegram
    ):
        scrape_item.return_value = (
            "Amazon",
            "Test product",
            100.0,
            [],
            False,
            self.products[0]["url"],
        )

        products, modified, handled = process_command(None, self.products)

        self.assertTrue(handled)
        self.assertTrue(modified)
        self.assertFalse(products[0]["in_stock"])
        self.assertEqual(products[0]["last_price"], 100.0)


if __name__ == "__main__":
    unittest.main()
