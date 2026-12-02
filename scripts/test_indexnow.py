#!/usr/bin/env python3
"""Tests for IndexNow (free Bing/DuckDuckGo/Yahoo instant indexing).

  1. The key file route serves the exact key as text/plain at
     /<key>.txt (same pattern as the TikTok verification file).
  2. build_payload produces the IndexNow body (host, key,
     keyLocation, urlList) with the canonical Vercel host.
  3. urls_from_sitemap extracts every <loc> from a sitemap.xml.
  4. product_urls builds home + /deals + product URLs from
     data/products.json.
  5. submit_urls POSTs one JSON request per 10,000-URL chunk and
     accepts only HTTP 200; HTTP errors, network errors and
     non-200 statuses fail cleanly (never raise).
  6. The finder hook (_notify_indexnow) never raises: a failing
     submission is logged and swallowed so the finder run survives.

Pure helpers are tested in-process. The Flask route runs in a worker
subprocess with a fresh temp SQLite DB (importing app/db binds
db.DB_PATH at import time — see test_seo_small_items.py).

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets, no live hosts.
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error

THIS_FILE = os.path.abspath(__file__)
BASE_DIR = os.path.dirname(os.path.dirname(THIS_FILE))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

import indexnow_submit as ix  # noqa: E402
import find_products as finder  # noqa: E402


class TestPayload(unittest.TestCase):
    def test_build_payload(self):
        urls = ["https://home-shopping-opal.vercel.app/",
                "https://home-shopping-opal.vercel.app/deals"]
        payload = ix.build_payload(urls)
        self.assertEqual(payload["host"], "home-shopping-opal.vercel.app")
        self.assertEqual(payload["key"], ix.KEY)
        self.assertEqual(payload["keyLocation"],
                         "https://home-shopping-opal.vercel.app/%s.txt"
                         % ix.KEY)
        self.assertEqual(payload["urlList"], urls)

    def test_key_is_32_hex_chars(self):
        self.assertEqual(len(ix.KEY), 32)
        int(ix.KEY, 16)  # raises unless hex

    def test_key_location_matches_key(self):
        self.assertTrue(ix.KEY_LOCATION.endswith("/%s.txt" % ix.KEY))


class TestSitemapParsing(unittest.TestCase):
    def test_urls_from_sitemap(self):
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
               '<url><loc>https://home-shopping-opal.vercel.app/</loc></url>'
               '<url><loc>https://home-shopping-opal.vercel.app/deals</loc>'
               '</url>'
               '<url><loc>https://home-shopping-opal.vercel.app/product/x'
               '</loc></url>'
               '</urlset>')
        self.assertEqual(ix.urls_from_sitemap(xml), [
            "https://home-shopping-opal.vercel.app/",
            "https://home-shopping-opal.vercel.app/deals",
            "https://home-shopping-opal.vercel.app/product/x",
        ])

    def test_urls_from_sitemap_empty(self):
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
               '</urlset>')
        self.assertEqual(ix.urls_from_sitemap(xml), [])


class TestProductUrls(unittest.TestCase):
    def test_product_urls(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as f:
            json.dump({"products": [
                {"id": "alpha-widget"},
                {"id": "beta-gadget"},
                {"id": ""},
                {},
            ]}, f)
        try:
            urls = ix.product_urls(f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(urls, [
            "https://home-shopping-opal.vercel.app/",
            "https://home-shopping-opal.vercel.app/deals",
            "https://home-shopping-opal.vercel.app/product/alpha-widget",
            "https://home-shopping-opal.vercel.app/product/beta-gadget",
        ])


class _FakeResponse:
    def __init__(self, status=200, body=b""):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestSubmit(unittest.TestCase):
    def test_submit_200(self):
        seen = []

        def opener(req):
            seen.append(req)
            return _FakeResponse(200, b"")

        ok, status, _detail = ix.submit_urls(
            ["https://home-shopping-opal.vercel.app/deals"], opener=opener)
        self.assertTrue(ok)
        self.assertEqual(status, 200)
        self.assertEqual(len(seen), 1)
        body = json.loads(seen[0].data.decode("utf-8"))
        self.assertEqual(body["host"], "home-shopping-opal.vercel.app")
        self.assertEqual(body["urlList"],
                         ["https://home-shopping-opal.vercel.app/deals"])
        self.assertEqual(seen[0].full_url, ix.API_URL)

    def test_submit_202_accepted(self):
        def opener(req):
            return _FakeResponse(202, b"")

        ok, status, _detail = ix.submit_urls(
            ["https://home-shopping-opal.vercel.app/"], opener=opener)
        self.assertTrue(ok)
        self.assertEqual(status, 202)

    def test_submit_falls_back_to_bing(self):
        # api.indexnow.org returns Bing's outage page (HTTP 400) while
        # www.bing.com/indexnow accepts the same payload (HTTP 202).
        tried = []

        def opener(req):
            tried.append(req.full_url)
            if "api.indexnow.org" in req.full_url:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {},
                    io.BytesIO(b"outage page"))
            return _FakeResponse(202, b"")

        ok, status, _detail = ix.submit_urls(
            ["https://home-shopping-opal.vercel.app/"], opener=opener)
        self.assertTrue(ok)
        self.assertEqual(status, 202)
        self.assertEqual(tried, list(ix.API_URLS))

    def test_submit_http_error(self):
        def opener(req):
            raise urllib.error.HTTPError(
                req.full_url, 403, "Forbidden", {}, io.BytesIO(b"key error"))

        ok, status, _detail = ix.submit_urls(
            ["https://home-shopping-opal.vercel.app/"], opener=opener)
        self.assertFalse(ok)
        self.assertEqual(status, 403)

    def test_submit_network_error(self):
        def opener(req):
            raise urllib.error.URLError("no route to host")

        ok, status, _detail = ix.submit_urls(
            ["https://home-shopping-opal.vercel.app/"], opener=opener)
        self.assertFalse(ok)
        self.assertEqual(status, 0)

    def test_submit_empty_is_noop(self):
        calls = []

        def opener(req):
            calls.append(req)
            return _FakeResponse(200, b"")

        ok, status, _detail = ix.submit_urls([], opener=opener)
        self.assertTrue(ok)
        self.assertEqual(calls, [])

    def test_submit_dedupes(self):
        seen = []

        def opener(req):
            seen.append(json.loads(req.data.decode("utf-8"))["urlList"])
            return _FakeResponse(200, b"")

        ix.submit_urls(["https://home-shopping-opal.vercel.app/",
                        "https://home-shopping-opal.vercel.app/"],
                       opener=opener)
        self.assertEqual(seen, [["https://home-shopping-opal.vercel.app/"]])


class TestFinderHook(unittest.TestCase):
    def test_notify_swallows_failure(self):
        real_run = finder.subprocess.run

        def boom(*args, **kwargs):
            raise RuntimeError("network down")

        finder.subprocess.run = boom
        try:
            # Must not raise: the finder run survives a dead notifier.
            finder._notify_indexnow(["some-new-product"])
        finally:
            finder.subprocess.run = real_run

    def test_notify_empty_is_noop(self):
        calls = []
        real_run = finder.subprocess.run
        finder.subprocess.run = lambda *a, **k: calls.append(a)
        try:
            finder._notify_indexnow([])
        finally:
            finder.subprocess.run = real_run
        self.assertEqual(calls, [])

    def test_notify_calls_script_with_product_urls(self):
        seen = []
        real_run = finder.subprocess.run

        class Proc:
            stdout = "IndexNow: HTTP 200 — submitted 1 URL(s)\n"
            stderr = ""

        finder.subprocess.run = lambda *a, **k: seen.append(a[0]) or Proc()
        try:
            finder._notify_indexnow(["alpha-widget"])
        finally:
            finder.subprocess.run = real_run
        self.assertEqual(len(seen), 1)
        argv = seen[0]
        self.assertTrue(argv[1].endswith("indexnow_submit.py"))
        self.assertEqual(argv[2], "--urls")
        self.assertEqual(
            argv[3],
            "https://home-shopping-opal.vercel.app/product/alpha-widget")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-indexnow-test-")
    env = dict(os.environ)
    env["HS_INDEXNOW_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestKeyFileRoute(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_key_file_route(self):
        self._assert_worker("key_file")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_INDEXNOW_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _worker_key_file():
    from app import app as flask_app
    client = flask_app.test_client()
    resp = client.get("/%s.txt" % ix.KEY,
                      base_url="https://home-shopping-opal.vercel.app")
    assert resp.status_code == 200, resp.status_code
    assert resp.get_data(as_text=True) == ix.KEY, resp.get_data(as_text=True)
    assert resp.mimetype == "text/plain", resp.mimetype


_WORKERS = {
    "key_file": _worker_key_file,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_INDEXNOW_WORKER"):
    _worker_main(os.environ["HS_INDEXNOW_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
