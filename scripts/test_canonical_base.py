#!/usr/bin/env python3
"""Tests for cross-domain canonicals (consolidate SEO on Vercel).

  Rule (canonical.py): a request served from a pythonanywhere.com
  host emits Vercel URLs for the canonical link, og:url and JSON-LD
  "url" fields; every other host (Vercel itself, localhost/dev)
  self-canonicalizes.

  The pure rule is tested in-process (canonical.py imports nothing
  but stdlib). The rendered pages are tested in a worker subprocess
  with a fresh temp SQLite DB seeded from the real products.json —
  importing app/db binds db.DB_PATH at import time, so the Flask
  checks must not run in this process (see test_homepage_rows.py).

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

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

import canonical as canonical_mod  # noqa: E402  (pure stdlib module)

VERCEL = "https://home-shopping-opal.vercel.app"
PA = "https://sayedwahed.pythonanywhere.com"

SCENARIOS = ("render_vercel", "render_pa", "render_localhost",
             "render_product_pa", "render_product_vercel")


class TestCanonicalRule(unittest.TestCase):
    def test_vercel_host_self(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "home-shopping-opal.vercel.app", VERCEL), VERCEL)

    def test_pa_host_points_at_vercel(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "sayedwahed.pythonanywhere.com", PA), VERCEL)

    def test_pa_host_with_port(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "sayedwahed.pythonanywhere.com:443", PA), VERCEL)

    def test_pa_host_case_insensitive(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "SayedWahed.PythonAnywhere.com", PA), VERCEL)

    def test_any_pa_subdomain(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "other.pythonanywhere.com",
                "https://other.pythonanywhere.com"), VERCEL)

    def test_lookalike_domain_not_matched(self):
        # "evilpythonanywhere.com" is NOT a pythonanywhere.com host.
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "evilpythonanywhere.com",
                "https://evilpythonanywhere.com"),
            "https://evilpythonanywhere.com")

    def test_localhost_self(self):
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "localhost", "http://localhost:5000"),
            "http://localhost:5000")
        self.assertEqual(
            canonical_mod.canonical_base_for(
                "127.0.0.1:5000", "http://127.0.0.1:5000"),
            "http://127.0.0.1:5000")

    def test_empty_host_self(self):
        self.assertEqual(
            canonical_mod.canonical_base_for("", VERCEL), VERCEL)
        self.assertEqual(
            canonical_mod.canonical_base_for(None, VERCEL), VERCEL)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-canonical-test-")
    env = dict(os.environ)
    env["HS_CANONICAL_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestCanonicalRendering(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_render_vercel(self):
        self._assert_worker("render_vercel")

    def test_render_pa(self):
        self._assert_worker("render_pa")

    def test_render_localhost(self):
        self._assert_worker("render_localhost")

    def test_render_product_pa(self):
        self._assert_worker("render_product_pa")

    def test_render_product_vercel(self):
        self._assert_worker("render_product_vercel")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_CANONICAL_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _canonical_of(html):
    m = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    assert m, "no canonical link in page"
    return m.group(1)


def _og_url_of(html):
    m = re.search(r'<meta property="og:url" content="([^"]+)"', html)
    assert m, "no og:url in page"
    return m.group(1)


def _json_ld(html, want=None):
    # The homepage now carries a WebSite block (head) before the
    # ItemList block (body), so select by @type instead of assuming
    # the first JSON-LD block is the one wanted.
    for m in re.finditer(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        data = json.loads(m.group(1))
        if want is None or data.get("@type") == want:
            return data
    raise AssertionError(
        "no JSON-LD block%s in page"
        % (" of type %s" % want if want else ""))


def _worker_render_home(base_url, expect_base):
    from app import app as flask_app

    client = flask_app.test_client()
    resp = client.get("/?lang=en", base_url=base_url)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert _canonical_of(html) == expect_base + "/", \
        "canonical %r" % _canonical_of(html)
    assert _og_url_of(html) == expect_base + "/", \
        "og:url %r" % _og_url_of(html)
    data = _json_ld(html, "ItemList")
    assert data["@type"] == "ItemList", data.get("@type")
    assert data["url"] == expect_base + "/", "ItemList url %r" % data["url"]
    first = data["itemListElement"][0]
    assert first["offers"]["url"].startswith(expect_base + "/product/"), \
        "first offer url %r" % first["offers"]["url"]


def _worker_render_product(base_url, expect_base):
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    row = conn.execute("SELECT id FROM products LIMIT 1").fetchone()
    assert row is not None, "no products in seeded DB"
    product_id = row["id"]
    conn.close()

    client = flask_app.test_client()
    resp = client.get("/product/%s" % product_id, base_url=base_url)
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    want = expect_base + "/product/" + product_id
    assert _canonical_of(html) == want, "canonical %r" % _canonical_of(html)
    assert _og_url_of(html) == want, "og:url %r" % _og_url_of(html)
    data = _json_ld(html, "Product")
    assert data["@type"] == "Product", data.get("@type")
    assert data["offers"]["url"] == want, \
        "offers url %r" % data["offers"]["url"]


def _worker_render_vercel():
    _worker_render_home(VERCEL, VERCEL)


def _worker_render_pa():
    _worker_render_home(PA, VERCEL)


def _worker_render_localhost():
    _worker_render_home("http://localhost:5000", "http://localhost:5000")


def _worker_render_product_pa():
    _worker_render_product(PA, VERCEL)


def _worker_render_product_vercel():
    _worker_render_product(VERCEL, VERCEL)


_WORKERS = {
    "render_vercel": _worker_render_vercel,
    "render_pa": _worker_render_pa,
    "render_localhost": _worker_render_localhost,
    "render_product_pa": _worker_render_product_pa,
    "render_product_vercel": _worker_render_product_vercel,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_CANONICAL_WORKER"):
    _worker_main(os.environ["HS_CANONICAL_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
