#!/usr/bin/env python3
"""Send a newsletter to confirmed Home Shopping subscribers.

Free path: Gmail SMTP (500 mails/day) configured in the environment
(SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM). No mail is
ever sent to an unconfirmed address. Every mail carries a fresh
one-click unsubscribe link — a new token is issued per recipient per
mailing, so the link in the newest mail always works.

  Dry run (default — sends nothing, prints the recipient count):
      python scripts/send_newsletter.py --subject "..." --body-file body.txt
  Actually send:
      python scripts/send_newsletter.py --subject "..." --body-file body.txt --send
  Stay under the daily Gmail cap:
      python scripts/send_newsletter.py --subject "..." --body-file body.txt --send --limit 100

BASE_URL (default https://home-shopping-opal.vercel.app) builds the
unsubscribe links. Only counts are printed — never addresses.
"""

import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

import db as store_db
import mail as mail_mod

DEFAULT_BASE_URL = "https://home-shopping-opal.vercel.app"


def confirmed_subscribers(conn):
    return conn.execute(
        "SELECT * FROM subscribers WHERE confirmed = 1 "
        "ORDER BY created_at ASC"
    ).fetchall()


def send_newsletter(subject, body_text, send=False, limit=None, base_url=None):
    """Send (or dry-run) the newsletter. Returns a summary dict.

    Counts only — recipient addresses are never printed or returned.
    When ``send`` is False nothing is sent and no token is touched.
    """
    base_url = base_url or os.environ.get("BASE_URL") or DEFAULT_BASE_URL
    conn = store_db.connect()
    try:
        rows = confirmed_subscribers(conn)
        if limit is not None:
            rows = rows[:limit]
        summary = {"status": "dry-run", "recipients": len(rows),
                   "sent": 0, "failed": 0}
        if not send:
            return summary
        if not mail_mod.smtp_configured():
            summary["status"] = "disabled"
            return summary
        summary["status"] = "sent"
        for row in rows:
            email = row["email"]
            token, token_hash, _expires = mail_mod.make_confirm_token()
            # Unsubscribe tokens do not expire (unsubscribe never
            # checks the expiry); the confirm-token expiry is ignored.
            store_db.set_unsubscribe_token(conn, email, token_hash, None)
            unsub_url = "%s/unsubscribe/%s" % (base_url.rstrip("/"), token)
            body = ("%s\n\n---\nUnsubscribe any time: %s\n"
                    % (body_text.rstrip("\n"), unsub_url))
            result = mail_mod.send_mail(email, subject, body)
            if result.get("status") == "sent":
                summary["sent"] += 1
            else:
                summary["failed"] += 1
        return summary
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subject", required=True,
                        help="Subject line of the newsletter.")
    parser.add_argument("--body-file", required=True,
                        help="Path to a plain-text file with the body.")
    parser.add_argument("--send", action="store_true",
                        help="Actually send. Without it, dry-run only.")
    parser.add_argument("--limit", type=int, default=None,
                        help="Send to at most this many subscribers.")
    args = parser.parse_args(argv)
    with open(args.body_file, "r", encoding="utf-8") as handle:
        body_text = handle.read()
    summary = send_newsletter(args.subject, body_text, send=args.send,
                              limit=args.limit)
    print("newsletter: status=%s recipients=%d sent=%d failed=%d"
          % (summary["status"], summary["recipients"],
             summary["sent"], summary["failed"]))
    if summary["status"] == "disabled":
        print("newsletter: SMTP is not configured — nothing was sent.")
        return 1
    if summary["failed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
