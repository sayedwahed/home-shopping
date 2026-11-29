#!/usr/bin/env python3
"""Tests for the JSON mode of scripts/refresh_prices.py.

Covers:
  * refresh_json_product: price update (+ derived discount), video_url
    set from a real .mp4, poster-image video rejected, no change when
    the API data matches what is stored, product skipped (untouched)
    when the API returns nothing for it, affiliate link / id / name /
    category never touched, API error keeps the old data.
  * main --json: --dry-run writes nothing, --limit refreshes only N
    products, a real write round-trips data/products.json (indent 2,
    raw UTF-8, top-level keys preserved) and only touches changed
    products, missing secrets is a harmless no-op (exit 0).

The AliExpress API is mocked (no network, no secrets). The real API
path is proven separately by a live --dry-run --limit 3.

Run:  python scripts/test_refresh_prices_json.py
Standard library only. No network, no secrets, no live hosts.
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, SCRIPTS_DIR)

import refresh_prices  # noqa: E402

MP4 = (
    "https://video.aliexpress-media.com/play/u/ae_sg_item/"
    "2215998649727/p/1/e/6/t/10301/5000232324880.mp4"
)
MP4_AUTH = (
    "https://gv-vod-cdn.aliexpress-media.com/ae_sg_gmc/video_target/"
    "gv94-6417a375-a1d168e5-94637dec-436d/trans/abc-h265-hd.mp4"
    "?auth_key=1787752005-0-0-4b21673918de75ca78530a044882cfe4"
)
POSTER = (
    "https://ae01.alicdn.com/kf/HTB1tyl7bELrK1Rjy0Fjq6zYXFXaC/"
    "poster.jpg"
)
IMAGE = "https://ae-pic-a1.aliexpress-media.com/kf/Hd667743a26c248e8bcb5e7190892f31dZ.jpg"


def make_product(**overrides):
    """One products.json entry, mirroring the real TTP223 sensor."""
    product = {
        "affiliate_link": "https://s.click.aliexpress.com/e/_c3Ojkieh",
        "aliexpress_item_id": "2261799821639032",
        "category": "electronics",
        "category_en": "Electronics",
        "description_en": "Capacitive TTP223 touch sensor for Arduino projects.",
        "discount_percent": 73,
        "id": "ttp223-touch-sensor",
        "image": IMAGE,
        "name_en": "TTP223 Touch Sensor Modules for Electronics Projects",
        "old_price_usd": 11.09,
        "price_usd": 3.01,
        "rating": 4.9,
    }
    product.update(overrides)
    return product


def make_api_item(**overrides):
    """One API productdetail row matching the stored product above."""
    item = {
        "product_id": "2261799821639032",
        "product_title": "TTP223 Touch Sensor Modules",
        "target_sale_price": "3.01",
        "target_original_price": "11.09",
        "product_main_image_url": IMAGE,
        "product_video_url": "",
        "product_small_image_urls": [],
        "evaluate_rate": "4.9",
    }
    item.update(overrides)
    return item


def payload_for(item):
    """Wrap an API product row (or None) in the productdetail envelope."""
    products = [] if item is None else [item]
    return {
        "aliexpress_affiliate_productdetail_get_response": {
            "resp_result": {
                "result": {"products": {"product": products}}
            }
        }
    }


def fake_api_call_factory(by_item_id):
    """api_call mock: returns the payload for the requested item id."""
    def fake_api_call(method, biz_params, app_key, app_secret):
        item_id = biz_params["product_ids"]
        return payload_for(by_item_id.get(item_id))
    return fake_api_call


class TestRefreshJsonProduct(unittest.TestCase):
    def test_price_update_recomputes_discount(self):
        product = make_product()
        item = make_api_item(target_sale_price="2.50")
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertTrue(changed)
        self.assertEqual(product["price_usd"], 2.50)
        # (11.09 - 2.50) / 11.09 = 77.46% -> 77
        self.assertEqual(product["discount_percent"], 77)
        self.assertEqual(updates["price_usd"], 2.50)
        self.assertEqual(product["old_price_usd"], 11.09)
        self.assertEqual(product["image"], IMAGE)

    def test_old_price_image_and_rating_update(self):
        product = make_product()
        new_image = "https://ae-pic-a1.aliexpress-media.com/kf/new.jpg"
        item = make_api_item(
            target_original_price="12.50",
            product_main_image_url=new_image,
            evaluate_rate="4.7",
        )
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertTrue(changed)
        self.assertEqual(product["old_price_usd"], 12.50)
        self.assertEqual(product["image"], new_image)
        self.assertEqual(product["rating"], 4.7)
        # Discount follows the new old price: (12.50 - 3.01) / 12.50 = 76%
        self.assertEqual(product["discount_percent"], 76)
        self.assertEqual(updates["image"], new_image)

    def test_video_url_set_from_real_mp4(self):
        product = make_product()
        self.assertNotIn("video_url", product)
        item = make_api_item(product_video_url=MP4_AUTH)
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertTrue(changed)
        self.assertEqual(product["video_url"], MP4_AUTH)
        self.assertEqual(updates["video_url"], MP4_AUTH)

    def test_poster_image_is_not_stored_as_video(self):
        product = make_product()
        item = make_api_item(product_video_url=POSTER)
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, _updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertFalse(changed)
        self.assertNotIn("video_url", product)

    def test_no_change_when_api_data_matches(self):
        product = make_product(video_url=MP4)
        before = copy.deepcopy(product)
        item = make_api_item(product_video_url=MP4)
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertFalse(changed)
        self.assertEqual(updates, {})
        self.assertEqual(product, before)

    def test_product_skipped_when_api_returns_nothing(self):
        product = make_product()
        before = copy.deepcopy(product)
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory({}),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertFalse(changed)
        self.assertEqual(updates, {})
        self.assertEqual(product, before)

    def test_affiliate_link_and_identity_untouched(self):
        product = make_product()
        item = make_api_item(
            target_sale_price="2.00",
            product_video_url=MP4,
            product_title="A DIFFERENT TITLE FROM THE API",
        )
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            changed, _updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertTrue(changed)
        self.assertEqual(
            product["affiliate_link"],
            "https://s.click.aliexpress.com/e/_c3Ojkieh")
        self.assertEqual(product["id"], "ttp223-touch-sensor")
        self.assertEqual(
            product["name_en"],
            "TTP223 Touch Sensor Modules for Electronics Projects")
        self.assertEqual(product["category"], "electronics")
        self.assertEqual(product["aliexpress_item_id"], "2261799821639032")

    def test_api_error_keeps_old_data(self):
        product = make_product()
        before = copy.deepcopy(product)
        with mock.patch.object(
            refresh_prices, "api_call",
            side_effect=RuntimeError("network down"),
        ):
            changed, updates = refresh_prices.refresh_json_product(
                product, "key", "secret", "track")
        self.assertFalse(changed)
        self.assertEqual(updates, {})
        self.assertEqual(product, before)


class TestJsonModeMain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hs-refresh-json-test-")
        self.json_path = os.path.join(self.tmp, "products.json")
        self.env = {
            "ALIEXPRESS_APP_KEY": "key",
            "ALIEXPRESS_APP_SECRET": "secret",
            "ALIEXPRESS_TRACKING_ID": "track",
        }

    def write_catalog(self, products):
        data = {
            "currency": "EGP",
            "note": "test catalog",
            "products": products,
            "store": "Home Shopping",
        }
        with open(self.json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return data

    def read_catalog(self):
        with open(self.json_path, encoding="utf-8") as f:
            return json.load(f)

    def test_dry_run_writes_nothing(self):
        self.write_catalog([make_product()])
        before = open(self.json_path, "rb").read()
        item = make_api_item(target_sale_price="2.50")
        with mock.patch.dict(os.environ, self.env), mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(
                {"2261799821639032": item}),
        ):
            code = refresh_prices.main([
                "--json", "--json-path", self.json_path,
                "--dry-run",
            ])
        self.assertEqual(code, 0)
        self.assertEqual(open(self.json_path, "rb").read(), before)

    def test_limit_refreshes_only_n_products(self):
        second = make_product(
            id="second-product",
            aliexpress_item_id="9999999999999999",
            affiliate_link="https://s.click.aliexpress.com/e/_second",
        )
        self.write_catalog([make_product(), second])
        by_id = {
            "2261799821639032": make_api_item(target_sale_price="2.50"),
            "9999999999999999": make_api_item(
                product_id="9999999999999999",
                target_sale_price="1.00",
                target_original_price="5.00",
                evaluate_rate="4.8",
            ),
        }
        with mock.patch.dict(os.environ, self.env), mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(by_id),
        ):
            code = refresh_prices.main([
                "--json", "--json-path", self.json_path, "--limit", "1",
            ])
        self.assertEqual(code, 0)
        data = self.read_catalog()
        self.assertEqual(data["products"][0]["price_usd"], 2.50)
        self.assertEqual(data["products"][1]["price_usd"], 3.01)

    def test_write_roundtrip_only_touches_changed_products(self):
        arabic = make_product(
            id="second-product",
            aliexpress_item_id="9999999999999999",
            affiliate_link="https://s.click.aliexpress.com/e/_second",
            name_en="منتج عربي",
        )
        self.write_catalog([make_product(), arabic])
        by_id = {
            "2261799821639032": make_api_item(
                target_sale_price="2.50", product_video_url=MP4),
            "9999999999999999": make_api_item(
                product_id="9999999999999999",
                target_sale_price="3.01",
                target_original_price="11.09",
                product_main_image_url=IMAGE,
                product_video_url="",
                evaluate_rate="4.9",
            ),
        }
        with mock.patch.dict(os.environ, self.env), mock.patch.object(
            refresh_prices, "api_call",
            side_effect=fake_api_call_factory(by_id),
        ):
            code = refresh_prices.main([
                "--json", "--json-path", self.json_path,
            ])
        self.assertEqual(code, 0)
        data = self.read_catalog()
        # First product changed (price + video); second untouched.
        self.assertEqual(data["products"][0]["price_usd"], 2.50)
        self.assertEqual(data["products"][0]["video_url"], MP4)
        self.assertEqual(data["products"][1], arabic)
        # Top-level keys preserved, Arabic kept as raw UTF-8.
        self.assertEqual(
            list(data.keys()), ["currency", "note", "products", "store"])
        raw = open(self.json_path, "rb").read()
        self.assertIn("منتج عربي".encode("utf-8"), raw)
        self.assertNotIn(b"\\u0645", raw)

    def test_missing_secrets_is_a_noop(self):
        self.write_catalog([make_product()])
        before = open(self.json_path, "rb").read()
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("ALIEXPRESS_")
        }
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
            refresh_prices, "api_call",
            side_effect=AssertionError("API must not be called"),
        ):
            code = refresh_prices.main([
                "--json", "--json-path", self.json_path,
            ])
        self.assertEqual(code, 0)
        self.assertEqual(open(self.json_path, "rb").read(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
