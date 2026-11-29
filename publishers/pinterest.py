"""Pinterest API v5 client for the Home Shopping auto-publish pipeline.

Auth: OAuth 2.0 with the scopes the playbook lists (see
~/workspace/goals/home-shopping-store-development/hidden_files/
pinterest-clone-playbook.md section 11):

    boards:read, boards:write, pins:read, pins:write

Token endpoint (Pinterest's documented form-post flow):
    POST https://api.pinterest.com/v5/oauth/token
    grant_type=authorization_code|refresh_token
    + client_id, client_secret, code|refresh_token, redirect_uri
Access tokens last 30 days; continuous refresh tokens 60 days
(refresh at least every 60 days or re-authorise).

Creating a pin:
    POST https://api.pinterest.com/v5/pins
    {"board_id": ..., "title": ..., "description": ...,
     "link": ..., "media_source": {"source_type": "image_url",
                                   "url": ...}}
The API takes the destination link and the image URL as SEPARATE
fields — unlike the Pinterest web UI's "Save from URL", which locks
the destination to the image URL and earns no commission (learned
2026-11-29). That is why the API, not the web UI, is the route for
automatic publishing.

Updating a pin:
    PATCH https://api.pinterest.com/v5/pins/{pin_id}
    {"title": ..., "description": ...}
Pinterest lets you change a pin's title, description and board
after creation — but NEVER its link or its image. That is exactly
what the price sync needs: pins live for months/years while
AliExpress prices move, so scripts/sync_pin_prices.py re-renders
the title/description from the CURRENT store price and PATCHes
them. The pin keeps its original destination link and image, so
the affiliate commission path is untouched.

Access levels (playbook section 11): every new developer app starts
on Trial access — 1,000 requests/day, 300 writes/day, but pins are
sandbox entities visible only to our own account (building/testing
only). Standard access (real public publishing, 100 writes/minute)
needs a screen recording of the OAuth flow submitted to Pinterest
for review. This module works against either level; the level is a
property of the app/token, not of this code.

Secrets come ONLY from the environment, never from files:
    PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID
The one-time OAuth setup that mints tokens (mirroring
scripts/blogger_auth.py) is scripts/pinterest_auth.py.

Standard library only — no new dependencies (the GitHub Actions
workflow does not pip-install requirements).
"""

import json
import urllib.error
import urllib.parse
import urllib.request

SCOPES = ["boards:read", "boards:write", "pins:read", "pins:write"]
SCOPE_STRING = ",".join(SCOPES)
AUTH_URL = "https://www.pinterest.com/oauth/"
TOKEN_URL = "https://api.pinterest.com/v5/oauth/token"
API_BASE = "https://api.pinterest.com/v5"

TIMEOUT = 30

# Pinterest API v5 hard limits (playbook section 11 / sections 3-4).
MAX_TITLE = 100
MAX_DESCRIPTION = 800
MAX_LINK = 2048


class PinterestApiError(Exception):
    """A Pinterest API call failed. Carries the exact error."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.message = message
        self.status = status

    def __str__(self):
        if self.status:
            return "Pinterest API error (HTTP %s): %s" % (self.status,
                                                          self.message)
        return "Pinterest API error: %s" % self.message


def _post_json(url, payload, headers=None, timeout=TIMEOUT):
    """POST a JSON body, return the parsed JSON response.

    Raises PinterestApiError with Pinterest's exact error message on
    any non-2xx response or transport failure. Pinterest error
    bodies look like {"code": 400, "message": "..."}.
    """
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001 - fall back to the HTTP reason
            raise PinterestApiError(exc.reason, status=exc.code) from exc
        message = body.get("message") or str(body) or exc.reason
        raise PinterestApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise PinterestApiError("network error: %s" % exc.reason) from exc


def _patch_json(url, payload, headers=None, timeout=TIMEOUT):
    """PATCH a JSON body, return the parsed JSON response.

    Same error handling as _post_json: PinterestApiError with
    Pinterest's exact error message on any non-2xx response or
    transport failure.
    """
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="PATCH")
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001 - fall back to the HTTP reason
            raise PinterestApiError(exc.reason, status=exc.code) from exc
        message = body.get("message") or str(body) or exc.reason
        raise PinterestApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise PinterestApiError("network error: %s" % exc.reason) from exc


def _post_form(url, fields, timeout=TIMEOUT):
    """POST urlencoded form fields, return the parsed JSON response."""
    data = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    request.add_header("Content-Type",
                       "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            message = body.get("error_description") or body.get("message") \
                or body.get("error") or str(body) or exc.reason
        except Exception:  # noqa: BLE001 - fall back to the HTTP reason
            message = exc.reason
        raise PinterestApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise PinterestApiError("network error: %s" % exc.reason) from exc


def exchange_refresh_token(client_id, client_secret, refresh_token,
                           timeout=TIMEOUT):
    """Trade a refresh token for a short-lived access token.

    Returns the access token string. Raises PinterestApiError on
    failure (e.g. invalid_grant when the refresh token expired —
    Pinterest refresh tokens last 60 days — or was revoked).
    """
    result = _post_form(TOKEN_URL, {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
    }, timeout=timeout)
    token = result.get("access_token")
    if not token:
        raise PinterestApiError(
            "token endpoint returned no access_token: %s" % result)
    return token


def exchange_code(client_id, client_secret, code, redirect_uri,
                  timeout=TIMEOUT):
    """Trade a one-time authorisation code for tokens (auth helper).

    Returns the full token response dict (access_token, refresh_token,
    expires_in, ...). The caller prints ONLY the refresh token.
    """
    result = _post_form(TOKEN_URL, {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "redirect_uri": redirect_uri,
    }, timeout=timeout)
    if not result.get("access_token"):
        raise PinterestApiError(
            "token endpoint returned no access_token: %s" % result)
    return result


def create_pin(access_token, board_id, title, description, link,
               image_url, timeout=TIMEOUT):
    """Create one pin. Returns (pin_id, pin_url).

    Raises PinterestApiError with Pinterest's exact error on failure
    (400 bad request, 401 expired/invalid token, 429 rate limit).
    The pin URL is built from the returned id — Pinterest's API
    response carries the id, not the URL.
    """
    if not title or len(title) > MAX_TITLE:
        raise PinterestApiError(
            "title must be 1-%d characters (got %d)"
            % (MAX_TITLE, len(title or "")))
    if description is None or len(description) > MAX_DESCRIPTION:
        raise PinterestApiError(
            "description must be at most %d characters (got %d)"
            % (MAX_DESCRIPTION, len(description or "")))
    if not link or len(link) > MAX_LINK:
        raise PinterestApiError(
            "link must be 1-%d characters (got %d)"
            % (MAX_LINK, len(link or "")))
    if not (image_url or "").strip().startswith("https://"):
        raise PinterestApiError(
            "image_url must be an https URL (got %r)" % (image_url,))
    payload = {
        "board_id": str(board_id),
        "title": title,
        "description": description,
        "link": link,
        "media_source": {"source_type": "image_url", "url": image_url},
    }
    result = _post_json(
        "%s/pins" % API_BASE,
        payload,
        headers={"Authorization": "Bearer %s" % access_token},
        timeout=timeout,
    )
    pin_id = result.get("id")
    if not pin_id:
        raise PinterestApiError(
            "create pin returned no id: %s" % result)
    return pin_id, "https://www.pinterest.com/pin/%s/" % pin_id


def update_pin(access_token, pin_id, title, description, timeout=TIMEOUT):
    """Update one pin's title and description. Returns the pin id.

    PATCH https://api.pinterest.com/v5/pins/{pin_id} with ONLY
    {"title": ..., "description": ...}. Pinterest does NOT allow
    changing a pin's link or image after creation — this function
    never sends them, so the pin keeps its original affiliate
    destination and image. Same validation and error handling as
    create_pin (400 bad request, 401 expired/invalid token, 429
    rate limit, all as PinterestApiError with the exact message).
    """
    if not title or len(title) > MAX_TITLE:
        raise PinterestApiError(
            "title must be 1-%d characters (got %d)"
            % (MAX_TITLE, len(title or "")))
    if description is None or len(description) > MAX_DESCRIPTION:
        raise PinterestApiError(
            "description must be at most %d characters (got %d)"
            % (MAX_DESCRIPTION, len(description or "")))
    payload = {"title": title, "description": description}
    result = _patch_json(
        "%s/pins/%s" % (API_BASE, pin_id),
        payload,
        headers={"Authorization": "Bearer %s" % access_token},
        timeout=timeout,
    )
    return result.get("id") or str(pin_id)
