#!/usr/bin/env python3
"""Tests for the live "up to N% off" hero claim (store-skills-daily, Dec 3).

The bug: the announcement bar (base.html) and hero eyebrow (index.html)
hardcoded "up to 73% off" in all four locales, while the promo rail
("Top deals — up to N% off") already used the computed max_discount.
When the daily price refresh moved the real maximum (73% on Dec 2 ->
71% on Dec 3, AirPods case), the same homepage contradicted itself:
"up to 73% off" next to "Top deals — up to 71% off".

The fix: announce + hero_eyebrow take a %s placeholder filled with the
live maximum; db.max_discount_percent() (indexed MAX over the stored
discounts, same rounding as pricing.display_price) is injected into
every template context, so product/category pages show it too. When
the maximum is 0 (no DB / no discounted products) the templates fall
back to number-less strings instead of printing a stale claim.

Why the subprocess? Importing app/db binds db.DB_PATH at import time,
and test_product_video.py (which runs after this file alphabetically)
relies on setting STORE_DB_PATH before its own import. So every check
that touches the Flask app runs in a worker subprocess with a fresh
temp SQLite DB (seeded from the real products.json — never live data,
never the real store.db). The test cases in this process only spawn the
worker and assert it passes. i18n string checks are pure and run
in-process.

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
sys.path.insert(0, BASE_DIR)

import i18n as i18n_mod  # noqa: E402  (pure module, no DB binding)

SCENARIOS = ("helper", "render", "render_empty")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-maxdisc-test-")
    env = dict(os.environ)
    env["HS_MAXDISC_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestMaxDiscountStrings(unittest.TestCase):
    def test_announce_and_hero_take_live_placeholder(self):
        # Every locale must carry exactly one %s and no hardcoded number.
        for key in ("announce", "hero_eyebrow"):
            for lang in ("en", "fr", "es", "ar"):
                text = i18n_mod.STRINGS[key].get(lang)
                self.assertIsInstance(text, str, "%s missing %s" % (key, lang))
                self.assertIn("%s", text, "%s %s has no placeholder" % (key, lang))
                self.assertNotIn("73", text, "%s %s still hardcodes 73" % (key, lang))
                self.assertNotIn("71", text, "%s %s hardcodes 71" % (key, lang))

    def test_nonum_fallbacks_complete(self):
        for key in ("announce_nonum", "hero_eyebrow_nonum"):
            for lang in ("en", "fr", "es", "ar"):
                text = i18n_mod.STRINGS[key].get(lang)
                self.assertIsInstance(text, str, "%s missing %s" % (key, lang))
                self.assertTrue(text.strip(), "%s %s is empty" % (key, lang))
                self.assertNotIn("%s", text, "%s %s must need no number" % (key, lang))
                self.assertNotIn("73", text, "%s %s hardcodes 73" % (key, lang))

    def test_placeholder_formats_to_percent(self):
        # Same %-formatting the templates use (|format(max_discount)).
        self.assertEqual(
            i18n_mod.t("en", "announce") % 71,
            "Big discounts on selected products — up to 71% off | See the deals below")
        self.assertEqual(
            i18n_mod.t("en", "hero_eyebrow") % 71,
            "AliExpress deals · Up to 71% off")


class TestMaxDiscountRender(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_helper_matches_catalog_max(self):
        self._assert_worker("helper")

    def test_render_homepage_and_product_page(self):
        self._assert_worker("render")

    def test_render_empty_catalog_falls_back(self):
        self._assert_worker("render_empty")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_MAXDISC_WORKER=<scenario>). Workers
# seed the temp DB explicitly (the import no longer seeds it).
# ---------------------------------------------------------------------------

def _worker_helper():
    import db as store_db
    import json
    import os

    # This worker imports db only (not app), so seed the temp DB itself.
    store_db.init_db()
    store_db.seed_from_json()
    conn = store_db.connect()
    # Live max comes from the catalog, never a hardcoded number: the
    # daily price refresh moves it (73% Dec 2, 71% Dec 3, 66% Dec 4).
    with open(os.path.join(BASE_DIR, "data", "products.json")) as f:
        catalog = json.load(f)
    products = catalog if isinstance(catalog, list) else catalog.get("products", [])
    live = max((p.get("discount_percent") or 0) for p in products)
    assert store_db.max_discount_percent(conn) == live, \
        store_db.max_discount_percent(conn)
    # Empty catalog -> 0, never None (templates test `if max_discount`).
    conn.execute("DELETE FROM products")
    conn.commit()
    assert store_db.max_discount_percent(conn) == 0
    conn.close()


def _worker_render():
    import db as store_db
    import html as html_mod
    import i18n as i18n_mod
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id FROM products ORDER BY id LIMIT 1").fetchone()
    product_id = row["id"]
    live = store_db.max_discount_percent(conn)
    conn.close()

    client = flask_app.test_client()
    html = client.get("/?lang=en").get_data(as_text=True)
    # Announce bar + hero eyebrow + promo rail all agree on the live max.
    assert (i18n_mod.t("en", "announce") % live) in html, \
        "announce bar does not show the live max"
    assert (i18n_mod.t("en", "hero_eyebrow") % live) in html, \
        "hero eyebrow does not show the live max"
    assert ("Top deals — up to %d%% off" % live) in html, \
        "promo rail does not show the live max"
    # The Dec-2 stale claim (73%) must not appear — unless it IS the
    # live max again one day, in which case it is a true claim.
    if live != 73:
        assert "up to 73% off" not in html and "Up to 73% off" not in html, \
            "stale 73% claim on homepage"
    # Product pages get the number from the context processor, not the
    # homepage's explicit kwarg — this is the path every other page uses.
    html_p = client.get("/product/%s?lang=en" % product_id).get_data(as_text=True)
    assert (i18n_mod.t("en", "announce") % live) in html_p, \
        "announce bar lacks live max on product page"
    if live != 73:
        assert "up to 73% off" not in html_p
    # Locales render their own wording with the same live number.
    # (Jinja escapes the apostrophe in "jusqu'à", so unescape first.)
    html_fr = html_mod.unescape(client.get("/?lang=fr").get_data(as_text=True))
    assert ("jusqu'à -%d %%" % live) in html_fr
    html_ar = client.get("/?lang=ar").get_data(as_text=True)
    assert ("حتى %d%%" % live) in html_ar


def _worker_render_empty():
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the tables exist to be emptied.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    conn.execute("DELETE FROM products")
    conn.commit()
    assert store_db.max_discount_percent(conn) == 0
    conn.close()

    client = flask_app.test_client()
    resp = client.get("/?lang=en")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # Number-less fallbacks render; no half-formatted claim leaks out.
    assert "Big discounts on selected products | See the deals below" in html
    assert "up to % off" not in html
    assert "up to None% off" not in html
    assert "up to 0% off" not in html


_WORKERS = {
    "helper": _worker_helper,
    "render": _worker_render,
    "render_empty": _worker_render_empty,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_MAXDISC_WORKER"):
    _worker_main(os.environ["HS_MAXDISC_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
