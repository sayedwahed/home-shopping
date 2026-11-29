#!/usr/bin/env python3
"""One-time Pinterest OAuth helper — mints the refresh token for the
auto-publish pipeline. RUN ONCE, on the owner's own computer, then
never again (unless the token is revoked).

WHAT IT DOES (and does NOT do):
* Builds the Pinterest sign-in URL for YOUR account; you open it,
  sign in as wahedsayed21@gmail.com and click Allow.
* You paste the one-time code back here; the helper exchanges it
  for tokens and prints ONLY the refresh token. Copy it into GitHub
  Secrets as PINTEREST_REFRESH_TOKEN.
* It NEVER prints the client secret and NEVER writes any secret to
  a file. The client ID/secret come from the environment or the
  command line each time you run it — they are not stored anywhere
  by this script.
* --list-boards prints your boards (id + name) so you can pick the
  board ID for PINTEREST_BOARD_ID.

WHY MANUAL ONLY: Pinterest redirect URIs must be https (or a
custom scheme) — http://127.0.0.1 loopback capture, like the
Blogger helper uses, is not accepted. So the flow is: open the
printed URL, Allow, copy the ?code= value out of the address bar
of the page you land on (the store homepage loads; the code sits
in its URL), paste it here.

ONE-TIME SETUP (do these first, in this order):
1. Wait for Pinterest to approve Trial access for the "Home
   Shopping" developer app (App ID 1646402). You get an email.
   Until Trial is approved, the redirect URI field and the App
   Secret are locked by Pinterest itself.
2. developers.pinterest.com -> My apps -> Home Shopping ->
   Configure: save the redirect URI
   https://home-shopping-opal.vercel.app/ and copy the App Secret
   (shown once — if you lose it, regenerate it). Never paste the
   secret into chat or a file.
3. Run this helper:
       PINTEREST_CLIENT_ID=1646402 \\
       PINTEREST_CLIENT_SECRET=<your app secret> \\
       python scripts/pinterest_auth.py
   Or: python scripts/pinterest_auth.py --client-id ... (the secret
   will be asked for without echoing it).
   - Open the printed URL, sign in as wahedsayed21@gmail.com,
     click Allow for boards/pins access.
   - Paste the code from the redirect URL when asked.
   - The helper prints the refresh token. With --list-boards it
     also prints your board IDs.
4. GitHub -> sayedwahed/home-shopping -> Settings -> Secrets and
   variables -> Actions -> New repository secret, add:
       PINTEREST_CLIENT_ID (= 1646402),
       PINTEREST_CLIENT_SECRET,
       PINTEREST_REFRESH_TOKEN (the value printed here),
       PINTEREST_BOARD_ID (the Home Shopping Deals board id from
       --list-boards).
   The daily workflow then publishes the top 5 unpinned products
   automatically. Treat these values like passwords — never put
   them in chat, files, or the repo.

TOKEN LIFETIMES: Pinterest access tokens last 30 days; the
refresh token lasts 60 days and must be used at least once in
that window. The publish script (scripts/publish_top_pins.py)
refreshes the access token on every run, so the stored refresh
token stays alive as long as the daily workflow keeps running.
If the workflow ever stops for 60+ days, re-run this helper.
"""

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from publishers.pinterest import (  # noqa: E402
    AUTH_URL, SCOPE_STRING, PinterestApiError, exchange_code)

APP_ID = "1646402"
DEFAULT_REDIRECT_URI = "https://home-shopping-opal.vercel.app/"
API_BASE = "https://api.pinterest.com/v5"


def build_auth_url(client_id, redirect_uri):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE_STRING,
        "state": "home-shopping-setup",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def list_boards(access_token):
    """GET /v5/boards — print id + name for every board."""
    request = urllib.request.Request("%s/boards" % API_BASE)
    request.add_header("Authorization", "Bearer %s" % access_token)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            message = body.get("message") or str(body)
        except Exception:  # noqa: BLE001 - fall back to the HTTP reason
            message = exc.reason
        print("ERROR listing boards (HTTP %s): %s" % (exc.code, message))
        return 2
    except urllib.error.URLError as exc:
        print("ERROR listing boards: network error: %s" % exc.reason)
        return 2
    items = data.get("items", [])
    if not items:
        print("No boards found on this account.")
        return 0
    print("\n=== YOUR BOARDS (use the id as PINTEREST_BOARD_ID) ===")
    for board in items:
        print("  %s  %s" % (board.get("id"), board.get("name")))
    print("=========================================================")
    return 0


def exchange_and_print(client_id, client_secret, code, redirect_uri,
                       show_boards):
    try:
        result = exchange_code(client_id, client_secret, code,
                               redirect_uri)
    except PinterestApiError as exc:
        print("ERROR exchanging the code: %s" % exc)
        return 2
    refresh_token = result.get("refresh_token")
    if not refresh_token:
        print("ERROR: Pinterest returned no refresh token. Re-run and "
              "approve again.")
        return 2
    print("\n=== PINTEREST REFRESH TOKEN (store it as a GitHub secret) ===")
    print("PINTEREST_REFRESH_TOKEN=%s" % refresh_token)
    print("==============================================================")
    print("Add these four GitHub secrets to sayedwahed/home-shopping:")
    print("  PINTEREST_CLIENT_ID=%s," % client_id)
    print("  PINTEREST_CLIENT_SECRET,")
    print("  PINTEREST_REFRESH_TOKEN (the value above),")
    print("  PINTEREST_BOARD_ID (from --list-boards).")
    print("Never paste the refresh token or the client secret into "
          "chat or a file.")
    if show_boards:
        return list_boards(result.get("access_token"))
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="One-time Pinterest OAuth helper (mints a refresh "
                    "token).")
    parser.add_argument("--client-id", default=None,
                        help="OAuth client ID (or PINTEREST_CLIENT_ID).")
    parser.add_argument("--client-secret", default=None,
                        help="OAuth client secret (or "
                             "PINTEREST_CLIENT_SECRET; prompted securely "
                             "if omitted).")
    parser.add_argument("--redirect-uri", default=DEFAULT_REDIRECT_URI,
                        help="Redirect URI saved in the Pinterest app "
                             "(default: the store URL).")
    parser.add_argument("--list-boards", action="store_true",
                        help="After exchanging, also list your boards "
                             "with their IDs.")
    args = parser.parse_args()

    client_id = args.client_id or os.environ.get("PINTEREST_CLIENT_ID")
    client_secret = (args.client_secret
                     or os.environ.get("PINTEREST_CLIENT_SECRET"))
    if not client_id:
        print("ERROR: no client ID. Set PINTEREST_CLIENT_ID or pass "
              "--client-id.")
        return 2
    if not client_secret:
        # getpass does not echo; the secret never appears on screen.
        client_secret = getpass.getpass(
            "Pinterest OAuth client secret (not echoed): ").strip()
    if not client_secret:
        print("ERROR: no client secret given.")
        return 2

    url = build_auth_url(client_id, args.redirect_uri)
    print("Open this URL in your browser, sign in as "
          "wahedsayed21@gmail.com and click Allow:")
    print(url)
    print("Pinterest will redirect to %s?code=... — copy the code "
          "out of the address bar." % args.redirect_uri)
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
                              args.redirect_uri, args.list_boards)


if __name__ == "__main__":
    sys.exit(main())
