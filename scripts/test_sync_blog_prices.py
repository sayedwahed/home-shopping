#!/usr/bin/env python3
"""Unit tests for the Blogger price-sync step.

Covers: post rebuild on a price/discount change, no-op when
the price and discount are unchanged, PUT payload (the full
post resource — kind, blog, title, content, labels) + 400/401
error handling, first-sync behaviour for entries with no
last_price (never silently seeded), dry-run making NO network
calls, missing-secrets exit 2, --max cap, and the live flow
(last_price + last_discount_pct stamped only after a
successful PUT, abort on first error).

Run:  python scripts/test_sync_blog_prices.py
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

import sync_blog_prices as sync  # noqa: E402
from publishers.blogger import (  # noqa: E402
    BloggerApiError, update_post)

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")

BLOGGER_ENV = {
    "BLOGGER_CLIENT_ID": "test-client-id",
    "BLOGGER_CLIENT_SECRET": "test-client-secret",
    "BLOGGER_REFRESH_TOKEN": "test-refresh-token",
    "BLOGGER_BLOG_ID": "2047117568974462171",
}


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


def make_entry(post_id, last_price, last_pct=50, product_id="a"):
    entry = {
        "post_id": post_id,
        "post_url": ("https://homeshopping-deals.blogspot.com/2026/11/"
                     "test-%s.html" % product_id),
        "published_at": "2026-11-29T17:06:52+00:00",
    }
    if last_price is not None:
        entry["last_price"] = last_price
    if last_pct is not None:
        entry["last_discount_pct"] = last_pct
    return entry


class TestRebuild(unittest.TestCase):
    def test_rebuild_uses_new_price_and_discount_in_title_and_body(self):
        product = make_product("a", price=6.50, old_price=10.00,
                               discount=35)
        title, body, labels = sync.rebuild_post(product)
        self.assertIn("35% Off on AliExpress", title)
        self.assertIn("$6.50 (was $10.00, 35% off)", body)
        self.assertIn("Buy on AliExpress", body)
        self.assertIn(
            "Affiliate link — we may earn a commission", body)
        self.assertEqual(labels, ["Electronics", "Deals"])

    def test_price_change_detected(self):
        product = make_product("a", price=6.50)
        self.assertTrue(sync.price_changed(make_entry("1", 5.00),
                                           product))

    def test_discount_only_change_detected(self):
        # Same price, but the old price moved: 5.00 was 10.00 (50%
        # off), now 5.00 was 8.00 (38% off) — the title must change.
        product = make_product("a", price=5.00, old_price=8.00,
                               discount=38)
        self.assertTrue(sync.price_changed(make_entry("1", 5.00, 50),
                                           product))

    def test_unchanged_price_and_discount_is_no_change(self):
        product = make_product("a", price=5.00, old_price=10.00,
                               discount=50)
        self.assertFalse(sync.price_changed(make_entry("1", 5.00, 50),
                                            product))

    def test_missing_last_price_needs_first_sync(self):
        # Posts published by the publisher carry no last_price —
        # the first sync rebuilds and stamps them; the drift is
        # never silently accepted as current.
        product = make_product("a", price=5.00)
        entry = make_entry("1", None, None)
        self.assertTrue(sync.price_changed(entry, product))

    def test_missing_last_discount_pct_needs_first_sync(self):
        product = make_product("a", price=5.00, old_price=10.00,
                               discount=50)
        entry = make_entry("1", 5.00, None)
        self.assertTrue(sync.price_changed(entry, product))

    def test_product_without_price_is_not_changed(self):
        product = make_product("a", price=5.00)
        product.pop("price_usd")
        self.assertFalse(sync.price_changed(make_entry("1", 5.00),
                                            product))


class TestFindChanges(unittest.TestCase):
    def test_only_changed_products_listed(self):
        products = [make_product("a", price=6.50, old_price=10.00,
                                 discount=35),
                    make_product("b", price=5.00, old_price=10.00,
                                 discount=50)]
        tracking = {"a": make_entry("1", 5.00, 50, "a"),
                    "b": make_entry("2", 5.00, 50, "b")}
        changes, skipped = sync.find_changes(products, tracking)
        self.assertEqual([p["id"] for p, _, _, _, _, _ in changes],
                         ["a"])
        self.assertEqual(changes[0][2], 5.00)
        self.assertEqual(changes[0][3], 6.50)
        self.assertEqual(changes[0][5], 35)
        self.assertEqual(skipped, [])

    def test_gone_product_missing_post_id_and_no_link_skipped(self):
        products = [make_product("a", price=6.50),
                    make_product("nolink", price=6.50, link=False)]
        tracking = {
            "a": make_entry("1", 5.00, 50, "a"),
            "gone": make_entry("9", 5.00, 50, "gone"),
            "nopost": {"post_url": "https://example.com/x",
                       "last_price": 5.00},
            "nolink": make_entry("3", 5.00, 50, "nolink"),
        }
        changes, skipped = sync.find_changes(products, tracking)
        self.assertEqual(len(changes), 1)
        self.assertEqual(len(skipped), 3)
        self.assertTrue(any("gone" in line for line in skipped))
        self.assertTrue(any("nopost" in line for line in skipped))
        self.assertTrue(any("nolink" in line for line in skipped))


class TestUpdatePostClient(unittest.TestCase):
    class _Resp:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def test_update_post_sends_put_with_full_post_resource(self):
        # A PUT replaces the whole post, so the payload must be
        # the complete resource (kind, blog, title, content,
        # labels) — never a partial patch.
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp(
                            {"id": "3853443558652035100",
                             "url": "https://homeshopping-deals."
                                    "blogspot.com/2026/11/test.html"}
                        )) as mocked:
            post_id, url = update_post(
                "2047117568974462171", "ya29_test",
                "3853443558652035100",
                "Autumn/Winter Y2k Women — 56% Off on AliExpress",
                "<p><strong>Price:</strong> $21.82 (was $50.41, 56% "
                "off)</p>",
                labels=["Fashion", "Deals"])
        self.assertEqual(post_id, "3853443558652035100")
        self.assertTrue(url.startswith("https://homeshopping-deals."))
        request = mocked.call_args[0][0]
        self.assertEqual(
            request.full_url,
            "https://www.googleapis.com/blogger/v3/blogs/"
            "2047117568974462171/posts/3853443558652035100")
        self.assertEqual(request.get_method(), "PUT")
        self.assertEqual(request.get_header("Authorization"),
                         "Bearer ya29_test")
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["kind"], "blogger#post")
        self.assertEqual(body["blog"], {"id": "2047117568974462171"})
        self.assertIn("56% Off", body["title"])
        self.assertIn("$21.82", body["content"])
        self.assertEqual(body["labels"], ["Fashion", "Deals"])

    def test_update_post_http_error_carries_blogger_message(self):
        import urllib.error
        for status, message in (
                (400, "Invalid post ID."),
                (401, "Invalid Credentials")):
            error_body = json.dumps(
                {"error": {"code": status, "message": message,
                           "errors": [{"reason": "authError",
                                       "message": message}]}}).encode(
                                           "utf-8")
            http_error = urllib.error.HTTPError(
                "https://www.googleapis.com/blogger/v3/blogs/1/posts/1",
                status, "Error", {}, io.BytesIO(error_body))
            with mock.patch("urllib.request.urlopen",
                            side_effect=http_error):
                with self.assertRaises(BloggerApiError) as ctx:
                    update_post("1", "bad", "1", "T", "C")
            self.assertIn(message, str(ctx.exception))
            self.assertEqual(ctx.exception.status, status)

    def test_update_post_missing_id_or_url_raises(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp({"id": "1"})):
            with self.assertRaises(BloggerApiError):
                update_post("1", "tok", "1", "T", "C")


class TestMainEnvAndDryRun(unittest.TestCase):
    def test_missing_env_exits_2_and_changes_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(sync, "load_json", return_value={}):
                with redirect_stdout(io.StringIO()) as out:
                    code = sync.main(["--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("missing Blogger credentials", out.getvalue())

    def test_dry_run_makes_no_network_calls(self):
        store = {"products": [make_product("a", price=6.50,
                                           old_price=10.00, discount=35),
                              make_product("b", price=5.00)]}
        tracking = {"a": make_entry("1", 5.00, 50, "a"),
                    "b": make_entry("2", 5.00, 50, "b")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch(
                        "urllib.request.urlopen",
                        side_effect=AssertionError("network!")):
                    with redirect_stdout(io.StringIO()) as out:
                        code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("$5.00 -> $6.50", text)
        self.assertIn("50% -> 35%", text)
        self.assertIn("35% Off on AliExpress", text)
        self.assertIn("Dry run: nothing was updated", text)

    def test_no_changes_prints_nothing_to_update(self):
        store = {"products": [make_product(
            "a", price=5.00, old_price=10.00, discount=50)]}
        tracking = {"a": make_entry("1", 5.00, 50, "a")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with redirect_stdout(io.StringIO()) as out:
                    code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("nothing to update", out.getvalue())

    def test_max_caps_the_plan(self):
        store = {"products": [make_product("a", price=6.50),
                              make_product("b", price=7.00),
                              make_product("c", price=8.00)]}
        tracking = {"a": make_entry("1", 5.00, 50, "a"),
                    "b": make_entry("2", 5.00, 50, "b"),
                    "c": make_entry("3", 5.00, 50, "c")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch(
                        "urllib.request.urlopen",
                        side_effect=AssertionError("network!")):
                    with redirect_stdout(io.StringIO()) as out:
                        code = sync.main(["--dry-run", "--max", "2"])
        self.assertEqual(code, 0)
        self.assertIn("capped at 2 of 3", out.getvalue())
        self.assertIn("Would update 2 post(s)", out.getvalue())

    def test_first_sync_lists_unstamped_entries_as_changes(self):
        # An entry with no last_price is NOT silently seeded: the
        # dry run must show it as a change (first sync rebuilds
        # and stamps it).
        store = {"products": [make_product(
            "a", price=5.00, old_price=10.00, discount=50)]}
        tracking = {"a": make_entry("1", None, None, "a")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch(
                        "urllib.request.urlopen",
                        side_effect=AssertionError("network!")):
                    with redirect_stdout(io.StringIO()) as out:
                        code = sync.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("(not stamped) -> $5.00", out.getvalue())
        self.assertIn("Would update 1 post(s)", out.getvalue())


class TestLiveSyncFlow(unittest.TestCase):
    def test_updates_stamp_tracking_and_stop_on_error(self):
        store = {"products": [make_product("a", price=6.50,
                                           old_price=10.00, discount=35),
                              make_product("b", price=7.00)]}
        tracking = {"a": make_entry("1", 5.00, 50, "a"),
                    "b": make_entry("2", 5.00, 50, "b")}
        saved = {}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        def fake_save(new_tracking):
            saved.clear()
            saved.update(new_tracking)

        calls = {"n": 0}

        def fake_update(blog_id, token, post_id, title, content,
                        labels=None):
            calls["n"] += 1
            self.assertEqual(blog_id, "2047117568974462171")
            self.assertEqual(token, "ya29_test")
            if calls["n"] == 1:
                self.assertEqual(post_id, "1")
                self.assertIn("35% Off", title)
                return "1", "https://example.com/1"
            raise BloggerApiError("Invalid Credentials", status=401)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch.object(sync, "save_tracking",
                                       side_effect=fake_save):
                    with mock.patch(
                            "publishers.blogger.exchange_refresh_token",
                            return_value="ya29_test"):
                        with mock.patch(
                                "publishers.blogger.update_post",
                                side_effect=fake_update):
                            with redirect_stdout(io.StringIO()):
                                code = sync.main([])
        self.assertEqual(code, 2)  # error aborts the run
        # First success was recorded with the NEW price + discount...
        self.assertEqual(saved["a"]["last_price"], 6.50)
        self.assertEqual(saved["a"]["last_discount_pct"], 35)
        self.assertIn("updated_at", saved["a"])
        # ...and the original post fields were preserved, not
        # overwritten by the update response.
        self.assertEqual(saved["a"]["post_id"], "1")
        self.assertTrue(saved["a"]["post_url"].startswith(
            "https://homeshopping-deals.blogspot.com/"))
        # ...second was never updated.
        self.assertEqual(saved["b"]["last_price"], 5.00)
        self.assertEqual(saved["b"]["last_discount_pct"], 50)
        self.assertEqual(calls["n"], 2)

    def test_token_exchange_failure_exits_2_without_updating(self):
        store = {"products": [make_product("a", price=6.50)]}
        tracking = {"a": make_entry("1", 5.00, 50, "a")}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch(
                        "publishers.blogger.exchange_refresh_token",
                        side_effect=BloggerApiError(
                            "invalid_grant", status=400)):
                    with mock.patch(
                            "publishers.blogger.update_post",
                            side_effect=AssertionError("must not run")):
                        with mock.patch.object(sync, "save_tracking") \
                                as mocked_save:
                            with redirect_stdout(io.StringIO()) as out:
                                code = sync.main([])
        self.assertEqual(code, 2)
        self.assertIn("exchanging refresh token", out.getvalue())
        mocked_save.assert_not_called()

    def test_first_sync_stamps_unstamped_entry_after_put(self):
        # The first live sync PUTs the rebuilt post for an entry
        # with no last_price, then stamps it — proving the entry
        # is not silently seeded.
        store = {"products": [make_product(
            "a", price=5.00, old_price=10.00, discount=50)]}
        tracking = {"a": make_entry("1", None, None, "a")}
        saved = {}

        def fake_load(path, default):
            if path == sync.PRODUCTS_PATH:
                return store
            return dict(tracking)

        def fake_save(new_tracking):
            saved.clear()
            saved.update(new_tracking)

        with mock.patch.dict(os.environ, BLOGGER_ENV):
            with mock.patch.object(sync, "load_json",
                                   side_effect=fake_load):
                with mock.patch.object(sync, "save_tracking",
                                       side_effect=fake_save):
                    with mock.patch(
                            "publishers.blogger.exchange_refresh_token",
                            return_value="ya29_test"):
                        with mock.patch(
                                "publishers.blogger.update_post",
                                return_value=("1",
                                              "https://example.com/1")
                                ) as mocked_update:
                            with redirect_stdout(io.StringIO()):
                                code = sync.main([])
        self.assertEqual(code, 0)
        mocked_update.assert_called_once()
        self.assertEqual(saved["a"]["last_price"], 5.00)
        self.assertEqual(saved["a"]["last_discount_pct"], 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
