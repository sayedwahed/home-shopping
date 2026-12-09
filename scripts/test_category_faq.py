#!/usr/bin/env python3
"""Tests for vault items 5 + 6: real category landing pages and the FAQ page.

  5. Category landing pages (/category/<slug>):
     - one page per real category in the catalog (the stored category
       name, exactly as ?cat= uses it), rendering that category's real
       products with the shared product card;
     - a unique description per category, computed from real data only
       (product count, biggest discount, price range — see seo.py);
     - SEO title + meta description, breadcrumb (Home > Category),
       canonical + hreflang inherited from base.html, ItemList and
       BreadcrumbList JSON-LD;
     - unknown slugs (and lowercase variants of a real category) 404;
     - every category URL in /sitemap.xml, with a <lastmod> equal to
       the latest created_at among that category's products.
  6. FAQ page (/faq):
     - renders the honest Q&As (affiliate store: buying, shipping and
       returns happen on AliExpress; prices USD; the store earns a
       commission at no extra cost to the buyer);
     - a FAQPage JSON-LD block with the same Q&As as the visible page;
     - a footer link to /faq on every page; /faq in the sitemap with
       no <lastmod> (no real date exists for it).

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
import urllib.parse
import xml.etree.ElementTree as ET

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

import seo as seo_mod  # noqa: E402  (pure stdlib module)

VERCEL = "https://home-shopping-opal.vercel.app"

SCENARIOS = ("render_category", "render_category_404",
             "render_faq", "sitemap")


class TestCategorySlug(unittest.TestCase):
    def test_plain_unchanged(self):
        self.assertEqual(seo_mod.category_slug("Electronics"),
                         "Electronics")

    def test_percent_encoded_space(self):
        # Vercel passes PATH_INFO still encoded: "Phone%20Accessories".
        self.assertEqual(seo_mod.category_slug("Phone%20Accessories"),
                         "Phone Accessories")

    def test_already_decoded(self):
        self.assertEqual(seo_mod.category_slug("Phone Accessories"),
                         "Phone Accessories")

    def test_plus_is_literal(self):
        # "+" in a path is a literal plus, not a space.
        self.assertEqual(seo_mod.category_slug("A+B"), "A+B")

    def test_empty(self):
        self.assertEqual(seo_mod.category_slug(""), "")
        self.assertEqual(seo_mod.category_slug(None), "")


class TestCategoryDescription(unittest.TestCase):
    def _products(self):
        return [
            {"price_usd": 3.01, "discount_percent": 73},
            {"price_usd": 21.16, "discount_percent": 64},
            {"price_usd": 7.08, "discount_percent": 0},
        ]

    def test_full_data(self):
        desc = seo_mod.category_description("Electronics", self._products())
        self.assertIn("Electronics deals", desc)
        self.assertIn("3 hand-picked products", desc)
        self.assertIn("discounts up to 73% off", desc)
        self.assertIn("priced from $3.01 to $21.16", desc)
        self.assertIn("All prices are in USD", desc)

    def test_single_product(self):
        desc = seo_mod.category_description(
            "Gaming", [{"price_usd": 5.5, "discount_percent": 10}])
        self.assertIn("1 hand-picked product", desc)
        self.assertNotIn("products", desc.split("hand-picked")[1][:12])

    def test_no_discount(self):
        desc = seo_mod.category_description(
            "Toys", [{"price_usd": 4.0, "discount_percent": 0}])
        self.assertNotIn("% off", desc)
        self.assertIn("$4.00", desc)

    def test_empty(self):
        self.assertEqual(seo_mod.category_description("Empty", []), "")
        self.assertEqual(seo_mod.category_description("Empty", None), "")

    def test_numbers_come_from_input_only(self):
        # Nothing invented: the numbers in the output are the inputs'.
        desc = seo_mod.category_description("Shoes", [
            {"price_usd": 9.99, "discount_percent": 42},
            {"price_usd": 12.50, "discount_percent": 11},
        ])
        self.assertIn("2 hand-picked products", desc)
        self.assertIn("up to 42% off", desc)
        self.assertIn("$9.99 to $12.50", desc)
        self.assertNotIn("73", desc)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-catfaq-test-")
    env = dict(os.environ)
    env["HS_CATFAQ_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestCategoryFaqRendering(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_render_category(self):
        self._assert_worker("render_category")

    def test_render_category_404(self):
        self._assert_worker("render_category_404")

    def test_render_faq(self):
        self._assert_worker("render_faq")

    def test_sitemap(self):
        self._assert_worker("sitemap")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_CATFAQ_WORKER=<scenario>).
# ---------------------------------------------------------------------------

_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_META_DESC_RE = re.compile(
    r'<meta name="description" content="([^"]*)">')
_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _json_ld_blocks(html):
    blocks = []
    for m in re.finditer(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        blocks.append(json.loads(m.group(1)))
    return blocks


def _client():
    from app import app as flask_app
    import db as store_db
    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so workers can read the catalog first.
    store_db.seed_from_json(skip_if_unchanged=True)
    return flask_app.test_client()


def _categories(conn):
    rows = conn.execute(
        "SELECT category, COUNT(*) AS n FROM products"
        " GROUP BY category ORDER BY category").fetchall()
    return {r["category"]: r["n"] for r in rows}


def _worker_render_category():
    client = _client()
    import db as store_db
    conn = store_db.connect()
    cats = _categories(conn)
    assert cats, "no categories in seeded DB"
    # The biggest category exercises the full grid; a one-product
    # category ("Gaming") exercises the singular description.
    slug = max(cats, key=lambda c: cats[c])
    rows = conn.execute(
        "SELECT id, title, price_usd, discount_percent, rating, category"
        " FROM products WHERE category = ? ORDER BY id", (slug,)).fetchall()
    products = [dict(r) for r in rows]
    conn.close()
    assert len(products) == cats[slug] > 1

    resp = client.get(
        "/category/" + urllib.parse.quote(slug, safe=""), base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)

    # SEO title + meta description from this category's real data.
    title = _TITLE_RE.search(html).group(1)
    assert title == "%s Deals | Home Shopping" % slug, title
    assert len(title) <= 60, title
    desc = _META_DESC_RE.search(html).group(1)
    assert desc == seo_mod.category_description(slug, products), desc
    assert str(cats[slug]) in desc, desc  # real product count

    # Every product of the category is rendered, with its cleaned
    # display title. Titles are HTML-escaped by Jinja ("&" -> "&amp;"),
    # so compare against the escaped form.
    from markupsafe import escape as jinja_escape
    for p in products:
        assert str(jinja_escape(seo_mod.display_title(p))) in html, (
            "missing product %s" % p["id"])
        assert ("/product/" + p["id"]) in html, p["id"]

    # BreadcrumbList: Home > Category, pointing at the category page.
    crumbs = [b for b in _json_ld_blocks(html)
              if b.get("@type") == "BreadcrumbList"]
    assert len(crumbs) == 1, "BreadcrumbList blocks: %d" % len(crumbs)
    items = crumbs[0]["itemListElement"]
    assert [i["position"] for i in items] == [1, 2], items
    assert items[0]["item"] == VERCEL + "/", items[0]
    assert items[1]["item"] == (
        VERCEL + "/category/" + urllib.parse.quote(slug, safe="")), items[1]
    assert items[1]["name"] == slug, items[1]

    # ItemList JSON-LD: one entry per product, real price + URL.
    lists = [b for b in _json_ld_blocks(html)
             if b.get("@type") == "ItemList"]
    assert len(lists) == 1, "ItemList blocks: %d" % len(lists)
    entries = lists[0]["itemListElement"]
    assert len(entries) == len(products), (
        len(entries), len(products))
    assert [e["position"] for e in entries] == list(
        range(1, len(products) + 1))
    by_id = {p["id"]: p for p in products}
    for e in entries:
        pid = e["offers"]["url"].rsplit("/product/", 1)[1]
        assert e["name"] == seo_mod.display_title(by_id[pid]), e
        assert e["offers"]["price"] == "%.2f" % by_id[pid]["price_usd"], e
        assert e["offers"]["priceCurrency"] == "USD", e

    # The Bing verification tag (commit f5bddb69) is untouched.
    assert "msvalidate.01" in html, "Bing verification tag missing"

    # A category with a space in its name renders under its encoded URL
    # (the live Vercel adapter passes PATH_INFO still percent-encoded,
    # so the route must unquote the slug before the DB lookup).
    spaced = [c for c in cats if " " in c]
    assert spaced, "no space category in seeded DB"
    resp = client.get(
        "/category/" + urllib.parse.quote(spaced[0], safe=""),
        base_url=VERCEL)
    assert resp.status_code == 200, (spaced[0], resp.status_code)
    assert spaced[0] in resp.get_data(as_text=True), spaced[0]


def _worker_render_category_404():
    client = _client()
    for bad in ("NoSuchCategory", "electronics", "Electronics%2",
                "phone-accessories"):
        resp = client.get("/category/" + bad, base_url=VERCEL)
        assert resp.status_code == 404, (bad, resp.status_code)


def _worker_render_faq():
    client = _client()
    resp = client.get("/faq", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)

    title = _TITLE_RE.search(html).group(1)
    assert title == "Frequently Asked Questions | Home Shopping", title
    desc = _META_DESC_RE.search(html).group(1)
    assert "Home Shopping" in desc and "USD" in desc, desc

    # FAQPage JSON-LD: one Question per visible Q&A, same text.
    pages = [b for b in _json_ld_blocks(html)
             if b.get("@type") == "FAQPage"]
    assert len(pages) == 1, "FAQPage blocks: %d" % len(pages)
    questions = pages[0]["mainEntity"]
    assert len(questions) >= 5, len(questions)
    for q in questions:
        assert q["@type"] == "Question", q
        assert q["name"] in html, "question not visible: %r" % q["name"]
        answer = q["acceptedAnswer"]
        assert answer["@type"] == "Answer", answer
        assert answer["text"] in html, "answer not visible: %r" % q["name"]

    # The honest facts are in the answers (and nowhere contradicted).
    joined = " ".join(q["acceptedAnswer"]["text"] for q in questions)
    assert "AliExpress" in joined
    assert "USD" in joined or "US dollars" in joined
    assert "commission" in joined
    assert "15-day" in joined
    assert "not on this store" in joined

    # The footer links to /faq.
    assert 'href="/faq"' in html, "no footer link to /faq"


def _worker_sitemap():
    client = _client()
    import db as store_db
    conn = store_db.connect()
    cats = _categories(conn)
    rows = conn.execute(
        "SELECT id, category, created_at FROM products").fetchall()
    products = [dict(r) for r in rows]
    conn.close()
    assert products and cats

    resp = client.get("/sitemap.xml", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    root = ET.fromstring(resp.get_data(as_text=True))
    assert root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"

    urls = root.findall("sm:url", _NS)
    # home + about + privacy + terms + faq + deals + one per category
    # + one per product
    assert len(urls) == 6 + len(cats) + len(products), (
        "sitemap urls %d, categories %d, products %d"
        % (len(urls), len(cats), len(products)))

    by_loc = {}
    for u in urls:
        by_loc[u.find("sm:loc", _NS).text] = u

    # /faq is present, with no lastmod (no real date exists for it).
    faq = by_loc.get(VERCEL + "/faq")
    assert faq is not None, "no /faq in sitemap"
    assert faq.find("sm:lastmod", _NS) is None, "fake lastmod on /faq"

    # Every category URL is present, lastmod = latest created_at among
    # its own products (a real date), never a fake one.
    for cat, n in cats.items():
        loc = VERCEL + "/category/" + urllib.parse.quote(cat, safe="")
        entry = by_loc.get(loc)
        assert entry is not None, "missing sitemap url for %s" % cat
        latest = max(
            (seo_mod.sitemap_date(p["created_at"]) or "")
            for p in products if p["category"] == cat)
        lastmod = entry.find("sm:lastmod", _NS)
        if latest:
            assert lastmod is not None, "no lastmod for %s" % cat
            assert lastmod.text == latest, (cat, lastmod.text, latest)
        else:
            assert lastmod is None, "fake lastmod for %s" % cat


_WORKERS = {
    "render_category": _worker_render_category,
    "render_category_404": _worker_render_category_404,
    "render_faq": _worker_render_faq,
    "sitemap": _worker_sitemap,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_CATFAQ_WORKER"):
    _worker_main(os.environ["HS_CATFAQ_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
