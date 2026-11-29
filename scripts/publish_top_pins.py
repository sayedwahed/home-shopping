#!/usr/bin/env python3
"""Pin the store's top products to Pinterest (official API v5).

One pin per product, up to 5 a day (owner's decision 2026-11-29,
from the Pinterest clone playbook). Runs in a daily workflow, using
the playbook's title/description templates — see
~/workspace/goals/home-shopping-store-development/hidden_files/
pinterest-clone-playbook.md (sections 3-4 for the templates,
section 11 for the API, section 12 for the daily checklist).

SELECTION:
* Only products that have an s.click affiliate link AND an image
  are candidates. A product WITHOUT an affiliate link is skipped —
  it is never pinned and no link is ever invented.
* A product pinned in the last 7 days is skipped (playbook rule:
  never repeat a product pinned in the last 7 days). A product MAY
  be pinned again after 7 days, but ONLY with a different image —
  the image URL is tracked too, and an image that was ever pinned
  is never pinned again (playbook: a "fresh pin" needs a NEW image;
  re-titling the same image does not count since TransActV2).
* One product per category where possible (spread across boards —
  never 5 pins to one board in a day); a second pass fills any
  remaining slots with the next-best products.
* Ranking is the finder score (commission x discount x rating x
  log10(1+sales) — see scripts/find_products.py).
* The Underwear category is NEVER pinned by this script: the
  playbook allows it only with a plain flat-lay image, and the
  script cannot verify an image — when in doubt, don't pin it.

TEMPLATES (playbook defaults, never invented claims):
* Title — Template 1: "[Product] — [X]% Off, Only $[price]".
  Keyword first, exact price/% in the title, 40-70 chars ideal,
  hard cap 100 (Pinterest max). Long names are cut at a word
  boundary.
* Description — Template A (deal-first): "[Product keyword],
  $[price] (was $[old], [X]% off), rated [rating]★. [One benefit
  sentence.] Shop now — link in pin. Affiliate link — we may earn
  a commission at no extra cost to you." Keyword + price in the
  first 50 chars, 200-300 chars target, hard cap 800. The benefit
  sentence comes from the product's own description when it is a
  real sentence distinct from the name; otherwise a short
  category-neutral template line is used (no product-specific
  claim is ever invented).

TRACKING: data/pinterest_pins.json maps product_id ->
{pin_id, pin_url, board_id, image_url, title, pinned_at}. It is
written back after EVERY successful pin (so a later failure cannot
lose a published pin). The script pins to ONE board for now
(PINTEREST_BOARD_ID — the flagship "Home Shopping Deals" board);
per-board routing comes when the other 11 playbook boards exist.

AUTH: Pinterest API v5 writes need OAuth 2.0 — the access token is
minted once (after the developer app is granted Standard access)
and stored as a GitHub secret (see publishers/pinterest.py).
Secrets come ONLY from the environment:
  PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID
If any is missing the script exits 2 and publishes NOTHING (same
convention as the finder and the Blogger publisher).

CADENCE NOTE: the playbook ramps 3 pins/day in week 1
(2026-11-29 → 12-05), then 5/day. The daily workflow passes
--max 3 during week 1; the script's own default cap is 5.

Usage:
    python scripts/publish_top_pins.py [--dry-run] [--max 5]
        --dry-run  print exactly what would be pinned (titles,
                   descriptions, links, images) without any
                   network call. Still requires the 2 env vars
                   to be set (they may be dummy values — nothing
                   is sent anywhere).
        --max N    pin at most N products this run (default 5).
"""

import argparse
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

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRODUCTS_PATH = os.path.join(BASE_DIR, "data", "products.json")
TRACKING_PATH = os.path.join(BASE_DIR, "data", "pinterest_pins.json")

DEFAULT_MAX = 5
REPEAT_BAN_DAYS = 7

# The playbook allows Underwear pins only with a verified plain
# flat-lay image; this script cannot verify images, so it never
# pins the category at all.
SKIP_CATEGORIES = {"Underwear"}

DISCLOSURE = ("Affiliate link — we may earn a commission at no extra "
              "cost to you.")

# Category-neutral benefit lines (template copy, used ONLY when the
# product has no distinct description of its own — see
# benefit_sentence). No product-specific claim is invented here.
BENEFIT_LINES = {
    "Electronics": "A handy gadget for everyday projects.",
    "Home": "A practical find for your home.",
    "Phone Accessories": "A handy accessory for your phone.",
    "Fashion": "An affordable style find.",
    "Beauty": "A simple step for your skincare routine.",
    "Shoes": "Comfort that fits your day.",
    "Sports": "Gear for your active days.",
    "Toys": "A fun pick for playtime.",
    "Baby": "A useful essential for little ones.",
    "Pet Supplies": "Something handy for pet care.",
    "Office": "A useful addition to your desk setup.",
    "Car Accessories": "A handy extra for your car.",
    "Gaming": "A useful upgrade for your setup.",
    "General": "A practical pick at a great price.",
}

REQUIRED_ENV = ["PINTEREST_ACCESS_TOKEN", "PINTEREST_BOARD_ID"]

# Pinterest API v5 hard limits (playbook section 11).
MAX_TITLE = 100
MAX_DESCRIPTION = 800
MAX_LINK = 2048


def _local_score(candidate):
    """Finder score formula (commission x discount x rating x log10).

    Only used if find_products cannot be imported; identical formula.
    """
    commission = candidate.get("commission_rate") or 0
    discount = candidate.get("discount") or 0
    rating = candidate.get("rating") or 0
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
    """Finder score for a store product (same convention as the
    Blogger publisher: missing commission counts as 1.0)."""
    candidate = {
        "commission_rate": product.get("commission_rate") or 1.0,
        "discount": discount_fraction(product),
        "rating": product.get("rating") or 0,
        "sales": parse_sales(product),
    }
    if finder_score is not None:
        return finder_score(candidate)
    return _local_score(candidate)


def money(value):
    """$3.01 formatting (two decimals, no invented precision)."""
    try:
        return "$%.2f" % float(value)
    except (TypeError, ValueError):
        return None


def _cut_at_word(text, budget):
    """Cut text to at most `budget` chars at a word boundary."""
    text = (text or "").strip()
    if len(text) <= budget:
        return text
    cut = text[:budget].rsplit(" ", 1)[0].strip()
    return cut or text[:budget].strip()


def build_title(product):
    """Pin title — playbook Template 1 (default).

    "[Product] — [X]% Off, Only $[price]". Ideal 40-70 chars,
    hard cap 100. The name is cut at a word boundary to fit.
    """
    name = (product.get("name_en") or product.get("name") or "").strip()
    discount_pct = round(discount_fraction(product) * 100)
    price = money(product.get("price_usd"))
    if discount_pct > 0 and price:
        suffix = " — %d%% Off, Only %s" % (discount_pct, price)
    elif price:
        suffix = " — Only %s" % price
    else:
        suffix = ""
    short = _cut_at_word(name, 70 - len(suffix))
    title = "%s%s" % (short, suffix)
    if len(title) > MAX_TITLE:
        short = _cut_at_word(name, MAX_TITLE - len(suffix))
        title = "%s%s" % (short, suffix)
    return title


def benefit_sentence(product):
    """The benefit sentence for Template A.

    The product's own description when it is a real sentence
    distinct from the name; otherwise a short category-neutral
    template line (no product-specific claim invented).
    """
    description = (product.get("description_en")
                   or product.get("description") or "").strip()
    name = (product.get("name_en") or product.get("name") or "").strip()
    if description and description != name and 20 <= len(description) <= 200:
        if description[-1] in ".!?":
            return description
        return description + "."
    category = (product.get("category_en") or "General").strip()
    return BENEFIT_LINES.get(category, BENEFIT_LINES["General"])


def build_description(product):
    """Pin description — playbook Template A (deal-first).

    Keyword + price in the first 50 chars, disclosure always
    present, hard cap 800 chars.
    """
    name = (product.get("name_en") or product.get("name") or "").strip()
    keyword = _cut_at_word(name, 32)
    price = money(product.get("price_usd"))
    old_price = money(product.get("old_price_usd"))
    discount_pct = round(discount_fraction(product) * 100)
    rating = product.get("rating")
    if old_price and discount_pct > 0:
        price_part = "%s (was %s, %d%% off)" % (
            price, old_price, discount_pct)
    else:
        price_part = "%s" % price
    rating_part = (", rated %s★" % rating) if rating else ""
    description = "%s, %s%s. %s Shop now — link in pin. %s" % (
        keyword, price_part, rating_part,
        benefit_sentence(product), DISCLOSURE)
    if len(description) > MAX_DESCRIPTION:
        # Defensive only — the template as built is 200-300 chars.
        # Drop the benefit sentence rather than the disclosure.
        description = "%s, %s%s. Shop now — link in pin. %s" % (
            keyword, price_part, rating_part, DISCLOSURE)
    return description


def build_pin(product):
    """(title, description, link, image_url) for one product."""
    title = build_title(product)
    description = build_description(product)
    link = (product.get("affiliate_link") or "").strip()
    image_url = (product.get("image") or "").strip()
    return title, description, link, image_url


def pinned_date(entry):
    """YYYY-MM-DD a tracking entry was pinned (None if unstamped)."""
    if not isinstance(entry, dict):
        return None
    raw = (entry.get("pinned_at") or "").strip()
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    return None


def select_products(products, tracking, today, max_n):
    """Top N pinnable products, ranked by finder score.

    Skips: no s.click link, no image, Underwear category, pinned
    within the last 7 days, or an image that was ever pinned.
    One product per category where possible; a second pass fills
    any remaining slots with the next-best products.
    """
    pinned_images = {entry.get("image_url")
                     for entry in tracking.values()
                     if isinstance(entry, dict) and entry.get("image_url")}
    try:
        today_d = datetime.strptime(today, "%Y-%m-%d").date()
    except ValueError:
        today_d = datetime.now(timezone.utc).date()
    candidates = []
    for product in products:
        if not (product.get("affiliate_link") or "").strip().startswith(
                "https://s.click.aliexpress.com/"):
            continue
        image = (product.get("image") or "").strip()
        if not image:
            continue
        if (product.get("category_en") or "").strip() in SKIP_CATEGORIES:
            continue
        entry = tracking.get(product.get("id"))
        if entry:
            pdate = pinned_date(entry)
            if pdate:
                try:
                    age = (today_d - datetime.strptime(
                        pdate, "%Y-%m-%d").date()).days
                except ValueError:
                    age = 0
                if age < REPEAT_BAN_DAYS:
                    continue
        if image in pinned_images:
            continue
        candidates.append(product)
    ranked = sorted(candidates, key=product_score, reverse=True)
    selected = []
    used_categories = set()
    for product in ranked:
        if len(selected) >= max_n:
            break
        category = (product.get("category_en") or "General").strip()
        if category in used_categories:
            continue
        selected.append(product)
        used_categories.add(category)
    if len(selected) < max_n:
        for product in ranked:
            if len(selected) >= max_n:
                break
            if product not in selected:
                selected.append(product)
    return selected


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


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Pin the top store products to Pinterest.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be pinned; no network.")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX,
                        help="Max products to pin (default 5; pass 3 "
                             "during the week-1 ramp).")
    args = parser.parse_args(argv)

    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print("ERROR: missing Pinterest credentials: %s. Set them as "
              "environment variables (GitHub secrets in the workflow); "
              "nothing was pinned." % ", ".join(missing))
        return 2

    store_data = load_json(PRODUCTS_PATH, {})
    products = store_data.get("products", [])
    tracking = load_json(TRACKING_PATH, {})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    selected = select_products(products, tracking, today, args.max)
    for product in products:
        product_id = product.get("id")
        if not (product.get("affiliate_link") or "").strip().startswith(
                "https://s.click.aliexpress.com/"):
            print("  skipped %s: no affiliate link — never pinned."
                  % product_id)
        elif not (product.get("image") or "").strip():
            print("  skipped %s: no image — never pinned." % product_id)
        elif (product.get("category_en") or "").strip() in SKIP_CATEGORIES:
            print("  skipped %s: category %s is never pinned by this "
                  "script." % (product_id, product.get("category_en")))
    if not selected:
        print("Nothing new to pin "
              "(%d product(s) in the store, %d already pinned)."
              % (len(products), len(tracking)))
        return 0

    print("Selected %d product(s) to pin "
          "(today %s, cap %d):" % (len(selected), today, args.max))
    pins = []
    for product in selected:
        title, description, link, image_url = build_pin(product)
        pins.append((product, title, description, link, image_url))
        print("  - %s | %s" % (product.get("id"), title))
        print("    desc: %s" % description)
        print("    link: %s" % link)
        print("    image: %s" % image_url)

    if args.dry_run:
        print("Dry run: nothing was pinned and no network call "
              "was made.")
        return 0

    from publishers.registry import get_publisher

    publisher = get_publisher("pinterest")
    pinned = 0
    for product, title, description, link, image_url in pins:
        result = publisher.publish_draft(
            title, description, image_url=image_url, link=link,
            dry_run=False)
        if result.get("status") != "published":
            print("ERROR pinning %s: %s Stopping — nothing "
                  "further was pinned."
                  % (product.get("id"), result.get("detail")))
            return 2
        tracking[product["id"]] = {
            "pin_id": result.get("pin_id"),
            "pin_url": result.get("url"),
            "board_id": os.environ["PINTEREST_BOARD_ID"],
            "image_url": image_url,
            "title": title,
            "pinned_at": datetime.now(timezone.utc).isoformat(),
        }
        save_tracking(tracking)
        pinned += 1
        print("  pinned %s -> %s"
              % (product.get("id"), result.get("url")))
    print("Pinned %d pin(s) to Pinterest." % pinned)
    return 0


if __name__ == "__main__":
    sys.exit(main())
