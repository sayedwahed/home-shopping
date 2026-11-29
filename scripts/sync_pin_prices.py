#!/usr/bin/env python3
"""Keep Pinterest pin prices in sync with the store (price sync).

WHY: pins live for months/years on Pinterest while AliExpress
prices move. A pin that still says "$1.44" after the price rose
to $2.10 misleads the clicker and wastes the pin. This script
re-renders each pinned product's title and description from the
CURRENT store price and PATCHes the live pin — so old pins stay
honest without being deleted and re-pinned (which would lose
their saves and ranking).

WHAT PINTEREST ALLOWS: a pin's title, description and board can
be changed after creation — its LINK and IMAGE can never be
changed. This script PATCHes ONLY title + description (see
publishers.pinterest.update_pin), so a pin keeps its original
affiliate destination and image, and the commission path is
untouched. The title/description are rebuilt with the SAME
playbook formulas the publisher uses (Template 1 + Template A
from scripts/publish_top_pins.py — imported, never duplicated).

TRACKING: data/pinterest_pins.json maps product_id ->
{pin_id, pin_url, product_id, image_url, title, last_price,
pinned_at, updated_at}. last_price is the price the pin's text
last showed; it is updated ONLY after a successful PATCH. If the
file does not exist, it is seeded from the 3 LIVE manual pins
(verified 2026-11-29 ~12:25 EET — pin IDs and prices below are
the verified ones, matched to the catalog by affiliate link).

AUTH: Pinterest API v5 writes need OAuth 2.0. Secrets come ONLY
from the environment:
  PINTEREST_ACCESS_TOKEN
If it is missing the script exits 2 and changes NOTHING (same
convention as the finder and the publishers). The token is minted
once with scripts/pinterest_auth.py and refreshed by the
publisher pipeline.

Usage:
    python scripts/sync_pin_prices.py [--dry-run]
        --dry-run  print exactly what would change (old -> new
                   price, rebuilt title) without any network
                   call. Still requires PINTEREST_ACCESS_TOKEN
                   to be set (it may be a dummy value — nothing
                   is sent anywhere).
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from publish_top_pins import (  # noqa: E402 - reuse the pin formulas
    build_description, build_title, money)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS_PATH = os.path.join(BASE_DIR, "data", "products.json")
TRACKING_PATH = os.path.join(BASE_DIR, "data", "pinterest_pins.json")

REQUIRED_ENV = ["PINTEREST_ACCESS_TOKEN"]

# The 3 LIVE manual pins (verified 2026-11-29 ~12:25 EET by opening
# each pin and checking its Visit link = the store's s.click link).
# (pin_id, affiliate_link, price_usd at pin time). Matched to the
# catalog by affiliate link — never by name. If a link ever stops
# matching a catalog product, that pin is skipped and reported.
MANUAL_PINS = [
    ("1133288693775746056",
     "https://s.click.aliexpress.com/e/_c2ygYJ9x", 1.44),
    ("1133288693775746109",
     "https://s.click.aliexpress.com/e/_c3Y9RsCV", 7.53),
    ("1133288693775746181",
     "https://s.click.aliexpress.com/e/_c44T0mtB", 4.20),
]
# When the 3 manual pins were verified live (~12:25 EET = 10:25 UTC).
MANUAL_PINS_PINNED_AT = "2026-11-29T10:25:00+00:00"


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_tracking(tracking):
    """Write data/pinterest_pins.json atomically (temp file + replace)."""
    tmp_path = TRACKING_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(tracking, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, TRACKING_PATH)


def seed_tracking(products):
    """Build tracking from the 3 verified manual pins.

    Returns (tracking, skipped): tracking maps product_id -> entry
    (same shape publish_top_pins.py writes, plus last_price);
    skipped is a list of (pin_id, link) that matched no catalog
    product — those pins are never invented into the file.
    """
    by_link = {}
    for product in products:
        link = (product.get("affiliate_link") or "").strip()
        if link:
            by_link[link] = product
    tracking = {}
    skipped = []
    for pin_id, link, price in MANUAL_PINS:
        product = by_link.get(link)
        if product is None:
            skipped.append((pin_id, link))
            continue
        product_id = product.get("id")
        tracking[product_id] = {
            "pin_id": pin_id,
            "pin_url": "https://www.pinterest.com/pin/%s/" % pin_id,
            "product_id": product_id,
            "image_url": (product.get("image") or "").strip(),
            "title": build_title(product),
            "last_price": price,
            "pinned_at": MANUAL_PINS_PINNED_AT,
        }
    return tracking, skipped


def current_price(product):
    """Current store price as a float, or None if the product has none."""
    try:
        price = float(product.get("price_usd"))
    except (TypeError, ValueError):
        return None
    return price


def price_changed(entry, product):
    """True when the pin's text is out of date with the store price.

    A missing last_price means the pin was created by the publisher
    (which does not stamp it) — treat it as needing a first sync so
    the pin's text is set to the current price and stamped.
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
    return abs(price - last) > 0.005


def rebuild_pin_text(product):
    """(title, description) for a product at its CURRENT price."""
    return build_title(product), build_description(product)


def find_changes(products, tracking):
    """(changes, skipped) for one sync run.

    changes: [(product, entry, old_price, new_price)] — one per
    pinned product whose store price differs from last_price.
    skipped: human-readable lines for tracked entries that cannot
    be synced (product gone from the catalog, entry without a
    pin_id, or product without a price).
    """
    by_id = {p.get("id"): p for p in products if p.get("id")}
    changes = []
    skipped = []
    for product_id, entry in tracking.items():
        if not isinstance(entry, dict):
            skipped.append("%s: tracking entry is not an object — "
                           "skipped." % product_id)
            continue
        pin_id = entry.get("pin_id")
        if not pin_id:
            skipped.append("%s: no pin_id in tracking — skipped."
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
        if price_changed(entry, product):
            changes.append((product, entry, entry.get("last_price"),
                            price))
    return changes, skipped


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Sync Pinterest pin prices with the store.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would change; no network.")
    args = parser.parse_args(argv)

    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print("ERROR: missing Pinterest credentials: %s. Set them as "
              "environment variables (GitHub secrets in the workflow); "
              "nothing was changed." % ", ".join(missing))
        return 2

    store_data = load_json(PRODUCTS_PATH, {})
    products = store_data.get("products", [])
    seeded = False
    if os.path.exists(TRACKING_PATH):
        tracking = load_json(TRACKING_PATH, {})
    else:
        tracking, seed_skipped = seed_tracking(products)
        seeded = True
        if args.dry_run:
            print("Tracking file does not exist — would seed it from "
                  "the %d verified manual pin(s) (dry run: file not "
                  "written)." % len(tracking))
        else:
            save_tracking(tracking)
            print("Seeded tracking from the %d verified manual pin(s)."
                  % len(tracking))
        for pin_id, link in seed_skipped:
            print("  skipped pin %s: affiliate link %s matches no "
                  "catalog product — not seeded." % (pin_id, link))

    changes, skipped = find_changes(products, tracking)
    for line in skipped:
        print("  skipped %s" % line)
    if not changes:
        print("nothing to update "
              "(%d pinned product(s) checked, prices all current)."
              % len(tracking))
        return 0

    if args.dry_run:
        print("Would update %d pin(s) "
              "(price changed since the pin was last synced):"
              % len(changes))
    else:
        print("Updating %d pin(s) "
              "(price changed since the pin was last synced):"
              % len(changes))
    plan = []
    for product, entry, old_price, new_price in changes:
        title, description = rebuild_pin_text(product)
        plan.append((product, entry, old_price, new_price,
                     title, description))
        print("  - %s | %s -> %s | %s"
              % (product.get("id"), money(old_price), money(new_price),
                 title))
        print("    desc: %s" % description)

    if args.dry_run:
        print("Dry run: nothing was updated and no network call "
              "was made.")
        return 0

    from publishers.pinterest import PinterestApiError, update_pin

    updated = 0
    for product, entry, old_price, new_price, title, description in plan:
        try:
            update_pin(os.environ["PINTEREST_ACCESS_TOKEN"],
                       entry["pin_id"], title, description)
        except PinterestApiError as exc:
            print("ERROR updating pin %s (%s): %s Stopping — nothing "
                  "further was updated."
                  % (entry["pin_id"], product.get("id"), exc))
            return 2
        entry["last_price"] = new_price
        entry["title"] = title
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_tracking(tracking)
        updated += 1
        print("  updated %s (pin %s) -> %s"
              % (product.get("id"), entry["pin_id"], money(new_price)))
    print("Updated %d pin(s) on Pinterest." % updated)
    return 0


if __name__ == "__main__":
    sys.exit(main())
