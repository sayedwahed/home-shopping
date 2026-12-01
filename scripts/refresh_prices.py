#!/usr/bin/env python3
"""Daily price refresh for the Flask store (system 4 of the spec).

Two modes, one API path (signed MD5 productdetail calls, USD/EN):

* SQLite mode (default): updates price_usd / old_price_usd / image /
  rating / video_url (+ gallery) in the local database, exactly as
  before.
* JSON mode (--json): updates data/products.json itself — the catalog
  source of truth that db.py seeds the live DBs (Neon on Vercel,
  SQLite on PythonAnywhere) from. This is the mode a workflow should
  run, because the local SQLite file (data/store.db) is NOT in the
  repo, so refreshing it would change nothing live.

JSON mode refreshes ONLY price_usd, old_price_usd, image, rating and
video_url (plus discount_percent, which is derived from the two
prices). It NEVER changes affiliate links, product IDs, names or
categories, and NEVER invents a price/image/video: if the API no
longer returns a product, its entry is left untouched and logged.

If the three secrets are missing it exits gracefully (code 0) and
changes nothing, so a scheduled run is a harmless no-op until the
owner sets them:
  ALIEXPRESS_APP_KEY, ALIEXPRESS_APP_SECRET, ALIEXPRESS_TRACKING_ID

Usage:
    python scripts/refresh_prices.py                       # uses ./data/store.db
    python scripts/refresh_prices.py --db PATH
    python scripts/refresh_prices.py --json                # refresh data/products.json
    python scripts/refresh_prices.py --json --dry-run      # show changes, write nothing
    python scripts/refresh_prices.py --json --limit 3      # refresh only 3 products

Run daily (GitHub Actions, after the price refresh the finder runs)
once the API app is approved.
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db as store_db  # noqa: E402
from find_products import (gallery_images, split_evaluate_rate,
                            valid_video_url)  # noqa: E402

API_URL = "https://api-sg.aliexpress.com/sync"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON_PATH = os.path.join(BASE_DIR, "data", "products.json")

PRODUCTDETAIL_FIELDS = (
    "product_id,product_title,target_sale_price,target_original_price,"
    "product_main_image_url,product_video_url,"
    "product_small_image_urls,evaluate_rate"
)


def md5_sign(params, app_secret):
    """AliExpress sign: MD5(secret + sorted key+value pairs + secret)."""
    ordered = sorted(params.items())
    raw = app_secret + "".join(k + str(v) for k, v in ordered) + app_secret
    return hashlib.md5(raw.encode("utf-8")).hexdigest().upper()


def api_call(method, biz_params, app_key, app_secret):
    """One signed AliExpress API call. Returns parsed JSON or raises."""
    params = {
        "method": method,
        "app_key": app_key,
        "sign_method": "md5",
        "format": "json",
        "v": "2.0",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
    }
    params.update(biz_params)
    params["sign"] = md5_sign(params, app_secret)
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(API_URL, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_product_info(item_id, app_key, app_secret, tracking_id):
    """One productdetail call for an AliExpress item id.

    Returns the API product dict, or None when the API returns no
    product for the id. Raises on transport/API errors.
    """
    result = api_call(
        "aliexpress.affiliate.productdetail.get",
        {
            "product_ids": item_id,
            "fields": PRODUCTDETAIL_FIELDS,
            "target_currency": "USD",
            "target_language": "EN",
            "tracking_id": tracking_id,
        },
        app_key,
        app_secret,
    )
    resp = result.get("aliexpress_affiliate_productdetail_get_response", {})
    items = (resp.get("resp_result", {}) or {}).get("result", {}) or {}
    products = items.get("products", {}).get("product", []) if isinstance(items, dict) else []
    if not products:
        return None
    return products[0]


def compute_updates(current, info):
    """Compare API productdetail `info` against normalized `current`.

    `current` uses the normalized keys price_usd, old_price_usd,
    image_url, video_url, rating, feedback_rate, discount_percent.
    Returns {field: new_value} for the fields that actually changed,
    using the same normalized keys.

    Only fields the API returned a usable value for are ever set, and
    only when the value differs — so a product whose API data matches
    what is stored produces no update. discount_percent is recomputed
    from the new prices when either price changes. A missing/invalid
    seller video never clears an existing one.
    """
    updates = {}
    sale = info.get("target_sale_price")
    if sale:
        try:
            price = float(str(sale).replace(",", ""))
            if price > 0 and price != current.get("price_usd"):
                updates["price_usd"] = round(price, 2)
        except (TypeError, ValueError):
            pass
    original = info.get("target_original_price")
    if original:
        try:
            old = float(str(original).replace(",", ""))
            if old > 0 and old != current.get("old_price_usd"):
                updates["old_price_usd"] = round(old, 2)
        except (TypeError, ValueError):
            pass
    image = info.get("product_main_image_url")
    if image and image != current.get("image_url"):
        updates["image_url"] = image
    # Seller video: captured when the API returns a real .mp4, so
    # products added before the video feature still gain a video on
    # the next refresh. A missing/invalid video never clears the
    # stored URL — it may simply be newer than this call returned.
    video = valid_video_url(info.get("product_video_url"))
    if video and video != current.get("video_url"):
        updates["video_url"] = video
    # evaluate_rate is either a 0-5 star value or a positive-feedback
    # percentage — never store a percentage as stars. A real star rating
    # replaces any feedback percentage; a percentage clears any legacy
    # value still sitting in the rating field.
    star, feedback = split_evaluate_rate(info.get("evaluate_rate"))
    if star is not None:
        if star != current.get("rating"):
            updates["rating"] = star
        if current.get("feedback_rate") is not None:
            updates["feedback_rate"] = None
    elif feedback is not None:
        if feedback != current.get("feedback_rate"):
            updates["feedback_rate"] = feedback
        if isinstance(current.get("rating"), (int, float)) \
                and current["rating"] > 5:
            updates["rating"] = None
    if "price_usd" in updates or "old_price_usd" in updates:
        new = updates.get("price_usd", current.get("price_usd"))
        old = updates.get("old_price_usd", current.get("old_price_usd"))
        if old and new and old > new:
            discount = round((old - new) / old * 100)
            if discount != current.get("discount_percent"):
                updates["discount_percent"] = discount
    return updates


def refresh_one(conn, product, app_key, app_secret, tracking_id, stamp):
    """Refresh one product row from the affiliate productdetail API (USD)."""
    info = fetch_product_info(
        product["aliexpress_item_id"], app_key, app_secret, tracking_id
    )
    if info is None:
        print(f"  no API data returned for {product['id']}")
        return False
    current = {
        "price_usd": product["price_usd"],
        "old_price_usd": product["old_price_usd"],
        "image_url": product["image_url"],
        "video_url": product["video_url"],
        "rating": product["rating"],
        "feedback_rate": product["feedback_rate"],
        "discount_percent": product["discount_percent"],
    }
    updates = compute_updates(current, info)
    # Gallery: captured when the API returns extra images, so products
    # added before the gallery feature still gain a multi-image
    # showcase on the next refresh.
    gallery = gallery_images(
        updates.get("image_url") or product["image_url"],
        info.get("product_small_image_urls"),
    )
    if len(gallery) > 1:
        new_images = json.dumps(gallery, ensure_ascii=False)
        if new_images != (product["images"] or None):
            updates["images"] = new_images
    if updates:
        sets = ", ".join(f"{k} = ?" for k in updates) + ", updated_at = ?"
        conn.execute(
            f"UPDATE products SET {sets} WHERE id = ?",
            (*updates.values(), stamp, product["id"]),
        )
        print(f"  updated {product['id']}: {updates}")
        return True
    return False


def refresh_json_product(product, app_key, app_secret, tracking_id):
    """Refresh one products.json entry in place from the API.

    Returns (changed, updates) where `updates` uses the JSON field
    names (image, not image_url). Only price_usd / old_price_usd /
    image / rating / video_url (+ the derived discount_percent) ever
    change; affiliate_link, id, name and category are never touched.
    A product the API no longer returns is left exactly as it was.
    """
    try:
        info = fetch_product_info(
            product["aliexpress_item_id"], app_key, app_secret, tracking_id
        )
    except Exception as exc:  # noqa: BLE001 - never corrupt the catalog
        print(f"  API call failed for {product['id']}: {exc}. Keeping old data.")
        return False, {}
    if info is None:
        print(f"  no API data returned for {product['id']}")
        return False, {}
    current = {
        "price_usd": product.get("price_usd"),
        "old_price_usd": product.get("old_price_usd"),
        "image_url": product.get("image"),
        "video_url": product.get("video_url"),
        "rating": product.get("rating"),
        "feedback_rate": product.get("feedback_rate"),
        "discount_percent": product.get("discount_percent"),
    }
    updates = compute_updates(current, info)
    if not updates:
        return False, {}
    display = {
        ("image" if key == "image_url" else key): value
        for key, value in updates.items()
    }
    for key, value in updates.items():
        product["image" if key == "image_url" else key] = value
    print(f"  updated {product['id']}: {display}")
    return True, display


def run_json_mode(json_path, dry_run, limit, app_key, app_secret, tracking_id):
    """Refresh data/products.json from the API. Returns exit code 0."""
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    products = data.get("products", [])
    if limit is not None:
        products = products[:limit]
    changed = 0
    for product in products:
        print(f"Refreshing {product['id']} ({product.get('aliexpress_item_id')}) ...")
        try:
            ok, _updates = refresh_json_product(
                product, app_key, app_secret, tracking_id
            )
        except Exception as exc:  # noqa: BLE001 - never corrupt the catalog
            print(f"  API call failed for {product['id']}: {exc}. Keeping old data.")
            continue
        if ok:
            changed += 1
    if dry_run:
        print(
            f"Dry run: {changed} product(s) would change. "
            "Nothing was written."
        )
        return 0
    if changed:
        # Same writer as find_products.py (indent 2, raw UTF-8, no
        # trailing newline) so the diff only touches changed products.
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"Done. {changed} product(s) updated in {json_path}.")
    else:
        print("No product data changed.")
    return 0


def run_sqlite_mode(db_path, limit, app_key, app_secret, tracking_id):
    """Refresh the local SQLite DB from the API. Returns exit code 0."""
    store_db.init_db(db_path)
    conn = store_db.connect(db_path)
    stamp = datetime.now(timezone.utc).isoformat()
    changed = 0
    try:
        products = conn.execute("SELECT * FROM products").fetchall()
        if limit is not None:
            products = products[:limit]
        for product in products:
            print(f"Refreshing {product['id']} ({product['aliexpress_item_id']}) ...")
            try:
                if refresh_one(conn, product, app_key, app_secret, tracking_id, stamp):
                    changed += 1
            except Exception as exc:  # noqa: BLE001 - never corrupt the DB
                print(f"  API call failed for {product['id']}: {exc}. Keeping old data.")
        conn.commit()
    finally:
        conn.close()
    print(f"Done. {changed} product(s) updated." if changed else "No product data changed.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Refresh prices from AliExpress API.")
    parser.add_argument("--db", default=store_db.DB_PATH)
    parser.add_argument(
        "--json",
        action="store_true",
        help="refresh data/products.json (the catalog source of truth) "
        "instead of the local SQLite DB",
    )
    parser.add_argument(
        "--json-path",
        default=JSON_PATH,
        help="products.json path for --json mode (default: data/products.json)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would change; write nothing",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="refresh only the first N products (for testing)",
    )
    args = parser.parse_args(argv)

    app_key = os.environ.get("ALIEXPRESS_APP_KEY")
    app_secret = os.environ.get("ALIEXPRESS_APP_SECRET")
    tracking_id = os.environ.get("ALIEXPRESS_TRACKING_ID")

    if not app_key or not app_secret or not tracking_id:
        missing = [
            name
            for name, value in (
                ("ALIEXPRESS_APP_KEY", app_key),
                ("ALIEXPRESS_APP_SECRET", app_secret),
                ("ALIEXPRESS_TRACKING_ID", tracking_id),
            )
            if not value
        ]
        target = "products.json" if args.json else "the database"
        print(
            "AliExpress API secrets are missing (" + ", ".join(missing) + "). "
            f"Skipping the API refresh; {target} was not changed."
        )
        return 0

    if args.json:
        return run_json_mode(
            args.json_path, args.dry_run, args.limit,
            app_key, app_secret, tracking_id,
        )
    return run_sqlite_mode(
        args.db, args.limit, app_key, app_secret, tracking_id
    )


if __name__ == "__main__":
    sys.exit(main())
