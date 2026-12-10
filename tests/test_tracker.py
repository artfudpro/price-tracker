"""Tests for price-tracker. Uses only local HTML fixtures — no real sites."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from price_tracker.core import (  # noqa: E402
    PriceNotFoundError,
    Product,
    check_all,
    extract_price,
    parse_price,
    send_telegram_alert,
)

FIXTURE_HTML = """<!DOCTYPE html>
<html><head><title>Test Store</title></head><body>
  <h1>Wireless Headphones</h1>
  <span class="product-price">$49.99</span>
  <div data-price="129.50" class="hidden-price">Keyboard</div>
</body></html>"""


class TestParsePrice(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_price("$49.99"), 49.99)

    def test_thousands_comma(self):
        self.assertEqual(parse_price("$1,299.99"), 1299.99)

    def test_european_decimal(self):
        self.assertEqual(parse_price("1.299,99"), 1299.99)

    def test_no_number(self):
        with self.assertRaises(ValueError):
            parse_price("free!")


class TestExtractPrice(unittest.TestCase):
    def test_css_selector(self):
        self.assertEqual(extract_price(FIXTURE_HTML, selector=".product-price"), 49.99)

    def test_regex_capture_group(self):
        self.assertEqual(
            extract_price(FIXTURE_HTML, regex=r'data-price="([0-9]+\.[0-9]{2})"'),
            129.50,
        )

    def test_missing_selector(self):
        with self.assertRaises(PriceNotFoundError):
            extract_price(FIXTURE_HTML, selector=".does-not-exist")

    def test_unmatched_regex(self):
        with self.assertRaises(PriceNotFoundError):
            extract_price(FIXTURE_HTML, regex=r"nope-(\d+)")

    def test_no_extractor(self):
        with self.assertRaises(PriceNotFoundError):
            extract_price(FIXTURE_HTML)


class TestCheckAll(unittest.TestCase):
    def test_history_append_and_alert(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.json"
            product = Product(
                name="Headphones", url="https://example.com/h",
                target_price=50.0, selector=".product-price",
            )
            # Monkeypatch the fetcher so no network is needed.
            import price_tracker.core as core
            real_fetch = core.fetch_html
            core.fetch_html = lambda url, timeout=15: FIXTURE_HTML
            try:
                results = check_all([product], history)
                self.assertEqual(len(results), 1)
                self.assertTrue(results[0].ok)
                self.assertEqual(results[0].price, 49.99)
                self.assertTrue(results[0].below_target)  # 49.99 <= 50.00

                results2 = check_all([product], history)
                self.assertEqual(len(results2), 1)
                data = json.loads(history.read_text())
                self.assertEqual(len(data["Headphones"]), 2)  # appended, not overwritten
            finally:
                core.fetch_html = real_fetch

    def test_broken_selector_does_not_crash_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.json"
            import price_tracker.core as core
            real_fetch = core.fetch_html
            core.fetch_html = lambda url, timeout=15: FIXTURE_HTML
            try:
                products = [
                    Product(name="Broken", url="https://example.com/b",
                            target_price=10.0, selector=".missing"),
                    Product(name="Good", url="https://example.com/g",
                            target_price=100.0, selector=".product-price"),
                ]
                results = check_all(products, history)
                self.assertEqual(len(results), 2)
                self.assertFalse(results[0].ok)
                self.assertIn("price not found", results[0].error)
                self.assertTrue(results[1].ok)
                self.assertEqual(results[1].price, 49.99)
            finally:
                core.fetch_html = real_fetch


class TestTelegram(unittest.TestCase):
    def test_not_configured_returns_false(self):
        import os
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        os.environ.pop("TELEGRAM_CHAT_ID", None)
        self.assertFalse(send_telegram_alert("test"))


if __name__ == "__main__":
    unittest.main()
