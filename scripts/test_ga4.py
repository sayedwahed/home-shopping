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

    def test_go_page_fires_affiliate_click_event(self):
        # The store's only conversion is the outbound affiliate click:
        # the /go disclosure form must carry the id + data attributes,
        # and store.js must fire a GA4 affiliate_click on submit
        # (beacon transport, guarded when gtag is blocked).
        import json

        products_path = os.path.join(BASE_DIR, "data", "products.json")
        with open(products_path, encoding="utf-8") as fh:
            catalog = json.load(fh)
        products = catalog.get("products", catalog)
        self.assertTrue(products, "no products in products.json")
        product_id = products[0]["id"]
        resp = self.client.get("/go/" + product_id)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('id="goContinueForm"', html)
        self.assertIn('data-product-id="%s"' % product_id, html)
        self.assertIn("data-price=", html)
        js = self.client.get("/static/js/store.js").get_data(as_text=True)
        self.assertIn("affiliate_click", js)
        self.assertIn("transport_type", js)
        self.assertIn("beacon", js)

    def test_product_page_fires_view_item_event(self):
        # GA4 funnel: product-page view -> affiliate_click. The
        # product page carries a [data-product-view] hook (id + sale
        # price); store.js fires view_item from it.
        import json

        products_path = os.path.join(BASE_DIR, "data", "products.json")
        with open(products_path, encoding="utf-8") as fh:
            catalog = json.load(fh)
        products = catalog.get("products", catalog)
        self.assertTrue(products, "no products in products.json")
        product_id = products[0]["id"]
        resp = self.client.get("/product/" + product_id)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("data-product-view", html)
        self.assertIn('data-id="%s"' % product_id, html)
        self.assertIn("data-price=", html)
        js = self.client.get("/static/js/store.js").get_data(as_text=True)
        self.assertIn("view_item", js)

    def test_llms_txt_serves(self):
        resp = self.client.get("/llms.txt")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/plain", resp.content_type)
        body = resp.get_data(as_text=True)
        self.assertIn("Home Shopping", body)
        self.assertIn("https://home-shopping-opal.vercel.app/", body)
        self.assertIn("homeshopping-deals.blogspot.com", body)


class ConsentBannerTest(unittest.TestCase):
    """Cookie-consent banner, Consent Mode v2 (Option B, Sayed 2026-12-02).

    The banner must gate GA4: analytics_storage denied by default,
    granted only after the visitor taps Accept; Decline leaves it
    denied; the choice persists in localStorage so the banner does not
    reappear on every visit.
    """

    @classmethod
    def setUpClass(cls):
        from app import app as flask_app

        cls.client = flask_app.test_client()

    def test_homepage_has_banner_markup_en(self):
        # ?lang=en forces English: an earlier test may have set the
        # language cookie to fr/ar on this shared test client.
        resp = self.client.get("/?lang=en")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('id="consentBanner"', html)
        self.assertIn('id="consentAccept"', html)
        self.assertIn('id="consentDecline"', html)
        self.assertIn("/static/js/consent.js", html)
        self.assertIn(
            "We use cookies for analytics", html,
        )
        self.assertIn("No ads, no selling your data", html)
        self.assertIn(">Accept<", html)
        self.assertIn(">Decline<", html)
        # Hidden by default; consent.js unhides it only with no choice.
        self.assertIn('class="consent-banner hidden"', html)

    def test_banner_translated_fr_and_ar(self):
        fr = self.client.get("/?lang=fr").get_data(as_text=True)
        # Jinja autoescape turns the apostrophe into &#39; in the HTML.
        self.assertIn("Nous utilisons des cookies pour l&#39;analyse", fr)
        self.assertIn("Pas de publicité", fr)
        self.assertIn(">Accepter<", fr)
        self.assertIn(">Refuser<", fr)
        ar = self.client.get("/?lang=ar").get_data(as_text=True)
        self.assertIn("نستخدم ملفات تعريف الارتباط للتحليلات", ar)
        self.assertIn(">موافق<", ar)
        self.assertIn(">رفض<", ar)

    def test_ga4_js_defaults_to_denied_before_config(self):
        js = self.client.get("/static/js/ga4.js").get_data(as_text=True)
        self.assertIn("gtag('consent', 'default'", js)
        self.assertIn("analytics_storage: 'denied'", js)
        self.assertIn("ad_storage: 'denied'", js)
        # Default-denied MUST come before 'config' — otherwise the
        # first page view would be measured before consent.
        self.assertLess(
            js.index("gtag('consent', 'default'"),
            js.index("gtag('config'"),
        )
        # A stored "granted" choice is restored before config too.
        self.assertIn("hs-consent", js)
        self.assertIn(
            "gtag('consent', 'update', {analytics_storage: 'granted'})",
            js,
        )

    def test_consent_js_serves_and_persists_choice(self):
        resp = self.client.get("/static/js/consent.js")
        self.assertEqual(resp.status_code, 200)
        js = resp.get_data(as_text=True)
        self.assertIn("hs-consent", js)
        self.assertIn("localStorage", js)
        self.assertIn("consentAccept", js)
        self.assertIn("consentDecline", js)
        self.assertIn(
            "gtag(\"consent\", \"update\", {analytics_storage: \"granted\"})",
            js,
        )
        # Decline must NOT grant anything: only one consent update in
        # the file, and it is the Accept path.
        self.assertEqual(js.count('consent", "update"'), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
