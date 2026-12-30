"""JSON watchlist persistence tests using an isolated temporary file."""

import os
import tempfile
import unittest
from unittest.mock import patch

from price_tracker.storage import load_products, save_products


class ProductStorageTests(unittest.TestCase):
    def test_saved_products_can_be_loaded_again(self):
        products = [{
            "id": 1,
            "title": "Test product",
            "last_price": 100.0,
        }]

        with tempfile.TemporaryDirectory() as temp_dir:
            database_file = os.path.join(temp_dir, "products.json")
            with patch("price_tracker.storage.DB_FILE", database_file):
                save_products(products)
                loaded_products = load_products()

        self.assertEqual(loaded_products, products)


if __name__ == "__main__":
    unittest.main()
