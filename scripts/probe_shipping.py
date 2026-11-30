#!/usr/bin/env python3
"""Probe: does our EXISTING Affiliate API return real shipping data?

Background (2026-11-30): Google Merchant Center blocks all 113
products with "Missing shipping information". The Affiliate API we
already use has a method `aliexpress.affiliate.product.shipping.get`
(and per-variant shipping in sku.detail.get) — if it works with our
app's credentials, the feed can carry REAL shipping (fee + delivery
days to the US) with no new application at all, instead of waiting
weeks for a Dropshipping API app.

This script is read-only diagnostics: it calls the shipping method
for a few products from data/products.json and prints the raw
response plus a one-line summary per product. It writes nothing and
commits nothing. Secrets come from the environment (the same three
the finder/refresh workflows already use); it never prints them.

Run in GitHub Actions (secrets live only there):
  python scripts/probe_shipping.py [--limit N] [--ship-to US]

Exit code 0 unless the environment is missing (2) or the products
file cannot be read (2). An API error for a product is reported,
not fatal — the point is to learn what the method returns.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import refresh_prices as refresh_mod  # noqa: E402  (reuses api_call)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON_PATH = os.path.join(BASE_DIR, "data", "products.json")

METHOD = "aliexpress.affiliate.product.shipping.get"


def fetch_shipping(item_id, price_usd, ship_to, app_key, app_secret,
                   tracking_id):
    """One shipping.get call. Returns the parsed JSON response.

    The method requires target_sale_price (the product's current sale
    price) — without it the API answers MissingParameter.
    """
    return refresh_mod.api_call(
        METHOD,
        {
            "product_id": item_id,
            "target_sale_price": price_usd,
            "ship_to_country": ship_to,
            "target_currency": "USD",
            "target_language": "EN",
            "tracking_id": tracking_id,
        },
        app_key,
        app_secret,
    )


def _pick(mapping, *keys):
    """First present value for any of the keys (0 counts as present)."""
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return None


def summarize(result):
    """Pull the shipping options out of a shipping.get response.

    Returns (options, error): options is a list of dicts with
    whatever the API returned per option (fee, delivery days, method
    name when present); error is the API error string, or None.
    """
    resp = result.get(
        "aliexpress_affiliate_product_shipping_get_response", {}) or {}
    if not isinstance(resp, dict):
        return [], "unexpected response shape: %r" % (result,)[:200]
    error = resp.get("error_response") or resp.get("error")
    if error:
        return [], str(error)[:300]
    body = resp.get("resp_result", {}) or {}
    result_body = body.get("result", {}) if isinstance(body, dict) else {}
    options = []
    if isinstance(result_body, dict):
        raw_options = result_body.get("shipping_options") or \
            result_body.get("options") or result_body.get("shipping") or []
        if isinstance(raw_options, dict):
            raw_options = [raw_options]
        for opt in raw_options if isinstance(raw_options, list) else []:
            if isinstance(opt, dict):
                options.append({
                    "method": _pick(opt, "shipping_method",
                                    "method", "name"),
                    "fee": _pick(opt, "shipping_fee", "fee", "price"),
                    "days_min": _pick(opt, "delivery_days_min",
                                      "min_delivery_days"),
                    "days_max": _pick(opt, "delivery_days_max",
                                      "max_delivery_days"),
                })
    return options, None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--ship-to", default="US")
    args = parser.parse_args(argv)

    app_key = os.environ.get("ALIEXPRESS_APP_KEY")
    app_secret = os.environ.get("ALIEXPRESS_APP_SECRET")
    tracking_id = os.environ.get("ALIEXPRESS_TRACKING_ID")
    if not app_key or not app_secret or not tracking_id:
        print("MISSING ENV: need ALIEXPRESS_APP_KEY, "
              "ALIEXPRESS_APP_SECRET, ALIEXPRESS_TRACKING_ID",
              file=sys.stderr)
        return 2
    try:
        with open(JSON_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("CANNOT READ %s: %s" % (JSON_PATH, exc), file=sys.stderr)
        return 2
    products = data if isinstance(data, list) else data.get("products", [])
    chosen = [p for p in products if p.get("aliexpress_item_id")][:args.limit]
    if not chosen:
        print("NO PRODUCTS with aliexpress_item_id in %s" % JSON_PATH,
              file=sys.stderr)
        return 2

    print("PROBE %s ship_to=%s products=%d" %
          (METHOD, args.ship_to, len(chosen)))
    for product in chosen:
        item_id = str(product["aliexpress_item_id"])
        try:
            result = fetch_shipping(
                item_id, product.get("price_usd"), args.ship_to,
                app_key, app_secret, tracking_id)
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            print("%s: CALL FAILED: %s" % (item_id, exc)[:300])
            continue
        options, error = summarize(result)
        if error:
            print("%s: API ERROR: %s" % (item_id, error))
        elif not options:
            print("%s: NO SHIPPING OPTIONS in response: %s"
                  % (item_id, json.dumps(result)[:500]))
        else:
            for opt in options:
                print("%s: method=%s fee=%s days=%s-%s" % (
                    item_id, opt["method"], opt["fee"],
                    opt["days_min"], opt["days_max"]))
        print("%s: RAW: %s" % (item_id, json.dumps(result)[:1000]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
