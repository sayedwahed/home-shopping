#!/usr/bin/env python3
"""Tests for the FREE email capture (2026-12-02, last benchmark item).

No SMTP, no paid service, no third-party provider: POST /subscribe
saves the address as a confirmed subscriber in the store's own DB
(capture-only — no mail is ever sent in this mode) and shows a
success message. The double opt-in path is kept untouched for the
day SMTP is configured.

  1. New i18n keys (sub_captured, sub_form_title, sub_form_sub)
     exist in all 4 languages.
  2. Capture mode: a new address is stored confirmed=1 with no
     token; the success message shows.
  3. Duplicate: posting the same address twice shows "already
     subscribed" and leaves exactly one row.
  4. Invalid email: rejected with the invalid message, nothing stored.
  5. Re-subscribe: a previously unsubscribed address is confirmed
     again instead of duplicated.
  6. SMTP path preserved: with SMTP configured (send_mail mocked),
     the address stays pending and the confirmation message shows.
  7. The inline form renders on the homepage and on /deals, in
     English and Arabic.

Same subprocess pattern as test_benchmark_fixes.py: importing app/db
binds db.DB_PATH at import time, so every check that touches the
Flask app runs in a worker subprocess with a fresh temp SQLite DB
(seeded from the real products.json — never live data, never the
real store.db).

Run:  python -m pytest scripts/test_email_capture.py -q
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

SCENARIOS = ("i18n", "capture_new", "capture_duplicate",
             "capture_invalid", "capture_resubscribe", "smtp_path",
             "form_renders")

NEW_KEYS = ("sub_captured", "sub_form_title", "sub_form_sub")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-capture-test-")
    env = dict(os.environ)
    env["HS_CAPTURE_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    # Capture mode must see NO SMTP config, whatever the parent env has.
    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
                 "SMTP_FROM"):
        env.pop(name, None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestEmailCapture(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_i18n_keys_complete(self):
        self._assert_worker("i18n")

    def test_capture_new_address(self):
        self._assert_worker("capture_new")

    def test_capture_duplicate(self):
        self._assert_worker("capture_duplicate")

    def test_capture_invalid_email(self):
        self._assert_worker("capture_invalid")

    def test_capture_resubscribe(self):
        self._assert_worker("capture_resubscribe")

    def test_smtp_path_preserved(self):
        self._assert_worker("smtp_path")

    def test_form_renders(self):
        self._assert_worker("form_renders")


# ---------------------------------------------------------------------------
# Workers: run in the subprocess (HS_CAPTURE_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _worker_i18n():
    import i18n as i18n_mod

    for key in NEW_KEYS:
        assert key in i18n_mod.STRINGS, "missing STRINGS key %s" % key
        for lang in ("en", "fr", "es", "ar"):
            text = i18n_mod.STRINGS[key].get(lang)
            assert isinstance(text, str) and text.strip(), \
                "%s missing %s" % (key, lang)
            assert i18n_mod.t(lang, key) == text


def _post_subscribe(client, email):
    """GET /subscribe for a fresh CSRF token, then POST the address."""
    page = client.get("/subscribe?lang=en").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m, "no csrf_token on /subscribe page"
    return client.post("/subscribe?lang=en", data={
        "email": email, "csrf_token": m.group(1)})


def _worker_capture_new():
    # The first request seeds the temp DB (lazy seed).
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = _post_subscribe(client, "buyer@example.com")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    # Success message, never a "not configured" dead end.
    assert "on the list" in html, html
    assert "not configured" not in html.lower()
    # Stored confirmed, with no token (nothing to confirm by mail).
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "buyer@example.com")
    assert row is not None, "address was not stored"
    assert row["confirmed"] == 1, row["confirmed"]
    assert row["token_hash"] is None, row["token_hash"]
    assert row["created_at"] and row["confirmed_at"]
    assert store_db.count_subscribers(conn, confirmed_only=True) == 1
    conn.close()


def _worker_capture_duplicate():
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    assert _post_subscribe(client, "twice@example.com").status_code == 200
    resp = _post_subscribe(client, "twice@example.com")
    assert resp.status_code == 200, resp.status_code
    assert "already subscribed" in resp.get_data(as_text=True)
    conn = store_db.connect()
    assert store_db.count_subscribers(conn) == 1, \
        "duplicate row stored"
    conn.close()


def _worker_capture_invalid():
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = _post_subscribe(client, "not-an-email")
    assert resp.status_code == 200, resp.status_code
    assert "valid email address" in resp.get_data(as_text=True)
    conn = store_db.connect()
    assert store_db.count_subscribers(conn) == 0
    conn.close()


def _worker_capture_resubscribe():
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    # The import no longer seeds the DB (lazy seed runs on the first
    # request); seed explicitly so the tables exist for the fixture.
    store_db.seed_from_json(skip_if_unchanged=True)
    conn = store_db.connect()
    stamp = "2026-11-01T00:00:00+00:00"
    conn.execute(
        "INSERT INTO subscribers (email, confirmed, token_hash, "
        "token_expires_at, created_at, confirmed_at, unsubscribed_at) "
        "VALUES (?, 0, NULL, NULL, ?, ?, ?)",
        ("back@example.com", stamp, stamp, stamp))
    conn.commit()
    conn.close()

    client = flask_app.test_client()
    resp = _post_subscribe(client, "back@example.com")
    assert resp.status_code == 200, resp.status_code
    assert "on the list" in resp.get_data(as_text=True)
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "back@example.com")
    assert row["confirmed"] == 1, row["confirmed"]
    assert row["unsubscribed_at"] is None
    assert store_db.count_subscribers(conn) == 1
    conn.close()


def _worker_smtp_path():
    # SMTP configured (send_mail mocked — no network): the old
    # double-opt-in path must still run, address stays pending.
    os.environ["SMTP_HOST"] = "smtp.example.invalid"
    os.environ["SMTP_USER"] = "user"
    os.environ["SMTP_PASS"] = "pass"
    os.environ["SMTP_FROM"] = "store@example.com"
    import mail as mail_mod
    mail_mod.send_mail = lambda *a, **k: {"status": "sent"}
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = _post_subscribe(client, "optin@example.com")
    assert resp.status_code == 200, resp.status_code
    html = resp.get_data(as_text=True)
    assert "confirmation email was sent" in html, html
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "optin@example.com")
    assert row is not None and row["confirmed"] == 0, row
    assert row["token_hash"], "pending row needs a confirm token"
    conn.close()


def _worker_form_renders():
    from app import app as flask_app

    client = flask_app.test_client()
    for path in ("/?lang=en", "/deals?lang=en"):
        html = client.get(path).get_data(as_text=True)
        assert 'action="/subscribe"' in html, path
        assert "Get the best deals in your inbox" in html, path
        assert 'name="csrf_token"' in html, path
    html_ar = client.get("/?lang=ar").get_data(as_text=True)
    assert "احصل على أفضل العروض في بريدك" in html_ar
    html_ar = client.get("/deals?lang=ar").get_data(as_text=True)
    assert "احصل على أفضل العروض في بريدك" in html_ar


def _main():
    scenario = os.environ.get("HS_CAPTURE_WORKER")
    workers = {
        "i18n": _worker_i18n,
        "capture_new": _worker_capture_new,
        "capture_duplicate": _worker_capture_duplicate,
        "capture_invalid": _worker_capture_invalid,
        "capture_resubscribe": _worker_capture_resubscribe,
        "smtp_path": _worker_smtp_path,
        "form_renders": _worker_form_renders,
    }
    fn = workers.get(scenario)
    if fn is None:
        raise SystemExit("unknown HS_CAPTURE_WORKER=%r" % scenario)
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    fn()
    print("PASS %s" % scenario)


if os.environ.get("HS_CAPTURE_WORKER"):
    _main()
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
