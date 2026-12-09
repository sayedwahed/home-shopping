#!/usr/bin/env python3
"""Tests for the /go noindex fix (store-skills-daily, Dec 5).

What the Dec 5 skills check found on the live store:
- /go/<id> pages had NO <meta name="robots"> tag. robots.txt already
  Disallows /go/, so crawlers are blocked — but a noindex meta is
  defence-in-depth so an interstitial /go URL can never surface in
  search results as a landing page.

The fix: templates/go.html overrides base.html's head_extra block with
<meta name="robots" content="noindex, nofollow">. Only /go pages get
it — the homepage and product pages must NOT carry it.

Same worker-subprocess pattern as test_homepage_meta_dec4.py:
importing app/db binds db.DB_PATH at import time, so render checks
run in a worker with a fresh temp SQLite DB seeded from the real
products.json (never live data, never the real store.db).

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

SCENARIOS = ("render",)

NOINDEX = '<meta name="robots" content="noindex, nofollow">'


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-go-noindex-test-")
    env = dict(os.environ)
    env["HS_GO_NOINDEX_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestGoNoindexRender(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_go_page_has_noindex(self):
        self._assert_worker("render")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_GO_NOINDEX_WORKER=<scenario>).
# The worker seeds the temp DB explicitly (the import no longer does).
# ---------------------------------------------------------------------------

def _worker_render():
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the worker can read the catalog.
    store_db.seed_from_json(skip_if_unchanged=True)
    client = flask_app.test_client()
    conn = store_db.connect()
    row = conn.execute(
        "SELECT id FROM products ORDER BY id LIMIT 1").fetchone()
    conn.close()
    assert row, "no products in seeded temp DB"

    # The /go interstitial carries exactly one robots noindex tag.
    html_go = client.get("/go/%s?lang=en" % row["id"]).get_data(as_text=True)
    assert len(re.findall(r'<meta name="robots"', html_go)) == 1, \
        "/go page must have exactly one robots meta tag"
    assert NOINDEX in html_go, "/go page lacks the noindex meta tag"

    # The homepage and product pages must NOT carry it — only /go does.
    html_home = client.get("/?lang=en").get_data(as_text=True)
    assert NOINDEX not in html_home, "homepage must not be noindex"
    html_p = client.get("/product/%s?lang=en" % row["id"]).get_data(
        as_text=True)
    assert NOINDEX not in html_p, "product page must not be noindex"


_WORKERS = {
    "render": _worker_render,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if __name__ == "__main__":
    worker = os.environ.get("HS_GO_NOINDEX_WORKER")
    if worker:
        _worker_main(worker)
    else:
        unittest.main()
