"""Blogger API v3 client for the Home Shopping auto-publish pipeline.

Auth (confirmed from the official docs — see below): a plain API key
only reads PUBLIC Blogger data. Writing a post requires OAuth 2.0
with the blogger scope:

    https://developers.google.com/blogger/docs/3.0/using
      "Requests for public data can use an API key or OAuth 2.0 token,
       while requests for private user data must be authorized with an
       OAuth 2.0 token."
      "If the request requires authorization (such as a request for an
       individual's private data), then the application must provide an
       OAuth 2.0 token with the request."
      "Your application must use OAuth 2.0 to authorize requests. No
       other authorization protocols are supported."
    Scope: https://www.googleapis.com/auth/blogger
    Adding a post: "POST https://www.googleapis.com/blogger/v3/blogs/
    blogId/posts/ ... Authorization: /* OAuth 2.0 token here */ ...
    You must be authenticated to create a post."

So this module uses the refresh-token flow: the daily workflow
exchanges the stored refresh token for a short-lived access token
and POSTs the new post with it. Secrets come ONLY from the
environment, never from files:

    BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,
    BLOGGER_REFRESH_TOKEN, BLOGGER_BLOG_ID

The one-time setup that mints the refresh token is
scripts/blogger_auth.py (run once on the owner's own computer).

Standard library only — no new dependencies (the GitHub Actions
workflow does not pip-install requirements).
"""

import json
import urllib.error
import urllib.parse
import urllib.request

SCOPE = "https://www.googleapis.com/auth/blogger"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://www.googleapis.com/blogger/v3"

TIMEOUT = 30


class BloggerApiError(Exception):
    """A Blogger/Google API call failed. Carries the exact error."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.message = message
        self.status = status

    def __str__(self):
        if self.status:
            return "Blogger API error (HTTP %s): %s" % (self.status,
                                                        self.message)
        return "Blogger API error: %s" % self.message


def _post_json(url, payload, headers=None, timeout=TIMEOUT):
    """POST a JSON body, return the parsed JSON response.

    Raises BloggerApiError with Google's exact error message on any
    non-2xx response or transport failure.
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
            raise BloggerApiError(exc.reason, status=exc.code) from exc
        # Blogger's insert errors carry error as a dict, but be
        # robust to a string (see _post_form: a string .get() raised
        # AttributeError and masked the real reason).
        err = body.get("error", {})
        if isinstance(err, str):
            message = err or exc.reason
            details = []
        else:
            message = err.get("message") or str(err) or exc.reason
            # Google's 400s carry the real reason in error.errors[]
            # (e.g. which field is invalid); "Bad Request" alone hides it.
            details = err.get("errors") or []
        bits = []
        for d in details:
            if isinstance(d, dict):
                bits.append("%s: %s" % (d.get("reason", "?"),
                                        d.get("message", "")))
        if bits:
            message = "%s [%s]" % (message, "; ".join(bits))
        raise BloggerApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise BloggerApiError("network error: %s" % exc.reason) from exc


def _put_json(url, payload, headers=None, timeout=TIMEOUT):
    """PUT a JSON body, return the parsed JSON response.

    Same error handling as _post_json: BloggerApiError with
    Google's exact error message on any non-2xx response or
    transport failure.
    """
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="PUT")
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
            raise BloggerApiError(exc.reason, status=exc.code) from exc
        # Same robustness as _post_json: error may be a dict or a
        # string; never crash on a string .get().
        err = body.get("error", {})
        if isinstance(err, str):
            message = err or exc.reason
            details = []
        else:
            message = err.get("message") or str(err) or exc.reason
            details = err.get("errors") or []
        bits = []
        for d in details:
            if isinstance(d, dict):
                bits.append("%s: %s" % (d.get("reason", "?"),
                                        d.get("message", "")))
        if bits:
            message = "%s [%s]" % (message, "; ".join(bits))
        raise BloggerApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise BloggerApiError("network error: %s" % exc.reason) from exc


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
        except Exception:  # noqa: BLE001 - fall back to the HTTP reason
            raise BloggerApiError(exc.reason, status=exc.code) from exc
        # Google's token endpoint returns {"error": "invalid_grant",
        # "error_description": "..."} — error is a STRING, not a
        # dict. The old code called err.get(...) on that string,
        # which raised AttributeError and masked EVERY token failure
        # (invalid_grant / invalid_client) as the bare HTTP reason
        # ("Bad Request") — so 9 runs failed with an identical
        # message and the log could never tell a token failure from
        # an insert failure (runs #1-#9, 2026-11-29). Surface the
        # real reason.
        err = body.get("error", {})
        if isinstance(err, str):
            # The error CODE is the informative part ("invalid_grant",
            # "invalid_client", ...). Google's error_description for
            # token failures is literally "Bad Request" — useless on
            # its own, so it is only appended when it says more.
            message = err
            desc = body.get("error_description")
            if desc and desc not in (err, "Bad Request"):
                message = "%s: %s" % (err, desc)
            message = message or exc.reason
        else:
            message = (err.get("error_description")
                       or err.get("error") or str(err) or exc.reason)
        raise BloggerApiError(message, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise BloggerApiError("network error: %s" % exc.reason) from exc


def exchange_refresh_token(client_id, client_secret, refresh_token,
                           timeout=TIMEOUT):
    """Trade a refresh token for a short-lived access token.

    Returns the access token string. Raises BloggerApiError on failure
    (e.g. invalid_grant when the refresh token expired or was revoked).
    """
    result = _post_form(TOKEN_URL, {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
    }, timeout=timeout)
    token = result.get("access_token")
    if not token:
        raise BloggerApiError(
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
        raise BloggerApiError(
            "token endpoint returned no access_token: %s" % result)
    return result


def insert_post(blog_id, access_token, title, content, labels=None,
                timeout=TIMEOUT):
    """Insert (publish) one post. Returns (post_id, post_url).

    Raises BloggerApiError with Google's exact error on failure.
    """
    payload = {
        "kind": "blogger#post",
        "blog": {"id": str(blog_id)},
        "title": title,
        "content": content,
    }
    if labels:
        payload["labels"] = list(labels)
    result = _post_json(
        "%s/blogs/%s/posts/" % (API_BASE, blog_id),
        payload,
        headers={"Authorization": "Bearer %s" % access_token},
        timeout=timeout,
    )
    post_id = result.get("id")
    post_url = result.get("url")
    if not post_id or not post_url:
        raise BloggerApiError(
            "insert returned no post id/url: %s" % result)
    return post_id, post_url


def update_post(blog_id, access_token, post_id, title, content,
                labels=None, timeout=TIMEOUT):
    """Update (replace) one post. Returns (post_id, post_url).

    PUT https://www.googleapis.com/blogger/v3/blogs/{blog_id}/
    posts/{post_id} with the FULL post resource (kind, blog,
    title, content, labels). A PUT replaces the whole post, so
    the caller must send the complete rebuilt post — see
    scripts/sync_blog_prices.py, which rebuilds with build_post()
    from scripts/publish_top_products.py. The post keeps its id,
    URL and published date; only its content changes.
    Raises BloggerApiError with Google's exact error on failure.
    """
    payload = {
        "kind": "blogger#post",
        "blog": {"id": str(blog_id)},
        "title": title,
        "content": content,
    }
    if labels:
        payload["labels"] = list(labels)
    result = _put_json(
        "%s/blogs/%s/posts/%s" % (API_BASE, blog_id, post_id),
        payload,
        headers={"Authorization": "Bearer %s" % access_token},
        timeout=timeout,
    )
    new_id = result.get("id")
    post_url = result.get("url")
    if not new_id or not post_url:
        raise BloggerApiError(
            "update returned no post id/url: %s" % result)
    return new_id, post_url
