#!/usr/bin/env python3
"""Tests for the 6 small SEO items (hreflang, sitemap lastmod/images,
short product titles + real meta descriptions, BreadcrumbList,
WebSite SearchAction).

  1. hreflang: 5 <link rel="alternate"> tags (en/fr/es/ar + x-default)
     on every page, absolute URLs on the canonical base, ?lang= kept.
  2. sitemap <lastmod>: real per-product date from DB created_at only;
     homepage lastmod = latest product date; about/privacy have none.
  3. product <title> shortened to ~60 chars (word boundary) and the
     meta description a real sentence from real data (short name +
     price + discount % + rating); the full title stays visible on
     the page itself.
  4. BreadcrumbList JSON-LD on product pages (Home > Category > Product).
  5. WebSite JSON-LD with SearchAction on the homepage (?q= search).
  6. image sitemap: <image:image><image:loc> per product with a real
     image_url; XML stays valid.

Pure helpers (seo.py) are tested in-process. Rendered pages run in a
worker subprocess with a fresh temp SQLite DB seeded from the real
products.json — importing app/db binds db.DB_PATH at import time, so
Flask checks must not run in this process (see test_homepage_rows.py).

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets, no live hosts.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

import seo as seo_mod  # noqa: E402  (pure stdlib module)

VERCEL = "https://home-shopping-opal.vercel.app"

SCENARIOS = ("render_home", "render_product", "sitemap")


class TestShortTitle(unittest.TestCase):
    def test_short_unchanged(self):
        self.assertEqual(seo_mod.short_title("Gold Watch"), "Gold Watch")
        self.assertEqual(seo_mod.short_title(""), "")
        self.assertEqual(seo_mod.short_title(None), "")

    def test_long_truncates_at_word_boundary(self):
        title = ("1-10pcs Fountain Pen Filler Ink Pen Syringe Absorbor "
                 "Device Tool Suction Pipette Ink Cartridge Supplies")
        short = seo_mod.short_title(title)
        self.assertTrue(len(short) <= 45, short)
        self.assertTrue(short.endswith("..."), short)
        # Word boundary: the char after the cut is a space or end.
        self.assertNotIn("  ", short)
        self.assertFalse(short[:-3].endswith(" "))

    def test_long_no_spaces(self):
        title = "A" * 100
        self.assertEqual(seo_mod.short_title(title), "A" * 42 + "...")

    def test_exact_limit_unchanged(self):
        self.assertEqual(seo_mod.short_title("X" * 45), "X" * 45)


class TestMetaDescription(unittest.TestCase):
    def test_full_data(self):
        desc = seo_mod.product_meta_description({
            "title": "Fountain Pen Filler Ink Pen Syringe Absorbor Device",
            "price_usd": 1.88, "discount_percent": 58, "rating": 4.9})
        self.assertIn("$1.88", desc)
        self.assertIn("(58% off)", desc)
        self.assertIn("rated 4.9/5", desc)
        self.assertIn("Top deal from Home Shopping.", desc)
        self.assertNotIn("Absorbor Device Tool", desc)  # short name only

    def test_no_discount_no_rating(self):
        desc = seo_mod.product_meta_description({
            "title": "TTP223 Touch Sensor", "price_usd": 3.01,
            "discount_percent": 0, "rating": None})
        self.assertIn("$3.01", desc)
        self.assertNotIn("% off", desc)
        self.assertNotIn("rated", desc)

    def test_no_price(self):
        desc = seo_mod.product_meta_description({"title": "Widget"})
        self.assertEqual(desc, "Widget. Top deal from Home Shopping.")

    def test_uses_only_input_data(self):
        # Nothing invented: the numbers in the output are the inputs'.
        desc = seo_mod.product_meta_description({
            "title": "Thing", "price_usd": 2.5,
            "discount_percent": 77, "rating": 4.7})
        self.assertIn("$2.50", desc)
        self.assertIn("(77% off)", desc)
        self.assertIn("rated 4.7/5", desc)


class TestSitemapDate(unittest.TestCase):
    def test_iso_timestamps(self):
        self.assertEqual(
            seo_mod.sitemap_date("2026-11-29T07:27:48.671367+00:00"),
            "2026-11-29")
        self.assertEqual(
            seo_mod.sitemap_date("2026-11-28T00:00:00Z"), "2026-11-28")

    def test_plain_date(self):
        self.assertEqual(seo_mod.sitemap_date("2026-11-29"), "2026-11-29")

    def test_invalid(self):
        for bad in (None, "", "garbage", "2026/11/29", "29-11-2026",
                    "2026-13-40"):
            self.assertIsNone(seo_mod.sitemap_date(bad), bad)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-seo-test-")
    env = dict(os.environ)
    env["HS_SEO_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestSeoRendering(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_render_home(self):
        self._assert_worker("render_home")

    def test_render_product(self):
        self._assert_worker("render_product")

    def test_sitemap(self):
        self._assert_worker("sitemap")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_SEO_WORKER=<scenario>).
# ---------------------------------------------------------------------------

_HREFLANG_RE = re.compile(
    r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">')
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_META_DESC_RE = re.compile(
    r'<meta name="description" content="([^"]*)">')
_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
       "image": "http://www.google.com/schemas/sitemap-image/1.1"}


def _json_ld_blocks(html):
    blocks = []
    for m in re.finditer(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        blocks.append(json.loads(m.group(1)))
    return blocks


def _client():
    from app import app as flask_app
    return flask_app.test_client()


def _worker_render_home():
    client = _client()
    resp = client.get("/", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)

    # 1. hreflang: 4 languages + x-default, absolute canonical URLs.
    tags = dict(_HREFLANG_RE.findall(html))
    assert set(tags) == {"en", "fr", "es", "ar", "x-default"}, tags.keys()
    for code, href in tags.items():
        assert href.startswith(VERCEL + "/"), href
        if code == "x-default":
            assert "lang=en" in href, href
        else:
            assert ("lang=" + code) in href, href

    # 5. WebSite JSON-LD with SearchAction.
    sites = [b for b in _json_ld_blocks(html) if b.get("@type") == "WebSite"]
    assert len(sites) == 1, "WebSite blocks: %d" % len(sites)
    action = sites[0]["potentialAction"]
    assert action["@type"] == "SearchAction", action
    assert action["target"]["urlTemplate"] == (
        VERCEL + "/?q={search_term_string}"), action["target"]
    assert action["query-input"] == "required name=search_term_string"


def _worker_render_product():
    # Import the app first: it seeds the temp DB from products.json.
    client = _client()
    import db as store_db
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id, title, price_usd, discount_percent, rating,"
        " feedback_rate, category"
        " FROM products WHERE discount_percent > 0"
        " ORDER BY LENGTH(title) DESC LIMIT 1").fetchone()
    assert row is not None, "no discounted product in seeded DB"
    product = dict(row)
    conn.close()

    resp = client.get("/product/%s" % product["id"], base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)

    # 1. hreflang on the product page too (same page, ?lang= variants).
    tags = dict(_HREFLANG_RE.findall(html))
    assert set(tags) == {"en", "fr", "es", "ar", "x-default"}, tags.keys()
    for href in tags.values():
        assert href.startswith(
            VERCEL + "/product/" + product["id"]), href

    # 3. Short <title> (<=70 incl. suffix) + real meta description.
    title = _TITLE_RE.search(html).group(1)
    assert title.endswith(" | Home Shopping"), title
    assert len(title) <= 70, "title %d chars: %r" % (len(title), title)
    assert len(title) < len(product["title"]) + len(" | Home Shopping"), \
        "long raw title was not shortened: %r" % title
    desc = _META_DESC_RE.search(html).group(1)
    assert desc != product["title"], "meta description is the raw title"
    assert ("$%.2f" % product["price_usd"]) in desc, desc
    assert ("(%d%% off)" % product["discount_percent"]) in desc, desc
    # Rating in the description is honest: stars only for a real 0-5
    # rating, otherwise the positive-feedback percentage.
    if product["rating"]:
        assert ("rated %g/5" % product["rating"]) in desc, desc
        assert "/5" in desc, desc
    elif product["feedback_rate"]:
        assert ("%g%% positive feedback"
                % product["feedback_rate"]) in desc, desc
        assert "rated " not in desc, desc
    # The full title stays visible on the page itself (breadcrumb / data).
    assert product["title"] in html, "full title not visible on page"

    # 4. BreadcrumbList JSON-LD: Home > Category > Product.
    crumbs = [b for b in _json_ld_blocks(html)
              if b.get("@type") == "BreadcrumbList"]
    assert len(crumbs) == 1, "BreadcrumbList blocks: %d" % len(crumbs)
    items = crumbs[0]["itemListElement"]
    assert [i["position"] for i in items] == [1, 2, 3], items
    assert items[0]["name"] == "Home", items[0]
    assert items[0]["item"] == VERCEL + "/", items[0]
    # url_for percent-encodes the space in "Pet Supplies" as %20.
    import urllib.parse
    assert items[1]["item"] == (
        VERCEL + "/category/" + urllib.parse.quote(
            product["category"], safe="")), items[1]
    assert items[2]["name"] == product["title"], items[2]
    assert items[2]["item"] == (
        VERCEL + "/product/" + product["id"]), items[2]

    # Product JSON-LD is still intact.
    products = [b for b in _json_ld_blocks(html)
                if b.get("@type") == "Product"]
    assert len(products) == 1, "Product blocks: %d" % len(products)
    assert products[0]["offers"]["price"] == (
        "%.2f" % product["price_usd"])


def _worker_sitemap():
    # Import the app first: it seeds the temp DB from products.json.
    client = _client()
    import db as store_db
    conn = store_db.connect()
    rows = conn.execute(
        "SELECT id, image_url, created_at FROM products").fetchall()
    products = {r["id"]: dict(r) for r in rows}
    cats = conn.execute(
        "SELECT DISTINCT category FROM products").fetchall()
    conn.close()
    assert products, "no products in seeded DB"

    resp = client.get("/sitemap.xml", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    assert "application/xml" in resp.content_type, resp.content_type
    root = ET.fromstring(resp.get_data(as_text=True))
    assert root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"

    urls = root.findall("sm:url", _NS)
    # home + about + privacy + terms + faq + one per category + one per product
    assert len(urls) == 5 + len(cats) + len(products), (
        "sitemap urls %d, categories %d, products %d"
        % (len(urls), len(cats), len(products)))

    by_loc = {}
    for u in urls:
        loc = u.find("sm:loc", _NS).text
        by_loc[loc] = u

    # 2. Homepage lastmod = latest product date; about/privacy/terms have none.
    home = by_loc[VERCEL + "/"]
    home_lastmod = home.find("sm:lastmod", _NS)
    latest = max(seo_mod.sitemap_date(p["created_at"]) or ""
                 for p in products.values())
    assert home_lastmod is not None, "homepage has no lastmod"
    assert home_lastmod.text == latest, (
        home_lastmod.text, latest)
    for path in ("/about", "/privacy", "/terms"):
        assert by_loc[VERCEL + path].find("sm:lastmod", _NS) is None, path

    # 2 + 6. Every product: lastmod from its real created_at date and
    # one image:image with its real image_url (where one exists).
    for pid, p in products.items():
        entry = by_loc.get(VERCEL + "/product/" + pid)
        assert entry is not None, "missing sitemap url for %s" % pid
        want_date = seo_mod.sitemap_date(p["created_at"])
        lastmod = entry.find("sm:lastmod", _NS)
        if want_date:
            assert lastmod is not None, "no lastmod for %s" % pid
            assert lastmod.text == want_date, (pid, lastmod.text, want_date)
            assert re.match(r"^\d{4}-\d{2}-\d{2}$", lastmod.text)
        else:
            assert lastmod is None, "fake lastmod for %s" % pid
        images = entry.findall("image:image", _NS)
        if p.get("image_url"):
            assert len(images) == 1, "images for %s: %d" % (pid, len(images))
            loc = images[0].find("image:loc", _NS).text
            assert loc == p["image_url"], (pid, loc, p["image_url"])
        else:
            assert not images, "image for imageless %s" % pid


_WORKERS = {
    "render_home": _worker_render_home,
    "render_product": _worker_render_product,
    "sitemap": _worker_sitemap,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_SEO_WORKER"):
    _worker_main(os.environ["HS_SEO_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
