#!/usr/bin/env python3
"""Tests for the 2026-12-02 benchmark fixes (formats borrowed from the
world's strongest deals stores — Slickdeals, Brad's Deals, Amazon
Today's Deals, Krazy Coupon Lady; formats only, never content).

  1. "How we pick every deal" trust block on the homepage — the four
     checks ARE the finder's BALANCED filter, stated plainly.
  2. Freshness proof — real "N new deals this week" (+ "N added
     today" when > 0) and "Prices checked daily" on the homepage.
  3. "Most popular" sort — real /go click counts (products.clicks),
     never invented.
  4. /deals landing page — every product at 50% off or more, biggest
     discount first, with ItemList JSON-LD and a sitemap entry.
  5. "How to get this deal" 3-step box on product pages.
  6. Category ItemList no longer claims a 15-day merchant return
     policy (same honesty rule the Dec-2 professionalisation round
     applied to product pages — the store is not the seller).

Same subprocess pattern as test_homepage_rows.py: importing app/db
binds db.DB_PATH at import time, so every check that touches the
Flask app runs in a worker subprocess with a fresh temp SQLite DB
(seeded from the real products.json — never live data, never the
real store.db).

Run:  python -m pytest scripts/test_benchmark_fixes.py -q
Standard library only. No network, no secrets, no live hosts.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)

SCENARIOS = ("i18n", "popular_sort", "render_home", "render_deals",
             "render_product_howto", "category_no_return_policy")

NEW_KEYS = (
    "sort_popular",
    "fresh_week", "fresh_today", "prices_checked_daily",
    "deals_title", "deals_sub", "deals_empty",
    "how_pick_title", "how_pick_sub", "how_pick_rating",
    "how_pick_orders", "how_pick_discount", "how_pick_fresh",
    "how_pick_more",
    "howto_title", "howto_1", "howto_2", "howto_3",
)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-bench-test-")
    env = dict(os.environ)
    env["HS_BENCH_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestBenchmarkFixes(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_i18n_keys_complete(self):
        self._assert_worker("i18n")

    def test_popular_sort_orders_by_clicks(self):
        self._assert_worker("popular_sort")

    def test_homepage_freshness_and_how_pick(self):
        self._assert_worker("render_home")

    def test_deals_page(self):
        self._assert_worker("render_deals")

    def test_product_howto_box(self):
        self._assert_worker("render_product_howto")

    def test_category_no_return_policy(self):
        self._assert_worker("category_no_return_policy")


# ---------------------------------------------------------------------------
# Workers: run in the subprocess (HS_BENCH_WORKER=<scenario>). Workers
# that read the catalog seed the temp DB explicitly (the import no
# longer seeds it).
# ---------------------------------------------------------------------------

def _worker_i18n():
    import i18n as i18n_mod

    for key in NEW_KEYS:
        assert key in i18n_mod.STRINGS, "missing STRINGS key %s" % key
        for lang in ("en", "fr", "es", "ar"):
            text = i18n_mod.STRINGS[key].get(lang)
            assert isinstance(text, str) and text.strip(), \
                "%s missing %s" % (key, lang)
            assert i18n_mod.t(lang, key) == text


def _worker_popular_sort():
    # The import no longer seeds the DB; seed explicitly.
    import db as store_db

    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    rows = conn.execute(
        "SELECT id FROM products ORDER BY id LIMIT 3").fetchall()
    ids = [r["id"] for r in rows]
    # Real click counts: most-clicked first, ties fall back to id order.
    for pid, n in ((ids[0], 5), (ids[1], 3), (ids[2], 1)):
        conn.execute("UPDATE products SET clicks = ? WHERE id = ?",
                     (n, pid))
    conn.commit()
    got = [p["id"] for p in store_db.get_all_products(conn, sort="popular")]
    assert got[:3] == ids, got[:3]
    # Reversed counts reverse the order.
    for pid, n in ((ids[0], 1), (ids[1], 3), (ids[2], 5)):
        conn.execute("UPDATE products SET clicks = ? WHERE id = ?",
                     (n, pid))
    conn.commit()
    got = [p["id"] for p in store_db.get_all_products(conn, sort="popular")]
    assert got[:3] == [ids[2], ids[1], ids[0]], got[:3]
    # Unknown sort still falls back to the default (newest) order.
    assert store_db.get_all_products(conn, sort="bogus") == \
        store_db.get_all_products(conn, sort="featured")
    conn.close()


def _worker_render_home():
    from app import app as flask_app

    client = flask_app.test_client()
    resp = client.get("/?lang=en")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # Freshness proof: a real count + "new deals this week", never a
    # made-up number (the count comes from real created_at dates).
    m = re.search(r"(\d+) new deals this week", html)
    assert m, "freshness line missing"
    assert int(m.group(1)) >= 0
    # "Added today" is a COUNT, never a raw set/dict repr: the route
    # must pass len(new_today), not the set itself.
    if "added today" in html:
        assert re.search(r"(\d+) added today", html), \
            "today count is not a number"
        assert "{'" not in html.split("added today")[0][-200:], \
            "set repr leaked into freshness line"
    assert "Prices checked daily" in html
    # "How we pick" block: title + all four real checks + About link.
    assert "How we pick every deal" in html
    assert "4.5 or higher" in html
    assert "1,000+ orders" in html
    assert "20%+ real discount" in html
    assert "Prices re-checked every day" in html
    assert "/about" in html
    # "Most popular" is a real toolbar option.
    assert 'value="popular"' in html
    assert "Most popular" in html
    # The sort actually works end to end (all clicks are 0 here, so
    # the page just has to render, not a specific order).
    assert client.get("/?lang=en&sort=popular").status_code == 200
    # Arabic renders.
    html_ar = client.get("/?lang=ar").get_data(as_text=True)
    assert "كيف نختار كل عرض" in html_ar
    assert "عروض جديدة هذا الأسبوع" in html_ar


def _worker_render_deals():
    # The first request seeds the temp DB (lazy seed).
    from app import app as flask_app

    client = flask_app.test_client()
    resp = client.get("/deals?lang=en")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # (The apostrophe renders escaped as &#39; — assert the stable part.)
    assert "Biggest Discounts" in html
    assert "Today" in html and "Discounts" in html
    # Every card on the page really is 50% off or more, biggest first —
    # read the discount the visitor actually sees on each card
    # (badge-off), not the raw stored value: the route recomputes the
    # discount from price/old price, so the page is the truth here.
    cards = html.split('<article class="card')[1:]
    shown = []
    for card in cards:
        m_id = re.search(r'href="/product/([^"]+)"', card)
        m_disc = re.search(r'badge-off">-(\d+)%', card)
        assert m_id and m_disc, "card without id/discount badge"
        shown.append((m_id.group(1), int(m_disc.group(1))))
    assert shown, "no products on /deals"
    assert len({pid for pid, _ in shown}) == len(shown), \
        "duplicate products on /deals"
    assert all(d >= 50 for _, d in shown), shown
    discs = [d for _, d in shown]
    assert discs == sorted(discs, reverse=True), discs[:10]
    # Subtitle carries the real count.
    assert ("%d deals at 50%% off or more" % len(shown)) in html
    # ItemList JSON-LD present, no invented return policy.
    assert '"@type": "ItemList"' in html
    assert "hasMerchantReturnPolicy" not in html
    # Linked from the mega menu + listed in the sitemap.
    home = client.get("/?lang=en").get_data(as_text=True)
    assert 'href="/deals"' in home
    sitemap = client.get("/sitemap.xml").get_data(as_text=True)
    assert "<loc>http" in sitemap and "/deals</loc>" in sitemap
    # Arabic renders.
    html_ar = client.get("/deals?lang=ar").get_data(as_text=True)
    assert "أكبر خصومات اليوم" in html_ar


def _worker_render_product_howto():
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id FROM products ORDER BY id LIMIT 1").fetchone()
    pid = row["id"]
    conn.close()

    client = flask_app.test_client()
    resp = client.get("/product/%s?lang=en" % pid)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert "How to get this deal" in html
    assert "Tap “Buy Now” above." in html
    assert "continue to AliExpress" in html
    assert "same price, same seller" in html
    assert "Prices checked daily" in html
    # Arabic renders.
    html_ar = client.get("/product/%s?lang=ar" % pid).get_data(as_text=True)
    assert "كيف تحصل على هذا العرض" in html_ar


def _worker_category_no_return_policy():
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    row = conn.execute(
        "SELECT category FROM products ORDER BY category LIMIT 1"
    ).fetchone()
    cat = row["category"]
    conn.close()

    client = flask_app.test_client()
    resp = client.get("/category/%s?lang=en" % cat)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # The 15-day return-policy claim is gone from the category
    # ItemList (same honesty rule as product pages).
    assert "hasMerchantReturnPolicy" not in html
    assert "MerchantReturnFiniteReturnWindow" not in html
    assert '"@type": "ItemList"' in html


_WORKERS = {
    "i18n": _worker_i18n,
    "popular_sort": _worker_popular_sort,
    "render_home": _worker_render_home,
    "render_deals": _worker_render_deals,
    "render_product_howto": _worker_render_product_howto,
    "category_no_return_policy": _worker_category_no_return_policy,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_BENCH_WORKER"):
    _worker_main(os.environ["HS_BENCH_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
