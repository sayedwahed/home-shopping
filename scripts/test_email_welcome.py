#!/usr/bin/env python3
"""Tests for the store email system end-to-end (2026-12-02).

Covers what test_email_capture.py does not:

  1. Welcome mail: with SMTP configured (send_mail mocked — no
     network), subscribing then opening the confirm link sends a
     welcome email to the same address, with a one-click
     unsubscribe link, and the row ends up confirmed=1.
  2. Bad/expired confirm link: the fail page shows and NO mail
     is sent.
  3. No SMTP (capture mode): subscribing stores the address
     confirmed and a stray confirm link fails silently — no mail,
     no crash.
  4. Newsletter script: dry-run sends nothing; --send mails only
     confirmed subscribers, each mail carries its own unsubscribe
     link, tokens differ per recipient, and confirmed stays 1.

Same subprocess pattern as test_email_capture.py: importing app/db
binds db.DB_PATH at import time, so every check that touches the
Flask app runs in a worker subprocess with a fresh temp SQLite DB
(seeded from the real products.json — never live data, never the
real store.db).

Run:  python -m pytest scripts/test_email_welcome.py -q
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

SCENARIOS = ("welcome_sent", "welcome_bad_token", "welcome_no_smtp",
             "newsletter_dry_run", "newsletter_send")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-welcome-test-")
    env = dict(os.environ)
    env["HS_WELCOME_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
                 "SMTP_FROM"):
        env.pop(name, None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestEmailWelcome(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_welcome_sent_on_confirm(self):
        self._assert_worker("welcome_sent")

    def test_welcome_bad_token_sends_nothing(self):
        self._assert_worker("welcome_bad_token")

    def test_welcome_no_smtp_no_crash(self):
        self._assert_worker("welcome_no_smtp")

    def test_newsletter_dry_run(self):
        self._assert_worker("newsletter_dry_run")

    def test_newsletter_send(self):
        self._assert_worker("newsletter_send")


# ---------------------------------------------------------------------------
# Workers: run in the subprocess (HS_WELCOME_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _mock_smtp(captured):
    """Point mail.send_mail at a list. Returns the mail module."""
    os.environ["SMTP_HOST"] = "smtp.example.invalid"
    os.environ["SMTP_USER"] = "user"
    os.environ["SMTP_PASS"] = "pass"
    os.environ["SMTP_FROM"] = "store@example.com"
    import mail as mail_mod

    def _fake(to_address, subject, body_text):
        captured.append((to_address, subject, body_text))
        return {"status": "sent"}

    mail_mod.send_mail = _fake
    return mail_mod


def _post_subscribe(client, email):
    """GET /subscribe for a fresh CSRF token, then POST the address."""
    page = client.get("/subscribe?lang=en").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m, "no csrf_token on /subscribe page"
    return client.post("/subscribe?lang=en", data={
        "email": email, "csrf_token": m.group(1)})


def _worker_welcome_sent():
    captured = []
    _mock_smtp(captured)
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = _post_subscribe(client, "newfan@example.com")
    assert resp.status_code == 200, resp.status_code
    assert len(captured) == 1, "confirm mail not sent: %r" % (captured,)
    to_addr, _subject, confirm_body = captured[0]
    assert to_addr == "newfan@example.com"
    m = re.search(r"/confirm/([A-Za-z0-9_\-]+)", confirm_body)
    assert m, "no confirm link in confirm mail: %r" % (confirm_body,)
    token = m.group(1)

    # The address is still pending before the click.
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "newfan@example.com")
    assert row is not None and row["confirmed"] == 0, row
    conn.close()

    resp = client.get("/confirm/%s?lang=en" % token)
    assert resp.status_code == 200, resp.status_code
    assert "Subscription confirmed" in resp.get_data(as_text=True)

    # Exactly one more mail: the welcome, to the same address, with
    # a one-click unsubscribe link.
    assert len(captured) == 2, "welcome mail not sent: %r" % (captured,)
    to_addr, subject, welcome_body = captured[1]
    assert to_addr == "newfan@example.com"
    assert "Welcome" in subject, subject
    assert "/unsubscribe/" in welcome_body, welcome_body
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "newfan@example.com")
    assert row["confirmed"] == 1, row
    conn.close()


def _worker_welcome_bad_token():
    captured = []
    _mock_smtp(captured)
    from app import app as flask_app

    client = flask_app.test_client()
    resp = client.get("/confirm/this-token-does-not-exist?lang=en")
    assert resp.status_code == 200, resp.status_code
    assert "Confirmation failed" in resp.get_data(as_text=True)
    assert captured == [], "mail sent for a bad token: %r" % (captured,)


def _worker_welcome_no_smtp():
    # Capture mode: no SMTP at all. Subscribing stores the address
    # confirmed; a stray confirm link fails quietly — no mail, no crash.
    import app as _app  # noqa: F401
    import db as store_db
    from app import app as flask_app

    client = flask_app.test_client()
    resp = _post_subscribe(client, "capture@example.com")
    assert resp.status_code == 200, resp.status_code
    assert "on the list" in resp.get_data(as_text=True)
    resp = client.get("/confirm/stray-token?lang=en")
    assert resp.status_code == 200, resp.status_code
    assert "Confirmation failed" in resp.get_data(as_text=True)
    conn = store_db.connect()
    row = store_db.get_subscriber_by_email(conn, "capture@example.com")
    assert row is not None and row["confirmed"] == 1, row
    conn.close()


def _seed_confirmed(conn, emails):
    stamp = "2026-12-02T00:00:00+00:00"
    for email in emails:
        conn.execute(
            "INSERT INTO subscribers (email, confirmed, token_hash, "
            "token_expires_at, created_at, confirmed_at) "
            "VALUES (?, 1, NULL, NULL, ?, ?)",
            (email, stamp, stamp))
    conn.execute(
        "INSERT INTO subscribers (email, confirmed, token_hash, "
        "token_expires_at, created_at) VALUES "
        "('pending@example.com', 0, 'hash', '2099-01-01T00:00:00+00:00', ?)",
        (stamp,))
    conn.commit()


def _worker_newsletter_dry_run():
    captured = []
    _mock_smtp(captured)
    import db as store_db
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    import send_newsletter as newsletter

    conn = store_db.connect()
    store_db.init_db()
    _seed_confirmed(conn, ["one@example.com", "two@example.com"])
    conn.close()
    summary = newsletter.send_newsletter(
        "Deals of the week", "Top deal: widget $1.99.", send=False)
    assert summary["status"] == "dry-run", summary
    assert summary["recipients"] == 2, summary  # pending excluded
    assert summary["sent"] == 0 and summary["failed"] == 0, summary
    assert captured == [], "dry-run sent mail: %r" % (captured,)


def _worker_newsletter_send():
    captured = []
    _mock_smtp(captured)
    import db as store_db
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    import send_newsletter as newsletter

    conn = store_db.connect()
    store_db.init_db()
    _seed_confirmed(conn, ["one@example.com", "two@example.com"])
    conn.close()
    summary = newsletter.send_newsletter(
        "Deals of the week", "Top deal: widget $1.99.", send=True)
    assert summary["status"] == "sent", summary
    assert summary["recipients"] == 2, summary
    assert summary["sent"] == 2 and summary["failed"] == 0, summary
    assert len(captured) == 2, captured
    tokens = set()
    for to_addr, subject, body in captured:
        assert to_addr in ("one@example.com", "two@example.com"), to_addr
        assert subject == "Deals of the week", subject
        assert "Top deal: widget $1.99." in body, body
        m = re.search(r"/unsubscribe/([A-Za-z0-9_\-]+)", body)
        assert m, "no unsubscribe link in newsletter: %r" % (body,)
        tokens.add(m.group(1))
    assert len(tokens) == 2, "each recipient needs its own token"
    conn = store_db.connect()
    for email in ("one@example.com", "two@example.com"):
        row = store_db.get_subscriber_by_email(conn, email)
        assert row["confirmed"] == 1, row
        assert row["token_hash"], "token not stored for %s" % email
    # The pending address got no mail and no token.
    row = store_db.get_subscriber_by_email(conn, "pending@example.com")
    assert row["confirmed"] == 0 and row["token_hash"] == "hash", row
    conn.close()


def _main():
    scenario = os.environ.get("HS_WELCOME_WORKER")
    workers = {
        "welcome_sent": _worker_welcome_sent,
        "welcome_bad_token": _worker_welcome_bad_token,
        "welcome_no_smtp": _worker_welcome_no_smtp,
        "newsletter_dry_run": _worker_newsletter_dry_run,
        "newsletter_send": _worker_newsletter_send,
    }
    fn = workers.get(scenario)
    if fn is None:
        raise SystemExit("unknown HS_WELCOME_WORKER=%r" % scenario)
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    fn()
    print("PASS %s" % scenario)


if os.environ.get("HS_WELCOME_WORKER"):
    _main()
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
