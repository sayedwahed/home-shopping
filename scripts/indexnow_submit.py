#!/usr/bin/env python3
"""Submit store URLs to search engines via IndexNow (free, instant).

IndexNow (indexnow.org) is the free protocol Bing, DuckDuckGo, Yahoo
and Yandex use for instant indexing: instead of waiting for a crawler
to re-read the sitemap, the store tells the engines directly whenever
a page is created or changed. Google does NOT consume IndexNow, so
this complements (never replaces) the Google Search Console sitemap +
Request Indexing flow.

How it works:
  * A public key file lives at https://<host>/<key>.txt (served by a
    Flask route in app.py, same pattern as the TikTok verification
    file). The key is a public verification token, NOT a secret.
  * This script POSTs {"host", "key", "keyLocation", "urlList"} to
    the IndexNow endpoint. HTTP 200/202 = accepted. Two endpoints
    are tried in order (api.indexnow.org, then www.bing.com/indexnow)
    because the first can return Bing's generic outage page while
    the second accepts the same payload. URLs are sent in chunks
    of 10,000 (the protocol limit); the store has ~136, so one
    request covers everything.
  * Modes: --sitemap fetches the LIVE sitemap and submits every URL
    (catch-up: everything live right now); --urls submits explicit
    URLs (used by the finder hook for newly added products);
    --products builds URLs from data/products.json.
  * Best-effort by design: any network/API failure prints a warning
    and exits non-zero, but callers (the finder hook) must never fail
    their run because of it.

Usage:
    python scripts/indexnow_submit.py --sitemap
    python scripts/indexnow_submit.py --urls https://.../product/x ...
    python scripts/indexnow_submit.py --products [data/products.json]
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HOST = "home-shopping-opal.vercel.app"
BASE = "https://" + HOST
# Public verification key (not a secret): the same value is served at
# https://home-shopping-opal.vercel.app/<KEY>.txt by app.py.
KEY = "05471208ef0cb88a9f51039d90a5d292"
KEY_LOCATION = "%s/%s.txt" % (BASE, KEY)
# Both IndexNow endpoints accept the same payload. api.indexnow.org
# is tried first; www.bing.com/indexnow is the fallback — on
# 2026-12-02 the first returned Bing's generic outage page (HTTP 400)
# while the second accepted the identical submission (HTTP 202).
API_URL = "https://api.indexnow.org/indexnow.json"
API_URLS = (API_URL, "https://www.bing.com/indexnow")
ACCEPTED_STATUSES = (200, 202)
MAX_URLS_PER_REQUEST = 10000
_SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def build_payload(urls):
    """IndexNow request body for one chunk of URLs."""
    return {
        "host": HOST,
        "key": KEY,
        "keyLocation": KEY_LOCATION,
        "urlList": list(urls),
    }


def submit_urls(urls, opener=None):
    """Submit URLs to IndexNow. Returns (ok, status, detail).

    `opener` is injectable for tests (defaults to urlopen). Each
    chunk is POSTed to the IndexNow endpoints in order until one
    accepts it (HTTP 200 or 202); a chunk is accepted only then.
    Anything else (400 bad key/URL, 403 key file missing, 429 too
    many) fails that chunk. An empty list is a no-op success.
    """
    urls = [u for u in dict.fromkeys(urls) if u]
    if not urls:
        return True, 200, "nothing to submit"
    opener = opener or urllib.request.urlopen
    last_status = 200
    for start in range(0, len(urls), MAX_URLS_PER_REQUEST):
        chunk = urls[start:start + MAX_URLS_PER_REQUEST]
        body = json.dumps(build_payload(chunk)).encode("utf-8")
        accepted = False
        last = (False, 0, "no endpoint tried")
        for api_url in API_URLS:
            req = urllib.request.Request(
                api_url, data=body,
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST")
            try:
                with opener(req) as resp:
                    status = resp.status
                    detail = resp.read().decode("utf-8", "replace")[:200]
            except urllib.error.HTTPError as exc:
                last = (False, exc.code,
                        exc.read().decode("utf-8", "replace")[:200])
                continue
            except urllib.error.URLError as exc:
                last = (False, 0, "network error: %s" % exc.reason)
                continue
            if status in ACCEPTED_STATUSES:
                last_status = status
                accepted = True
                break
            last = (False, status, detail)
        if not accepted:
            return last
    return True, last_status, "submitted %d URL(s)" % len(urls)


def urls_from_sitemap(xml_text):
    """All <loc> URLs from a sitemap.xml document."""
    root = ET.fromstring(xml_text)
    return [el.text.strip() for el in root.findall("sm:url/sm:loc", _SITEMAP_NS)
            if el.text and el.text.strip()]


def fetch_sitemap(sitemap_url):
    """Download a sitemap.xml and return its text."""
    req = urllib.request.Request(
        sitemap_url, headers={"User-Agent": "HomeShopping-IndexNow/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def product_urls(products_path, base=BASE):
    """Store URLs built from data/products.json: home, /deals, products.

    Category pages are covered by the --sitemap mode; this mode is
    for the finder hook's catch-up and only needs the pages that
    change when products are added.
    """
    with open(products_path, encoding="utf-8") as f:
        data = json.load(f)
    urls = [base + "/", base + "/deals"]
    for p in data.get("products", []):
        pid = (p.get("id") or "").strip()
        if pid:
            urls.append("%s/product/%s" % (base, pid))
    return urls


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--sitemap", nargs="?", const=BASE + "/sitemap.xml",
                       metavar="URL",
                       help="fetch this sitemap and submit every URL "
                            "(default: the live store sitemap)")
    group.add_argument("--urls", nargs="+", metavar="URL",
                       help="submit these explicit URLs")
    group.add_argument("--products", nargs="?", const="data/products.json",
                       metavar="PATH",
                       help="build URLs from data/products.json")
    args = parser.parse_args(argv)

    if args.sitemap:
        print("Fetching sitemap %s ..." % args.sitemap)
        try:
            urls = urls_from_sitemap(fetch_sitemap(args.sitemap))
        except Exception as exc:  # noqa: BLE001 - report and exit non-zero
            print("ERROR: could not fetch sitemap: %s" % exc)
            return 2
    elif args.urls:
        urls = args.urls
    else:
        try:
            urls = product_urls(args.products)
        except Exception as exc:  # noqa: BLE001 - report and exit non-zero
            print("ERROR: could not read %s: %s" % (args.products, exc))
            return 2

    print("Submitting %d URL(s) to IndexNow (%s) ..." % (len(urls), HOST))
    ok, status, detail = submit_urls(urls)
    print("IndexNow: HTTP %s — %s" % (status, detail))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
