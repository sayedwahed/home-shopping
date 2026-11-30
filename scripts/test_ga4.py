#!/usr/bin/env python3
"""Tests for the Google Analytics 4 integration.

Covers:
  * the homepage loads the gtag.js loader (Measurement ID G-Z0WDWPKZ3Z)
    and the external ga4.js config file, with NO inline gtag script
    (the strict CSP forbids inline scripts);
  * the Content-Security-Policy header allow-lists the Google Analytics
    hosts (script-src googletagmanager, connect-src + img-src
    google-analytics) so the tag can actually fire in the browser;
  * /static/js/ga4.js serves and contains the Measurement ID.

Background: the first GA4 deploy (commit ef763f3) put the snippet in
base.html and Vercel deployed it Ready, yet Realtime showed 0 users
after real visits — the old CSP (script-src 'self') blocked the
gtag.js loader outright. These tests pin the fix.

Run:  python scripts/test_ga4.py
Standard library only. No network, no secrets, no live hosts.
"""

import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

# The Flask test below must use a temp SQLite DB: point the DB path
# there and make sure no Postgres URL leaks in from the environment
# BEFORE importing app (it reads the env at import time).
TMP = tempfile.mkdtemp(prefix="hs-ga4-test-")
TEST_DB = os.path.join(TMP, "store.db")
os.environ["STORE_DB_PATH"] = TEST_DB
os.environ.pop("DATABASE_URL", None)

MEASUREMENT_ID = "G-Z0WDWPKZ3Z"


class Ga4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app as flask_app

        cls.client = flask_app.test_client()

    def test_homepage_loads_gtag_loader_and_config(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn(
            "https://www.googletagmanager.com/gtag/js?id=" + MEASUREMENT_ID,
            html,
        )
        self.assertIn("/static/js/ga4.js", html)
        # No inline gtag config: the CSP forbids inline scripts, so the
        # config must live in the external ga4.js file.
        self.assertNotIn("gtag('config'", html)
        self.assertNotIn('gtag("config"', html)

    def test_csp_allows_google_analytics_hosts(self):
        resp = self.client.get("/")
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertIn("script-src", csp)
        self.assertIn("www.googletagmanager.com", csp)
        self.assertIn("connect-src", csp)
        self.assertIn("www.google-analytics.com", csp)
        self.assertIn("region1.google-analytics.com", csp)
        # The CSP stays strict: no inline scripts allowed.
        self.assertNotIn("unsafe-inline", csp)

    def test_ga4_js_serves_with_measurement_id(self):
        resp = self.client.get("/static/js/ga4.js")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(MEASUREMENT_ID, resp.get_data(as_text=True))
        self.assertIn("gtag('config'", resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
