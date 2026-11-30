#!/usr/bin/env python3
"""Probe: does our EXISTING Affiliate API return real shipping data?

Background (2026-11-30): Google Merchant Center blocks all 113
products with "Missing shipping information". The Affiliate API we
already use has two candidate methods:
  * aliexpress.affiliate.product.sku.detail.get — variants, with
    shipping fee + delivery days per variant (per AliExpress docs).
  * aliexpress.affiliate.product.shipping.get — shipping options,
    but it demands product_id + target_sale_price + sku_id.

So the probe works in two steps per product: first fetch the SKUs,
then call shipping.get with the first SKU id. Both raw responses
are printed (truncated) so the real field names can be seen and the
parser adjusted — the exact response shapes are not documented
well enough to trust blindly.

This script is read-only diagnostics: it writes nothing and commits
nothing. Secrets come from the environment (the same three the
finder/refresh workflows already use); it never prints them.

Run in GitHub Actions (secrets live only there):
  python scripts/probe_shipping.py [--limit N] [--ship-to US]

Exit code 0 unless the environment is missing (2) or the products
file cannot be read (2). An API error for a product is reported,
not fatal — the point is to learn what the methods return.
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

SKU_METHOD = "aliexpress.affiliate.product.sku.detail.get"
SHIP_METHOD = "aliexpress.affiliate.product.shipping.get"


def _pick(mapping, *keys):
    """First present value for any of the keys (0 counts as present)."""
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return None


def _error_of(resp, method_key):
    """The API error string from a method response, or None."""
    body = resp.get(method_key, {}) or {}
    if not isinstance(body, dict):
        return "unexpected response shape: %r" % (resp,)[:200]
    error = body.get("error_response") or body.get("error")
    return str(error)[:300] if error else None


def _result_of(resp, method_key):
    """The result payload of a method response ({} when absent)."""
    body = resp.get(method_key, {}) or {}
    if not isinstance(body, dict):
        return {}
    inner = body.get("resp_result", {}) or {}
    if not isinstance(inner, dict):
        return {}
    result = inner.get("result", {}) or {}
    return result if isinstance(result, dict) else {}


def fetch_skus(item_id, ship_to, app_key, app_secret, tracking_id):
    """One sku.detail.get call. Returns the parsed JSON response."""
    return refresh_mod.api_call(
        SKU_METHOD,
        {
            "product_id": item_id,
            "ship_to_country": ship_to,
            "target_currency": "USD",
            "target_language": "EN",
            "tracking_id": tracking_id,
        },
        app_key,
        app_secret,
    )


def summarize_skus(result):
    """Pull the variants out of a sku.detail.get response.

    Returns (skus, error): skus is a list of dicts with sku_id and
    whatever shipping info the variant carries (fee, delivery days).
    The response shape varies, so several layouts are tried.
    """
    error = _error_of(
        result, "aliexpress_affiliate_product_sku_detail_get_response")
    if error:
        return [], error
    payload = _result_of(
        result, "aliexpress_affiliate_product_sku_detail_get_response")
    raw = (_pick(payload, "skus", "sku", "variants")
           or payload.get("product", {}))
    if isinstance(raw, dict):
        raw = _pick(raw, "sku", "skus", "variants") or raw
    if isinstance(raw, dict):
        raw = [raw]
    skus = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        sku_id = _pick(entry, "sku_id", "id")
        if not sku_id:
            continue
        skus.append({
            "sku_id": str(sku_id),
            "fee": _pick(entry, "shipping_fee", "fee", "shipping_cost"),
            "days_min": _pick(entry, "delivery_days_min",
                              "min_delivery_days"),
            "days_max": _pick(entry, "delivery_days_max",
                              "max_delivery_days"),
            "delivery": _pick(entry, "delivery_days", "delivery_time"),
        })
    return skus, None


def fetch_shipping(item_id, price_usd, sku_id, ship_to,
                   app_key, app_secret, tracking_id):
    """One shipping.get call. Returns the parsed JSON response.

    The method requires target_sale_price AND sku_id — without either
    the API answers MissingParameter.
    """
    return refresh_mod.api_call(
        SHIP_METHOD,
        {
            "product_id": item_id,
            "target_sale_price": price_usd,
            "sku_id": sku_id,
            "ship_to_country": ship_to,
            "target_currency": "USD",
            "target_language": "EN",
            "tracking_id": tracking_id,
        },
        app_key,
        app_secret,
    )


def summarize_shipping(result):
    """Pull the shipping options out of a shipping.get response.

    Returns (options, error): options is a list of dicts with
    whatever the API returned per option (fee, delivery days, method
    name when present); error is the API error string, or None.
    """
    error = _error_of(
        result, "aliexpress_affiliate_product_shipping_get_response")
    if error:
        return [], error
    payload = _result_of(
        result, "aliexpress_affiliate_product_shipping_get_response")
    raw_options = (_pick(payload, "shipping_options", "options",
                         "shipping") or [])
    if isinstance(raw_options, dict):
        raw_options = [raw_options]
    options = []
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

    print("PROBE sku.detail.get + shipping.get ship_to=%s products=%d"
          % (args.ship_to, len(chosen)))
    for product in chosen:
        item_id = str(product["aliexpress_item_id"])
        try:
            sku_result = fetch_skus(
                item_id, args.ship_to, app_key, app_secret, tracking_id)
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            print("%s: SKU CALL FAILED: %s" % (item_id, exc)[:300])
            continue
        skus, error = summarize_skus(sku_result)
        print("%s: SKU RAW: %s"
              % (item_id, json.dumps(sku_result)[:1500]))
        if error:
            print("%s: SKU API ERROR: %s" % (item_id, error))
            continue
        if not skus:
            print("%s: NO SKUS in response" % item_id)
            continue
        for sku in skus[:3]:
            print("%s: sku=%s fee=%s days=%s-%s delivery=%s" % (
                item_id, sku["sku_id"], sku["fee"],
                sku["days_min"], sku["days_max"], sku["delivery"]))
        try:
            ship_result = fetch_shipping(
                item_id, product.get("price_usd"), skus[0]["sku_id"],
                args.ship_to, app_key, app_secret, tracking_id)
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            print("%s: SHIP CALL FAILED: %s" % (item_id, exc)[:300])
            continue
        options, error = summarize_shipping(ship_result)
        print("%s: SHIP RAW: %s"
              % (item_id, json.dumps(ship_result)[:1500]))
        if error:
            print("%s: SHIP API ERROR: %s" % (item_id, error))
        elif not options:
            print("%s: NO SHIPPING OPTIONS in response" % item_id)
        else:
            for opt in options:
                print("%s: ship method=%s fee=%s days=%s-%s" % (
                    item_id, opt["method"], opt["fee"],
                    opt["days_min"], opt["days_max"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
