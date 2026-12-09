#!/usr/bin/env python3
"""Tests for Wave 3 homepage rows #12 and #16.

  #12 "Customers also viewed": server-side ranking by real /go click
      counts (clicks_per_product), cap 8, hidden when there is no click
      data, products no longer in the catalog excluded.
  #16 Occasion collections: "Gifts under $10" (price_usd <= 10),
      "Gaming setup" (category == "Gaming"), "Home office"
      (category == "Office"); a row is skipped when it has fewer
      than 3 products.

Why the subprocess? Importing app/db binds db.DB_PATH at import time,
and test_product_video.py (which runs after this file alphabetically)
relies on setting STORE_DB_PATH before its own import. So every check
that touches the Flask app runs in a worker subprocess with a fresh
temp SQLite DB (seeded from the real products.json, clicks inserted
by the test — never live data, never the real store.db). The test
cases in this process only spawn the worker and assert it passes.

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets, no live hosts.
"""

import os
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)

SCENARIOS = ("ranking", "collections", "i18n",
             "render_zero_clicks", "render_with_clicks")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-rows-test-")
    env = dict(os.environ)
    env["HS_ROWS_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestHomepageRows(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_ranking_order_and_cap(self):
        self._assert_worker("ranking")

    def test_collection_rules(self):
        self._assert_worker("collections")

    def test_i18n_keys_complete(self):
        self._assert_worker("i18n")

    def test_render_zero_clicks(self):
        self._assert_worker("render_zero_clicks")

    def test_render_with_clicks(self):
        self._assert_worker("render_with_clicks")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_ROWS_WORKER=<scenario>). The first
# request seeds the temp DB from data/products.json (lazy seed); clicks
# are then inserted by the scenario itself.
# ---------------------------------------------------------------------------

def _fake_products(n=12):
    """Catalog-like dicts: id p0..pN, mixed categories/prices."""
    cats = ["Gaming", "Office", "Home", "Electronics"]
    return [{"id": "p%d" % i,
             "title": "Product %d" % i,
             "category": cats[i % len(cats)],
             "price_usd": float(i + 1)} for i in range(n)]


def _worker_ranking():
    from app import collection_row, rank_by_clicks  # noqa: F401  (import check)
    from app import rank_by_clicks as rank

    products = _fake_products(12)
    # Click order must win over catalog order; cap 8.
    clicks = [("p%d" % i, 12 - i) for i in range(12)]
    got = rank(products, clicks)
    assert [p["id"] for p in got] == ["p%d" % i for i in range(8)], got
    # Reversed click counts reverse the row.
    clicks = [("p%d" % i, i + 1) for i in range(12)]
    got = rank(products, clicks)
    assert [p["id"] for p in got] == ["p%d" % i for i in range(11, 3, -1)], got
    # Zero clicks: hidden (empty row), even with products in catalog.
    assert rank(products, []) == []
    assert rank(products, [("p1", 0), ("p2", 0)]) == []
    # Products no longer in the catalog are excluded, order preserved.
    clicks = [("gone-1", 99), ("p3", 50), ("gone-2", 40), ("p1", 10)]
    got = rank(products, clicks)
    assert [p["id"] for p in got] == ["p3", "p1"], got
    # Fewer than the cap: no padding, no invented products.
    assert [p["id"] for p in rank(products, [("p5", 2)])] == ["p5"]
    assert collection_row is not None  # imported above; used in collections


def _worker_collections():
    from app import collection_row

    products = [
        {"id": "g1", "category": "Gaming", "price_usd": 5.00},
        {"id": "g2", "category": "Gaming", "price_usd": 9.99},
        {"id": "g3", "category": "Gaming", "price_usd": 10.00},
        {"id": "g4", "category": "Gaming", "price_usd": 10.01},
        {"id": "o1", "category": "Office", "price_usd": 25.00},
        {"id": "o2", "category": "Office", "price_usd": 30.00},
        {"id": "h1", "category": "Home", "price_usd": 2.00},
        {"id": "h2", "category": "Home", "price_usd": 8.50},
    ]
    under_10 = lambda p: (p.get("price_usd") is not None
                          and p["price_usd"] <= 10)
    # Gifts under $10: boundary is inclusive (10.00 in, 10.01 out).
    row = collection_row(products, under_10)
    assert [p["id"] for p in row] == ["g1", "g2", "g3", "h1", "h2"], row
    # Gaming: exact category match, all four qualify.
    row = collection_row(products, lambda p: p.get("category") == "Gaming")
    assert [p["id"] for p in row] == ["g1", "g2", "g3", "g4"], row
    # Office: only 2 products -> row skipped entirely.
    row = collection_row(products, lambda p: p.get("category") == "Office")
    assert row == [], row
    # Exactly 3 is enough; 2 is not.
    assert len(collection_row(products[:3],
                              lambda p: p.get("category") == "Gaming")) == 3
    assert collection_row(products[:2],
                          lambda p: p.get("category") == "Gaming") == []
    # Cap 8.
    many = [{"id": "x%d" % i, "category": "Home", "price_usd": 1.0}
            for i in range(12)]
    assert len(collection_row(many, lambda p: True)) == 8


def _worker_i18n():
    import i18n as i18n_mod

    keys = ("also_viewed", "also_viewed_sub",
            "gifts_under_10", "gifts_under_10_sub",
            "gaming_setup", "gaming_setup_sub",
            "home_office", "home_office_sub")
    for key in keys:
        assert key in i18n_mod.STRINGS, "missing STRINGS key %s" % key
        for lang in ("en", "fr", "es", "ar"):
            text = i18n_mod.STRINGS[key].get(lang)
            assert isinstance(text, str) and text.strip(), \
                "%s missing %s" % (key, lang)
            assert i18n_mod.t(lang, key) == text


def _seed_clicks(conn, plan):
    """plan: [(product_id, n_clicks)] — fake /go presses, ip_hash only."""
    for product_id, n in plan:
        for _ in range(n):
            conn.execute(
                "INSERT INTO clicks (product_id, ip_hash, country,"
                " created_at) VALUES (?, ?, ?, ?)",
                (product_id, "hash-test-only", "US",
                 "2026-11-29T00:00:00Z"))
    conn.commit()


def _rail_section(html, heading):
    """HTML slice for one homepage rail (heading .. next rail heading)."""
    start = html.find(heading)
    assert start != -1, "heading %r not rendered" % heading
    nxt = html.find('<h2 class="sec-title">', start + len(heading))
    return html[start:] if nxt == -1 else html[start:nxt]


def _worker_render_zero_clicks():
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = client.get("/?lang=en")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # No click data yet -> the row is hidden entirely.
    assert "Customers also viewed" not in html, "also_viewed shown w/o clicks"
    assert "also_viewed" not in html
    # Real collections render: gifts (88 products <= $10) + office (10).
    assert "Gifts under $10" in html
    assert "Home office" in html
    # Gaming has only 1 real product (< 3) -> row skipped.
    assert "Gaming setup" not in html
    # No click detail ever leaks into the page.
    assert "ip_hash" not in html
    # Filtered homepage: no rails at all.
    html_q = client.get("/?lang=en&q=sensor").get_data(as_text=True)
    assert "Gifts under $10" not in html_q
    assert "Home office" not in html_q
    # Arabic renders (RTL copy present).
    html_ar = client.get("/?lang=ar").get_data(as_text=True)
    assert "هدايا بأقل من 10$" in html_ar
    assert "مكتب منزلي" in html_ar
    conn = store_db.connect()
    assert store_db.total_clicks(conn) == 0
    conn.close()


def _worker_render_with_clicks():
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    rows = conn.execute(
        "SELECT id, title FROM products ORDER BY id LIMIT 3").fetchall()
    ids = [r["id"] for r in rows]
    titles = [r["title"] for r in rows]
    # Most clicks -> first in the row; one product with a single click.
    _seed_clicks(conn, [(ids[0], 5), (ids[1], 3), (ids[2], 1)])
    conn.close()

    client = flask_app.test_client()
    resp = client.get("/?lang=en")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert "Customers also viewed" in html
    assert "The most-clicked products in the store." in html
    section = _rail_section(html, "Customers also viewed")
    for product_id in ids:
        assert ("/product/%s" % product_id) in section, \
            "%r missing from also-viewed rail" % product_id
    # Ranking order inside the rail follows click counts, not catalog order.
    assert (section.index("/product/%s" % ids[0])
            < section.index("/product/%s" % ids[1])
            < section.index("/product/%s" % ids[2])), \
        "rail not in click order"
    # Filtered homepage still hides the rails.
    html_q = client.get("/?lang=en&q=sensor").get_data(as_text=True)
    assert "Customers also viewed" not in html_q
    # Arabic heading renders.
    html_ar = client.get("/?lang=ar").get_data(as_text=True)
    assert "شاهده عملاء آخرون أيضًا" in html_ar
    assert "أكثر المنتجات نقرًا في المتجر." in html_ar


_WORKERS = {
    "ranking": _worker_ranking,
    "collections": _worker_collections,
    "i18n": _worker_i18n,
    "render_zero_clicks": _worker_render_zero_clicks,
    "render_with_clicks": _worker_render_with_clicks,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_ROWS_WORKER"):
    _worker_main(os.environ["HS_ROWS_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
