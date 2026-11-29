#!/usr/bin/env python3
"""Cross-domain canonical base for the Home Shopping store.

The same store runs on three hosts:

  * Vercel https://home-shopping-opal.vercel.app/ — the main store,
    verified in Google Search Console, sitemap submitted.
  * PythonAnywhere https://sayedwahed.pythonanywhere.com/ — the
    ops/admin host, fully functional.
  * GitHub Pages https://sayedwahed.github.io/home-shopping/ — a stale
    static copy (single page, 3 products).

All three used to self-canonicalize, so Google treated them as three
separate stores and split the ranking signals. The rule: a request
served from a pythonanywhere.com host emits Vercel URLs for the
canonical link, og:url and JSON-LD "url" fields, so Google
consolidates everything on the main store. Every other host
(Vercel itself, localhost/dev) self-canonicalizes.

Pure stdlib, no Flask/DB imports, so it is unit-testable in-process.
"""

CANONICAL_HOST = "home-shopping-opal.vercel.app"
CANONICAL_BASE = "https://" + CANONICAL_HOST


def canonical_base_for(host, base_url):
    """Base URL for canonical / og:url / JSON-LD links.

    `host` is the request host (may include a port and any casing);
    `base_url` is the site's own base URL (BASE_URL env or url_root).
    """
    h = (host or "").split(":")[0].strip().lower()
    if h.endswith(".pythonanywhere.com"):
        return CANONICAL_BASE
    return base_url
