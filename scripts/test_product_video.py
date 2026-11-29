#!/usr/bin/env python3
"""Tests for product videos on the storefront.

Covers:
  * finder: product_video_url validation (only real .mp4 accepted;
    poster images / http / empty rejected), gallery extraction
    (main image first, small images deduped, capped), the candidate
    mapping, and to_store_product only writing video_url/images when
    the API actually returned them.
  * db: auto-migration adds video_url/images to a legacy products
    table; seed stores + re-seeds them idempotently.
  * refresh_prices: refresh_one picks up a seller video + gallery
    from productdetail (API call mocked — no network).
  * storefront (Flask test client, temp SQLite DB): a product with a
    seller video renders a <video> player (+ image fallback); a
    product without one renders the Ken Burns showcase over its own
    images; the homepage shows neither; / , /health and /go still
    work; the CSP header allows the AliExpress video CDNs.

Run:  python scripts/test_product_video.py
Standard library only. No network, no secrets, no live hosts.
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, SCRIPTS_DIR)

# The Flask test below must use a temp SQLite DB: point the DB path
# there and make sure no Postgres URL leaks in from the environment
# BEFORE importing db/app (both read the env at import time).
TMP = tempfile.mkdtemp(prefix="hs-video-test-")
TEST_DB = os.path.join(TMP, "store.db")
os.environ["STORE_DB_PATH"] = TEST_DB
os.environ.pop("DATABASE_URL", None)

from find_products import (  # noqa: E402
    gallery_images,
    normalise_candidate,
    to_store_product,
    valid_video_url,
)
import db as store_db  # noqa: E402
import refresh_prices  # noqa: E402

MP4 = ("https://video.aliexpress-media.com/play/u/ae_sg_item/"
       "2215998649727/p/1/e/6/t/10301/5000232324880.mp4")
MP4_AUTH = ("https://gv-vod-cdn.aliexpress-media.com/ae_sg_gmc/video_target/"
            "gv94-6417a375-a1d168e5-94637dec-436d/trans/abc-h265-hd.mp4"
            "?auth_key=1787752005-0-0-4b21673918de75ca78530a044882cfe4")
JPG = ("https://ae01.alicdn.com/kf/HTB1tyl7bELrK1Rjy0Fjq6zYXFXaC/"
       "dress-1.jpg")


def _raw(**overrides):
    """Minimal fake API product row, as extract_products returns it."""
    raw = {
        "product_id": "1005000000000001",
        "product_title": "Test Widget Pro",
        "product_main_image_url": "https://ae-pic-a1.aliexpress-media.com/kf/abc.jpg",
        "target_sale_price": "4.38",
        "target_original_price": "9.99",
        "discount": "0.56",
        "evaluate_rate": "4.9",
        "lastest_volume": "12000",
        "commission_rate": "0.07",
        "shop_id": "123",
        "first_level_category_name": "Home & Garden",
    }
    raw.update(overrides)
    return raw


class TestVideoUrlValidation(unittest.TestCase):
    def test_mp4_accepted(self):
        self.assertEqual(valid_video_url(MP4), MP4)

    def test_mp4_with_auth_key_accepted(self):
        # Real AliExpress video URLs carry a temporary auth_key query.
        self.assertEqual(valid_video_url(MP4_AUTH), MP4_AUTH)

    def test_poster_image_in_video_field_rejected(self):
        # The API sometimes puts a .jpg poster in product_video_url.
        self.assertIsNone(valid_video_url(JPG))

    def test_empty_and_http_rejected(self):
        self.assertIsNone(valid_video_url(None))
        self.assertIsNone(valid_video_url(""))
        self.assertIsNone(valid_video_url("   "))
        self.assertIsNone(valid_video_url(
            "http://video.aliexpress-media.com/x.mp4"))

    def test_non_mp4_rejected(self):
        self.assertIsNone(valid_video_url(
            "https://video.aliexpress-media.com/x.webm"))
        self.assertIsNone(valid_video_url(
            "https://video.aliexpress-media.com/x"))


class TestGallery(unittest.TestCase):
    def test_main_first_then_smalls_deduped(self):
        main = "https://ae-pic-a1.aliexpress-media.com/kf/main.jpg"
        smalls = [
            "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg",
            "https://ae-pic-a1.aliexpress-media.com/kf/main.jpg",
            "https://ae-pic-a1.aliexpress-media.com/kf/b.jpg",
            "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg",
        ]
        self.assertEqual(
            gallery_images(main, smalls),
            [main,
             "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg",
             "https://ae-pic-a1.aliexpress-media.com/kf/b.jpg"])

    def test_capped_and_junk_dropped(self):
        main = "https://ae-pic-a1.aliexpress-media.com/kf/main.jpg"
        smalls = (["http://example.com/x.jpg", "", None, 42]
                  + ["https://ae-pic-a1.aliexpress-media.com/kf/%d.jpg" % i
                     for i in range(10)])
        got = gallery_images(main, smalls)
        self.assertEqual(len(got), 6)
        self.assertEqual(got[0], main)
        self.assertTrue(all(u.startswith("https://") for u in got))

    def test_no_images(self):
        self.assertEqual(gallery_images(None, None), [])
        self.assertEqual(gallery_images("", []), [])


class TestCandidateMapping(unittest.TestCase):
    def test_video_and_gallery_captured(self):
        cand = normalise_candidate(_raw(
            product_video_url=MP4_AUTH,
            product_small_image_urls=[
                "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg",
                "https://ae-pic-a1.aliexpress-media.com/kf/b.jpg",
            ]))
        self.assertEqual(cand["video_url"], MP4_AUTH)
        self.assertEqual(len(cand["images"]), 3)
        self.assertTrue(cand["images"][0].endswith("abc.jpg"))

    def test_poster_image_video_becomes_none(self):
        cand = normalise_candidate(_raw(product_video_url=JPG))
        self.assertIsNone(cand["video_url"])
        # Gallery still has the main image.
        self.assertEqual(len(cand["images"]), 1)

    def test_no_video_fields(self):
        cand = normalise_candidate(_raw())
        self.assertIsNone(cand["video_url"])
        self.assertEqual(len(cand["images"]), 1)

    def test_to_store_product_writes_media_only_when_present(self):
        cand = normalise_candidate(_raw(product_video_url=MP4))
        entry = to_store_product(cand, "https://s.click.aliexpress.com/e/x",
                                 set())
        self.assertEqual(entry["video_url"], MP4)
        self.assertNotIn("images", entry)  # single image: no gallery key
        cand2 = normalise_candidate(_raw(
            product_video_url=MP4,
            product_small_image_urls=[
                "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg"]))
        entry2 = to_store_product(cand2, "https://s.click.aliexpress.com/e/x",
                                  {"test-widget-pro-1005000000000001"})
        self.assertEqual(entry2["video_url"], MP4)
        self.assertEqual(len(entry2["images"]), 2)


class TestDbMigrationAndSeed(unittest.TestCase):
    def test_legacy_table_gets_media_columns(self):
        path = os.path.join(TMP, "legacy.db")
        # Old schema: exactly the pre-video CREATE TABLE.
        legacy = store_db._schema_sql(False).replace(
            "    video_url           TEXT,\n    images              TEXT,\n",
            "")
        self.assertNotIn("video_url", legacy)
        conn = sqlite3.connect(path)
        conn.executescript(legacy)
        conn.commit()
        conn.close()
        store_db.init_db(path)
        conn = sqlite3.connect(path)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(products)")}
        conn.close()
        self.assertIn("video_url", cols)
        self.assertIn("images", cols)

    def test_seed_stores_video_and_gallery_idempotently(self):
        with open(os.path.join(BASE_DIR, "data",
                               "products.json"), encoding="utf-8") as f:
            products = json.load(f)
        products["products"] = products["products"][:2]
        products["products"][0]["video_url"] = MP4
        products["products"][0]["images"] = [
            products["products"][0]["image"],
            "https://ae-pic-a1.aliexpress-media.com/kf/extra.jpg",
        ]
        tmp_json = os.path.join(TMP, "products.json")
        with open(tmp_json, "w", encoding="utf-8") as f:
            json.dump(products, f)
        path = os.path.join(TMP, "seed.db")
        ins1, upd1 = store_db.seed_from_json(tmp_json, path)
        self.assertEqual((ins1, upd1), (2, 0))
        ins2, upd2 = store_db.seed_from_json(tmp_json, path)
        self.assertEqual((ins2, upd2), (0, 2))
        conn = store_db.connect(path)
        try:
            row = conn.execute(
                "SELECT video_url, images FROM products WHERE id = ?",
                (products["products"][0]["id"],)).fetchone()
            self.assertEqual(row["video_url"], MP4)
            self.assertEqual(json.loads(row["images"]), [
                products["products"][0]["image"],
                "https://ae-pic-a1.aliexpress-media.com/kf/extra.jpg",
            ])
            row2 = conn.execute(
                "SELECT video_url, images FROM products WHERE id = ?",
                (products["products"][1]["id"],)).fetchone()
            self.assertIsNone(row2["video_url"])
            self.assertIsNone(row2["images"])
        finally:
            conn.close()


class TestRefreshPicksUpVideo(unittest.TestCase):
    def test_refresh_one_updates_video_and_gallery(self):
        path = os.path.join(TMP, "refresh.db")
        store_db.init_db(path)
        conn = store_db.connect(path)
        try:
            conn.execute(
                "INSERT INTO products (id, title, category, price_usd,"
                " currency, image_url, affiliate_url, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("p1", "Widget", "Home", 4.38, "USD",
                 "https://ae-pic-a1.aliexpress-media.com/kf/main.jpg",
                 "https://s.click.aliexpress.com/e/x",
                 "2026-11-29T00:00:00Z", "2026-11-29T00:00:00Z"))
            conn.commit()
            payload = {"aliexpress_affiliate_productdetail_get_response": {
                "resp_result": {"result": {"products": {"product": [{
                    "product_id": "1005000000000001",
                    "target_sale_price": "4.38",
                    "target_original_price": "9.99",
                    "product_main_image_url":
                        "https://ae-pic-a1.aliexpress-media.com/kf/main.jpg",
                    "product_video_url": MP4,
                    "product_small_image_urls": [
                        "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg"],
                    "evaluate_rate": "4.9",
                }]}}}}}
            with mock.patch.object(refresh_prices, "api_call",
                                  return_value=payload):
                product = conn.execute(
                    "SELECT * FROM products WHERE id = 'p1'").fetchone()
                changed = refresh_prices.refresh_one(
                    conn, product, "key", "secret", "track",
                    "2026-11-29T01:00:00Z")
            self.assertTrue(changed)
            row = conn.execute(
                "SELECT video_url, images FROM products WHERE id = 'p1'"
                ).fetchone()
            self.assertEqual(row["video_url"], MP4)
            self.assertEqual(len(json.loads(row["images"])), 2)
        finally:
            conn.close()


class TestStorefront(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Importing app seeds the TEMP db from the real products.json.
        from app import app as flask_app
        cls.client = flask_app.test_client()
        # Give two real products media: one a seller video + gallery,
        # one a plain product (showcase from its single image).
        with open(os.path.join(BASE_DIR, "data",
                               "products.json"), encoding="utf-8") as f:
            products = json.load(f)
        video_id = products["products"][0]["id"]
        plain_id = products["products"][1]["id"]
        products["products"][0]["video_url"] = MP4
        products["products"][0]["images"] = [
            products["products"][0]["image"],
            "https://ae-pic-a1.aliexpress-media.com/kf/extra1.jpg",
            "https://ae-pic-a1.aliexpress-media.com/kf/extra2.jpg",
        ]
        tmp_json = os.path.join(TMP, "products-media.json")
        with open(tmp_json, "w", encoding="utf-8") as f:
            json.dump(products, f)
        store_db.seed_from_json(tmp_json, TEST_DB)
        cls.video_id = video_id
        cls.plain_id = plain_id

    def test_video_product_page(self):
        # ?lang=en: the test client keeps cookies, and the Arabic test
        # runs first alphabetically (hs_lang=ar would stick otherwise).
        resp = self.client.get("/product/%s?lang=en" % self.video_id)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("<video", html)
        self.assertIn(MP4, html)
        self.assertIn("Product video", html)
        self.assertIn("pvideo-fallback", html)
        self.assertNotIn("data-showcase", html)

    def test_video_label_arabic(self):
        resp = self.client.get("/product/%s?lang=ar" % self.video_id)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("فيديو المنتج", resp.get_data(as_text=True))

    def test_showcase_product_page(self):
        resp = self.client.get("/product/%s" % self.plain_id)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("<video", html)
        self.assertIn("data-showcase", html)
        self.assertIn("show-frame on", html)
        self.assertIn("show-chip", html)

    def test_homepage_has_no_video_or_showcase(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("<video", html)
        self.assertNotIn("data-showcase", html)

    def test_health_go_and_404(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(
            self.client.get("/go/%s" % self.plain_id).status_code, 200)
        self.assertEqual(
            self.client.get("/product/does-not-exist").status_code, 404)

    def test_csp_allows_video_cdns(self):
        resp = self.client.get("/product/%s" % self.video_id)
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertIn("media-src", csp)
        self.assertIn("video.aliexpress-media.com", csp)
        self.assertIn("gv-vod-cdn.aliexpress-media.com", csp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
