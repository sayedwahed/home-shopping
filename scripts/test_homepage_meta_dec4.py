#!/usr/bin/env python3
"""Tests for the homepage meta fixes (store-skills-daily, Dec 4).

What the Dec 4 skills check found on the live store:
- Homepage <title> was 63 chars ("Home Shopping | Selected AliExpress
  Products with Big Discounts") — over the ~60-char display guideline.
  FR (76) and ES (78) were over it too.
- Homepage meta description was 103 chars — short of the 150-160
  range, so Google shows a truncated snippet. Same in all locales.
- The homepage had NO twitter:title / twitter:description (product
  pages already had them), so link shares fell back to generic text.
- Organization JSON-LD sameAs listed the Tales Without Borders
  YouTube channel (@TalesWithoutBordertv) — a separate project, not
  the store — so the schema claimed a wrong identity.

The fixes: shorter site_title (en/fr/es), longer site_desc (all four
locales), a twitter_meta block in base.html defaulting to the site
title/desc with product.html overriding it (exactly one of each tag
per page), and the Tales URL dropped from sameAs in index.html.

Same worker-subprocess pattern as test_max_discount_hero.py: importing
app/db binds db.DB_PATH at import time, so render checks run in a
worker with a fresh temp SQLite DB seeded from the real products.json
(never live data, never the real store.db). i18n string checks are
pure and run in-process.

Run:  python -m unittest discover -s scripts -p "test_*.py"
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
sys.path.insert(0, BASE_DIR)

import i18n as i18n_mod  # noqa: E402  (pure module, no DB binding)

SCENARIOS = ("render",)


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-meta-dec4-test-")
    env = dict(os.environ)
    env["HS_META_DEC4_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestHomepageMetaStrings(unittest.TestCase):
    def test_site_title_short_enough(self):
        # Google truncates titles around 60 chars; EN was 63, FR 76, ES 78.
        for lang in ("en", "fr", "es"):
            title = i18n_mod.STRINGS["site_title"][lang]
            self.assertLessEqual(
                len(title), 60,
                "site_title %s is %d chars: %r" % (lang, len(title), title))
        # AR is left as-is (Arabic display differs); just non-empty.
        self.assertTrue(i18n_mod.STRINGS["site_title"]["ar"].strip())

    def test_site_desc_full_length(self):
        # Was ~103 chars (EN); target 140-160 so the snippet is a real
        # sentence instead of a clipped fragment.
        for lang in ("en", "fr", "es", "ar"):
            desc = i18n_mod.STRINGS["site_desc"][lang]
            self.assertGreaterEqual(
                len(desc), 140,
                "site_desc %s is only %d chars" % (lang, len(desc)))
            self.assertLessEqual(
                len(desc), 160,
                "site_desc %s is %d chars (over 160)" % (lang, len(desc)))

    def test_site_desc_has_no_hardcoded_discount(self):
        # The live max moves with every price refresh (73% Dec 2, 71%
        # Dec 3, 66% Dec 4) — a number here would go stale like the
        # hero claim did. Keep it number-free.
        for lang in ("en", "fr", "es", "ar"):
            desc = i18n_mod.STRINGS["site_desc"][lang]
            self.assertFalse(
                re.search(r"\d+%", desc),
                "site_desc %s hardcodes a discount: %r" % (lang, desc))


class TestHomepageMetaRender(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_render_homepage_and_product_page(self):
        self._assert_worker("render")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_META_DEC4_WORKER=<scenario>).
# Importing app here seeds the temp DB from data/products.json.
# ---------------------------------------------------------------------------

def _worker_render():
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    html = client.get("/?lang=en").get_data(as_text=True)

    # <title> is the new short EN title (44 chars).
    m = re.search(r"<title>([^<]*)</title>", html)
    assert m, "no <title> on homepage"
    assert m.group(1) == "Home Shopping | Hand-Picked AliExpress Deals", \
        m.group(1)
    assert len(m.group(1)) <= 60

    # Meta description is the new longer site_desc (140-160 chars).
    m = re.search(r'<meta name="description" content="([^"]*)">', html)
    assert m, "no meta description on homepage"
    assert 140 <= len(m.group(1)) <= 160, \
        "meta description is %d chars" % len(m.group(1))

    # Exactly one twitter:title + one twitter:description, matching the
    # title/desc — the homepage had neither before Dec 4.
    assert len(re.findall(r'<meta name="twitter:title"', html)) == 1, \
        "homepage must have exactly one twitter:title"
    assert len(re.findall(r'<meta name="twitter:description"', html)) == 1, \
        "homepage must have exactly one twitter:description"
    assert '<meta name="twitter:title" content="Home Shopping | ' \
        'Hand-Picked AliExpress Deals">' in html
    assert '<meta name="twitter:description" content="Home Shopping: ' \
        'hand-picked AliExpress products with prices in USD, big ' \
        'discounts and direct buy links' in html

    # Organization sameAs: store profiles only — the Tales Without
    # Borders channel is a separate project and must not be claimed.
    # (The footer still links to it as Sayed's channel; only the
    # schema identity claim is removed.)
    import json as json_mod
    orgs = []
    for block in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            html, re.S):
        try:
            orgs.append(json_mod.loads(block))
        except ValueError:
            pass
    orgs = [b for b in orgs if b.get("@type") == "Organization"]
    assert len(orgs) == 1, "Organization blocks: %d" % len(orgs)
    assert "https://www.youtube.com/@TalesWithoutBordertv" not in \
        orgs[0].get("sameAs", []), "sameAs still claims the Tales channel"
    assert set(orgs[0].get("sameAs", [])) == {
        "https://homeshopping-deals.blogspot.com",
        "https://www.pinterest.com/homeshopping0015/",
        "https://www.tiktok.com/@shopping.house74",
    }, orgs[0].get("sameAs")

    # Product page: exactly one twitter:title/description each, and
    # they are the product's own (base default overridden, not doubled).
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id FROM products ORDER BY id LIMIT 1").fetchone()
    conn.close()
    html_p = client.get("/product/%s?lang=en" % row["id"]).get_data(as_text=True)
    assert len(re.findall(r'<meta name="twitter:title"', html_p)) == 1, \
        "product page must have exactly one twitter:title"
    assert len(re.findall(r'<meta name="twitter:description"', html_p)) == 1, \
        "product page must have exactly one twitter:description"


_WORKERS = {
    "render": _worker_render,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if __name__ == "__main__":
    worker = os.environ.get("HS_META_DEC4_WORKER")
    if worker:
        _worker_main(worker)
    else:
        unittest.main()
