#!/usr/bin/env python3
"""Publish the store's top new products to the Blogger blog.

One post per product, top 5 new products a day (owner's decision
2026-11-28, raised 3 -> 5 on 2026-11-29 for more Google visibility:
more indexed posts = more search terms covered). Runs in the daily
find-products workflow, right after the finder merges new products
into data/products.json.

SELECTION:
* Only products that have never been published (not in
  data/blog_posts.json) are candidates.
* Prefer products added TODAY (created_at date == today UTC),
  ranked by the finder score (commission x discount x rating x
  log10(1+sales) — see scripts/find_products.py). If nothing was
  added today, take the newest never-published products instead.
* A product WITHOUT an affiliate_url (s.click.aliexpress.com) is
  skipped — it is never published and no link is ever invented.

RANKING NOTE: data/products.json does not store a commission rate
for the 3 launch products, and it stores a sales number only for
products the finder added (see find_products.to_store_product).
For products without a stored commission the score treats the
commission factor as 1.0 (equal for all); sales fall back to the
number parsed from the "Over N sold" note, else 0. The finder
itself already ranks by the full score when it ADDS products, so
this is only a re-rank of the same top set.

TRACKING: data/blog_posts.json maps product_id ->
{post_id, post_url, published_at}. It is written back after EVERY
successful publish (so a later failure cannot lose a published
post) and is committed by the workflow. NEVER re-publish a product
already in this file.

SKIP LIST (bisect tool): data/blog_skip.json lists product IDs the
publisher must never select — a JSON list, or {"ids": [...],
"reason": "..."}. It exists because the Blogger API returns a bare
HTTP 400 on the silicone suction mat on BOTH blogs (runs #1-#5 on
the old blog, run #6 on the new blog), while title and labels were
both ruled out. Skipping that one product tests whether the NEXT
product publishes — if it does, the cause is that product's data;
if it also fails, the cause is systemic (the affiliate link or the
post template). A skipped product is never published and the skip
is printed in the log. Remove an ID from the file to un-skip it.

LINK-MODE BISECT (run #9): run #8 (2026-11-29) proved the manual
shape was NOT the fix — the Y2k jacket failed with a 47-char title,
no sales-note line, no name-as-description paragraph, single-word
labels, on the new blog. Title, labels, blog and product are ALL
ruled out now. The remaining prime suspect is the s.click affiliate
link in the post body (Blogger's API may filter redirect/short
links that the web UI accepts — the manual posts carry the same
link and worked, but they were posted via the web UI, not the API).
--link-mode store builds the post with a link to the store's own
product page instead (https://home-shopping-opal.vercel.app/product/<id>)
— the buyer still reaches AliExpress through the store's /go link,
so the commission still flows. If store mode publishes, the link
was the trigger; if it also fails, the cause is the template or
the app/token, and the next bisect is a minimal post.

AUTH: Blogger API v3 writes need OAuth 2.0 — a plain API key can
only read public data (see publishers/blogger.py for the official
doc citation). Secrets come ONLY from the environment:
  BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,
  BLOGGER_REFRESH_TOKEN, BLOGGER_BLOG_ID
If any is missing the script exits 2 and publishes NOTHING (same
convention as the finder). The refresh token is minted once with
scripts/blogger_auth.py.

Usage:
    python scripts/publish_top_products.py [--dry-run] [--max 5]
        [--link-mode affiliate|store]
        --dry-run  print exactly what would be published (titles,
                   URLs, labels) without any network call. Still
                   requires the 4 env vars to be set (they may be
                   dummy values — nothing is sent anywhere).
        --max N    publish at most N products this run (default 5).
        --link-mode  Buy link in the post: "affiliate" (the
                   s.click link, default) or "store" (the store's
                   own product page — bisect tool, see LINK-MODE
                   BISECT above). Also read from BLOG_LINK_MODE.
"""

import argparse
import html
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

try:
    from find_products import score as finder_score
except Exception:  # noqa: BLE001 - fall back to a local copy of the formula
    finder_score = None

from seo import display_title as _seo_display_title  # noqa: E402


def _blog_display_name(product):
    """Cleaned display name for a blog product (same rules as the store).

    The store shows cleaned titles (seo.display_title); the blog must
    use the same words, or post titles/intros carry the raw AliExpress
    keyword stuffing the store just removed.
    """
    raw = (product.get("name_en") or product.get("name") or "").strip()
    return _seo_display_title({"id": product.get("id"), "title": raw})

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS_PATH = os.path.join(BASE_DIR, "data", "products.json")
TRACKING_PATH = os.path.join(BASE_DIR, "data", "blog_posts.json")
SKIP_PATH = os.path.join(BASE_DIR, "data", "blog_skip.json")

DEFAULT_MAX = 5
# The 3 launch products predate created_at stamping; they were added
# on the store's launch day. Missing created_at is treated as this
# date (so they are "old", never "added today").
LAUNCH_DATE = "2026-11-28"

DISCLOSURE = ("Affiliate link — we may earn a commission at no extra "
              "cost to you.")

# Store-mode Buy link (bisect tool — see LINK-MODE BISECT above):
# the post links to the store's own product page; the buyer reaches
# AliExpress through the store's /go link, so the commission still
# flows. Overridable via BLOG_STORE_URL.
STORE_BASE_URL = os.environ.get(
    "BLOG_STORE_URL", "https://home-shopping-opal.vercel.app").rstrip("/")
STORE_DISCLOSURE = ("Shop via our store — buying through the link "
                    "there may earn us a commission at no extra cost "
                    "to you.")
LINK_MODES = ("affiliate", "store")

REQUIRED_ENV = ["BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET",
                "BLOGGER_REFRESH_TOKEN", "BLOGGER_BLOG_ID"]


def _local_score(candidate):
    """Finder score formula (commission x discount x rating x log10).

    Only used if find_products cannot be imported; identical formula.
    A feedback-only product scores on the equivalent 0-5 scale
    (90% == 4.5) — the percentage itself is never a star rating.
    """
    commission = candidate.get("commission_rate") or 0
    discount = candidate.get("discount") or 0
    rating = candidate.get("rating") or 0
    if not rating and candidate.get("feedback_rate"):
        rating = candidate["feedback_rate"] / 20.0
    sales = candidate.get("sales") or 0
    return commission * discount * rating * math.log10(1 + sales)


def parse_sales(product):
    """Sales count for a product: stored number, else the note, else 0."""
    sales = product.get("sales")
    if isinstance(sales, (int, float)) and sales > 0:
        return int(sales)
    for key in ("sales_note_en", "sales_note"):
        note = product.get(key) or ""
        match = re.search(r"([\d,]+)", str(note))
        if match:
            try:
                return int(match.group(1).replace(",", ""))
            except ValueError:
                continue
    return 0


def discount_fraction(product):
    """Discount as a 0-1 fraction: discount_percent, else from prices."""
    percent = product.get("discount_percent")
    if percent is not None:
        try:
            return float(percent) / 100.0
        except (TypeError, ValueError):
            pass
    price = product.get("price_usd")
    old = product.get("old_price_usd")
    if price and old and old > price:
        return (old - price) / old
    return 0.0


def product_score(product):
    """Finder score for a store product (see RANKING NOTE above)."""
    candidate = {
        "commission_rate": product.get("commission_rate") or 1.0,
        "discount": discount_fraction(product),
        "rating": product.get("rating") or 0,
        "feedback_rate": product.get("feedback_rate") or 0,
        "sales": parse_sales(product),
    }
    if finder_score is not None:
        return finder_score(candidate)
    return _local_score(candidate)


def created_date(product):
    """YYYY-MM-DD the product was added (launch date if unstamped)."""
    raw = (product.get("created_at") or "").strip()
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    return LAUNCH_DATE


def load_skip_ids(path=SKIP_PATH):
    """Product IDs the publisher must never select (bisect tool).

    Accepts a JSON list ["id", ...] or {"ids": [...], "reason": ...}.
    A missing or malformed file means nothing is skipped.
    """
    data = load_json(path, [])
    if isinstance(data, dict):
        data = data.get("ids", [])
    if not isinstance(data, list):
        return set()
    return {str(item).strip() for item in data if str(item).strip()}


def select_products(products, published_ids, today, max_n,
                    skipped_ids=frozenset()):
    """Top N never-published products: today's first, else the newest.

    Returns a list of product dicts, ranked by finder score within
    each group. Products without an affiliate link are skipped here
    (they are never publishable); so are IDs in skipped_ids (the
    blog skip list — see the module docstring).
    """
    candidates = [
        p for p in products
        if p.get("id") not in published_ids
        and p.get("id") not in skipped_ids
        and (p.get("affiliate_link") or "").strip().startswith(
            "https://s.click.aliexpress.com/")
    ]
    today_added = [p for p in candidates
                   if created_date(p) == today]
    if today_added:
        pool = sorted(today_added, key=product_score, reverse=True)
    else:
        pool = sorted(
            candidates,
            key=lambda p: (created_date(p), product_score(p)),
            reverse=True)
    return pool[:max_n]


def money(value):
    """$3.01 formatting (two decimals, no invented precision)."""
    try:
        return "$%.2f" % float(value)
    except (TypeError, ValueError):
        return None


def _short_name(name, max_len):
    """Cut a product name at a word boundary to fit max_len chars."""
    name = (name or "").strip()
    if len(name) <= max_len:
        return name
    cut = name[:max_len].rsplit(" ", 1)[0].strip()
    return cut or name[:max_len].strip()


def build_search_description(product):
    """1-2 sentence search description from real product data only.

    WHY THIS EXISTS: the Blogger API v3 Post resource has NO
    searchDescription field. Both authoritative sources agree —
    the official reference (developers.google.com/blogger/docs/
    3.0/reference/posts lists only kind/id/blog/published/updated/
    url/selfLink/title/titleLink/content/images/author/replies/
    labels/location/status) and the live discovery document
    (googleapis.com/discovery/v1/apis/blogger/v3/rest — the Post
    schema has no searchDescription property). insert/patch/update
    all take that same Post schema, so a searchDescription sent in
    any API body is silently ignored. The only way to set a post's
    Search Description is the Blogger dashboard (Post settings ->
    Search Description), one post at a time. (One third-party Apps
    Script tutorial shows patching it, but with no proof it stuck
    — Google APIs drop unknown fields without an error.)

    So this sentence is used TWO ways:
    1. As the FIRST paragraph of every auto-published post body —
       Blogger auto-generates a post's description from the post's
       first text (verified live 2026-11-29: the desktop-charger
       post's BlogPosting description is exactly its first text,
       "Price: $17.60 (was $42.79, 58% off) Rating: 4.5 ..."),
       and Google's snippet comes from page content when no meta
       description exists. A real sentence first gives Google a
       proper snippet instead of a price fragment.
    2. As the text to paste into the Search Description field in
       the Blogger dashboard for posts already published (see
       BLOG_AUTOPUBLISH.md — the 3 live posts' texts are listed
       there).

    Only real data is used (name, sale price, discount %, rating).
    Nothing is invented: no "free shipping", no "best price".
    Capped at 150 chars (Blogger truncates search descriptions
    around there).
    """
    name = _short_name(_blog_display_name(product), 60)
    price = money(product.get("price_usd"))
    discount_pct = round(discount_fraction(product) * 100)
    rating = product.get("rating")
    feedback = product.get("feedback_rate")
    # A rating above 5 is a legacy feedback percentage in the wrong
    # field — never write it as "/5".
    if isinstance(rating, (int, float)) and rating > 5:
        if not feedback:
            feedback = rating
        rating = None
    if price and discount_pct > 0:
        first = "%s — now %s (%d%% off) on AliExpress" % (
            name, price, discount_pct)
    elif price:
        first = "%s — now %s on AliExpress" % (name, price)
    else:
        first = "%s — deal on AliExpress" % name
    if rating:
        first += ", rated %s/5" % rating
    elif feedback:
        first += ", %s%% positive feedback" % feedback
    text = "%s. Top deal from Home Shopping." % first
    if len(text) > 150:
        cut = text[:150].rsplit(" ", 1)[0].strip()
        text = (cut or text[:150].strip()).rstrip(".") + "."
    return text


def blog_label(category):
    """Single-word Blogger label for a store category.

    Blogger's API returns a bare HTTP 400 (no error detail) for some
    label combinations. All 3 manual posts (web UI) used single-word
    labels (Electronics/Fashion/Gaming + Deals) and published fine;
    all 4 API attempts failed on the first product, whose label was
    the multi-word "Phone Accessories" — even after the title was cut
    to 81 chars (run #4), so the title is ruled out and the label is
    the prime suspect. Map known multi-word categories to one word;
    anything else falls back to its first word.
    """
    mapping = {
        "Phone Accessories": "Phones",
        "Car Accessories": "Cars",
        "Pet Supplies": "Pets",
    }
    category = (category or "General").strip()
    if category in mapping:
        return mapping[category]
    return category.split()[0] if category.split() else "General"


def build_post(product, link_mode="affiliate", today=None):
    """(title, html_body, labels) for one product. No invented claims.

    The shape copies the 3 MANUAL posts (web UI, all published fine):
    short title (~51-55 chars), image, price, rating, Buy link,
    disclosure — NO sales-note line, and NO description paragraph
    when the description is just the product name repeated.

    CORRECTION to the earlier diagnosis: "title ruled out" was
    WRONG. Run #4 only proved that cutting 150 -> 81 chars did not
    fix the 400. All 3 manual titles are 51-55 chars and worked;
    every API title was 78-150 chars and failed (runs #1-#7). So
    title length is a live suspect again — the title is now capped
    at 55 chars total, like the manual ones. The sales-note line and
    the name-as-description paragraph are dropped for the same
    reason: the manual posts have neither.

    CORRECTION #2 (run #8, 2026-11-29): the manual shape was NOT
    the fix either — the Y2k jacket failed with a 47-char title.
    Title, labels, blog and product are all ruled out now. The
    remaining prime suspect is the s.click affiliate link in the
    body, so link_mode="store" builds the post with a link to the
    store's own product page instead (see LINK-MODE BISECT above).
    Only the Buy link and the disclosure change; title, labels,
    image, price and rating are identical in both modes.

    SEARCH DESCRIPTION (2026-11-29): the Blogger API cannot set a
    post's Search Description (no such field in the v3 Post
    resource), so build_search_description() is placed as the FIRST
    paragraph of the body instead — Blogger auto-generates a post's
    description from its first text, and Google's snippet comes
    from page content. The same text is what gets pasted into the
    dashboard's Search Description field for already-published
    posts (see BLOG_AUTOPUBLISH.md).
    """
    if link_mode not in LINK_MODES:
        raise ValueError("unknown link_mode %r (want affiliate|store)"
                         % (link_mode,))
    if today is None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # Cleaned display name (same rules as the store) — the raw name
    # is keyword-stuffed AliExpress text, and cutting it at 55 chars
    # produced truncated fragments ("Large curved retro style").
    # Keep the raw name only for the description comparison below:
    # description == raw name means "no real description", and the
    # paragraph must stay dropped.
    raw_name = (product.get("name_en") or product.get("name") or "").strip()
    name = _blog_display_name(product)
    description = (product.get("description_en")
                   or product.get("description") or "").strip()
    discount = discount_fraction(product)
    discount_pct = round(discount * 100)
    if discount_pct > 0:
        suffix = " — %d%% Off on AliExpress" % discount_pct
    else:
        suffix = " on AliExpress"
    # Total title length <= 55 chars (the manual posts are 51-55).
    # Cut the name at a word boundary to fit; fall back to a hard
    # cut if the first word alone is too long.
    max_name = 55 - len(suffix)
    short_name = name
    if len(short_name) > max_name:
        cut = short_name[:max_name].rsplit(" ", 1)[0].strip()
        short_name = cut or short_name[:max_name].strip()
    title = "%s%s" % (short_name, suffix)

    parts = []
    # Search description first (see build_search_description):
    # Blogger's auto-generated post description comes from the
    # post's first text, so this real sentence — not the price
    # line — is what Google shows as the snippet.
    parts.append("<p>%s</p>" % html.escape(
        build_search_description(product)))
    image = (product.get("image") or "").strip()
    if image:
        parts.append('<p><img src="%s" alt="%s" /></p>'
                     % (html.escape(image, quote=True),
                        html.escape(short_name, quote=True)))
    # A real description only: finder products carry no description,
    # so description == raw name there — repeating the name as a
    # paragraph adds nothing (the manual posts have a real sentence).
    if description and description != raw_name:
        parts.append("<p>%s</p>" % html.escape(description))
    price = money(product.get("price_usd"))
    old_price = money(product.get("old_price_usd"))
    if price:
        if old_price and discount_pct > 0:
            parts.append("<p><strong>Price:</strong> %s (was %s, %d%% "
                         "off)</p>" % (price, old_price, discount_pct))
        else:
            parts.append("<p><strong>Price:</strong> %s</p>" % price)
        # Prices move on AliExpress, so the post states when it was
        # checked and points at the store for today's price.
        parts.append("<p>Price checked on %s — see the Home Shopping "
                     "store for today's price.</p>" % today)
    rating = product.get("rating")
    if rating:
        parts.append("<p><strong>Rating:</strong> %s</p>"
                     % html.escape(str(rating)))
    # Every post links to the store product page as well as (in
    # affiliate mode) to AliExpress: the blog->store link was missing
    # from 9 of 12 live posts. The commission still flows — the
    # buyer reaches AliExpress through the store's /go link.
    # Store-skills Dec 5: tag the blog->store link with UTM so
    # blog-driven visits are attributable in GA4 (campaign blog /
    # referral) instead of landing as plain referral. The affiliate
    # (s.click) link itself is never tagged.
    buy_url = ("%s/product/%s?utm_source=blog&utm_medium=referral"
               % (STORE_BASE_URL, product.get("id", "")))
    if link_mode == "store":
        parts.append('<p><a href="%s">View this deal on Home Shopping'
                     '</a></p>' % html.escape(buy_url, quote=True))
        parts.append("<p>%s</p>" % STORE_DISCLOSURE)
    else:
        parts.append('<p><a href="%s">Buy on AliExpress</a></p>'
                     % html.escape(product["affiliate_link"], quote=True))
        parts.append("<p>%s</p>" % DISCLOSURE)
        parts.append('<p><a href="%s">View this deal on Home Shopping'
                     '</a></p>' % html.escape(buy_url, quote=True))

    category = (product.get("category_en") or product.get("category")
                or "General").strip()
    labels = [blog_label(category), "Deals"]
    return title, "\n".join(parts), labels


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_tracking(tracking):
    """Write data/blog_posts.json atomically (temp file + replace)."""
    tmp_path = TRACKING_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(tracking, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, TRACKING_PATH)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Publish the top new store products to Blogger.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be published; no network.")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX,
                        help="Max products to publish (default 5).")
    parser.add_argument("--link-mode", choices=LINK_MODES,
                        default=os.environ.get("BLOG_LINK_MODE",
                                               "affiliate"),
                        help="Buy link in the post: affiliate (s.click "
                             "link, default) or store (product page on "
                             "our store — bisect tool).")
    args = parser.parse_args(argv)

    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print("ERROR: missing Blogger credentials: %s. Set them as "
              "environment variables (GitHub secrets in the workflow); "
              "nothing was published." % ", ".join(missing))
        return 2

    store_data = load_json(PRODUCTS_PATH, {})
    products = store_data.get("products", [])
    tracking = load_json(TRACKING_PATH, {})
    published_ids = set(tracking.keys())
    skipped_ids = load_skip_ids()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    selected = select_products(products, published_ids, today, args.max,
                               skipped_ids)
    skipped_no_link = [
        p.get("id") for p in products
        if p.get("id") not in published_ids
        and not (p.get("affiliate_link") or "").strip().startswith(
            "https://s.click.aliexpress.com/")]
    for product_id in skipped_no_link:
        print("  skipped %s: no affiliate link — never published."
              % product_id)
    for product_id in sorted(skipped_ids):
        if any(p.get("id") == product_id for p in products):
            print("  skipped %s: in blog skip list (bisect — suspected "
                  "Blogger 400 trigger)."
                  % product_id)
    if not selected:
        print("Nothing new to publish "
              "(%d product(s) in the store, %d already published)."
              % (len(products), len(published_ids)))
        return 0

    print("Selected %d product(s) to publish "
          "(today %s, cap %d, link mode %s):"
          % (len(selected), today, args.max, args.link_mode))
    posts = []
    for product in selected:
        title, body, labels = build_post(product, args.link_mode,
                                         today=today)
        posts.append((product, title, body, labels))
        print("  - %s | %s | labels: %s"
              % (product.get("id"), title, ", ".join(labels)))
        print("    search: %s" % build_search_description(product))

    if args.dry_run:
        print("Dry run: nothing was published and no network call "
              "was made.")
        return 0

    from publishers.registry import get_publisher

    publisher = get_publisher("blogger")
    published = 0
    for product, title, body, labels in posts:
        result = publisher.publish_draft(title, body, labels=labels,
                                         dry_run=False)
        if result.get("status") != "published":
            print("ERROR publishing %s: %s Stopping — nothing "
                  "further was published."
                  % (product.get("id"), result.get("detail")))
            return 2
        tracking[product["id"]] = {
            "post_id": result.get("post_id"),
            "post_url": result.get("url"),
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        save_tracking(tracking)
        published += 1
        print("  published %s -> %s"
              % (product.get("id"), result.get("url")))
    print("Published %d post(s) to the blog." % published)
    return 0


if __name__ == "__main__":
    sys.exit(main())
