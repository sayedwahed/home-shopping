#!/usr/bin/env python3
"""Google Merchant Center product feed (RSS 2.0 + g: namespace).

Builds the feed from real catalog data only — every value comes from
the store DB (seeded from data/products.json). Deliberately OMITTED,
because no honest data exists for them and values must never be
invented:
  * brand — products.json carries no brand data (the AliExpress
    Affiliate API returns none). Google accepts a feed without brand
    and reports per-product diagnostics; that honest test is exactly
    what Sayed asked for (2026-11-30).
  * gtin / mpn — same reason: no data, never invented.
  * shipping — the store is an affiliate storefront; it does not ship
    anything, so there is no shipping data to report.

google_product_category IS included now (2026-12-02): the mapping
below was verified against Google's own taxonomy file
(google.com/basepages/producttype/taxonomy.en-US.txt) — top-level
paths only, one per store category, never guessed per product.
<g:product_type> carries the store's own category name.

Prices: <g:price> is the price the customer pays today (price_usd).
When old_price_usd is higher, it becomes the regular <g:price> and
price_usd the <g:sale_price> (Google's sale convention).

<g:id> is the AliExpress item id (16 digits, unique, stable) — NOT
the store slug: Google caps id at 50 chars and 110 of our 113 slugs
are longer (up to 62), which got the whole feed rejected on the first
submission (2026-11-30: "Value too long in attribute: id"). A product
without an item id falls back to its slug truncated to 50 chars.

Pure stdlib. No network, no secrets.
"""

from xml.sax.saxutils import escape as _xml_escape

from seo import display_title

TITLE_LIMIT = 150
DESCRIPTION_LIMIT = 5000
_G_NS = "http://base.google.com/ns/1.0"

# Store category -> Google product taxonomy (top-level paths, verified
# against google.com/basepages/producttype/taxonomy.en-US.txt,
# 2026-12-02). A category missing here simply omits the field —
# never guessed per product.
GOOGLE_PRODUCT_CATEGORY = {
    "Beauty": "Health & Beauty",
    "Car Accessories": "Vehicles & Parts",
    "Electronics": "Electronics",
    "Fashion": "Apparel & Accessories",
    "Gaming": "Electronics",
    "Home": "Home & Garden",
    "Office": "Office Supplies",
    "Pet Supplies": "Animals & Pet Supplies > Pet Supplies",
    "Phone Accessories": "Electronics",
    "Shoes": "Apparel & Accessories",
    "Sports": "Sporting Goods",
    "Toys": "Toys & Games",
    "Underwear": "Apparel & Accessories",
}


def _truncate(text, limit):
    """Cut to `limit` chars at a word boundary; '' for missing text."""
    if not text:
        return ""
    text = str(text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut or text[:limit]


def _money(value):
    """A USD amount as Google expects it: '12.34 USD'."""
    return "%.2f USD" % float(value)


def product_item(product, base_url):
    """One <item> for a catalog row, or None if it lacks real data.

    A product without a title, a price, or an image is skipped rather
    than shipped with a placeholder.
    """
    pid = product.get("id")
    # Feed titles are the CLEANED display titles, not the raw
    # AliExpress keyword stuffing (the Dec 2 store cleanup never
    # reached the feed: merchant_feed() passes raw DB rows). Same
    # function as the storefront, so feed and landing page agree —
    # Google compares the two.
    raw_title = product.get("title") or ""
    title = _truncate(display_title(product), TITLE_LIMIT)
    price = product.get("price_usd")
    image = product.get("image_url")
    if not pid or not title or price is None or not image:
        return None
    # Google caps <g:id> at 50 chars; the store slug is often longer,
    # so the AliExpress item id (short, unique, stable) is the id.
    gid = product.get("aliexpress_item_id") or _truncate(pid, 50)
    link = "%s/product/%s" % (base_url.rstrip("/"), pid)
    # The description is usually the raw title repeated verbatim —
    # clean it the same way (only the leading raw-title portion is
    # replaced; any extra sentences stay).
    raw_desc = product.get("description") or ""
    if raw_desc and raw_title and raw_desc.startswith(raw_title):
        raw_desc = display_title(product) + raw_desc[len(raw_title):]
    description = _truncate(raw_desc or title, DESCRIPTION_LIMIT)
    old_price = product.get("old_price_usd")
    lines = ["<item>"]
    lines.append("<g:id>%s</g:id>" % _xml_escape(str(gid)))
    lines.append("<title>%s</title>" % _xml_escape(title))
    lines.append("<description>%s</description>"
                 % _xml_escape(description))
    lines.append("<link>%s</link>" % _xml_escape(link))
    lines.append("<g:image_link>%s</g:image_link>"
                 % _xml_escape(image))
    if old_price and float(old_price) > float(price):
        lines.append("<g:price>%s</g:price>" % _money(old_price))
        lines.append("<g:sale_price>%s</g:sale_price>" % _money(price))
    else:
        lines.append("<g:price>%s</g:price>" % _money(price))
    lines.append("<g:availability>in_stock</g:availability>")
    lines.append("<g:condition>new</g:condition>")
    category = (product.get("category") or "").strip()
    if category:
        lines.append("<g:product_type>%s</g:product_type>"
                     % _xml_escape(category))
        google_category = GOOGLE_PRODUCT_CATEGORY.get(category)
        if google_category:
            lines.append("<g:google_product_category>%s"
                         "</g:google_product_category>"
                         % _xml_escape(google_category))
    lines.append("</item>")
    return "\n".join(lines)


def build_feed_xml(products, base_url):
    """Full feed XML for an iterable of catalog rows."""
    items = []
    skipped = 0
    for product in products:
        # DB rows support dict-style access; plain dicts too.
        row = product if isinstance(product, dict) else dict(product)
        item = product_item(row, base_url)
        if item is None:
            skipped += 1
        else:
            items.append(item)
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<rss version="2.0" xmlns:g="%s">' % _G_NS,
             "<channel>",
             "<title>Home Shopping</title>",
             "<link>%s/</link>" % base_url.rstrip("/"),
             "<description>Selected AliExpress products with big "
             "discounts.</description>"]
    parts.extend(items)
    parts.append("</channel>")
    parts.append("</rss>")
    return "\n".join(parts), len(items), skipped
