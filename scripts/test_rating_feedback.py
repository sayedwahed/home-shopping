#!/usr/bin/env python3
"""Tests for the rating/feedback split, the duplicate guard and the
NEW-badge window (fix 2026-12-01).

  * AliExpress evaluate_rate is either a 0-5 star value or a
    positive-feedback percentage. The two must never be mixed: a
    percentage is stored in `feedback_rate` and shown as
    "% positive feedback", never as stars ("98.7/5").
  * The finder drops a candidate whose normalised product name is
    already in the store (same product, different seller/item id).
  * The NEW badge shows only for products added in the last 7 days,
    using the durable `created_at` from data/products.json — a fresh
    seed (e.g. on Vercel) must not re-stamp the whole catalog.

Pure helpers are tested in-process. Rendered pages run in a worker
subprocess with a fresh temp SQLite DB seeded from the real
products.json (same pattern as test_homepage_rows.py).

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
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, SCRIPTS_DIR)

import find_products  # noqa: E402
import refresh_prices  # noqa: E402
import seo as seo_mod  # noqa: E402

THIS_FILE = os.path.abspath(__file__)
VERCEL = "https://home-shopping-opal.vercel.app"


def _candidate(**overrides):
    cand = {"title": "Test Widget", "price_usd": 5.0,
            "old_price_usd": 10.0, "discount": 0.5, "rating": 4.9,
            "feedback_rate": None, "sales": 5000,
            "commission_rate": 0.07, "category": "General",
            "aliexpress_item_id": "123",
            "image": "https://example.com/i.jpg"}
    cand.update(overrides)
    return cand


class TestSplitEvaluateRate(unittest.TestCase):
    def test_star_value_kept(self):
        self.assertEqual(find_products.split_evaluate_rate("4.9"),
                         (4.9, None))
        self.assertEqual(find_products.split_evaluate_rate(4.5),
                         (4.5, None))

    def test_percentage_kept_as_percentage(self):
        self.assertEqual(find_products.split_evaluate_rate("97%"),
                         (None, 97.0))
        self.assertEqual(find_products.split_evaluate_rate(98.7),
                         (None, 98.7))

    def test_unreadable_is_nothing(self):
        self.assertEqual(find_products.split_evaluate_rate(None),
                         (None, None))
        self.assertEqual(find_products.split_evaluate_rate(""), (None, None))
        self.assertEqual(find_products.split_evaluate_rate("0"), (None, None))

    def test_quality_value_never_invents_stars(self):
        self.assertEqual(find_products.quality_value(4.9, None), 4.9)
        self.assertEqual(find_products.quality_value(None, 90.0), 4.5)
        self.assertEqual(find_products.quality_value(None, None), 0)


class TestQualifiesAndScore(unittest.TestCase):
    def test_star_rating_passes(self):
        self.assertTrue(find_products.qualifies(_candidate()))

    def test_feedback_percentage_passes_at_equivalent_bar(self):
        # 90% feedback == 4.5 stars, the configured minimum.
        self.assertTrue(find_products.qualifies(
            _candidate(rating=None, feedback_rate=90.0)))
        self.assertTrue(find_products.qualifies(
            _candidate(rating=None, feedback_rate=98.7)))

    def test_low_feedback_fails(self):
        self.assertFalse(find_products.qualifies(
            _candidate(rating=None, feedback_rate=85.0)))

    def test_low_star_rating_fails(self):
        self.assertFalse(find_products.qualifies(
            _candidate(rating=4.0, feedback_rate=None)))

    def test_no_quality_signal_fails(self):
        self.assertFalse(find_products.qualifies(
            _candidate(rating=None, feedback_rate=None)))

    def test_score_uses_feedback_for_ranking(self):
        star = find_products.score(_candidate(rating=4.5,
                                              feedback_rate=None))
        feedback = find_products.score(_candidate(rating=None,
                                                  feedback_rate=90.0))
        self.assertAlmostEqual(star, feedback)


class TestNormaliseCandidate(unittest.TestCase):
    def _raw(self, evaluate_rate):
        return {"product_id": "123", "product_title": "Test Widget",
                "target_sale_price": "5.00",
                "target_original_price": "10.00", "discount": "50%",
                "evaluate_rate": evaluate_rate, "lastest_volume": "5000",
                "commission_rate": "7%",
                "first_level_category_name": "Electronics",
                "product_main_image_url": "https://example.com/i.jpg"}

    def test_percentage_becomes_feedback_rate(self):
        cand = find_products.normalise_candidate(self._raw("97%"))
        self.assertIsNone(cand["rating"])
        self.assertEqual(cand["feedback_rate"], 97.0)

    def test_star_value_becomes_rating(self):
        cand = find_products.normalise_candidate(self._raw("4.9"))
        self.assertEqual(cand["rating"], 4.9)
        self.assertIsNone(cand["feedback_rate"])


class TestToStoreProduct(unittest.TestCase):
    def test_feedback_rate_written_no_star_invented(self):
        cand = _candidate(rating=None, feedback_rate=98.7)
        entry = find_products.to_store_product(
            cand, "https://s.click.aliexpress.com/e/_x", set())
        self.assertIsNone(entry["rating"])
        self.assertEqual(entry["feedback_rate"], 98.7)
        self.assertEqual(
            entry["affiliate_link"],
            "https://s.click.aliexpress.com/e/_x")


class TestDedupeByName(unittest.TestCase):
    def test_same_title_different_item_id_dropped(self):
        existing = {find_products._norm_name(
            "Silicone Suction Phone Holder Mat")}
        kept = find_products.dedupe_by_name(
            [{"aliexpress_item_id": "111", "title": "Silicone Suction Phone Holder Mat"},
             {"aliexpress_item_id": "222", "title": "A Brand New Gadget"}],
            existing)
        self.assertEqual([c["aliexpress_item_id"] for c in kept], ["222"])

    def test_same_run_duplicate_dropped(self):
        kept = find_products.dedupe_by_name(
            [{"aliexpress_item_id": "111", "title": "Same Title"},
             {"aliexpress_item_id": "222", "title": "Same Title!"}],
            set())
        self.assertEqual([c["aliexpress_item_id"] for c in kept], ["111"])

    def test_punctuation_and_case_ignored(self):
        self.assertEqual(
            find_products._norm_name("Silicone  Suction-Phone Holder!"),
            find_products._norm_name("silicone suction phone holder"))


class TestRefreshComputeUpdates(unittest.TestCase):
    def _current(self, **overrides):
        current = {"price_usd": 3.01, "old_price_usd": 11.09,
                   "image_url": "https://example.com/i.jpg",
                   "video_url": None, "rating": 4.9,
                   "feedback_rate": None, "discount_percent": 73}
        current.update(overrides)
        return current

    def test_percentage_updates_feedback_not_rating(self):
        updates = refresh_prices.compute_updates(
            self._current(rating=98.7, feedback_rate=None),
            {"evaluate_rate": "97%"})
        self.assertEqual(updates.get("feedback_rate"), 97.0)
        self.assertIsNone(updates.get("rating"))

    def test_star_value_updates_rating_and_clears_feedback(self):
        updates = refresh_prices.compute_updates(
            self._current(rating=None, feedback_rate=97.0),
            {"evaluate_rate": "4.7"})
        self.assertEqual(updates.get("rating"), 4.7)
        self.assertIsNone(updates.get("feedback_rate"))

    def test_unchanged_values_produce_no_update(self):
        updates = refresh_prices.compute_updates(
            self._current(rating=None, feedback_rate=97.0),
            {"evaluate_rate": "97%"})
        self.assertNotIn("rating", updates)
        self.assertNotIn("feedback_rate", updates)


class TestSeoDescription(unittest.TestCase):
    def test_star_rating_rendered(self):
        desc = seo_mod.product_meta_description(
            {"title": "Test Widget", "price_usd": 1.88,
             "discount_percent": 58, "rating": 4.9})
        self.assertIn("rated 4.9/5", desc)

    def test_feedback_rendered_as_percentage(self):
        desc = seo_mod.product_meta_description(
            {"title": "Test Widget", "price_usd": 1.88,
             "discount_percent": 58, "rating": None,
             "feedback_rate": 98.7})
        self.assertIn("98.7% positive feedback", desc)
        self.assertNotIn("/5", desc)

    def test_legacy_percentage_never_rendered_as_stars(self):
        desc = seo_mod.product_meta_description(
            {"title": "Test Widget", "price_usd": 1.88,
             "discount_percent": 58, "rating": 98.7})
        self.assertIn("98.7% positive feedback", desc)
        self.assertNotIn("98.7/5", desc)


class TestCatalogData(unittest.TestCase):
    """Invariants of the migrated data/products.json."""

    def _products(self):
        with open(os.path.join(BASE_DIR, "data", "products.json"),
                  encoding="utf-8") as f:
            return json.load(f)["products"]

    def test_no_rating_above_five(self):
        for p in self._products():
            rating = p.get("rating")
            self.assertTrue(rating is None or rating <= 5,
                            "%s has rating %r" % (p["id"], rating))

    def test_no_duplicate_normalised_names(self):
        names = [find_products._norm_name(p.get("name_en") or p.get("name"))
                 for p in self._products()]
        self.assertEqual(len(names), len(set(names)),
                         "duplicate names: %s" % (
                             {n for n in names if names.count(n) > 1},))

    def test_suction_holder_appears_once(self):
        name = ("silicone suction phone holder mat multifunctional "
                "suction cup wall stand square anti slip single sided "
                "case mount back sticker")
        hits = [p for p in self._products()
                if find_products._norm_name(
                    p.get("name_en") or p.get("name")) == name]
        self.assertEqual(len(hits), 1, hits)

    def test_every_product_has_created_at(self):
        for p in self._products():
            self.assertTrue((p.get("created_at") or "").startswith("20"),
                            "%s has no created_at" % p["id"])

    def test_affiliate_links_untouched(self):
        for p in self._products():
            self.assertTrue(
                (p.get("affiliate_link") or "").startswith(
                    "https://s.click.aliexpress.com/"),
                "%s lost its affiliate link" % p["id"])


class TestSeedPrune(unittest.TestCase):
    """seed_from_json prunes products the owner removed from the JSON,
    but an empty file never wipes the catalog."""

    def _entry(self, product_id):
        return {"id": product_id, "name_en": "Product %s" % product_id,
                "name": "Product %s" % product_id,
                "description_en": "x", "description": "x",
                "category_en": "General", "category": "general",
                "price_usd": 1.0, "old_price_usd": 2.0,
                "image": "https://example.com/i.jpg",
                "affiliate_link": "https://s.click.aliexpress.com/e/_x",
                "aliexpress_item_id": product_id, "rating": 4.9,
                "sales_note_en": None, "sales_note": None,
                "discount_percent": 50}

    def _write_json(self, tmp, products):
        path = os.path.join(tmp, "products.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"products": products}, f)
        return path

    def _ids(self, db_path):
        import db as store_db
        conn = store_db.connect(db_path)
        ids = {r["id"] for r in conn.execute("SELECT id FROM products")}
        conn.close()
        return ids

    def test_removed_product_is_pruned(self):
        import db as store_db
        tmp = tempfile.mkdtemp(prefix="hs-prune-test-")
        db_path = os.path.join(tmp, "store.db")
        seed_path = self._write_json(
            tmp, [self._entry("a"), self._entry("b")])
        store_db.seed_from_json(seed_path, db_path)
        self.assertEqual(self._ids(db_path), {"a", "b"})
        seed_path = self._write_json(tmp, [self._entry("a")])
        store_db.seed_from_json(seed_path, db_path)
        self.assertEqual(self._ids(db_path), {"a"})

    def test_empty_seed_never_wipes_catalog(self):
        import db as store_db
        tmp = tempfile.mkdtemp(prefix="hs-prune-test-")
        db_path = os.path.join(tmp, "store.db")
        seed_path = self._write_json(tmp, [self._entry("a")])
        store_db.seed_from_json(seed_path, db_path)
        empty_path = self._write_json(tmp, [])
        store_db.seed_from_json(empty_path, db_path)
        self.assertEqual(self._ids(db_path), {"a"})


# ---------------------------------------------------------------------------
# Worker: rendered pages in a subprocess with a fresh temp DB seeded from
# the real products.json.
# ---------------------------------------------------------------------------

def _run_worker(scenario):
    tmp = tempfile.mkdtemp(prefix="hs-rating-test-")
    env = dict(os.environ)
    env["HS_RATING_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    return subprocess.run([sys.executable, THIS_FILE], env=env,
                          capture_output=True, text=True, timeout=180)


class TestRenderedPages(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_render_feedback_and_stars(self):
        self._assert_worker("render")

    def test_new_badge_window(self):
        self._assert_worker("new_badge")

    def test_rating_filter(self):
        self._assert_worker("rating_filter")


def _client():
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, SCRIPTS_DIR)
    from app import app as flask_app
    import db as store_db
    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so workers can read the catalog first.
    store_db.seed_from_json(skip_if_unchanged=True)
    return flask_app.test_client()


def _h1(html):
    match = re.search(r"<h1>(.*?)</h1>", html, re.S)
    assert match, "no <h1> on page"
    return match.group(1)


def _worker_render():
    client = _client()
    import db as store_db
    conn = store_db.connect()
    feedback_row = conn.execute(
        "SELECT id, feedback_rate FROM products"
        " WHERE feedback_rate IS NOT NULL LIMIT 1").fetchone()
    star_row = conn.execute(
        "SELECT id, rating FROM products"
        " WHERE rating IS NOT NULL LIMIT 1").fetchone()
    conn.close()
    assert feedback_row is not None, "no feedback product in seeded DB"
    assert star_row is not None, "no star-rated product in seeded DB"

    # Feedback product: percentage shown, never as stars, no
    # aggregateRating JSON-LD (there is no star rating to aggregate).
    resp = client.get("/product/%s" % feedback_row["id"], base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert ("%g%% positive feedback" % feedback_row["feedback_rate"]) in html, html
    assert ("%g/5" % feedback_row["feedback_rate"]) not in html, html
    assert "aggregateRating" not in html, html
    assert re.search(r"(9\d|100)(\.\d)?/5", html) is None, html

    # Star-rated product: stars + "X out of 5" shown on the page.
    # (No aggregateRating JSON-LD: Google requires a reviewCount
    # and no review-count data exists anywhere.)
    resp = client.get("/product/%s" % star_row["id"], base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert ("%g out of 5" % star_row["rating"]) in html, html
    assert "aggregateRating" not in html, html

    # Homepage cards: feedback text present, no bogus "/5" anywhere.
    resp = client.get("/", base_url=VERCEL)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert "positive feedback" in html, html
    assert re.search(r"(9\d|100)(\.\d)?/5", html) is None, html


def _worker_new_badge():
    client = _client()
    import db as store_db
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id FROM products LIMIT 1").fetchone()
    product_id = row["id"]
    now = datetime.now(timezone.utc)

    # 10 days old: outside the 7-day window, no NEW badge on its h1.
    old = (now - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("UPDATE products SET created_at = ? WHERE id = ?",
                 (old, product_id))
    conn.commit()
    html = client.get("/product/%s" % product_id,
                      base_url=VERCEL).get_data(as_text=True)
    assert "badge-new" not in _h1(html), _h1(html)

    # 2 days old: inside the window, the badge is there.
    recent = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("UPDATE products SET created_at = ? WHERE id = ?",
                 (recent, product_id))
    conn.commit()
    html = client.get("/product/%s" % product_id,
                      base_url=VERCEL).get_data(as_text=True)
    assert "badge-new" in _h1(html), _h1(html)
    conn.close()

    # A fresh seed keeps the real dates: re-seeding the same DB must
    # not re-stamp every product with today.
    store_db.seed_from_json()
    conn = store_db.connect()
    kept = conn.execute(
        "SELECT created_at FROM products WHERE id = ?",
        (product_id,)).fetchone()[0]
    conn.close()
    assert kept == recent, kept


def _worker_rating_filter():
    client = _client()
    import db as store_db
    conn = store_db.connect()
    good = conn.execute(
        "SELECT id, title FROM products"
        " WHERE feedback_rate >= 90 LIMIT 1").fetchone()
    bad = conn.execute(
        "SELECT id, title FROM products"
        " WHERE feedback_rate < 90 AND (rating IS NULL OR rating < 4.5)"
        " LIMIT 1").fetchone()
    conn.close()
    assert good is not None and bad is not None, "need a good and a bad row"
    good, bad = dict(good), dict(bad)

    # Page through the whole filtered list: the good product must be
    # there, the sub-90 feedback product must not. Titles are compared
    # by display title — that is what the page renders.
    import seo as seo_mod
    seen_good = False
    page = 1
    while page <= 20:
        resp = client.get("/?rating=4.5&page=%d" % page, base_url=VERCEL)
        assert resp.status_code == 200, resp.status_code
        html = resp.get_data(as_text=True)
        assert seo_mod.display_title(bad) not in html, (
            "sub-90 product %s leaked into rating filter page %d"
            % (bad["id"], page))
        if seo_mod.display_title(good) in html:
            seen_good = True
        if 'page=%d' % (page + 1) not in html:
            break
        page += 1
    assert seen_good, "good product %s missing from rating filter" % good["id"]


_WORKERS = {
    "render": _worker_render,
    "new_badge": _worker_new_badge,
    "rating_filter": _worker_rating_filter,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_RATING_WORKER"):
    _worker_main(os.environ["HS_RATING_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
