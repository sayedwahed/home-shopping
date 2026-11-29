#!/usr/bin/env python3
"""Unit tests for the Pinterest auto-publish pipeline.

Covers: title Template 1 + truncation, description Template A +
disclosure, selection rules (7-day repeat ban, never the same
image twice, one product per category where possible, Underwear
never pinned, no-link/no-image skipped), dry-run making NO network
calls, missing-secrets exit 2, the live flow (tracking recorded,
abort on first error), the Pinterest API v5 client (create_pin
payload + token exchange, with urlopen mocked), and the registry
wiring.

Run:  python scripts/test_publish_top_pins.py
Standard library only.
"""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, SCRIPTS_DIR)

import publish_top_pins as pub  # noqa: E402
from find_products import score as finder_score  # noqa: E402
from publishers.pinterest import (  # noqa: E402
    PinterestApiError, create_pin, exchange_refresh_token)
from publishers.registry import PinterestPublisher  # noqa: E402

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


def make_product(product_id, discount=50, rating=4.9, sales=5000,
                 created=TODAY, link=True, category="Electronics",
                 name=None, description=None, image=None):
    product = {
        "id": product_id,
        "name_en": name or "Test Product %s" % product_id,
        "description_en": description
        if description is not None else "A test product for unit tests.",
        "category_en": category,
        "category": category.lower(),
        "price_usd": 5.00,
        "old_price_usd": 10.00,
        "discount_percent": discount,
        "rating": rating,
        "sales": sales,
        "commission_rate": 0.10,
        "sales_note_en": "Over %s sold" % f"{sales:,}" if sales else None,
        "image": image or "https://example.com/img-%s.jpg" % product_id,
        "created_at": created,
    }
    if link:
        product["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_test%s" % product_id)
    return product


def days_ago(n):
    return (datetime.now(timezone.utc)
            - timedelta(days=n)).isoformat()


class TestScoreReuse(unittest.TestCase):
    def test_product_score_matches_finder_score(self):
        product = make_product("a", discount=50, rating=4.9, sales=5000)
        candidate = {
            "commission_rate": 0.10, "discount": 0.5,
            "rating": 4.9, "sales": 5000,
        }
        self.assertAlmostEqual(pub.product_score(product),
                               finder_score(candidate), places=9)

    def test_sales_parsed_from_note_when_no_number(self):
        product = make_product("a", sales=0)
        product.pop("sales")
        product["sales_note_en"] = "Over 5,000 sold"
        self.assertEqual(pub.parse_sales(product), 5000)

    def test_discount_from_prices_when_no_percent(self):
        product = make_product("a")
        product.pop("discount_percent")
        self.assertAlmostEqual(pub.discount_fraction(product), 0.5)


class TestBuildPin(unittest.TestCase):
    def test_title_template_1_exact(self):
        # Playbook Template 1: "[Product] — [X]% Off, Only $[price]".
        product = make_product("a")
        title, description, link, image_url = pub.build_pin(product)
        self.assertEqual(title, "Test Product a — 50% Off, Only $5.00")
        self.assertTrue(link.startswith(
            "https://s.click.aliexpress.com/"))
        self.assertEqual(image_url, "https://example.com/img-a.jpg")

    def test_long_name_title_stays_in_ideal_band(self):
        # The silicone mat's real 132-char name: the title must keep
        # the keyword first and the exact price/% — cut at a word
        # boundary, 40-70 chars ideal, never over 100.
        product = make_product("long")
        product["name_en"] = (
            "Silicone Suction Phone Holder Mat Multifunctional "
            "Suction Cup Wall Stand Square Anti-Slip Single-Sided "
            "Case Mount Back Sticker")
        product["price_usd"] = 1.44
        product["old_price_usd"] = 3.43
        product["discount_percent"] = 58
        product["rating"] = 4.5
        title, _, _, _ = pub.build_pin(product)
        self.assertLessEqual(len(title), 70)
        self.assertGreaterEqual(len(title), 40)
        self.assertIn("58% Off, Only $1.44", title)
        self.assertTrue(title.startswith("Silicone Suction Phone"))

    def test_no_discount_title_has_no_off_claim(self):
        product = make_product("a", discount=0)
        product["old_price_usd"] = None
        product.pop("discount_percent")
        title, description, _, _ = pub.build_pin(product)
        self.assertEqual(title, "Test Product a — Only $5.00")
        self.assertNotIn("% Off", title)
        self.assertNotIn("was", description)

    def test_description_template_a(self):
        # Playbook Template A: keyword + price in the first 50
        # chars, real price/old/rating, disclosure always present.
        product = make_product("a")
        _, description, _, _ = pub.build_pin(product)
        self.assertIn("$5.00", description[:50])
        self.assertIn("$5.00 (was $10.00, 50% off)", description)
        self.assertIn("rated 4.9", description)
        self.assertIn(pub.DISCLOSURE, description)
        self.assertLessEqual(len(description), 800)
        self.assertGreaterEqual(len(description), 150)

    def test_description_uses_product_description_when_real(self):
        product = make_product("a")
        _, description, _, _ = pub.build_pin(product)
        self.assertIn("A test product for unit tests.", description)

    def test_description_falls_back_to_category_line(self):
        # Finder products usually carry description == name; the
        # benefit slot then uses the category-neutral template line
        # — no product-specific claim is invented.
        product = make_product("a")
        product["description_en"] = product["name_en"]
        _, description, _, _ = pub.build_pin(product)
        self.assertIn("A handy gadget for everyday projects.",
                      description)
        self.assertIn(pub.DISCLOSURE, description)

    def test_very_long_name_never_exceeds_100_chars(self):
        product = make_product("long")
        product["name_en"] = " ".join(["Superlongword"] * 20)
        title, description, _, _ = pub.build_pin(product)
        self.assertLessEqual(len(title), 100)
        self.assertLessEqual(len(description), 800)


class TestSelection(unittest.TestCase):
    def test_top5_ranked_by_score_with_category_spread(self):
        # First pass: one product per category (best of each).
        # Second pass: fill remaining slots with the next-best.
        products = [
            make_product("elec-high", discount=80, rating=5.0,
                         sales=10000, category="Electronics"),
            make_product("elec-mid", discount=50, rating=4.9,
                         sales=1000, category="Electronics"),
            make_product("elec-low", discount=20, rating=4.5,
                         sales=100, category="Electronics"),
            make_product("home-top", discount=60, rating=4.9,
                         sales=5000, category="Home"),
            make_product("home-second", discount=40, rating=4.7,
                         sales=800, category="Home"),
            make_product("beauty-top", discount=70, rating=4.8,
                         sales=3000, category="Beauty"),
        ]
        selected = pub.select_products(products, {}, TODAY, 5)
        self.assertEqual(
            [p["id"] for p in selected],
            ["elec-high", "beauty-top", "home-top", "elec-mid",
             "home-second"])

    def test_pinned_within_7_days_is_excluded(self):
        products = [make_product("a"), make_product("b")]
        tracking = {"a": {"pinned_at": days_ago(3),
                          "image_url": products[0]["image"]}}
        selected = pub.select_products(products, tracking, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], ["b"])

    def test_pinned_8_days_ago_same_image_still_excluded(self):
        # 7-day ban lifted, but the image was already pinned — a
        # fresh pin needs a NEW image (TransActV2).
        products = [make_product("a"), make_product("b")]
        tracking = {"a": {"pinned_at": days_ago(8),
                          "image_url": products[0]["image"]}}
        selected = pub.select_products(products, tracking, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], ["b"])

    def test_pinned_8_days_ago_new_image_is_allowed(self):
        products = [make_product("a"), make_product("b")]
        tracking = {"a": {"pinned_at": days_ago(8),
                          "image_url": "https://example.com/old.jpg"}}
        selected = pub.select_products(products, tracking, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], ["a", "b"])

    def test_same_image_on_another_product_is_excluded(self):
        products = [make_product("a"), make_product("b")]
        products[1]["image"] = products[0]["image"]
        tracking = {"a": {"pinned_at": days_ago(30),
                          "image_url": products[0]["image"]}}
        selected = pub.select_products(products, tracking, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], [])

    def test_underwear_is_never_pinned(self):
        products = [make_product("u", category="Underwear"),
                    make_product("ok")]
        selected = pub.select_products(products, {}, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], ["ok"])

    def test_product_without_affiliate_link_or_image_is_skipped(self):
        products = [make_product("nolink", link=False),
                    make_product("noimg"),
                    make_product("ok")]
        products[1].pop("image")
        selected = pub.select_products(products, {}, TODAY, 5)
        self.assertEqual([p["id"] for p in selected], ["ok"])

    def test_cap_respected(self):
        products = [make_product("p%d" % i) for i in range(10)]
        self.assertEqual(
            len(pub.select_products(products, {}, TODAY, 5)), 5)


class TestMainEnvAndDryRun(unittest.TestCase):
    def _env(self, present=True):
        env = {} if not present else {
            name: "dummy-%s" % name for name in pub.REQUIRED_ENV}
        return mock.patch.dict(os.environ, env, clear=False)

    def test_missing_secrets_exits_2_and_pins_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(pub, "load_json", return_value={}):
                with redirect_stdout(io.StringIO()) as out:
                    code = pub.main(["--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("missing Pinterest credentials", out.getvalue())

    def test_dry_run_makes_no_network_calls(self):
        store = {"products": [make_product("a"), make_product("b")]}
        tracking = {}

        def fake_load(path, default):
            if path == pub.PRODUCTS_PATH:
                return store
            return tracking

        with self._env(present=True):
            with mock.patch.object(pub, "load_json",
                                   side_effect=fake_load):
                with mock.patch(
                        "urllib.request.urlopen",
                        side_effect=AssertionError("network call!")):
                    with redirect_stdout(io.StringIO()) as out:
                        code = pub.main(["--dry-run"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("Test Product a — 50% Off, Only $5.00", text)
        self.assertIn(pub.DISCLOSURE, text)
        self.assertIn("Dry run: nothing was pinned", text)

    def test_dry_run_excludes_recently_pinned(self):
        store = {"products": [make_product("a"), make_product("b")]}
        tracking = {"a": {"pinned_at": days_ago(1),
                          "image_url": store["products"][0]["image"]}}

        def fake_load(path, default):
            if path == pub.PRODUCTS_PATH:
                return store
            return tracking

        with self._env(present=True):
            with mock.patch.object(pub, "load_json",
                                   side_effect=fake_load):
                with redirect_stdout(io.StringIO()) as out:
                    code = pub.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertNotIn("Test Product a —", out.getvalue())
        self.assertIn("Test Product b —", out.getvalue())


class TestLivePinFlow(unittest.TestCase):
    def test_pin_records_tracking_and_stops_on_error(self):
        store = {"products": [make_product("a"), make_product("b")]}
        tracking = {}
        saved = {}

        def fake_load(path, default):
            if path == pub.PRODUCTS_PATH:
                return store
            return dict(tracking)

        def fake_save(new_tracking):
            saved.update(new_tracking)

        calls = {"n": 0}

        def fake_publish(title, body, image_url=None, dry_run=True,
                         link=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"status": "published",
                        "pin_id": "1133000000000000001",
                        "url": "https://www.pinterest.com/pin/"
                               "1133000000000000001/"}
            return {"status": "error",
                    "detail": "Pinterest API error (HTTP 401): "
                              "Invalid access token."}

        with mock.patch.dict(os.environ,
                             {n: "dummy" for n in pub.REQUIRED_ENV}):
            with mock.patch.object(pub, "load_json",
                                   side_effect=fake_load):
                with mock.patch.object(pub, "save_tracking",
                                       side_effect=fake_save):
                    with mock.patch(
                            "publishers.registry.PinterestPublisher"
                            ".publish_draft",
                            side_effect=fake_publish):
                        with redirect_stdout(io.StringIO()):
                            code = pub.main([])
        self.assertEqual(code, 2)  # error aborts the run
        self.assertIn("a", saved)  # first success was recorded
        self.assertNotIn("b", saved)  # second was never pinned
        self.assertEqual(calls["n"], 2)
        self.assertEqual(saved["a"]["pin_id"], "1133000000000000001")
        self.assertEqual(saved["a"]["image_url"],
                         store["products"][0]["image"])


class TestPinterestClient(unittest.TestCase):
    class _Resp:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def test_exchange_refresh_token(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp(
                            {"access_token": "pina_test",
                             "expires_in": 2592000})) as mocked:
            token = exchange_refresh_token("cid", "csecret", "refresh")
        self.assertEqual(token, "pina_test")
        request = mocked.call_args[0][0]
        self.assertIn("api.pinterest.com/v5/oauth/token",
                      request.full_url)
        self.assertIn(b"grant_type=refresh_token", request.data)

    def test_create_pin_sends_correct_payload(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp(
                            {"id": "1133000000000000001"})) as mocked:
            pin_id, url = create_pin(
                "pina_test", "1234567890123456",
                "Test Product a — 50% Off, Only $5.00",
                "Test Product a, $5.00 (was $10.00, 50% off).",
                "https://s.click.aliexpress.com/e/_testa",
                "https://example.com/img-a.jpg")
        self.assertEqual(pin_id, "1133000000000000001")
        self.assertEqual(
            url, "https://www.pinterest.com/pin/1133000000000000001/")
        request = mocked.call_args[0][0]
        self.assertEqual(request.full_url,
                         "https://api.pinterest.com/v5/pins")
        self.assertEqual(request.get_header("Authorization"),
                         "Bearer pina_test")
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["board_id"], "1234567890123456")
        self.assertEqual(body["title"],
                         "Test Product a — 50% Off, Only $5.00")
        self.assertEqual(body["link"],
                         "https://s.click.aliexpress.com/e/_testa")
        self.assertEqual(body["media_source"],
                         {"source_type": "image_url",
                          "url": "https://example.com/img-a.jpg"})

    def test_create_pin_http_error_carries_pinterest_message(self):
        import urllib.error
        for status, message in (
                (400, "The board you specified does not exist."),
                (401, "Invalid access token."),
                (429, "You have exceeded the rate limit.")):
            error_body = json.dumps(
                {"code": status, "message": message}).encode("utf-8")
            http_error = urllib.error.HTTPError(
                "https://api.pinterest.com/v5/pins", status, "Error",
                {}, io.BytesIO(error_body))
            with mock.patch("urllib.request.urlopen",
                            side_effect=http_error):
                with self.assertRaises(PinterestApiError) as ctx:
                    create_pin("bad", "1", "T", "D",
                               "https://s.click.aliexpress.com/e/_x",
                               "https://example.com/i.jpg")
            self.assertIn(message, str(ctx.exception))
            self.assertEqual(ctx.exception.status, status)

    def test_create_pin_rejects_bad_inputs_locally(self):
        with self.assertRaises(PinterestApiError):
            create_pin("tok", "1", "T" * 101, "D",
                       "https://s.click.aliexpress.com/e/_x",
                       "https://example.com/i.jpg")
        with self.assertRaises(PinterestApiError):
            create_pin("tok", "1", "T", "D" * 801,
                       "https://s.click.aliexpress.com/e/_x",
                       "https://example.com/i.jpg")
        with self.assertRaises(PinterestApiError):
            create_pin("tok", "1", "T", "D",
                       "https://s.click.aliexpress.com/e/_x",
                       "http://example.com/i.jpg")


class TestRegistryWiring(unittest.TestCase):
    def test_pinterest_publisher_disabled_without_env(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            pub_obj = PinterestPublisher()
            self.assertEqual(pub_obj.status(), "disabled")
            result = pub_obj.publish_draft("T", "D", dry_run=False)
        self.assertEqual(result["status"], "disabled")

    def test_pinterest_publisher_dry_run(self):
        with mock.patch.dict(os.environ,
                             {n: "dummy" for n in
                              PinterestPublisher.required_env}):
            with mock.patch(
                    "urllib.request.urlopen",
                    side_effect=AssertionError("network call!")):
                result = PinterestPublisher().publish_draft(
                    "T", "D", image_url="https://example.com/i.jpg",
                    link="https://s.click.aliexpress.com/e/_x",
                    dry_run=True)
        self.assertEqual(result["status"], "dry_run")

    def test_pinterest_publisher_live_uses_create_pin(self):
        with mock.patch.dict(os.environ,
                             {"PINTEREST_ACCESS_TOKEN": "pina_test",
                              "PINTEREST_BOARD_ID": "1234567890123456"}):
            with mock.patch(
                    "publishers.pinterest.create_pin",
                    return_value=("1133000000000000001",
                                  "https://www.pinterest.com/pin/"
                                  "1133000000000000001/")) as mocked:
                result = PinterestPublisher().publish_draft(
                    "T", "D", image_url="https://example.com/i.jpg",
                    link="https://s.click.aliexpress.com/e/_x",
                    dry_run=False)
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["pin_id"], "1133000000000000001")
        mocked.assert_called_once_with(
            "pina_test", "1234567890123456", "T", "D",
            "https://s.click.aliexpress.com/e/_x",
            "https://example.com/i.jpg")

    def test_pinterest_publisher_live_without_link_is_error(self):
        with mock.patch.dict(os.environ,
                             {n: "dummy" for n in
                              PinterestPublisher.required_env}):
            result = PinterestPublisher().publish_draft(
                "T", "D", dry_run=False)
        self.assertEqual(result["status"], "error")
        self.assertIn("link", result["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
