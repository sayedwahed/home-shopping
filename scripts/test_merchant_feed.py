#!/usr/bin/env python3
"""Tests for the Google Merchant Center product feed.

  * pure builder (merchant_feed.py): sale-price logic, 150-char title
    cap, cleaned display titles (same rules as the store), category
    fields from real data, products without title/price/image are
    skipped, and — the point of the whole exercise — NO brand, gtin,
    mpn or shipping elements ever appear (no data exists for them
    and values must never be invented). google_product_category IS
    included, from a static mapping verified against Google's own
    taxonomy file — never guessed per product.
  * rendered feed (worker subprocess, temp DB seeded from the real
    products.json): /merchant-feed.xml returns valid RSS with one
    <item> per catalog product, all required fields present, prices
    in USD, links on the canonical Vercel base.

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets, no live hosts.
"""

import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

import merchant_feed as feed_mod  # noqa: E402  (pure stdlib module)

VERCEL = "https://home-shopping-opal.vercel.app"
_GNS = "http://base.google.com/ns/1.0"
_G = {"g": _GNS}

FULL = {
    "id": "ttp223-touch-sensor",
    "aliexpress_item_id": "2261799821639032",
    "title": "TTP223 Touch Sensor Modules for Electronics Projects",
    "description": "Capacitive touch sensor for Arduino projects.",
    "price_usd": 3.01,
    "old_price_usd": 11.09,
    "image_url": "https://ae-pic-a1.aliexpress-media.com/kf/x.jpg",
}
NO_SALE = dict(FULL, id="plain-item",
               aliexpress_item_id="1000000000000001",
               title="Plain Item",
               price_usd=5.0, old_price_usd=None)
NO_IMAGE = dict(FULL, id="no-image", image_url=None)
LONG_TITLE = dict(FULL, id="long-title",
                  title=("Word " * 60).strip())
LONG_SLUG = dict(
    FULL,
    id=("1-4-pcs-soft-thick-sanrio-kuromi-hand-towel-super-absorbent"),
    aliexpress_item_id="1000000000000002")
NO_ITEM_ID = dict(FULL, id=("1-4-pcs-soft-thick-sanrio-kuromi-hand-towel-"
                            "super-absorbent"),
                  aliexpress_item_id=None)


class TestBuildFeedXml(unittest.TestCase):
    def test_sale_price_split(self):
        xml, count, skipped = feed_mod.build_feed_xml([FULL], VERCEL)
        self.assertEqual((count, skipped), (1, 0))
        self.assertIn("<g:price>11.09 USD</g:price>", xml)
        self.assertIn("<g:sale_price>3.01 USD</g:sale_price>", xml)

    def test_no_sale_when_no_old_price(self):
        xml, count, skipped = feed_mod.build_feed_xml([NO_SALE], VERCEL)
        self.assertEqual((count, skipped), (1, 0))
        self.assertIn("<g:price>5.00 USD</g:price>", xml)
        self.assertNotIn("sale_price", xml)

    def test_missing_image_skipped(self):
        xml, count, skipped = feed_mod.build_feed_xml(
            [FULL, NO_IMAGE], VERCEL)
        self.assertEqual((count, skipped), (1, 1))
        self.assertNotIn("no-image", xml)

    def test_long_title_capped_at_150(self):
        xml, count, skipped = feed_mod.build_feed_xml(
            [LONG_TITLE], VERCEL)
        root = ET.fromstring(xml)
        title = root.find("./channel/item/title").text
        self.assertTrue(len(title) <= 150, len(title))

    def test_id_is_item_id_not_long_slug(self):
        # Google caps <g:id> at 50 chars; 110 of our slugs are longer.
        # The AliExpress item id (16 digits) is the id instead.
        xml, count, skipped = feed_mod.build_feed_xml(
            [LONG_SLUG], VERCEL)
        root = ET.fromstring(xml)
        gid = root.find("./channel/item/g:id", {"g": _GNS}).text
        self.assertEqual(gid, "1000000000000002")
        self.assertTrue(len(gid) <= 50, len(gid))

    def test_id_falls_back_to_truncated_slug(self):
        xml, count, skipped = feed_mod.build_feed_xml(
            [NO_ITEM_ID], VERCEL)
        root = ET.fromstring(xml)
        gid = root.find("./channel/item/g:id", {"g": _GNS}).text
        self.assertTrue(len(gid) <= 50, len(gid))
        self.assertTrue(NO_ITEM_ID["id"].startswith(gid))

    def test_no_invented_fields_anywhere(self):
        xml, _c, _s = feed_mod.build_feed_xml(
            [FULL, NO_SALE, LONG_TITLE], VERCEL)
        lowered = xml.lower()
        for forbidden in ("<g:brand", "<g:gtin", "<g:mpn",
                          "<g:shipping"):
            self.assertNotIn(forbidden, lowered, forbidden)
        self.assertIn("<g:availability>in_stock</g:availability>", xml)
        self.assertIn("<g:condition>new</g:condition>", xml)

    def test_title_is_cleaned_like_the_store(self):
        # The feed used to ship raw AliExpress titles; it now uses
        # the same cleaned display titles as the storefront.
        stuffed = dict(
            FULL, id="1-pc-vintage-artistic-metal-bookmark-hollow-"
                    "painting-design",
            title=("1 Pc Vintage Artistic Metal Bookmark Hollow "
                   "Painting Design"),
            description=("1 Pc Vintage Artistic Metal Bookmark Hollow "
                         "Painting Design"))
        xml, count, skipped = feed_mod.build_feed_xml([stuffed], VERCEL)
        self.assertEqual((count, skipped), (1, 0))
        root = ET.fromstring(xml)
        item = root.find("./channel/item")
        self.assertEqual(item.find("title").text,
                         "Vintage Artistic Metal Bookmark")
        self.assertEqual(item.find("description").text,
                         "Vintage Artistic Metal Bookmark")

    def test_category_fields_from_real_category(self):
        product = dict(FULL, category="Phone Accessories")
        xml, _c, _s = feed_mod.build_feed_xml([product], VERCEL)
        self.assertIn(
            "<g:product_type>Phone Accessories</g:product_type>", xml)
        self.assertIn(
            "<g:google_product_category>Electronics"
            "</g:google_product_category>", xml)

    def test_unknown_category_omits_google_category(self):
        # A category with no verified taxonomy mapping omits the
        # field rather than guessing one.
        product = dict(FULL, category="Mystery Category")
        xml, _c, _s = feed_mod.build_feed_xml([product], VERCEL)
        self.assertIn(
            "<g:product_type>Mystery Category</g:product_type>", xml)
        self.assertNotIn("google_product_category", xml)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-feed-test-")
    env = dict(os.environ)
    env["HS_FEED_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestRenderedFeed(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_rendered_feed(self):
        self._assert_worker("feed")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_FEED_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _worker_feed():
    # Seed the temp DB from products.json (the import no longer does).
    from app import app as flask_app
    import db as store_db
    store_db.seed_from_json(skip_if_unchanged=True)
    client = flask_app.test_client()
    conn = store_db.connect()
    expected = conn.execute(
        "SELECT COUNT(*) FROM products").fetchone()[0]
    conn.close()
    assert expected > 0, "seeded DB is empty"

    resp = client.get("/merchant-feed.xml", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    assert "application/xml" in resp.headers.get("Content-Type", "")
    root = ET.fromstring(resp.get_data(as_text=True))
    items = root.findall("./channel/item")
    assert len(items) == expected, (len(items), expected)
    for item in items:
        title = item.find("title").text
        assert title and len(title) <= 150, title
        assert item.find("description").text
        link = item.find("link").text
        assert link.startswith(VERCEL + "/product/"), link
        assert item.find("g:image_link", _G).text.startswith("https://")
        price = item.find("g:price", _G).text
        assert price.endswith(" USD"), price
        assert item.find("g:availability", _G).text == "in_stock"
        assert item.find("g:condition", _G).text == "new"
        # Nothing invented: no brand/gtin/mpn/shipping elements.
        assert item.find("g:brand", _G) is None
        assert item.find("g:gtin", _G) is None
        assert item.find("g:mpn", _G) is None
        assert item.find("g:shipping", _G) is None
        # Google caps <g:id> at 50 chars (first submission failed 110
        # products on this); the id must be the short item id.
        gid = item.find("g:id", _G).text
        assert gid and len(gid) <= 50, gid


_WORKERS = {"feed": _worker_feed}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_FEED_WORKER"):
    _worker_main(os.environ["HS_FEED_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
