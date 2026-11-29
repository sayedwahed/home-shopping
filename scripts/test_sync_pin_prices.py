#!/usr/bin/env python3
"""Unit tests for the Pinterest price-sync step.

Covers: title/description rebuild on a price change, no-op when
the price is unchanged, PATCH payload (title + description only —
never link or image) + 400/401 error handling, seeding the
tracking file from the 3 verified live manual pins, dry-run making
NO network calls, missing-secrets exit 2, and the live flow
(last_price updated only after a successful PATCH, abort on first
error).

Run:  python scripts/test_sync_pin_prices.py
Standard library only.
"""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, SCRIPTS_DIR)

import sync_pin_prices as sync  # noqa: E402
from publishers.pinterest import (  # noqa: E402
    PinterestApiError, update_pin)

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


def make_product(product_id, price=5.00, old_price=10.00, discount=50,
                 rating=4.9, link=True, category="Electronics",
                 name=None, description=None, image=None):
    product = {
        "id": product_id,
        "name_en": name or "Test Product %s" % product_id,
        "description_en": description
        if description is not None else "A test product for unit tests.",
        "category_en": category,
        "category": category.lower(),
        "price_usd": price,
        "old_price_usd": old_price,
        "discount_percent": discount,
        "rating": rating,
        "sales": 5000,
        "commission_rate": 0.10,
        "sales_note_en": "Over 5,000 sold",
        "image": image or "https://example.com/img-%s.jpg" % product_id,
        "created_at": TODAY,
    }
    if link:
        product["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_test%s" % product_id)
    return product


def make_entry(pin_id, last_price, product_id="a"):
    return {
        "pin_id": pin_id,
        "pin_url": "https://www.pinterest.com/pin/%s/" % pin_id,
        "product_id": product_id,
        "image_url": "https://example.com/img-%s.jpg" % product_id,
        "title": "Test Product %s — 50%% Off, Only $5.00" % product_id,
        "last_price": last_price,
        "pinned_at": "2026-11-29T10:25:00+00:00",
    }


class TestRebuild(unittest.TestCase):
    def test_rebuild_uses_new_price_in_title_and_description(self):
        product = make_product("a", price=6.50, old_price=10.00,
                               discount=35)
        title, description = sync.rebuild_pin_text(product)
        self.assertIn("35% Off, Only $6.50", title)
        self.assertIn("$6.50 (was $10.00, 35% off)", description)
        self.assertIn("Affiliate link", description)

    def test_price_change_detected(self):
        product = make_product("a", price=6.50)
        self.assertTrue(sync.price_changed(make_entry("1", 5.00), product))

    def test_unchanged_price_is_no_change(self):
        product = make_product("a", price=5.00)
        self.assertFalse(sync.price_changed(make_entry("1", 5.00),
                                            product))

    def test_missing_last_price_needs_first_sync(self):
        # Pins created by the publisher carry no last_price — the
        # first sync sets the pin text to the current price.
        product = make_product("a", price=5.00)
        entry = make_entry("1", None)
        entry.pop("last_price")
        self.assertTrue(sync.price_changed(entry, product))

    def test_product_without_price_is_skipped(self):
        product = make_product("a", price=5.00)
        product.pop("price_usd")
        self.assertFalse(sync.price_changed(make_entry("1", 5.00),
                                            product))


class TestFindChanges(unittest.TestCase):
    def test_only_changed_products_listed(self):
        products = [make_product("a", price=6.50),
                    make_product("b", price=5.00)]
        tracking = {"a": make_entry("1", 5.00, "a"),
                    "b": make_entry("2", 5.00, "b")}
        changes, skipped = sync.find_changes(products, tracking)
        self.assertEqual([p["id"] for p, _, _, _ in changes], ["a"])
        self.assertEqual(changes[0][2], 5.00)
        self.assertEqual(changes[0][3], 6.50)
        self.assertEqual(skipped, [])

    def test_gone_product_and_missing_pin_id_skipped(self):
        products = [make_product("a", price=6.50)]
        tracking = {
            "a": make_entry("1", 5.00, "a"),
            "gone": make_entry("9", 5.00, "gone"),
            "nopin": {"last_price": 5.00},
        }
        changes, skipped = sync.find_changes(products, tracking)
        self.assertEqual(len(changes), 1)
        self.assertEqual(len(skipped), 2)
        self.assertTrue(any("gone" in line for line in skipped))
        self.assertTrue(any("nopin" in line for line in skipped))


class TestUpdatePinClient(unittest.TestCase):
    class _Resp:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def test_update_pin_sends_patch_with_title_and_description_only(self):
        # The link and image must NEVER be sent — Pinterest cannot
        # change them, and sending them would be a wrong payload.
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp(
                            {"id": "1133288693775746056"})) as mocked:
            pin_id = update_pin(
                "pina_test", "1133288693775746056",
                "Silicone Suction Phone Holder Mat — 58% Off, Only $1.44",
                "Silicone Suction Phone Holder, $1.44 (was $3.43, "
                "58% off).")
        self.assertEqual(pin_id, "1133288693775746056")
        request = mocked.call_args[0][0]
        self.assertEqual(request.full_url,
                         "https://api.pinterest.com/v5/pins/"
                         "1133288693775746056")
        self.assertEqual(request.get_method(), "PATCH")
        self.assertEqual(request.get_header("Authorization"),
                         "Bearer pina_test")
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(set(body.keys()), {"title", "description"})
        self.assertNotIn("link", body)
        self.assertNotIn("media_source", body)
        self.assertNotIn("image_url", body)

    def test_update_pin_http_error_carries_pinterest_message(self):
        import urllib.error
        for status, message in (
                (400, "The title you provided is invalid."),
                (401, "Invalid access token.")):
            error_body = json.dumps(
                {"code": status, "message": message}).encode("utf-8")
            http_error = urllib.error.HTTPError(
                "https://api.pinterest.com/v5/pins/1", status, "Error",
                {}, io.BytesIO(error_body))
            with mock.patch("urllib.request.urlopen",
                            side_effect=http_error):
                with self.assertRaises(PinterestApiError) as ctx:
                    update_pin("bad", "1", "T", "D")
            self.assertIn(message, str(ctx.exception))
            self.assertEqual(ctx.exception.status, status)

    def test_update_pin_rejects_bad_inputs_locally(self):
        with self.assertRaises(PinterestApiError):
            update_pin("tok", "1", "T" * 101, "D")
        with self.assertRaises(PinterestApiError):
            update_pin("tok", "1", "T", "D" * 801)


class TestSeedManualPins(unittest.TestCase):
    def _catalog(self):
        silicone = make_product(
            "silicone-suction-phone-holder-mat-multifunctional-"
            "suction-cu", price=1.44, old_price=3.43, discount=58,
            rating=4.5, category="Phone Accessories",
            name="Silicone Suction Phone Holder Mat Multifunctional "
                 "Suction Cu")
        silicone["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_c2ygYJ9x")
        boots = make_product(
            "fashion-winter-soft-sole-women-s-slipper-boots-"
            "fuzzy-outdoor", price=7.53, old_price=18.73, discount=59,
            rating=4.9, category="Shoes",
            name="Fashion Winter Soft Sole Women's Slipper Boots "
                 "Fuzzy Outdoor")
        boots["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_c3Y9RsCV")
        serum = make_product(
            "salicylic-acid-serum-for-acne-drying-lotion-acne-"
            "treatment-s", price=4.20, old_price=10.10, discount=58,
            rating=4.9, category="Beauty",
            name="Salicylic Acid Serum for Acne Drying Lotion Acne "
                 "Treatment S")
        serum["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_c44T0mtB")
        return [silicone, boots, serum]

    def test_seed_creates_three_entries_with_verified_ids_and_prices(self):
        tracking, skipped = sync.seed_tracking(self._catalog())
        self.assertEqual(skipped, [])
        self.assertEqual(len(tracking), 3)
        self.assertEqual(
            tracking["silicone-suction-phone-holder-mat-"
                     "multifunctional-suction-cu"]["pin_id"],
            "1133288693775746056")
        self.assertEqual(
            tracking["silicone-suction-phone-holder-mat-"
                     "multifunctional-suction-cu"]["last_price"], 1.44)
        self.assertEqual(
            tracking["fashion-winter-soft-sole-women-s-slipper-"
                     "boots-fuzzy-outdoor"]["pin_id"],
            "1133288693775746109")
        self.assertEqual(
            tracking["fashion-winter-soft-sole-women-s-slipper-"
                     "boots-fuzzy-outdoor"]["last_price"], 7.53)
        self.assertEqual(
            tracking["salicylic-acid-serum-for-acne-drying-lotion-"
                     "acne-treatment-s"]["pin_id"],
            "1133288693775746181")
        self.assertEqual(
            tracking["salicylic-acid-serum-for-acne-drying-lotion-"
                     "acne-treatment-s"]["last_price"], 4.20)
        # Entries carry the product's own image (never invented).
        for entry in tracking.values():
            self.assertTrue(entry["image_url"].startswith("https://"))
            self.assertTrue(entry["pin_url"].startswith(
                "https://www.pinterest.com/pin/"))

    def test_seed_skips_pin_with_no_catalog_match(self):
        products = self._catalog()[:2]  # serum missing
        tracking, skipped = sync.seed_tracking(products)
        self.assertEqual(len(tracking), 2)
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0][0], "1133288693775746181")


class TestMainEnvAndDryRun(unittest.TestCase):
    def test_missing_token_exits_2_and_changes_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(sync, "load_json", return_value={}):
                with redirect_stdout(io.StringIO()) as out:
                    code = sync.main(["--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("missing Pinterest credentials", out.getvalue())

    def test_dry_run_makes_no_network_calls(self):
        store = {"products": [make_product("a", price=6.50),
                              make_product("b", price=5.00)]}
        tracking = {"a": make_entry("1", 5.00, "a"),
                    "b": make_entry("2", 5.00, "b")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ,
                             {"PINTEREST_ACCESS_TOKEN": "dummy"}):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch("os.path.exists",
                                   return_value=True):
                    with mock.patch(
                            "urllib.request.urlopen",
                            side_effect=AssertionError("network!")):
                        with redirect_stdout(io.StringIO()) as out:
                            code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("$5.00 -> $6.50", text)
        self.assertIn("50% Off, Only $6.50", text)
        self.assertIn("Dry run: nothing was updated", text)

    def test_no_changes_prints_nothing_to_update(self):
        store = {"products": [make_product("a", price=5.00)]}
        tracking = {"a": make_entry("1", 5.00, "a")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ,
                             {"PINTEREST_ACCESS_TOKEN": "dummy"}):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch("os.path.exists",
                                   return_value=True):
                    with redirect_stdout(io.StringIO()) as out:
                        code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("nothing to update", out.getvalue())

    def test_dry_run_seeds_without_writing_the_file(self):
        # A product matching one manual pin: the seed builds 1 entry
        # in memory, but a dry run must not write the tracking file.
        silicone = make_product(
            "silicone-suction-phone-holder-mat-multifunctional-"
            "suction-cu", price=1.44, old_price=3.43, discount=58,
            rating=4.5, category="Phone Accessories",
            name="Silicone Suction Phone Holder Mat Multifunctional "
                 "Suction Cu")
        silicone["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_c2ygYJ9x")
        store = {"products": [silicone]}
        with mock.patch.dict(os.environ,
                             {"PINTEREST_ACCESS_TOKEN": "dummy"}):
            with mock.patch.object(sync, "load_json",
                                   return_value=store):
                with mock.patch("os.path.exists",
                                   return_value=False):
                    with mock.patch.object(sync, "save_tracking") \
                            as mocked_save:
                        with redirect_stdout(io.StringIO()) as out:
                            code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        mocked_save.assert_not_called()
        self.assertIn("would seed it from the 1 verified manual pin",
                      out.getvalue())
        self.assertIn("nothing to update", out.getvalue())


class TestLiveSyncFlow(unittest.TestCase):
    def test_updates_record_last_price_and_stop_on_error(self):
        store = {"products": [make_product("a", price=6.50),
                              make_product("b", price=7.00)]}
        tracking = {"a": make_entry("1", 5.00, "a"),
                    "b": make_entry("2", 5.00, "b")}
        saved = {}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        def fake_save(new_tracking):
            saved.clear()
            saved.update(new_tracking)

        calls = {"n": 0}

        def fake_update(token, pin_id, title, description):
            calls["n"] += 1
            self.assertEqual(token, "pina_test")
            if calls["n"] == 1:
                self.assertEqual(pin_id, "1")
                return "1"
            raise PinterestApiError("Invalid access token.",
                                    status=401)

        with mock.patch.dict(os.environ,
                             {"PINTEREST_ACCESS_TOKEN": "pina_test"}):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch("os.path.exists",
                                   return_value=True):
                    with mock.patch.object(sync, "save_tracking",
                                           side_effect=fake_save):
                        with mock.patch(
                                "publishers.pinterest.update_pin",
                                side_effect=fake_update):
                            with redirect_stdout(io.StringIO()):
                                code = sync.main([])
        self.assertEqual(code, 2)  # error aborts the run
        # First success was recorded with the NEW price...
        self.assertEqual(saved["a"]["last_price"], 6.50)
        self.assertIn("6.50", saved["a"]["title"])
        self.assertIn("updated_at", saved["a"])
        # ...second was never updated.
        self.assertEqual(saved["b"]["last_price"], 5.00)
        self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
