#!/usr/bin/env python3
"""One-time Blogger OAuth helper — mints the refresh token for the
auto-publish pipeline. RUN ONCE, on the owner's own computer, then
never again (unless the token is revoked).

WHAT IT DOES (and does NOT do):
* Opens Google's sign-in page for YOUR account; you click Allow.
* Exchanges the one-time code for tokens and prints ONLY the
  refresh token. Copy it into GitHub Secrets as BLOGGER_REFRESH_TOKEN.
* It NEVER prints the client secret and NEVER writes any secret to
  a file. The client ID/secret come from the environment or the
  command line each time you run it — they are not stored anywhere
  by this script.

ONE-TIME SETUP (do these first, in this order):
1. Google Cloud Console (console.cloud.google.com), signed in as
   wahedsayed21@gmail.com — create a project (e.g. "Home Shopping")
   or select an existing one.
2. APIs & Services -> Library -> search "Blogger API v3" -> Enable.
3. APIs & Services -> OAuth consent screen (Google Auth Platform):
   - User type: External. App name: "Home Shopping". Support email:
     your own address.
   - IMPORTANT — publish the app BEFORE running this helper:
     Audience -> Publishing status -> Publish app ("In production").
     While the app is in Testing, Google expires every refresh token
     after 7 DAYS, and tokens minted in Testing keep that 7-day clock
     even after you publish later — so publish FIRST, then run this
     helper. (If the console offers a "Personal" single-user mode,
     that also avoids the 7-day expiry.)
   - Data Access -> add the scope https://www.googleapis.com/auth/blogger
     (the Blogger API needs this scope to create posts).
4. APIs & Services -> Credentials -> Create credentials -> OAuth
   client ID -> application type "Desktop app" -> Create.
   - COPY the Client ID and the Client secret NOW. Google shows the
     client secret only once — if you lose it, delete the client and
     create a new one. Never paste the secret into chat or a file.
5. Run this helper:
       BLOGGER_CLIENT_ID=<your client id> \\
       BLOGGER_CLIENT_SECRET=<your client secret> \\
       python scripts/blogger_auth.py
   Or: python scripts/blogger_auth.py --client-id ... (the secret
   will be asked for without echoing it).
   - A Google sign-in page opens in your browser: sign in as
     wahedsayed21@gmail.com and click Allow for the Blogger access.
   - The helper catches the code on http://127.0.0.1 and prints the
     refresh token. If the browser cannot reach the local address,
     re-run with --manual and paste the code yourself.
6. GitHub -> sayedwahed/home-shopping -> Settings -> Secrets and
   variables -> Actions -> New repository secret, add all four:
       BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,
       BLOGGER_REFRESH_TOKEN, BLOGGER_BLOG_ID (= 4491922013386524706)
   The daily workflow then publishes the top 3 new products
   automatically. Treat these values like passwords — never put
   them in chat, files, or the repo.

If the helper prints a warning that the token response includes a
refresh_token_expires_in countdown, you minted the token while the
app was still in Testing: publish the app (step 3), delete the
OAuth client, create a new one, and run the helper again.
"""

import argparse
import getpass
import json
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from publishers.blogger import (  # noqa: E402
    AUTH_URL, SCOPE, TOKEN_URL, BloggerApiError, exchange_code)

BLOG_ID = "4491922013386524706"


def build_auth_url(client_id, redirect_uri):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_and_print(client_id, client_secret, code, redirect_uri):
    try:
        result = exchange_code(client_id, client_secret, code,
                               redirect_uri)
    except BloggerApiError as exc:
        print("ERROR exchanging the code: %s" % exc)
        return 2
    refresh_token = result.get("refresh_token")
    if not refresh_token:
        print("ERROR: Google returned no refresh token. This usually "
              "means access_type=offline was not honoured — re-run "
              "with prompt=consent (the default) and approve again.")
        return 2
    if result.get("refresh_token_expires_in"):
        print("WARNING: the token response includes "
              "refresh_token_expires_in=%s — this token was minted "
              "while the app was in Testing and will expire. Publish "
              "the app to Production first (see step 3 in the "
              "docstring), delete the OAuth client, create a new one, "
              "and run this helper again."
              % result["refresh_token_expires_in"])
    print("\n=== BLOGGER REFRESH TOKEN (store it as a GitHub secret) ===")
    print("BLOGGER_REFRESH_TOKEN=%s" % refresh_token)
    print("=============================================================")
    print("Add these four GitHub secrets to sayedwahed/home-shopping:")
    print("  BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,")
    print("  BLOGGER_REFRESH_TOKEN (the value above),")
    print("  BLOGGER_BLOG_ID=%s" % BLOG_ID)
    print("Never paste the refresh token or the client secret into "
          "chat or a file.")
    return 0


def run_local_server(client_id, client_secret):
    """Loopback capture: open the consent page, catch ?code= locally."""
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler naming
            query = urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query)
            received["code"] = query.get("code", [None])[0]
            received["error"] = query.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                "<html><body><h1>Done - you can close this tab.</h1>"
                "<p>Return to the terminal.</p></body></html>"
                .encode("utf-8"))
            threading.Thread(target=self.server.shutdown,
                             daemon=True).start()

        def log_message(self, *args):  # silence the access log
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    redirect_uri = "http://127.0.0.1:%d" % port
    url = build_auth_url(client_id, redirect_uri)
    print("Opening the Google sign-in page in your browser...")
    print("If it does not open, visit this URL yourself:")
    print(url)
    webbrowser.open(url)
    print("Waiting for you to sign in and click Allow...")
    server.serve_forever()
    if received.get("error"):
        print("ERROR: Google refused the authorisation: %s"
              % received["error"])
        return 2
    if not received.get("code"):
        print("ERROR: no code was received. Re-run with --manual and "
              "paste the code yourself.")
        return 2
    return exchange_and_print(client_id, client_secret,
                              received["code"], redirect_uri)


def run_manual(client_id, client_secret):
    """Manual flow: user pastes the code (or the full redirect URL)."""
    redirect_uri = "http://localhost"
    url = build_auth_url(client_id, redirect_uri)
    print("Open this URL in your browser, sign in as "
          "wahedsayed21@gmail.com and click Allow:")
    print(url)
    print("Google will redirect to http://localhost/?code=... — the "
          "page will fail to load; that is expected.")
    pasted = input("Paste the code (or the full redirect URL): ").strip()
    if "code=" in pasted:
        code = urllib.parse.parse_qs(
            urllib.parse.urlparse(pasted).query).get("code", [None])[0]
        if not code:
            code = pasted.split("code=", 1)[1].split("&")[0]
    else:
        code = pasted
    if not code:
        print("ERROR: no code given.")
        return 2
    return exchange_and_print(client_id, client_secret, code,
                              redirect_uri)


def main():
    parser = argparse.ArgumentParser(
        description="One-time Blogger OAuth helper (mints a refresh "
                    "token).")
    parser.add_argument("--client-id", default=None,
                        help="OAuth client ID (or BLOGGER_CLIENT_ID).")
    parser.add_argument("--client-secret", default=None,
                        help="OAuth client secret (or "
                             "BLOGGER_CLIENT_SECRET; prompted securely "
                             "if omitted).")
    parser.add_argument("--manual", action="store_true",
                        help="Paste the authorisation code manually "
                             "instead of the local-server capture.")
    args = parser.parse_args()

    client_id = args.client_id or os.environ.get("BLOGGER_CLIENT_ID")
    client_secret = (args.client_secret
                     or os.environ.get("BLOGGER_CLIENT_SECRET"))
    if not client_id:
        print("ERROR: no client ID. Set BLOGGER_CLIENT_ID or pass "
              "--client-id.")
        return 2
    if not client_secret:
        # getpass does not echo; the secret never appears on screen.
        client_secret = getpass.getpass(
            "Blogger OAuth client secret (not echoed): ").strip()
    if not client_secret:
        print("ERROR: no client secret given.")
        return 2

    if args.manual:
        return run_manual(client_id, client_secret)
    return run_local_server(client_id, client_secret)


if __name__ == "__main__":
    sys.exit(main())
