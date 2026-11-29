#!/usr/bin/env python3
"""Keep Blogger post prices in sync with the store (price sync).

WHY: blog posts are static once published while AliExpress prices
move. A post that still says "$21.82" after the price rose to
$25.00 misleads the reader and wastes the click. This script
re-renders each published product's post from the CURRENT store
price and PUTs the update — so old posts stay honest without
being deleted and re-published (which would lose their URL,
comments and ranking).

WHAT BLOGGER ALLOWS: a post is updated with a PUT of the FULL
post resource to /blogs/{blogId}/posts/{postId} (see
publishers.blogger.update_post). The post keeps its id, URL and
published date; only its title, content and labels change. The
post is rebuilt with the SAME build_post() the publisher uses
(scripts/publish_top_products.py — imported, never duplicated),
in affiliate link mode, so the Buy link and disclosure are
identical to a freshly published post.

TRACKING: data/blog_posts.json is SHARED with the publisher
(publish_top_products.py writes {post_id, post_url,
published_at} per product). This script only ADDS two fields
per entry: last_price (the price the post text last showed)
and last_discount_pct (the discount % the title last showed),
plus updated_at. Both are stamped ONLY after a successful PUT,
and the file is saved atomically after each success.

SEEDING — NO silent seeding: the 3 posts published by run #14
(2026-11-29) were written by the publisher, which does not
stamp last_price, so their entries carry NO last_price. This
script does NOT seed last_price from the current store price —
that would silently accept any drift that already happened
(a post whose price already moved would be marked "current"
and never fixed). Instead, an entry without last_price is
treated as needing a FIRST SYNC: the post is rebuilt from the
current store data and PUT, then stamped. If the price never
moved, the rebuild is identical content, so the PUT changes
nothing visible on the post — it only stamps the tracking.
After the first sync, only a real price or discount change
triggers an update.

AUTH: Blogger API v3 writes need OAuth 2.0. Secrets come ONLY
from the environment:
  BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,
  BLOGGER_REFRESH_TOKEN, BLOGGER_BLOG_ID
If any is missing the script exits 2 and changes NOTHING (same
convention as the finder and the publishers). The refresh token
is minted once with scripts/blogger_auth.py.

Usage:
    python scripts/sync_blog_prices.py [--dry-run] [--max N]
        --dry-run  print exactly what would change (old -> new
                   price and discount, rebuilt title) without
                   any network call. Still requires the 4 env
                   vars to be set (they may be dummy values —
                   nothing is sent anywhere).
        --max N    update at most N posts this run (default: all
                   stale posts).
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from publish_top_products import (  # noqa: E402 - reuse the post builder
    build_post, discount_fraction, money)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS_PATH = os.path.join(BASE_DIR, "data", "products.json")
TRACKING_PATH = os.path.join(BASE_DIR, "data", "blog_posts.json")

REQUIRED_ENV = ["BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET",
                "BLOGGER_REFRESH_TOKEN", "BLOGGER_BLOG_ID"]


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


def current_price(product):
    """Current store price as a float, or None if the product has none."""
    try:
        price = float(product.get("price_usd"))
    except (TypeError, ValueError):
        return None
    return price


def current_discount_pct(product):
    """Current discount as a whole percent (what build_post prints)."""
    return round(discount_fraction(product) * 100)


def price_changed(entry, product):
    """True when the post's text is out of date with the store.

    Either the price moved (more than half a cent — the post
    prints two decimals) or the discount % moved (the title
    prints the whole percent). A missing last_price means the
    post was published by the publisher, which does not stamp
    it — treat it as needing a first sync (see SEEDING above)
    so the post's text is set to the current price and stamped,
    never silently accepted as current.
    """
    price = current_price(product)
    if price is None:
        return False
    last = entry.get("last_price")
    if last is None:
        return True
    try:
        last = float(last)
    except (TypeError, ValueError):
        return True
    if abs(price - last) > 0.005:
        return True
    last_pct = entry.get("last_discount_pct")
    if last_pct is None:
        return True
    try:
        last_pct = int(last_pct)
    except (TypeError, ValueError):
        return True
    return current_discount_pct(product) != last_pct


def rebuild_post(product):
    """(title, html_body, labels) for a product at its CURRENT price."""
    return build_post(product)


def find_changes(products, tracking):
    """(changes, skipped) for one sync run.

    changes: [(product, entry, old_price, new_price,
               old_discount_pct, new_discount_pct)] — one per
    published product whose store price or discount differs from
    what the post last showed (or whose entry was never stamped).
    skipped: human-readable lines for tracked entries that cannot
    be synced (product gone from the catalog, entry without a
    post_id, product without a price or affiliate link).
    """
    by_id = {p.get("id"): p for p in products if p.get("id")}
    changes = []
    skipped = []
    for product_id, entry in tracking.items():
        if not isinstance(entry, dict):
            skipped.append("%s: tracking entry is not an object — "
                           "skipped." % product_id)
            continue
        post_id = entry.get("post_id")
        if not post_id:
            skipped.append("%s: no post_id in tracking — skipped."
                           % product_id)
            continue
        product = by_id.get(product_id)
        if product is None:
            skipped.append("%s: product no longer in the store "
                           "catalog — skipped." % product_id)
            continue
        price = current_price(product)
        if price is None:
            skipped.append("%s: product has no price — skipped."
                           % product_id)
            continue
        if not (product.get("affiliate_link") or "").strip():
            skipped.append("%s: product has no affiliate link — "
                           "the post cannot be rebuilt — skipped."
                           % product_id)
            continue
        if price_changed(entry, product):
            try:
                old_pct = int(entry.get("last_discount_pct"))
            except (TypeError, ValueError):
                old_pct = None
            changes.append((product, entry, entry.get("last_price"),
                            price, old_pct,
                            current_discount_pct(product)))
    return changes, skipped


def _show_price(value):
    """Printable price: $3.01, or '(not stamped)' when never stamped."""
    if value is None:
        return "(not stamped)"
    return money(value)


def _show_pct(value):
    """Printable discount: 56%, or '(not stamped)' when never stamped."""
    if value is None:
        return "(not stamped)"
    return "%d%%" % value


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Sync Blogger post prices with the store.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would change; no network.")
    parser.add_argument("--max", type=int, default=None,
                        help="Update at most N posts (default: all "
                             "stale posts).")
    args = parser.parse_args(argv)

    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print("ERROR: missing Blogger credentials: %s. Set them as "
              "environment variables (GitHub secrets in the workflow); "
              "nothing was changed." % ", ".join(missing))
        return 2

    store_data = load_json(PRODUCTS_PATH, {})
    products = store_data.get("products", [])
    tracking = load_json(TRACKING_PATH, {})

    changes, skipped = find_changes(products, tracking)
    for line in skipped:
        print("  skipped %s" % line)
    if args.max is not None:
        capped = changes[:args.max]
        if len(capped) < len(changes):
            print("  (capped at %d of %d stale post(s) by --max %d)"
                  % (len(capped), len(changes), args.max))
        changes = capped
    if not changes:
        print("nothing to update "
              "(%d published post(s) checked, prices all current)."
              % len(tracking))
        return 0

    if args.dry_run:
        print("Would update %d post(s) "
              "(price or discount changed since the post was last "
              "synced):" % len(changes))
    else:
        print("Updating %d post(s) "
              "(price or discount changed since the post was last "
              "synced):" % len(changes))
    plan = []
    for (product, entry, old_price, new_price,
         old_pct, new_pct) in changes:
        title, body, labels = rebuild_post(product)
        plan.append((product, entry, old_price, new_price,
                     old_pct, new_pct, title, body, labels))
        print("  - %s | %s -> %s | %s -> %s | %s"
              % (product.get("id"), _show_price(old_price),
                 _show_price(new_price), _show_pct(old_pct),
                 _show_pct(new_pct), title))
        print("    post: %s" % entry.get("post_url"))

    if args.dry_run:
        print("Dry run: nothing was updated and no network call "
              "was made.")
        return 0

    from publishers.blogger import (
        BloggerApiError, exchange_refresh_token, update_post)

    try:
        access_token = exchange_refresh_token(
            os.environ["BLOGGER_CLIENT_ID"],
            os.environ["BLOGGER_CLIENT_SECRET"],
            os.environ["BLOGGER_REFRESH_TOKEN"])
    except BloggerApiError as exc:
        print("ERROR exchanging refresh token: %s Stopping — nothing "
              "was updated." % exc)
        return 2

    blog_id = os.environ["BLOGGER_BLOG_ID"]
    updated = 0
    for (product, entry, old_price, new_price, old_pct, new_pct,
         title, body, labels) in plan:
        try:
            update_post(blog_id, access_token, entry["post_id"],
                        title, body, labels=labels)
        except BloggerApiError as exc:
            print("ERROR updating post %s (%s): %s Stopping — nothing "
                  "further was updated."
                  % (entry["post_id"], product.get("id"), exc))
            return 2
        entry["last_price"] = new_price
        entry["last_discount_pct"] = new_pct
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_tracking(tracking)
        updated += 1
        print("  updated %s (post %s) -> %s"
              % (product.get("id"), entry["post_id"],
                 _show_price(new_price)))
    print("Updated %d post(s) on Blogger." % updated)
    return 0


if __name__ == "__main__":
    sys.exit(main())
