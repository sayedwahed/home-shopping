#!/usr/bin/env python3
"""Tests for edge caching + no-cookie browsing (performance sprint, Dec 3).

Fixes pinned:
  * Edge caching (app._is_edge_cacheable): anonymous default-English
    GET 200s on product, category and info pages carry
    `Cache-Control: public, s-maxage=3600, stale-while-revalidate=86400`,
    so the Vercel edge serves repeat visits and crawlers without the
    slow serverless cold start (measured 1.7-2.1s TTFB warm, 20-37s
    spikes cold on Dec 3). Vercel consumes s-maxage / SWR from the
    header the browser sees (client gets plain `public`) — that is
    normal; the live proof is `X-Vercel-Cache: HIT` on a repeat
    request. And NO `Vary: Cookie` on the cached response: Vercel's
    CDN refuses to store any response that varies on Cookie
    (docs + 2026-09-30 changelog, reason vary_key_denied:cookie —
    measured live Dec 3: MISS on every hit while Vary was set).
  * No session cookie on plain browsing: the old per-session ip-api.com
    country lookup (up to +2s on first views) and the eager CSRF token
    in base.html forced a Set-Cookie on every first response, which
    blocks edge caching. Both are gone: the country is never looked up
    in the request path, and the token is created lazily, only when a
    template renders {{ csrf_token }}.
  * Forms still work: pages that render a form (homepage subscribe
    form, /go disclosure, /subscribe) still carry a real CSRF token —
    and are never edge-cached, so a cached page never carries a stale
    token.
  * Language choice bypasses the cache: ?lang= and the hs_lang cookie
    both skip the cached (English) variant, so a visitor never sees
    the wrong language.

Subprocess-worker pattern (same reason as test_max_discount_hero.py):
importing app binds db.DB_PATH at import time, so each scenario runs
in a fresh interpreter with a temp SQLite DB (auto-seeded from
data/products.json on app import).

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

SCENARIOS = ("cacheable", "forms", "lang_bypass", "no_cookie")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-edge-cache-test-")
    env = dict(os.environ)
    env["HS_EDGE_CACHE_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestEdgeCache(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\n%s\n%s" % (
                scenario, proc.stdout, proc.stderr))

    def test_public_pages_are_edge_cacheable(self):
        self._assert_worker("cacheable")

    def test_form_pages_never_cached_but_keep_token(self):
        self._assert_worker("forms")

    def test_language_choice_bypasses_cache(self):
        self._assert_worker("lang_bypass")

    def test_plain_browsing_sets_no_session_cookie(self):
        self._assert_worker("no_cookie")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_EDGE_CACHE_WORKER=<scenario>).
# _setup() seeds the temp DB from data/products.json.
# ---------------------------------------------------------------------------

def _setup():
    import db as store_db
    import seo as seo_mod
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the setup can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id, category FROM products ORDER BY id LIMIT 1").fetchone()
    product_id = row["id"]
    category_slug = seo_mod.category_slug(row["category"])
    conn.close()
    return flask_app, product_id, category_slug


def _assert_cacheable(resp):
    assert resp.status_code == 200, resp.status_code
    cc = resp.headers.get("Cache-Control", "")
    assert "s-maxage=3600" in cc, "no s-maxage: %r" % cc
    assert "stale-while-revalidate=86400" in cc, "no SWR: %r" % cc
    # No Vary: Cookie — Vercel refuses to store any response that
    # varies on Cookie (see module docstring). The language guard is
    # the request-side check in _is_edge_cacheable, not a Vary header.
    assert "Cookie" not in resp.headers.get("Vary", ""), \
        "Vary: Cookie blocks Vercel edge caching"
    assert "Set-Cookie" not in resp.headers, "Set-Cookie blocks caching"


def _assert_not_cached(resp):
    cc = resp.headers.get("Cache-Control", "")
    assert "s-maxage" not in cc, "must not be edge-cached: %r" % cc


def _worker_cacheable():
    flask_app, product_id, category_slug = _setup()
    client = flask_app.test_client()
    # Product page: cached, no cookie, no token anywhere in the HTML.
    resp = client.get("/product/%s" % product_id)
    _assert_cacheable(resp)
    html = resp.get_data(as_text=True)
    assert 'name="csrf-token"' not in html
    assert 'name="csrf_token"' not in html
    # Category + info pages: same.
    for path in ("/category/%s" % category_slug, "/about", "/privacy",
                 "/terms", "/faq", "/sitemap.xml", "/robots.txt"):
        resp = client.get(path)
        _assert_cacheable(resp)
    # Second visit of the same product page: still cached (no cookie
    # was set by the first visit, so nothing personalised crept in).
    resp = client.get("/product/%s" % product_id)
    _assert_cacheable(resp)


def _worker_forms():
    flask_app, product_id, _slug = _setup()
    client = flask_app.test_client()
    # Homepage, /deals, /go and /subscribe are never edge-cached ...
    for path in ("/", "/deals", "/go/%s" % product_id, "/subscribe"):
        resp = client.get(path)
        assert resp.status_code == 200, (path, resp.status_code)
        _assert_not_cached(resp)
    # ... but their forms still carry a real CSRF token (lazy token
    # created on render, not on every page).
    for path in ("/", "/go/%s" % product_id, "/subscribe"):
        html = client.get(path).get_data(as_text=True)
        import re
        m = re.search(r'name="csrf_token" value="([^"]+)"', html)
        assert m and len(m.group(1)) >= 20, (path, m)


def _worker_lang_bypass():
    flask_app, product_id, _slug = _setup()
    client = flask_app.test_client()
    # ?lang=ar bypasses the cache and renders Arabic (rtl).
    resp = client.get("/product/%s?lang=ar" % product_id)
    assert resp.status_code == 200, resp.status_code
    _assert_not_cached(resp)
    assert 'dir="rtl"' in resp.get_data(as_text=True)
    # The hs_lang cookie bypasses it too, on a fresh client.
    client2 = flask_app.test_client()
    client2.set_cookie("hs_lang", "ar")
    resp = client2.get("/product/%s" % product_id)
    assert resp.status_code == 200, resp.status_code
    _assert_not_cached(resp)
    assert 'dir="rtl"' in resp.get_data(as_text=True)
    # And the plain English variant is still the cached one.
    client3 = flask_app.test_client()
    resp = client3.get("/product/%s" % product_id)
    _assert_cacheable(resp)


def _worker_no_cookie():
    import geo as geo_mod

    flask_app, product_id, category_slug = _setup()
    # Belt and braces: if the request path ever touches the external
    # country lookup, fail loudly instead of hanging on a 2s timeout.
    def _boom(ip):
        raise AssertionError("ip-api lookup must not run on page views")
    geo_mod.detect_country = _boom

    client = flask_app.test_client()
    for path in ("/product/%s" % product_id,
                 "/category/%s" % category_slug,
                 "/about", "/privacy", "/sitemap.xml"):
        resp = client.get(path)
        assert resp.status_code == 200, (path, resp.status_code)
        assert "Set-Cookie" not in resp.headers, \
            "%s sets a session cookie" % path
    # No response ever set a cookie, so the client's jar stayed empty
    # by construction — nothing personalised crept into these pages.


_WORKERS = {
    "cacheable": _worker_cacheable,
    "forms": _worker_forms,
    "lang_bypass": _worker_lang_bypass,
    "no_cookie": _worker_no_cookie,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_EDGE_CACHE_WORKER"):
    _worker_main(os.environ["HS_EDGE_CACHE_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
