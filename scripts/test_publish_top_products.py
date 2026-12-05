#!/usr/bin/env python3
"""Unit tests for the Blogger auto-publish pipeline.

Covers: selection (top-3 ranking, today's preference, fallback to
newest unpublished), dedup via data/blog_posts.json, skipping
products without an affiliate link, missing-secrets exit 2, dry-run
making NO network calls, post content (title, disclosure, affiliate
link, image, labels), the Blogger OAuth client (token exchange +
insert, with urlopen mocked), and created_at stamping in the finder.

Run:  python scripts/test_publish_top_products.py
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

import publish_top_products as pub  # noqa: E402
from find_products import score as finder_score  # noqa: E402
from find_products import to_store_product  # noqa: E402
from publishers.blogger import (  # noqa: E402
    BloggerApiError, exchange_refresh_token, insert_post)

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


def make_product(product_id, discount=50, rating=4.9, sales=5000,
                 created=TODAY, link=True, category="Electronics"):
    product = {
        "id": product_id,
        "name_en": "Test Product %s" % product_id,
        "description_en": "A test product for unit tests.",
        "category_en": category,
        "category": category.lower(),
        "price_usd": 5.00,
        "old_price_usd": 10.00,
        "discount_percent": discount,
        "rating": rating,
        "sales": sales,
        "commission_rate": 0.10,
        "sales_note_en": "Over %s sold" % f"{sales:,}" if sales else None,
        "image": "https://example.com/img.jpg",
        "created_at": created,
    }
    if link:
        product["affiliate_link"] = (
            "https://s.click.aliexpress.com/e/_test%s" % product_id)
    return product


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


class TestSelection(unittest.TestCase):
    def test_top3_today_ranked_by_score(self):
        products = [
            make_product("low", discount=20, rating=4.5, sales=100),
            make_product("mid", discount=50, rating=4.9, sales=1000),
            make_product("high", discount=80, rating=5.0, sales=10000),
            make_product("fourth", discount=30, rating=4.6, sales=200),
        ]
        selected = pub.select_products(products, set(), TODAY, 3)
        self.assertEqual([p["id"] for p in selected],
                         ["high", "mid", "fourth"])

    def test_already_published_are_excluded(self):
        products = [make_product("a"), make_product("b")]
        selected = pub.select_products(products, {"a"}, TODAY, 3)
        self.assertEqual([p["id"] for p in selected], ["b"])

    def test_fallback_to_newest_unpublished_when_nothing_today(self):
        # All dates are in the past relative to TODAY, so nothing is
        # "today": the newest (by created_at) comes first.
        products = [
            make_product("old", created="2026-11-26"),
            make_product("older", created="2026-11-25"),
            make_product("newest", created="2026-11-27"),
        ]
        selected = pub.select_products(products, set(), TODAY, 3)
        self.assertEqual(selected[0]["id"], "newest")
        self.assertEqual(selected[1]["id"], "old")

    def test_product_without_affiliate_link_is_skipped(self):
        products = [make_product("nolink", link=False),
                    make_product("ok")]
        selected = pub.select_products(products, set(), TODAY, 3)
        self.assertEqual([p["id"] for p in selected], ["ok"])

    def test_cap_respected(self):
        products = [make_product("p%d" % i) for i in range(10)]
        self.assertEqual(len(pub.select_products(products, set(), TODAY, 3)),
                         3)

    def test_skipped_ids_are_excluded_from_selection(self):
        products = [
            make_product("low", discount=20, rating=4.5, sales=100),
            make_product("mid", discount=50, rating=4.9, sales=1000),
            make_product("high", discount=80, rating=5.0, sales=10000),
        ]
        selected = pub.select_products(products, set(), TODAY, 3,
                                       skipped_ids={"high"})
        self.assertEqual([p["id"] for p in selected], ["mid", "low"])

    def test_load_skip_ids_accepts_list_and_dict_shapes(self):
        with mock.patch.object(pub, "load_json",
                               return_value=["a", "b"]):
            self.assertEqual(pub.load_skip_ids(), {"a", "b"})
        with mock.patch.object(
                pub, "load_json",
                return_value={"ids": ["a"], "reason": "bisect"}):
            self.assertEqual(pub.load_skip_ids(), {"a"})

    def test_load_skip_ids_missing_file_is_empty(self):
        with mock.patch.object(pub, "load_json", return_value=[]):
            self.assertEqual(pub.load_skip_ids(), set())


class TestBuildPost(unittest.TestCase):
    def test_title_body_labels(self):
        product = make_product("a")
        title, body, labels = pub.build_post(product)
        self.assertEqual(title,
                         "Test Product a — 50% Off on AliExpress")
        self.assertIn("https://example.com/img.jpg", body)
        self.assertIn("$5.00 (was $10.00, 50% off)", body)
        self.assertIn("<strong>Rating:</strong> 4.9", body)
        # Manual shape: no sales-note line (the manual posts have none).
        self.assertNotIn("Over 5,000 sold", body)
        # Real description (distinct from the name) IS in the body.
        self.assertIn("A test product for unit tests.", body)
        self.assertIn(
            'href="https://s.click.aliexpress.com/e/_testa"', body)
        self.assertIn(pub.DISCLOSURE, body)
        self.assertEqual(labels, ["Electronics", "Deals"])

    def test_store_link_mode_has_no_affiliate_link(self):
        # Run #9 bisect: the s.click link is the prime suspect after
        # run #8 ruled out the manual shape (47-char title failed).
        # Store mode links to the store's own product page instead;
        # only the Buy link and disclosure change — title, labels,
        # image, price and rating are identical to affiliate mode.
        product = make_product("a")
        title, body, labels = pub.build_post(product, link_mode="store")
        self.assertEqual(title, "Test Product a — 50% Off on AliExpress")
        self.assertIn(
            "https://home-shopping-opal.vercel.app/product/a", body)
        self.assertIn("View this deal on Home Shopping", body)
        self.assertNotIn("s.click.aliexpress.com", body)
        self.assertNotIn(pub.DISCLOSURE, body)
        self.assertIn(pub.STORE_DISCLOSURE, body)
        self.assertIn("https://example.com/img.jpg", body)
        self.assertIn("$5.00 (was $10.00, 50% off)", body)
        self.assertEqual(labels, ["Electronics", "Deals"])

    def test_affiliate_mode_is_default(self):
        product = make_product("a")
        _, body, _ = pub.build_post(product)
        self.assertIn(
            'href="https://s.click.aliexpress.com/e/_testa"', body)
        self.assertIn("Buy on AliExpress", body)
        self.assertIn(pub.DISCLOSURE, body)
        # The post ALSO links to the store product page (the
        # blog->store link was missing from 9 of 12 live posts).
        self.assertIn(
            "https://home-shopping-opal.vercel.app/product/a", body)
        self.assertIn("View this deal on Home Shopping", body)
        product = make_product("a", discount=0)
        product["old_price_usd"] = None
        product.pop("discount_percent")
        title, _, _ = pub.build_post(product)
        self.assertEqual(title, "Test Product a on AliExpress")

    def test_title_uses_cleaned_display_name(self):
        # Post titles use the store's cleaned display titles, not the
        # raw AliExpress text cut at 55 chars (which produced
        # truncated fragments like "Large curved retro style" —
        # no noun).
        product = make_product(
            "1-pc-vintage-artistic-metal-bookmark-hollow-painting-"
            "design")
        product["name_en"] = (
            "1 Pc Vintage Artistic Metal Bookmark Hollow Painting "
            "Design")
        title, body, _ = pub.build_post(product)
        self.assertEqual(
            title,
            "Vintage Artistic Metal Bookmark — 50% Off on AliExpress")
        self.assertNotIn("1 Pc Vintage", title)
        self.assertNotIn("1 Pc Vintage", body)

    def test_store_link_tagged_with_blog_utm(self):
        # Store-skills Dec 5: the blog->store link carries UTM so
        # blog-driven visits are attributable in GA4 (campaign blog /
        # referral) instead of plain referral. Both link modes tag
        # the store link; the s.click affiliate link is never tagged.
        for mode in ("store", "affiliate"):
            _, body, _ = pub.build_post(
                make_product("a"), link_mode=mode)
            self.assertIn(
                'href="https://home-shopping-opal.vercel.app/product/a'
                '?utm_source=blog&amp;utm_medium=referral"',
                body, "store link lacks blog UTM in %s mode" % mode)
        _, body, _ = pub.build_post(make_product("a"))
        self.assertIn(
            'href="https://s.click.aliexpress.com/e/_testa"', body)
        # The affiliate link itself carries no UTM params.
        self.assertNotIn("s.click.aliexpress.com/e/_testa?utm", body)

    def test_price_checked_line_present(self):
        product = make_product("a")
        _, body, _ = pub.build_post(product, today="2026-12-02")
        self.assertIn("Price checked on 2026-12-02", body)
        self.assertIn(
            "see the Home Shopping store for today's price", body)

    def test_long_name_title_is_truncated(self):
        # Manual titles are 51-55 chars and worked; every API title
        # was 78-150 chars and failed (runs #1-#7). The title is now
        # capped at 55 chars total, like the manual ones.
        product = make_product("long")
        product["name_en"] = (
            "Silicone Suction Phone Holder Mat Multifunctional "
            "Suction Cup Wall Stand Square Anti-Slip Single-Sided "
            "Case Mount Back Sticker")
        title, body, _ = pub.build_post(product)
        self.assertLessEqual(len(title), 55)
        self.assertTrue(title.startswith("Silicone Suction Phone"))
        self.assertIn("50% Off on AliExpress", title)
        # The full 132-char name appears nowhere in the body now
        # (alt uses the short name; no name-as-description paragraph).
        self.assertNotIn(product["name_en"], body)
        self.assertIn('alt="Silicone Suction Phone Holder"', body)

    def test_name_as_description_adds_no_paragraph(self):
        # Finder products carry no real description (description ==
        # name). The manual posts have a real sentence; repeating the
        # name as a paragraph adds nothing, so it is dropped.
        product = make_product("a")
        product["description_en"] = product["name_en"]
        _, body, _ = pub.build_post(product)
        self.assertEqual(body.count("<p>Test Product a</p>"), 0)
        # A real description (distinct from the name) still appears.
        product2 = make_product("b")
        _, body2, _ = pub.build_post(product2)
        self.assertIn("A test product for unit tests.", body2)

    def test_multiword_category_becomes_single_word_label(self):
        # Labels were ruled out by run #5 (single-word labels also
        # failed); the single-word mapping stays anyway (better for
        # the blog's label pages).
        product = make_product("a")
        product["category_en"] = "Phone Accessories"
        _, _, labels = pub.build_post(product)
        self.assertEqual(labels, ["Phones", "Deals"])
        self.assertEqual(pub.blog_label("Car Accessories"), "Cars")
        self.assertEqual(pub.blog_label("Pet Supplies"), "Pets")
        self.assertEqual(pub.blog_label("Electronics"), "Electronics")
        self.assertEqual(pub.blog_label(""), "General")


class TestSearchDescription(unittest.TestCase):
    def test_description_with_discount(self):
        product = make_product("a")
        self.assertEqual(
            pub.build_search_description(product),
            "Test Product a — now $5.00 (50% off) on AliExpress, "
            "rated 4.9/5. Top deal from Home Shopping.")

    def test_description_without_discount(self):
        product = make_product("a", discount=0)
        product["old_price_usd"] = None
        product.pop("discount_percent")
        self.assertEqual(
            pub.build_search_description(product),
            "Test Product a — now $5.00 on AliExpress, rated 4.9/5. "
            "Top deal from Home Shopping.")

    def test_description_without_price(self):
        product = make_product("a")
        product["price_usd"] = None
        desc = pub.build_search_description(product)
        self.assertNotIn("$", desc)
        self.assertIn("deal on AliExpress", desc)

    def test_description_long_name_is_capped(self):
        product = make_product("long")
        product["name_en"] = (
            "Silicone Suction Phone Holder Mat Multifunctional "
            "Suction Cup Wall Stand Square Anti-Slip Single-Sided "
            "Case Mount Back Sticker")
        desc = pub.build_search_description(product)
        self.assertLessEqual(len(desc), 150)
        self.assertNotIn(product["name_en"], desc)
        self.assertTrue(desc.endswith("."))

    def test_description_invents_nothing(self):
        product = make_product("a")
        desc = pub.build_search_description(product).lower()
        self.assertNotIn("free shipping", desc)
        self.assertNotIn("best price", desc)

    def test_build_post_starts_with_search_description(self):
        # Blogger's auto description comes from the post's first
        # text, so the search sentence — not the image or price —
        # must be the first thing in the body.
        product = make_product("a")
        _, body, _ = pub.build_post(product)
        desc = pub.build_search_description(product)
        self.assertTrue(body.startswith("<p>%s</p>" % desc))


class TestMainEnvAndDryRun(unittest.TestCase):
    def _env(self, present=True):
        env = {} if not present else {
            name: "dummy-%s" % name for name in pub.REQUIRED_ENV}
        return mock.patch.dict(os.environ, env, clear=False)

    def test_missing_secrets_exits_2_and_publishes_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(pub, "load_json", return_value={}):
                with redirect_stdout(io.StringIO()) as out:
                    code = pub.main(["--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("missing Blogger credentials", out.getvalue())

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
        self.assertIn("Test Product a — 50% Off on AliExpress", text)
        self.assertIn("Dry run: nothing was published", text)

    def test_dry_run_with_store_link_mode(self):
        store = {"products": [make_product("a")]}

        def fake_load(path, default):
            if path == pub.PRODUCTS_PATH:
                return store
            return {}

        with self._env(present=True):
            with mock.patch.object(pub, "load_json",
                                   side_effect=fake_load):
                with redirect_stdout(io.StringIO()) as out:
                    code = pub.main(["--dry-run", "--link-mode", "store"])
        self.assertEqual(code, 0)
        self.assertIn("link mode store", out.getvalue())
        self.assertIn("Test Product a — 50% Off on AliExpress",
                      out.getvalue())

    def test_dry_run_excludes_already_published(self):
        store = {"products": [make_product("a"), make_product("b")]}
        tracking = {"a": {"post_url": "https://x.example/a"}}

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


class TestLivePublishFlow(unittest.TestCase):
    def test_publish_records_tracking_and_stops_on_error(self):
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

        def fake_publish(title, body, labels=None, dry_run=True):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"status": "published", "post_id": "111",
                        "url": "https://blog.example/111"}
            return {"status": "error",
                    "detail": "Blogger API error (HTTP 403): forbidden"}

        with mock.patch.dict(os.environ,
                             {n: "dummy" for n in pub.REQUIRED_ENV}):
            with mock.patch.object(pub, "load_json",
                                   side_effect=fake_load):
                with mock.patch.object(pub, "save_tracking",
                                       side_effect=fake_save):
                    with mock.patch(
                            "publishers.registry.BloggerPublisher"
                            ".publish_draft",
                            side_effect=fake_publish):
                        with redirect_stdout(io.StringIO()):
                            code = pub.main([])
        self.assertEqual(code, 2)  # error aborts the run
        self.assertIn("a", saved)  # first success was recorded
        self.assertNotIn("b", saved)  # second was never published
        self.assertEqual(calls["n"], 2)


class TestBloggerClient(unittest.TestCase):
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
                            {"access_token": "ya29.test",
                             "expires_in": 3600})) as mocked:
            token = exchange_refresh_token("cid", "csecret", "refresh")
        self.assertEqual(token, "ya29.test")
        request = mocked.call_args[0][0]
        self.assertIn("oauth2.googleapis.com/token", request.full_url)
        self.assertIn(b"grant_type=refresh_token", request.data)

    def test_insert_post_sends_bearer_and_returns_id_url(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=self._Resp(
                            {"id": "123",
                             "url": "https://blog.example/123"})) as mocked:
            post_id, url = insert_post(
                "4491922013386524706", "ya29.test", "Title",
                "<p>Body</p>", labels=["Electronics", "Deals"])
        self.assertEqual((post_id, url),
                         ("123", "https://blog.example/123"))
        request = mocked.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"),
                         "Bearer ya29.test")
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["title"], "Title")
        self.assertEqual(body["labels"], ["Electronics", "Deals"])

    def test_insert_post_http_error_carries_google_message(self):
        import urllib.error
        error_body = json.dumps(
            {"error": {"message": "Invalid Credentials"}}).encode("utf-8")
        http_error = urllib.error.HTTPError(
            "https://x", 401, "Unauthorized", {}, io.BytesIO(error_body))
        with mock.patch("urllib.request.urlopen",
                        side_effect=http_error):
            with self.assertRaises(BloggerApiError) as ctx:
                insert_post("1", "bad", "T", "<p>B</p>")
        self.assertIn("Invalid Credentials", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 401)

    def test_exchange_refresh_token_error_shows_real_reason(self):
        # REGRESSION (runs #1-#9 diagnosis, 2026-11-29): Google's
        # token endpoint returns {"error": "invalid_grant", ...}
        # where error is a STRING. The old _post_form called
        # err.get() on it, raised AttributeError, and masked every
        # token failure as the bare HTTP reason ("Bad Request") — so
        # 9 runs failed with an identical message and the log could
        # never tell a token failure from an insert failure.
        import urllib.error
        error_body = json.dumps(
            {"error": "invalid_grant",
             "error_description": "Bad Request"}).encode("utf-8")
        http_error = urllib.error.HTTPError(
            "https://oauth2.googleapis.com/token", 400,
            "Bad Request", {}, io.BytesIO(error_body))
        with mock.patch("urllib.request.urlopen",
                        side_effect=http_error):
            with self.assertRaises(BloggerApiError) as ctx:
                exchange_refresh_token("cid", "csecret", "refresh")
        self.assertIn("invalid_grant", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 400)

    def test_insert_post_string_error_body_does_not_crash(self):
        # Same string-error shape through the insert path: it must
        # surface as a BloggerApiError, never an AttributeError.
        import urllib.error
        error_body = json.dumps({"error": "something"}).encode("utf-8")
        http_error = urllib.error.HTTPError(
            "https://x", 400, "Bad Request", {}, io.BytesIO(error_body))
        with mock.patch("urllib.request.urlopen",
                        side_effect=http_error):
            with self.assertRaises(BloggerApiError) as ctx:
                insert_post("1", "ya29.test", "T", "<p>B</p>")
        self.assertIn("something", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 400)


class TestFinderStamping(unittest.TestCase):
    def test_to_store_product_stamps_created_at_sales_commission(self):
        candidate = {
            "aliexpress_item_id": "999", "title": "Stamped Widget",
            "image": None, "price_usd": 4.0, "old_price_usd": 8.0,
            "discount": 0.5, "rating": 4.8, "sales": 1234,
            "commission_rate": 0.07, "category": "Gadgets",
            "shop_id": "1",
        }
        product = to_store_product(candidate, "https://s.click.aliexpress.com/e/_x", set())
        self.assertEqual(product["created_at"][:10], TODAY)
        self.assertEqual(product["sales"], 1234)
        self.assertEqual(product["commission_rate"], 0.07)


if __name__ == "__main__":
    unittest.main(verbosity=2)
