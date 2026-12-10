"""Home Shopping — Flask affiliate store (systems 1-23 of the spec).

Multi-language storefront (EN / FR / ES / AR, owner's decision
2026-11-28), USD-only prices — no currency conversion. Product content
is shown in the visitor's language only when the data actually has it
(Arabic fields from data/products.json); French/Spanish product content
falls back to English.

Routes:
  /                     storefront (search / category filter / sort)
  /product/<id>         product page
  /category/<slug>      category landing page (real products + ItemList)
  /faq                  frequently asked questions (+ FAQPage JSON-LD)
  /go/<id>              disclosure interstitial — shows the product, an
                        affiliate-link notice and a "Continue to AliExpress"
                        button. NO auto-redirect, NO hidden JS, NO popups.
  /go/<id>/continue     POST only: records the click (only when the button
                        is pressed) and redirects to the affiliate URL.
                        CSRF-protected + rate-limited (system 22).
  /health               {"status": "ok"}
  /sitemap.xml          dynamic sitemap (home + every product page)
  /robots.txt           allows crawling, points at the sitemap
  /manifest.json        PWA manifest (system 9)
  /sw.js                service worker — static assets only (system 9)
  /subscribe            email signup, double opt-in (system 11)
  /confirm/<token>      confirm a subscription
  /unsubscribe/<token>  one-click unsubscribe
  /api/push/subscribe   web-push opt-in (system 10)
  /api/push/unsubscribe web-push opt-out
  /api/tiktok/draft     owner-only TikTok draft upload: exchanges a fresh
                        authorization code, inits a FILE_UPLOAD video
                        publish (SELF_ONLY) and PUTs the video to TikTok.
                        No secrets are logged or stored.
  /admin                admin login (systems 7-8)
  /admin/dashboard      product count, clicks, last 20 errors
  /admin/analytics      clicks per product/day, top countries
  /admin/export/csv     anonymised clicks export (admin only)
  /admin/publish        publishers status + dry-run drafts (system 12)
  /logout               (POST) end the admin session

Every response carries security headers (CSP, HSTS, X-Frame-Options,
X-Content-Type-Options, Referrer-Policy). The session cookie is HttpOnly
with SameSite=Lax. Admin sessions are signed; "Remember me" lasts 14 days.
"""

import csv
import io
import json
import os
import sys
from collections import Counter
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

# NOTE (2026-12-09, cold-start fix): only the modules the homepage and
# common read paths need are imported here. mail, merchant_feed,
# publishers.registry and requests are imported lazily inside the routes
# that use them, so a cold serverless start skips them; `push` was an
# unused import and was removed.
import auth as admin_auth
import canonical as canonical_mod
import db as store_db
import geo
import i18n as i18n_mod
import image_utils
import pricing as pricing_mod
import security
import seo as seo_mod

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# TikTok Content Posting API (Upload mode) — used only by the
# owner-only /api/tiktok/draft helper. The redirect URI is the one
# registered in the TikTok developer app (Sandbox + Production).
# NOTE: the inbox init endpoint (not /video/init/) is the Upload
# flow: /video/init/ is Direct Post and needs the video.publish
# scope, while the inbox endpoint needs video.upload. The inbox
# init takes source_info only — no title, no privacy level; the
# creator sets those in the TikTok app when publishing the draft.
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_INBOX_INIT_URL = (
    "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/")
TIKTOK_REDIRECT_URI = "https://home-shopping-opal.vercel.app/tiktok-callback"
TIKTOK_DRAFT_MAX_VIDEO_BYTES = 100 * 1024 * 1024

# FAQ page (English, store is English-first). Every answer is true of
# this store: an affiliate storefront — buying, payment, shipping and
# returns all happen on AliExpress; prices are USD; the store earns a
# commission from AliExpress at no extra cost to the buyer. The same
# list feeds the visible page and the FAQPage JSON-LD, so the two can
# never drift apart.
FAQ_ITEMS = [
    {
        "q": "What is Home Shopping?",
        "a": ("Home Shopping is a small store of hand-picked deals from "
              "AliExpress. We search the marketplace for products with "
              "real discounts, good ratings and a lot of sales, and list "
              "only the ones we would buy ourselves."),
    },
    {
        "q": "How do I buy a product?",
        "a": ("Click \u201cBuy Now\u201d on a product, read the short "
              "disclosure, then continue to AliExpress. You complete and "
              "pay for your order on AliExpress, not on this store."),
    },
    {
        "q": "Where do products ship from?",
        "a": ("Products ship from the AliExpress sellers listed on each "
              "product page. Shipping times and costs are set by "
              "AliExpress and the seller."),
    },
    {
        "q": "What is the return policy?",
        "a": ("Returns follow AliExpress policy, including a 15-day free "
              "return window on eligible items. Returns are handled "
              "through AliExpress, not through this store."),
    },
    {
        "q": "What currency are prices in?",
        "a": ("All prices on this store are in US dollars (USD). The "
              "final price is charged on AliExpress and may vary "
              "slightly."),
    },
    {
        "q": "Is this AliExpress?",
        "a": ("No. Home Shopping is an independent store that links to "
              "products on AliExpress. Your order, payment and delivery "
              "are with AliExpress."),
    },
    {
        "q": "How does the store earn money?",
        "a": ("When you buy through our links, AliExpress pays us a "
              "small commission. It costs you nothing extra \u2014 the "
              "price you pay is the AliExpress price."),
    },
]


def rank_by_clicks(products, click_counts, limit=8):
    """Catalog products ordered by real /go click counts (Wave 3 #12).

    `products` are _apply_pricing dicts (the live catalog); `click_counts`
    is a list of (product_id, clicks) pairs (from
    store_db.clicks_per_product, already click-ordered — the helper
    re-sorts defensively so the ranking holds whatever the caller
    passes). Only products still in the catalog are returned,
    zero-click products never appear, and the row is capped at `limit`.
    Returns [] when there is no click data at all — the "Customers also
    viewed" row is then hidden entirely. Only click counts are used
    here; no click detail is ever exposed.
    """
    by_id = {p["id"]: p for p in products}
    ranked = []
    for product_id, n in sorted(click_counts, key=lambda c: -c[1]):
        if n <= 0:
            continue
        product = by_id.get(product_id)
        if product is None:
            continue
        ranked.append(product)
        if len(ranked) >= limit:
            break
    return ranked


def collection_row(products, predicate, limit=8, minimum=3):
    """One occasion-collection row (Wave 3 #16) from real products only.

    Returns the first `limit` products matching `predicate`, or [] when
    fewer than `minimum` match — the row is then skipped entirely.
    """
    row = [p for p in products if predicate(p)][:limit]
    return row if len(row) >= minimum else []


def _safe_json(resp):
    """Parsed JSON body of a requests response, or {} when it is not
    a JSON object (a non-JSON error page must never crash the caller)."""
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _tiktok_error(payload, fallback):
    """Short, credential-free error string from a TikTok API payload.

    TikTok returns errors in two shapes — the OAuth style
    {"error": "invalid_grant", "error_description": "..."} and the
    v2 API style {"error": {"code": "...", "message": "..."}}.
    Either way only the short code/message is returned, never any
    request field (no client secret, code or token can appear here).
    """
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, str):
            desc = payload.get("error_description") or ""
            text = ("TikTok error %s: %s" % (err, desc)).strip(": ")
            return text[:200] or fallback
        if isinstance(err, dict):
            code = err.get("code") or ""
            msg = err.get("message") or ""
            if code or msg:
                return ("TikTok error %s: %s" % (code, msg)).strip(": ")[:200]
    return fallback


class _LazyCsrfToken:
    """CSRF token computed only when a template actually renders it.

    Creating the token writes the Flask session, which sets a session
    cookie — and a response carrying Set-Cookie is never edge-cached.
    Most pages (product, category, info) render no form, so they must
    not pay for a token: the token is created only when a template
    renders {{ csrf_token }} (subscribe form, /go form, admin forms).
    Truthiness never creates it. The token itself is URL-safe
    (secrets.token_urlsafe), so rendering it unescaped is safe.
    """

    __slots__ = ("_token",)

    def __init__(self):
        self._token = None

    def _get(self):
        if self._token is None:
            self._token = security.get_csrf_token()
        return self._token

    def __str__(self):
        return self._get()

    def __html__(self):
        return self._get()

    def __bool__(self):
        return True


# Paths whose GET 200 responses may be edge-cached (see
# _is_edge_cacheable): public pages with no form and no per-visitor
# state. Homepage, /deals, /go, /subscribe, /confirm, /unsubscribe
# and /admin are deliberately NOT here — a cached page would carry a
# stale CSRF token and break their forms.
_EDGE_CACHEABLE_PATHS = (
    "/about",
    "/faq",
    "/privacy",
    "/terms",
    "/sitemap.xml",
    "/merchant-feed.xml",
    "/robots.txt",
    "/llms.txt",
)
_EDGE_CACHEABLE_PREFIXES = ("/product/", "/category/")


def _is_edge_cacheable(request, resp):
    """True when this response may carry an edge-cache Cache-Control.

    Only anonymous default-English GET 200s: any ?lang= choice or
    hs_lang cookie bypasses the cache (the cached variant is the
    English one), and any Set-Cookie on the response disqualifies it
    (a session cookie means the page was personalised).

    Deliberately NO `Vary: Cookie` header on the cached response:
    Vercel's CDN does not cache responses that vary on Cookie at all
    (docs: "a Vary on Cookie isn't cacheable"; since 2026-09-30 such
    responses are served MISS with reason vary_key_denied:cookie and
    never stored — measured live Dec 3). The residual risk is small:
    a visitor who previously chose a non-English language and then
    opens a plain product URL may see the cached English page for up
    to 1h; every ?lang= link (including the header language switcher)
    bypasses the cache and renders the right language, so it
    self-heals on the next language click.
    """
    if request.method != "GET" or resp.status_code != 200:
        return False
    if "lang" in request.args:
        return False
    if i18n_mod.COOKIE in request.cookies:
        return False
    if "Set-Cookie" in resp.headers:
        return False
    path = request.path
    if path in _EDGE_CACHEABLE_PATHS:
        return True
    return any(path.startswith(p) for p in _EDGE_CACHEABLE_PREFIXES)


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get(
        "SECRET_KEY", "dev-only-change-me-in-production"
    )
    # Session cookie: HttpOnly + SameSite=Lax (spec system 1).
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    )
    app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 14  # 14 days
    # Template helper (system 16): serve the optimized local copy of a
    # product image when one exists, else the original remote URL.
    app.jinja_env.globals["optimized_image"] = image_utils.optimized_url

    @app.before_request
    def _before_request():
        _ensure_seed()
        g.db = store_db.connect()
        # UI language: ?lang= wins, then the hs_lang cookie, else English.
        g.lang, g.lang_from_param = i18n_mod.resolve_locale(request)
        # Country: never touch the session here. We used to ask
        # ip-api.com for the country on every new session — up to +2s
        # on a first page view, and it forced a session cookie onto
        # every first response, which blocks edge caching. The country
        # is only ever an analytics tag on recorded clicks, and
        # nothing on a plain page view needs it — so no lookup happens
        # here any more. And not even a session READ: merely reading
        # the session marks it accessed, and Flask then adds
        # `Vary: Cookie` to the response — which Vercel refuses to
        # cache at all (measured live Dec 3). Clicks keep whatever
        # country the session already has, else NULL (see
        # go_continue). Privacy page updated to match (2026-12-03).
        g.locale = geo.active_locale()
        g.country = geo.DEFAULT_COUNTRY

    @app.context_processor
    def _inject_categories():
        # Wave 3 #13: the header category nav + mega menu need the
        # category list on EVERY page, not just the homepage (index()
        # used to be the only route passing `categories`). Cheap
        # DISTINCT query; empty list if no DB is attached.
        # Same pattern for max_discount: the announcement bar (base.html)
        # and hero eyebrow (index.html) show "up to N% off" on EVERY
        # page, so the live maximum must be available in every template
        # context — not only on the homepage, where index() passes its
        # own computed value (explicit render kwargs win over this).
        # 0 when the DB is unavailable: templates fall back to the
        # number-less strings instead of printing a stale claim.
        conn = getattr(g, "db", None)
        if conn is None:
            return {"categories": [], "max_discount": 0}
        try:
            return {"categories": store_db.get_categories(conn),
                    "max_discount": store_db.max_discount_percent(conn)}
        except Exception:  # noqa: BLE001 - nav must never break a page
            return {"categories": [], "max_discount": 0}

    @app.teardown_request
    def _teardown_request(_exc=None):
        conn = getattr(g, "db", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def _security_headers(resp):
        # Every response carries these headers (spec system 1).
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' https://ae-pic-a1.aliexpress-media.com "
            "https://www.google-analytics.com data:; "
            "media-src 'self' https://video.aliexpress-media.com "
            "https://gv-vod-cdn.aliexpress-media.com "
            "https://ae01.alicdn.com; "
            "style-src 'self'; "
            "script-src 'self' https://www.googletagmanager.com "
            "https://www.google-analytics.com; "
            "connect-src 'self' https://www.google-analytics.com "
            "https://region1.google-analytics.com; "
            "font-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'"
        )
        resp.headers["Strict-Transport-Security"] = (
            "max-age=63072000; includeSubDomains"
        )
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # Persist an explicit ?lang= choice in a cookie (1 year) so the
        # language survives navigation, search, filters and pagination
        # without needing ?lang= on every link.
        lang_param = getattr(g, "lang_from_param", None)
        if lang_param:
            resp.set_cookie(
                i18n_mod.COOKIE, lang_param,
                max_age=365 * 24 * 3600, path="/",
                samesite="Lax", httponly=True)
        # Edge caching (2026-12-03, free speed fix): the Vercel edge
        # may serve these public GET pages for 1h (stale-while-
        # revalidate 1d), so repeat visits and crawlers skip the slow
        # serverless cold start (measured 1.7-2.1s TTFB warm, 20-37s
        # spikes cold). Only the anonymous default-English variant is
        # cached — see _is_edge_cacheable; pages with forms are never
        # cached, so a cached page never carries a stale CSRF token.
        # NOTE: Vercel consumes s-maxage / stale-while-revalidate from
        # the header the browser sees (client gets plain `public`) —
        # that is normal. The proof the edge cached it is
        # `X-Vercel-Cache: HIT` on a repeat request, not the
        # Cache-Control value. And NO `Vary: Cookie` here: Vercel
        # refuses to store any response that varies on Cookie.
        if _is_edge_cacheable(request, resp):
            resp.headers["Cache-Control"] = (
                "public, s-maxage=3600, stale-while-revalidate=86400"
            )
        return resp

    @app.context_processor
    def _inject_globals():
        lang = getattr(g, "lang", "en")
        return {
            "locale": getattr(g, "locale", geo.active_locale()),
            "country": getattr(g, "country", geo.DEFAULT_COUNTRY),
            # Canonical base for <link rel="canonical">, og:url and the
            # JSON-LD "url" fields (see _canonical_base / canonical.py):
            # Vercel on Vercel, localhost on localhost, but the
            # PythonAnywhere mirror points at the Vercel store.
            "canonical_base": _canonical_base(),
            # Lazy token (2026-12-03): creating it eagerly writes the
            # session on EVERY page render, which sets a session cookie
            # and blocks edge caching. Only the pages that render a
            # form (subscribe, /go, admin) ever need one.
            "csrf_token": _LazyCsrfToken(),
            # VAPID public key is public by design; empty when push is off.
            "vapid_public_key": os.environ.get("VAPID_PUBLIC_KEY", ""),
            # i18n: t('key') in templates, current language + direction,
            # the header switcher data, and translated category names.
            # lang_urls are built on the canonical base, so the hreflang
            # tags on the PythonAnywhere mirror point at the Vercel
            # store's language variants, like its canonical link does.
            "lang": lang,
            "lang_dir": i18n_mod.dir_of(lang),
            "t": lambda key: i18n_mod.t(lang, key),
            "languages": i18n_mod.LANGUAGES,
            "lang_urls": i18n_mod.lang_urls(request, _canonical_base()),
            "cat_label": lambda c: i18n_mod.category_label(c, lang),
            "js_i18n": i18n_mod.js_strings(lang),
        }

    def _base_url():
        return os.environ.get("BASE_URL") or request.url_root.rstrip("/")

    def _canonical_base():
        # Cross-domain canonicals: a request served from a
        # pythonanywhere.com host emits Vercel URLs for the canonical
        # link, og:url and JSON-LD "url" fields, so Google consolidates
        # ranking signals on the main store (see canonical.py). Vercel
        # itself and localhost/dev keep their own base URL.
        return canonical_mod.canonical_base_for(request.host, _base_url())

    def _apply_pricing(products):
        """Apply the pricing rules (system 17) to product rows.

        Rows become plain dicts; price_usd stays the live API price,
        old_price_usd is kept ONLY when it is a real higher original
        price, and discount_percent is recomputed from the two.
        """
        policy = pricing_mod.pricing_policy(g.db)
        out = []
        for p in products:
            d = dict(p)
            # Rating hygiene (defense in depth): a `rating` above 5 is
            # not a star rating — it is a legacy AliExpress
            # positive-feedback percentage stored in the wrong field.
            # Show it as feedback, never as "98.7/5". The migration in
            # data/products.json already moved these to `feedback_rate`;
            # this also covers any stale database row that still has one.
            rating = d.get("rating")
            if isinstance(rating, (int, float)) and rating > 5:
                if not d.get("feedback_rate"):
                    d["feedback_rate"] = rating
                d["rating"] = None
            price, old, discount = pricing_mod.display_price(d, policy)
            d["price_usd"] = price
            d["old_price_usd"] = old
            d["discount_percent"] = discount
            # Sales count parsed from the real API sales note
            # ("Over 5,000 sold") BEFORE localization — the localized
            # note keeps the same Western digits, but the English note
            # is the canonical source. None when there is no note.
            d["sales_count"] = _parse_sales_number(d.get("reviews"))
            # Gallery for the product-page showcase: stored in the DB as
            # a JSON list (main image first); fall back to the single
            # main image, or [] when the product has no image at all.
            # The template renders a Ken Burns slideshow over this list
            # when the seller provided no video.
            gallery = []
            raw_images = d.get("images")
            if isinstance(raw_images, str):
                try:
                    parsed = json.loads(raw_images)
                    if isinstance(parsed, list):
                        gallery = [u for u in parsed
                                   if isinstance(u, str) and u]
                except (ValueError, TypeError):
                    gallery = []
            elif isinstance(raw_images, list):
                gallery = [u for u in raw_images
                           if isinstance(u, str) and u]
            if not gallery and d.get("image_url"):
                gallery = [d["image_url"]]
            d["images"] = gallery
            # Localize product content for the visitor's language
            # (Arabic fields when present; FR/ES fall back to English).
            i18n_mod.localize_product(d, getattr(g, "lang", "en"))
            # Display title: the rendered page shows the cleaned name
            # (keyword-stuffed AliExpress titles read unprofessional).
            # The raw title stays in the DB/products.json; only the
            # rendered title is cleaned, and only from words the raw
            # title already has (see seo.display_title).
            raw_title = d.get("title") or ""
            display = seo_mod.display_title(
                d, getattr(g, "lang", "en"))
            d["title"] = display
            # The description is usually the raw title repeated
            # verbatim (113/116 products) — without this the stuffed
            # title leaks back onto the page via the visible
            # description and the Product JSON-LD. Only the leading
            # raw-title portion is replaced; any extra sentences stay.
            desc = d.get("description") or ""
            if desc and raw_title and desc.startswith(raw_title):
                d["description"] = display + desc[len(raw_title):]
            out.append(d)
        return out

    def _parse_sales_number(text):
        """Number of sales from a real sales note ("Over 5,000 sold").

        Returns an int, or None when the note is missing/unparseable.
        Only ever parses the stored note — never invents a number.
        """
        if not text:
            return None
        match = re.search(r"[\d][\d,]*", str(text))
        if not match:
            return None
        try:
            return int(match.group(0).replace(",", ""))
        except ValueError:
            return None

    def _best_seller_id(products):
        """ID of the product with the highest REAL sales count.

        `products` are _apply_pricing dicts. Returns None when no
        product carries a parseable sales number — then no badge is
        shown anywhere, rather than a badge assigned by hand.
        """
        ranked = [p for p in products
                  if p.get("sales_count") is not None]
        if not ranked:
            return None
        return max(ranked, key=lambda p: p["sales_count"])["id"]

    def _parse_created(value):
        """Parse a products.created_at ISO string to an aware datetime."""
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    def _load_us_stores():
        """US Stores promotion section (Dec 4, 2026): hand-picked top
        US-demand products sold on Walmart / Amazon, from
        data/us_stores_products.json. PROMOTION ONLY — there are NO
        affiliate links yet; retailer_url goes straight to the
        retailer's own page. Returns [] when the file is missing or
        invalid, so the homepage never breaks on this section."""
        path = os.path.join(BASE_DIR, "data", "us_stores_products.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            items = data.get("products", []) if isinstance(data, dict) else []
            return [p for p in items
                    if isinstance(p, dict) and p.get("retailer_url")]
        except (OSError, ValueError):
            return []

    def _new_product_ids(conn, days=7):
        """IDs of products added within the last `days` days (real dates)."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        ids = set()
        for row in conn.execute("SELECT id, created_at FROM products"):
            created = _parse_created(row["created_at"])
            if created is not None and created >= cutoff:
                ids.add(row["id"])
        return ids

    def _quality(p):
        """Internal quality score for RANKING only (never displayed).

        The star rating when the product has one, else the
        positive-feedback percentage on the same 0-5 scale
        (90% == 4.5 — the same equivalence the finder uses). A
        percentage is never shown as stars; this only keeps the
        deal-of-the-day / category-circle / bundle rankings working
        now that most products carry feedback instead of stars.
        """
        rating = p.get("rating")
        if isinstance(rating, (int, float)) and rating:
            return rating
        feedback = p.get("feedback_rate")
        if isinstance(feedback, (int, float)) and feedback:
            return feedback / 20.0
        return 0

    def _reviews_count(value):
        """Sold-count as a plain number for sorting.

        The DB stores reviews as None or a string like
        "Over 5,000 sold" — comparing raw values mixes str and int
        and raises TypeError. Digits only, 0 when there are none.
        """
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            digits = "".join(ch for ch in value if ch.isdigit())
            return int(digits) if digits else 0
        return 0

    def _deal_of_the_day(products):
        """Product with the highest real discount (tie-break: rating).

        `products` are _apply_pricing dicts. Returns None when no product
        has a discount — the hero card is then hidden entirely.
        """
        discounted = [p for p in products if p.get("discount_percent")]
        if not discounted:
            return None
        return max(discounted,
                   key=lambda p: (p["discount_percent"], _quality(p)))

    @app.route("/")
    def index():
        q = (request.args.get("q") or "").strip()
        cat = request.args.get("cat") or "all"
        sort = request.args.get("sort") or "featured"
        max_price = request.args.get("max_price")
        try:
            max_price = float(max_price) if max_price not in (None, "") else None
        except ValueError:
            max_price = None
        # Wave 2b filters: minimum rating + deals-only (real discounts).
        min_rating = request.args.get("rating")
        try:
            min_rating = float(min_rating) if min_rating not in (None, "") else None
            if min_rating is not None and not 0 <= min_rating <= 5:
                min_rating = None
        except ValueError:
            min_rating = None
        deals_only = request.args.get("deals") == "1"
        products = store_db.get_all_products(
            g.db, q=q or None, category=cat, sort=sort, max_price=max_price,
            min_rating=min_rating, deals_only=deals_only,
        )
        products = _apply_pricing(products)
        if sort == "featured":
            products = pricing_mod.featured_order(products)
        # Pagination: 24 products per page (the catalog grows by up to
        # 50 auto-added products a day; the homepage must stay fast).
        try:
            page = int(request.args.get("page") or 1)
        except ValueError:
            page = 1
        page = max(page, 1)
        PER_PAGE = 24
        total = len(products)
        total_pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
        page = min(page, total_pages)
        page_products = products[(page - 1) * PER_PAGE:page * PER_PAGE]
        categories = store_db.get_categories(g.db)
        # NEW badge + New arrivals + Deal of the Day (all from real data).
        new_ids = _new_product_ids(g.db)
        # Benchmark 2026-12-02 freshness proof: how many products were
        # added today (1 day) vs this week (the 7-day NEW set above).
        new_today = _new_product_ids(g.db, days=1)
        show_newest = (total > 8 and not q and cat == "all"
                       and max_price is None and min_rating is None
                       and not deals_only)
        newest = []
        if total > 8:
            newest = _apply_pricing(
                store_db.get_all_products(g.db, sort="newest"))[:8]
        all_products = _apply_pricing(store_db.get_all_products(g.db))
        deal = _deal_of_the_day(all_products)
        # Reference-design mobile homepage: category circles (top 8
        # categories by product count) — each circle shows the
        # highest-rated product's photo; promo banner uses the real
        # highest discount in the catalog (never a made-up number).
        cat_counts = Counter(p.get("category") for p in all_products)
        cat_circles = []
        for cat_name, _n in cat_counts.most_common(8):
            in_cat = [p for p in all_products
                      if p.get("category") == cat_name]
            # reviews is None or a string like "Over 5,000 sold" —
            # compare its digit count, never the raw value.
            rep = max(in_cat,
                      key=lambda p: (_quality(p),
                                     _reviews_count(p.get("reviews"))))
            cat_circles.append({"slug": cat_name,
                                "image_url": rep.get("image_url"),
                                "image_id": rep.get("id")})
        max_discount = max((p.get("discount_percent") or 0
                            for p in all_products), default=0)
        # Wave 2b: Best Seller (highest real sales count, or None) and
        # the deal rails — only on the default, unfiltered homepage,
        # page 1, so filtered/search results stay clean.
        best_seller_id = _best_seller_id(all_products)
        show_rails = (not q and cat == "all" and max_price is None
                      and min_rating is None and not deals_only
                      and page == 1)
        top_deals = sorted(
            [p for p in all_products
             if p.get("discount_percent") and p["discount_percent"] >= 50],
            key=lambda p: p["discount_percent"], reverse=True)[:8]
        under_10 = sorted(
            [p for p in all_products
             if p.get("price_usd") is not None and p["price_usd"] < 10],
            key=lambda p: p["price_usd"])[:8]
        # Wave 3 #12: Customers also viewed — real /go click counts
        # only (counts, never click detail). Hidden when there is no
        # click data yet.
        click_counts = [
            (row["product_id"], row["n"])
            for row in store_db.clicks_per_product(g.db)
            if row["n"] > 0
        ]
        also_viewed = rank_by_clicks(all_products, click_counts)
        # Wave 3 #16: occasion collections from real products only;
        # a row with fewer than 3 products is dropped entirely.
        gifts_under_10 = collection_row(
            all_products,
            lambda p: p.get("price_usd") is not None
            and p["price_usd"] <= 10)
        gaming_setup = collection_row(
            all_products, lambda p: p.get("category") == "Gaming")
        home_office = collection_row(
            all_products, lambda p: p.get("category") == "Office")
        # US Stores promotion section (Dec 4, 2026): only on the
        # default, unfiltered homepage page 1, like the deal rails.
        us_stores = _load_us_stores() if show_rails else []
        # Dec 10 (store-skills-daily): the homepage ItemList covered
        # only the 24 grid products while the page visibly shows ~48
        # unique products (Deal of the Day + New arrivals + grid +
        # rails). Build the deduped union in render order so the
        # schema describes every product actually on the page — never
        # a product that isn't rendered (rails/newest only when the
        # template renders them; the deal card renders on every
        # homepage variant, filtered pages included).
        _itemlist_sources = [page_products]
        if deal:
            _itemlist_sources.insert(0, [deal])
        if show_newest:
            _itemlist_sources.append(newest)
        if show_rails:
            _itemlist_sources.extend(
                (top_deals, under_10, also_viewed, gifts_under_10,
                 gaming_setup, home_office))
        _seen_ids = set()
        itemlist_products = []
        for _lst in _itemlist_sources:
            for _p in (_lst or []):
                _pid = _p.get("id")
                if _pid and _pid not in _seen_ids:
                    _seen_ids.add(_pid)
                    itemlist_products.append(_p)
        return render_template(
            "index.html",
            products=page_products,
            itemlist_products=itemlist_products,
            categories=categories,
            q=q,
            cat=cat,
            sort=sort,
            max_price=max_price,
            min_rating=min_rating,
            deals_only=deals_only,
            base_url=_base_url(),
            page=page,
            total_pages=total_pages,
            total=total,
            new_ids=new_ids,
            new_today=len(new_today),
            new_week=len(new_ids),
            newest=newest,
            show_newest=show_newest,
            deal=deal,
            best_seller_id=best_seller_id,
            show_rails=show_rails,
            top_deals=top_deals,
            under_10=under_10,
            also_viewed=also_viewed,
            gifts_under_10=gifts_under_10,
            gaming_setup=gaming_setup,
            home_office=home_office,
            us_stores=us_stores,
            cat_circles=cat_circles,
            max_discount=max_discount,
        )

    @app.route("/product/<product_id>")
    def product_page(product_id):
        product = store_db.get_product(g.db, product_id)
        if product is None:
            abort(404)
        product = _apply_pricing([product])[0]
        related = [
            p for p in store_db.get_all_products(g.db, category=product["category"])
            if p["id"] != product_id
        ]
        related = _apply_pricing(related)
        new_ids = _new_product_ids(g.db)
        # Wave 2b: "Frequently bought together" — genuinely complementary
        # pairs only: same category, highest rating first, max 2 others.
        # With unrelated products (one per category) this is empty and
        # the bundle stays HIDDEN; it appears automatically once the
        # finder adds same-category products.
        bundle_others = sorted(
            related, key=lambda p: _quality(p), reverse=True)[:2]
        bundle = [product] + bundle_others if bundle_others else []
        all_products = _apply_pricing(store_db.get_all_products(g.db))
        return render_template(
            "product.html", product=product, related=related,
            base_url=_base_url(), new_ids=new_ids,
            is_new=product["id"] in new_ids,
            bundle=bundle,
            best_seller_id=_best_seller_id(all_products),
            # SEO: short <title> (~60 chars) + a real meta description
            # built from real product data only (see seo.py).
            seo_title=seo_mod.short_title(product["title"]),
            seo_description=seo_mod.product_meta_description(product),
        )

    @app.route("/category/<slug>")
    def category_page(slug):
        """Category landing page: the category's real products + ItemList.

        `slug` is the stored category name, exactly as ?cat= uses it
        (e.g. "Electronics", "Phone Accessories"). Anything else — an
        unknown category, a lowercase variant — is a proper 404, never
        an empty page. The ?cat= filter on the homepage keeps working
        as before; this route is the SEO landing page for the category.
        """
        slug = seo_mod.category_slug(slug)
        categories = store_db.get_categories(g.db)
        if slug not in categories:
            abort(404)
        products = _apply_pricing(
            store_db.get_all_products(g.db, category=slug))
        if not products:
            abort(404)
        new_ids = _new_product_ids(g.db)
        all_products = _apply_pricing(store_db.get_all_products(g.db))
        return render_template(
            "category.html",
            label=slug,
            products=products,
            total=len(products),
            cat=slug,
            base_url=_base_url(),
            new_ids=new_ids,
            best_seller_id=_best_seller_id(all_products),
            # SEO: description computed from this category's real data
            # only (count, biggest discount, price range — see seo.py).
            description=seo_mod.category_description(slug, products),
        )

    @app.route("/deals")
    def deals_page():
        """Today's biggest discounts (benchmark 2026-12-02).

        Amazon Today's Deals / Slickdeals FrontPage format: the full
        list behind the homepage Top Deals rail — every product at 50%
        off or more, sorted by discount, biggest first. Threshold and
        order use the real discount_percent from the catalog; an empty
        list renders an honest empty state, never a 404 or a fake deal.
        """
        all_products = _apply_pricing(store_db.get_all_products(g.db))
        deals = sorted(
            [p for p in all_products
             if p.get("discount_percent") and p["discount_percent"] >= 50],
            key=lambda p: p["discount_percent"], reverse=True)
        new_ids = _new_product_ids(g.db)
        return render_template(
            "deals.html",
            products=deals,
            total=len(deals),
            base_url=_base_url(),
            new_ids=new_ids,
            best_seller_id=_best_seller_id(all_products),
        )

    @app.route("/faq")
    def faq_page():
        return render_template(
            "faq.html", faqs=FAQ_ITEMS, base_url=_base_url())

    @app.route("/wishlist")
    def wishlist_page():
        """Wishlist page (wave 2b). The saved items live in the
        visitor's localStorage, so the server renders the shell and
        store.js fills the grid from localStorage — no account needed.
        """
        return render_template("wishlist.html", base_url=_base_url())

    @app.route("/about")
    def about_page():
        return render_template("about.html", base_url=_base_url())

    @app.route("/privacy")
    def privacy_page():
        return render_template("privacy.html", base_url=_base_url())

    @app.route("/terms")
    def terms_page():
        return render_template("terms.html", base_url=_base_url())

    @app.route("/tiktok-callback")
    def tiktok_callback_page():
        """Return address for TikTok sign-in (Login Kit redirect URI).

        Plain placeholder page: it confirms the authorization step
        finished and links back to the store. It stores no login,
        password or access token and performs no OAuth exchange.
        """
        return render_template("tiktok-callback.html", base_url=_base_url())

    @app.route("/llms.txt")
    def llms_txt():
        """Machine-readable store overview for AI search engines.

        AI assistants (ChatGPT, Perplexity, Claude) read llms.txt to
        describe and cite the store accurately. Static file, no
        secrets, no prices beyond what the pages already show.
        """
        return app.send_static_file("llms.txt")

    @app.route("/tiktokkHOYO05hbUgD5lxgr0o6QW9ZAMorxlSH.txt")
    def tiktok_site_verification_file():
        """TikTok developer URL-prefix site verification file.

        TikTok requires this exact file (name + content) at the site
        root to verify the https://home-shopping-opal.vercel.app/
        URL prefix property. The value is a public verification
        token, not a secret.
        """
        return app.response_class(
            "tiktok-developers-site-verification=kHOYO05hbUgD5lxgr0o6QW9ZAMorxlSH",
            mimetype="text/plain",
        )

    @app.route("/05471208ef0cb88a9f51039d90a5d292.txt")
    def indexnow_key_file():
        """IndexNow key file (Bing/DuckDuckGo/Yahoo instant indexing).

        IndexNow requires this exact file (name + content) at the
        site root to prove ownership of the host before it accepts
        URL submissions (see scripts/indexnow_submit.py). The key is
        a public verification token, not a secret — same as the
        TikTok verification file above.
        """
        return app.response_class(
            "05471208ef0cb88a9f51039d90a5d292",
            mimetype="text/plain",
        )

    @app.route("/api/tiktok/draft", methods=["POST"])
    @security.rate_limit(security.tiktok_draft_limiter,
                         lambda: geo.ip_hash(geo.client_ip(request)))
    def tiktok_draft_upload():
        """Server-side TikTok draft upload (owner-only helper).

        The cloud browser cannot POST to TikTok's token endpoint, so
        this endpoint does the server-side steps for it:
        1. exchange the authorization code for an access token,
        2. init an inbox FILE_UPLOAD video publish (draft in the
           creator's inbox; privacy is set in the TikTok app),
        3. PUT the video bytes to TikTok's upload URL — unless the
           form asks for init-only mode, in which case it returns
           the upload URL + publish_id instead, so the video bytes
           can be PUT from another machine (PythonAnywhere's free
           proxy cannot reach TikTok's US upload host, and the
           upload URL is host-bound to it).

        The caller (the store owner, via static/tiktok-draft.html)
        supplies the Sandbox client key/secret, a FRESH authorization
        code and the video file. Nothing is logged or stored: the
        secret, code and access token live only in local variables
        for the duration of this request, and error responses carry
        only TikTok's short error code/message. No CSRF token: the
        form is a plain static page, so the endpoint relies on the
        client secret (owner-only) plus the per-IP rate limit
        instead. It is not linked from anywhere on the store.
        """
        import requests  # lazy: only the TikTok draft route needs it

        client_key = (request.form.get("client_key") or "").strip()
        client_secret = request.form.get("client_secret") or ""
        code = (request.form.get("code") or "").strip()
        video = request.files.get("video")
        if not client_key or not client_secret or not code or video is None:
            return jsonify({"ok": False,
                            "error": "Missing client_key, client_secret, "
                            "code or video file."}), 400
        video_bytes = video.read()
        if not video_bytes:
            return jsonify({"ok": False, "error": "Empty video file."}), 400
        if len(video_bytes) > TIKTOK_DRAFT_MAX_VIDEO_BYTES:
            return jsonify({"ok": False,
                            "error": "Video file too large (max 100 MB)."}), 400
        size = len(video_bytes)

        # 1. Exchange the authorization code for an access token.
        try:
            token_resp = requests.post(
                TIKTOK_TOKEN_URL,
                data={"client_key": client_key,
                      "client_secret": client_secret,
                      "code": code,
                      "grant_type": "authorization_code",
                      "redirect_uri": TIKTOK_REDIRECT_URI},
                timeout=20)
        except requests.RequestException:
            return jsonify({"ok": False,
                            "error": "Could not reach TikTok."}), 502
        token_data = _safe_json(token_resp)
        access_token = token_data.get("access_token")
        if not access_token:
            return jsonify({"ok": False,
                            "error": _tiktok_error(
                                token_data, "Token exchange failed.")}), 502
        scope_raw = token_data.get("scope") or ""
        scopes = (scope_raw.split(",") if isinstance(scope_raw, str)
                  else list(scope_raw))
        if "video.upload" not in scopes:
            return jsonify({"ok": False,
                            "error": "Token is missing the video.upload "
                            "scope."}), 502

        # 2. Init an inbox FILE_UPLOAD video publish (draft).
        try:
            init_resp = requests.post(
                TIKTOK_INBOX_INIT_URL,
                headers={"Authorization": "Bearer " + access_token,
                         "Content-Type": "application/json; charset=UTF-8"},
                json={"source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": size,
                        "total_chunk_count": 1}},
                timeout=20)
        except requests.RequestException:
            return jsonify({"ok": False,
                            "error": "Could not reach TikTok."}), 502
        init_data = _safe_json(init_resp)
        init = init_data.get("data") or {}
        publish_id = init.get("publish_id")
        upload_url = init.get("upload_url")
        if not publish_id or not upload_url:
            return jsonify({"ok": False,
                            "error": _tiktok_error(
                                init_data, "Video init failed.")}), 502

        # Init-only mode: return the upload URL without PUTing the video.
        # PythonAnywhere's free proxy cannot reach TikTok's US upload
        # host (open-upload.tiktokapis.us), and the upload URL is
        # host-bound (rewriting it to .com returns HTTP 404), so the
        # video bytes are PUT from another machine that can reach the
        # .us host. The upload URL is a one-time destination returned
        # to the owner only; it is never logged or stored.
        init_only = (request.form.get("init_only") or "").strip().lower() \
            in ("1", "true", "yes", "on")
        if init_only:
            return jsonify({"ok": True, "publish_id": publish_id,
                            "upload_url": upload_url})

        # 3. PUT the whole video in one chunk to TikTok's upload URL.
        try:
            put_resp = requests.put(
                upload_url,
                data=video_bytes,
                headers={"Content-Range": "bytes 0-%d/%d" % (size - 1, size),
                         "Content-Type": "video/mp4"},
                timeout=180)
        except requests.RequestException as exc:
            # Log only the upload host + exception type (never the full
            # URL, which may carry a signature, and never any secret).
            # The error log on PythonAnywhere shows the exact failure
            # (proxy refusal, SSL error, timeout, ...) for diagnosis.
            try:
                upload_host = urlparse(upload_url).netloc or "?"
            except Exception:
                upload_host = "?"
            app.logger.error("TikTok draft PUT failed: host=%s type=%s",
                             upload_host, type(exc).__name__)
            return jsonify({"ok": False,
                            "error": "Video upload to TikTok failed."}), 502
        if put_resp.status_code not in (200, 201):
            # Log the status + host (never the full URL) so a signature
            # rejection (e.g. 401/403 after a host rewrite) is visible
            # in the error log and distinguishable from a proxy failure.
            try:
                upload_host = urlparse(upload_url).netloc or "?"
            except Exception:
                upload_host = "?"
            app.logger.error("TikTok draft PUT HTTP %d: host=%s",
                             put_resp.status_code, upload_host)
            return jsonify({"ok": False,
                            "error": "Video upload failed (HTTP %d)."
                            % put_resp.status_code}), 502
        return jsonify({"ok": True, "publish_id": publish_id})

    @app.route("/go/<product_id>")
    def go_page(product_id):
        """Disclosure interstitial (spec system 5, read-only page).

        Shows the product image + title, a clear affiliate-link notice and
        a button. Nothing redirects automatically; nothing is recorded
        until the visitor presses the button (POST /go/<id>/continue).
        There is no direct <a> link to AliExpress anywhere on this page
        (or anywhere on the store): the only way out is the disclosed
        POST + 302, so no rel="nofollow sponsored" attribute is needed
        on any rendered link.
        """
        product = store_db.get_product(g.db, product_id)
        if product is None:
            abort(404)
        product = _apply_pricing([product])[0]
        ref = (request.args.get("ref") or "").strip()[:64]
        return render_template(
            "go.html", product=product, ref=ref, base_url=_base_url()
        )

    @app.route("/go/<product_id>/continue", methods=["POST"])
    @security.rate_limit(security.go_continue_limiter,
                         lambda: geo.ip_hash(geo.client_ip(request)))
    @security.csrf_protect
    def go_continue(product_id):
        """Record the click, then redirect to the affiliate URL.

        This is the ONLY place a click is recorded: an explicit press of
        the "Continue to AliExpress" button. The full IP is never stored —
        only its SHA-256 hash (see geo.ip_hash).
        """
        product = store_db.get_product(g.db, product_id)
        if product is None:
            abort(404)
        ref = (request.form.get("ref") or "").strip()[:64]
        stamp = datetime.now(timezone.utc).isoformat()
        store_db.record_click(
            g.db,
            product_id,
            ref or None,
            geo.ip_hash(geo.client_ip(request)),
            # None when unknown (2026-12-03): the store no longer looks
            # the country up, and a fake default ("US") would poison
            # the top-countries report. NULL is filtered out there.
            session.get("country"),
            stamp,
        )
        return redirect(product["affiliate_url"], code=302)

    @app.route("/health")
    def health():
        return {"status": "ok"}

    @app.route("/sitemap.xml")
    def sitemap():
        # <lastmod> comes ONLY from the DB's per-product created_at
        # (the real date the product first entered the store — the seed
        # preserves it, the finder stamps new products). A product
        # without a usable date gets no <lastmod>, never a fake one.
        # A category page's <lastmod> is the latest created_at among
        # its own products (the page genuinely changes when a product
        # is added to that category); /faq has none (no real date).
        # <image:image> carries the product's real main image only.
        products = store_db.get_all_products(g.db)
        categories = store_db.get_categories(g.db)
        base = _base_url()
        latest = None
        latest_by_cat = {}
        for p in products:
            d = seo_mod.sitemap_date(p["created_at"])
            if d and (latest is None or d > latest):
                latest = d
            cat = p["category"]
            if d and (cat not in latest_by_cat or d > latest_by_cat[cat]):
                latest_by_cat[cat] = d
        xml = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
               ' xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">']
        home = "<url><loc>%s/</loc>" % base
        if latest:
            # The homepage genuinely changes whenever a product is added.
            home += "<lastmod>%s</lastmod>" % latest
        xml.append(home + "</url>")
        xml.append("<url><loc>%s/about</loc></url>" % base)
        xml.append("<url><loc>%s/privacy</loc></url>" % base)
        xml.append("<url><loc>%s/terms</loc></url>" % base)
        xml.append("<url><loc>%s/faq</loc></url>" % base)
        # /deals changes whenever a product is added (same reasoning
        # as the homepage), so it shares the latest product date.
        deals_entry = "<url><loc>%s/deals</loc>" % base
        if latest:
            deals_entry += "<lastmod>%s</lastmod>" % latest
        xml.append(deals_entry + "</url>")
        for cat in categories:
            entry = ("<url><loc>%s%s</loc>"
                     % (base, url_for("category_page", slug=cat)))
            d = latest_by_cat.get(cat)
            if d:
                entry += "<lastmod>%s</lastmod>" % d
            xml.append(entry + "</url>")
        for p in products:
            entry = ("<url><loc>%s%s</loc>"
                     % (base, url_for("product_page", product_id=p["id"])))
            d = seo_mod.sitemap_date(p["created_at"])
            if d:
                entry += "<lastmod>%s</lastmod>" % d
            img = p["image_url"]
            if img:
                entry += ("<image:image><image:loc>%s</image:loc>"
                          "</image:image>" % xml_escape(img))
            xml.append(entry + "</url>")
        xml.append("</urlset>")
        return "\n".join(xml), 200, {"Content-Type": "application/xml"}

    @app.route("/merchant-feed.xml")
    def merchant_feed():
        import merchant_feed as feed_mod  # lazy: only this route needs it

        # Google Merchant Center product feed (free listings), built
        # live from the catalog DB so prices stay current. Links use
        # the canonical base (Vercel) on every host. Brand, GTIN and
        # shipping are deliberately omitted — no honest data exists
        # for them (see merchant_feed.py); Google's diagnostics will
        # say per product what that costs us.
        products = store_db.get_all_products(g.db)
        xml, _count, _skipped = feed_mod.build_feed_xml(
            products, _canonical_base())
        return xml, 200, {"Content-Type": "application/xml"}

    @app.route("/robots.txt")
    def robots():
        base = _base_url()
        body = (
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /go/\n"
            "Sitemap: %s/sitemap.xml\n" % base
        )
        return body, 200, {"Content-Type": "text/plain"}

    # --- PWA (system 9) ----------------------------------------------------

    @app.route("/manifest.json")
    def manifest():
        return send_from_directory(
            os.path.join(BASE_DIR, "static"),
            "manifest.json",
            mimetype="application/manifest+json",
        )

    @app.route("/sw.js")
    def service_worker():
        resp = send_from_directory(
            os.path.join(BASE_DIR, "static", "js"),
            "sw.js",
            mimetype="application/javascript",
        )
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    # --- Email double opt-in (system 11) ------------------------------------

    @app.route("/subscribe", methods=["GET"])
    def subscribe_form():
        return render_template("subscribe.html", message=None,
                               base_url=_base_url())

    @app.route("/subscribe", methods=["POST"])
    @security.csrf_protect
    def subscribe_post():
        import mail as mail_mod  # lazy: only the subscribe routes need it

        email = (request.form.get("email") or "").strip().lower()
        if not EMAIL_RE.match(email or ""):
            return render_template(
                "subscribe.html",
                message=i18n_mod.t(g.lang, "sub_invalid_email"),
                base_url=_base_url())
        existing = store_db.get_subscriber_by_email(g.db, email)
        if existing and existing["confirmed"]:
            return render_template(
                "subscribe.html",
                message=i18n_mod.t(g.lang, "sub_already"),
                base_url=_base_url())
        stamp = datetime.now(timezone.utc).isoformat()
        if not mail_mod.smtp_configured():
            # FREE capture mode: no SMTP is configured, so no
            # confirmation mail can be sent. Save the address as a
            # confirmed subscriber directly. This is capture-only —
            # sending newsletters still needs an SMTP/provider choice
            # — and the success message says exactly that.
            store_db.add_direct_subscriber(g.db, email, stamp)
            return render_template(
                "subscribe.html",
                message=i18n_mod.t(g.lang, "sub_captured"),
                base_url=_base_url())
        token, token_hash, expires = mail_mod.make_confirm_token()
        store_db.upsert_pending_subscriber(g.db, email, token_hash, expires, stamp)
        confirm_url = _base_url() + url_for("confirm_subscription", token=token)
        unsub_url = _base_url() + url_for("unsubscribe", token=token)
        if mail_mod.smtp_configured():
            result = mail_mod.send_mail(
                email,
                "Confirm your Home Shopping subscription",
                "Hi,\n\nPlease confirm your subscription to Home Shopping "
                "deal alerts by opening this link (valid 24 hours):\n%s\n\n"
                "If you did not ask for this, ignore this email.\n"
                "Unsubscribe any time: %s\n" % (confirm_url, unsub_url),
            )
            if result["status"] == "sent":
                message = i18n_mod.t(g.lang, "sub_sent") % email
            else:
                message = (i18n_mod.t(g.lang, "sub_save_fail")
                           % result.get("detail", "send error"))
        else:
            message = i18n_mod.t(g.lang, "sub_not_configured")
        return render_template("subscribe.html", message=message,
                               base_url=_base_url())

    @app.route("/confirm/<token>")
    def confirm_subscription(token):
        import mail as mail_mod  # lazy: only the subscribe routes need it

        stamp = datetime.now(timezone.utc).isoformat()
        row = store_db.get_subscriber_by_token_hash(
            g.db, mail_mod.hash_token(token))
        ok = store_db.confirm_subscriber(g.db, mail_mod.hash_token(token), stamp)
        if ok:
            # Welcome mail (best-effort — it never blocks the
            # confirmation page): only when SMTP is configured, and
            # only to the address that has just been confirmed. The
            # same token doubles as the one-click unsubscribe token.
            if row is not None and mail_mod.smtp_configured():
                unsub_url = _base_url() + url_for("unsubscribe", token=token)
                mail_mod.send_mail(
                    row["email"],
                    "Welcome to Home Shopping — your deal alerts are on",
                    "Hi,\n\nThanks for confirming your Home Shopping "
                    "subscription. You will get one short email when a "
                    "great deal lands — new deals every day, prices in "
                    "USD, no spam.\n\n"
                    "Shop the latest deals any time:\n%s\n\n"
                    "Unsubscribe any time: %s\n"
                    % (_base_url(), unsub_url),
                )
            return render_template(
                "message.html", title=i18n_mod.t(g.lang, "confirm_ok_title"),
                message=i18n_mod.t(g.lang, "confirm_ok_msg"),
                base_url=_base_url())
        return render_template(
            "message.html", title=i18n_mod.t(g.lang, "confirm_fail_title"),
            message=i18n_mod.t(g.lang, "confirm_fail_msg"),
            base_url=_base_url())

    @app.route("/unsubscribe/<token>")
    def unsubscribe(token):
        import mail as mail_mod  # lazy: only the subscribe routes need it

        stamp = datetime.now(timezone.utc).isoformat()
        ok = store_db.unsubscribe_subscriber(g.db, mail_mod.hash_token(token), stamp)
        if ok:
            return render_template(
                "message.html", title=i18n_mod.t(g.lang, "unsub_ok_title"),
                message=i18n_mod.t(g.lang, "unsub_ok_msg"),
                base_url=_base_url())
        return render_template(
            "message.html", title=i18n_mod.t(g.lang, "unsub_fail_title"),
            message=i18n_mod.t(g.lang, "unsub_fail_msg"),
            base_url=_base_url())

    # --- Web push opt-in/out (system 10) ------------------------------------

    @app.route("/api/push/subscribe", methods=["POST"])
    def push_subscribe():
        token = request.headers.get("X-CSRF-Token", "")
        if not security.validate_csrf_token(token):
            return jsonify({"error": "Invalid CSRF token."}), 403
        data = request.get_json(silent=True) or {}
        endpoint = data.get("endpoint") or ""
        keys = data.get("keys") or {}
        if not endpoint.startswith("https://") or not keys.get("p256dh"):
            return jsonify({"error": "Invalid push subscription."}), 400
        stamp = datetime.now(timezone.utc).isoformat()
        store_db.save_push_subscription(
            g.db, endpoint, keys.get("p256dh"), keys.get("auth"),
            session.get("country"), stamp)  # None when unknown, see above
        return jsonify({"status": "ok"})

    @app.route("/api/push/unsubscribe", methods=["POST"])
    def push_unsubscribe():
        token = request.headers.get("X-CSRF-Token", "")
        if not security.validate_csrf_token(token):
            return jsonify({"error": "Invalid CSRF token."}), 403
        data = request.get_json(silent=True) or {}
        endpoint = data.get("endpoint") or ""
        if endpoint:
            store_db.delete_push_subscription(g.db, endpoint)
        return jsonify({"status": "ok"})

    # --- Admin (systems 7, 8, 12, 18) ---------------------------------------

    @app.route("/admin", methods=["GET"])
    def admin_login():
        if admin_auth.is_admin_logged_in():
            return redirect(url_for("admin_dashboard"))
        return render_template(
            "admin/login.html",
            not_configured=not admin_auth.admin_configured(),
            error=None, locked=False, lock_seconds=0,
        )

    @app.route("/admin/login", methods=["POST"])
    @security.rate_limit(security.admin_login_limiter,
                         lambda: geo.ip_hash(geo.client_ip(request)))
    @security.csrf_protect
    def admin_login_post():
        if not admin_auth.admin_configured():
            admin_auth.admin_abort_unconfigured()
        if admin_auth.is_locked(g.db):
            return render_template(
                "admin/login.html", not_configured=False,
                error=None, locked=True,
                lock_seconds=admin_auth.lock_remaining_seconds(g.db),
            )
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if (username == os.environ.get("ADMIN_USER")
                and admin_auth.verify_admin_password(password)):
            admin_auth.clear_failed_logins(g.db)
            session["admin_user"] = username
            session.permanent = bool(request.form.get("remember"))
            return redirect(url_for("admin_dashboard"))
        admin_auth.record_failed_login(
            g.db, geo.ip_hash(geo.client_ip(request)))
        return render_template(
            "admin/login.html", not_configured=False,
            error="Invalid username or password.",
            locked=False, lock_seconds=0,
        )

    @app.route("/logout", methods=["POST"])
    @security.csrf_protect
    def admin_logout():
        session.pop("admin_user", None)
        return redirect(url_for("index"))

    @app.route("/admin/dashboard", methods=["GET"])
    @admin_auth.login_required
    def admin_dashboard():
        from publishers.registry import (  # lazy: only admin/publish needs it
            status_list as publisher_status)

        products = store_db.get_all_products(g.db)
        return render_template(
            "admin/dashboard.html",
            backend=store_db.describe(),
            auth_mode=admin_auth.auth_mode(),
            product_count=len(products),
            total_clicks=store_db.total_clicks(g.db),
            per_product=store_db.clicks_per_product(g.db),
            errors=store_db.get_recent_errors(g.db, limit=20),
            error_count=store_db.get_error_count(g.db),
            confirmed_subs=store_db.count_subscribers(g.db, confirmed_only=True),
            pending_subs=(store_db.count_subscribers(g.db)
                          - store_db.count_subscribers(g.db, confirmed_only=True)),
            push_count=store_db.count_push_subscriptions(g.db),
            publishers=publisher_status(),
        )

    @app.route("/admin/analytics", methods=["GET"])
    @admin_auth.login_required
    def admin_analytics():
        return render_template(
            "admin/analytics.html",
            total_clicks=store_db.total_clicks(g.db),
            product_count=len(store_db.get_all_products(g.db)),
            per_product_day=store_db.clicks_per_product_day(g.db, days=30),
            per_day=store_db.clicks_per_day(g.db, days=30),
            countries=store_db.top_countries(g.db, limit=10),
        )

    @app.route("/admin/export/csv", methods=["GET"])
    @admin_auth.login_required
    def admin_export_csv():
        rows = g.db.execute(
            "SELECT created_at, product_id, ref, ip_hash, country "
            "FROM clicks ORDER BY created_at DESC"
        ).fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["created_at", "product_id", "ref", "ip_hash", "country"])
        for r in rows:
            writer.writerow([r["created_at"], r["product_id"], r["ref"] or "",
                             r["ip_hash"] or "", r["country"] or ""])
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        resp = app.response_class(
            buf.getvalue(), mimetype="text/csv",
            headers={"Content-Disposition":
                     "attachment; filename=home-shopping-clicks-%s.csv" % stamp},
        )
        return resp

    @app.route("/admin/publish", methods=["GET"])
    @admin_auth.login_required
    def admin_publish():
        from publishers.registry import (  # lazy: only admin/publish needs it
            status_list as publisher_status)

        return render_template(
            "admin/publish.html", publishers=publisher_status(), result=None)

    @app.route("/admin/publish/run", methods=["POST"])
    @admin_auth.login_required
    @security.csrf_protect
    def admin_publish_run():
        from publishers.registry import (  # lazy: only admin/publish needs it
            get_publisher, status_list as publisher_status)

        name = (request.form.get("platform") or "").strip()
        title = (request.form.get("title") or "").strip()[:200]
        body = (request.form.get("body") or "").strip()
        image_url = (request.form.get("image_url") or "").strip()[:500] or None
        pub = get_publisher(name)
        if pub is None or not title or not body:
            result = {"platform": name or "?",
                      "status": "error",
                      "detail": "Choose a platform and fill in title and body."}
        else:
            result = pub.publish_draft(title, body, image_url=image_url,
                                       dry_run=True)
        return render_template(
            "admin/publish.html", publishers=publisher_status(),
            result=result)

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def server_error(err):
        try:
            conn = store_db.connect()
            try:
                store_db.log_error(conn, "error",
                                   "Unhandled 500: %s" % err,
                                   context=request.path)
            finally:
                conn.close()
        except Exception:
            pass
        return ("Something went wrong on our side. "
                "Please try again later."), 500

    return app


app = create_app()

# Lazy catalog seed (cold-start fix, 2026-12-09): the seed used to run
# at import time, which blocked every cold start on a sleeping Neon
# (two connections + 134 upserts, unguarded) and 500'd the instance
# when the wake failed. The import now does no DB work at all; the
# seed runs once per process, on the first request that touches the
# DB, capped at ~3s and fingerprint-gated (see db.seed_from_json):
# when products.json is unchanged the seed is a single cheap setting
# lookup. A failed attempt is never retried in this process — the
# next cold start tries again. Price updates still propagate: the
# daily refresh rewrites products.json, the fingerprint changes, and
# the next cold start's lazy seed upserts the new prices into Neon.
_SEED_ATTEMPTED = False


def _ensure_seed():
    """Run the catalog seed once per process, on first DB use.

    Capped and fingerprint-gated (see db.seed_from_json); failures
    are logged and never break the request — the catalog is served
    from whatever the DB already holds until a later cold start
    retries the seed.
    """
    global _SEED_ATTEMPTED
    if _SEED_ATTEMPTED:
        return
    _SEED_ATTEMPTED = True
    try:
        inserted, updated = store_db.seed_from_json(
            connect_timeout=3, retries=0, skip_if_unchanged=True)
        if inserted or updated:
            print("lazy seed: %d inserted, %d updated"
                  % (inserted, updated), file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - seed must never break a request
        print("lazy seed skipped: %r" % (exc,), file=sys.stderr)

if __name__ == "__main__":
    store_db.init_db()
    store_db.seed_from_json()
    app.run(host="127.0.0.1", port=5000, debug=False)
