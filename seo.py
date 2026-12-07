"""Small pure SEO helpers (stdlib only, no Flask/DB imports).

Used by the Flask storefront for short product titles, real meta
descriptions and sitemap dates. Every value comes from real product
data — nothing is invented: a price, discount or rating appears only
when the product actually has one, and a date appears only when the
product actually carries one.
"""

import re
import urllib.parse
from datetime import datetime

_TITLE_LIMIT = 45
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def short_title(title, limit=_TITLE_LIMIT):
    """Truncate a product title at a word boundary to at most `limit` chars.

    Short titles are returned unchanged. Long ones are cut at the last
    space before the limit — never mid-word, never longer than `limit`
    characters, and with no "..." suffix: a literal ellipsis in a
    <title> or meta description reads as an unfinished sentence in
    search results.
    """
    title = (title or "").strip()
    if len(title) <= limit:
        return title
    head = title[:limit]
    if " " in head:
        head = head.rsplit(" ", 1)[0]
    return head


_QTY_RE = re.compile(
    r"^\s*\d+\s*(?:-\s*\d+\s*)?(?:/\s*\d+\s*)?"
    r"(?:pcs?|pairs?|sets?|lots?)\b\s*",
    re.IGNORECASE)
_FOR_RE = re.compile(r"^\s*for\s+", re.IGNORECASE)
_TAIL_SPAM_RE = re.compile(
    r"\s+(?:20\d\d\s+new|20\d\d|new)\s*$", re.IGNORECASE)


def clean_title(title):
    """Strip AliExpress keyword-stuffing from a product title.

    Removes only boilerplate the raw title itself carries: a leading
    quantity ("1 Pc ", "1/3Pairs ", "1-10pcs "), a leading "For "
    ("For Magsafe ..." -> "Magsafe ..."), and trailing year spam
    ("... Hoodies 2025 new" -> "... Hoodies"). The remaining words
    are the product's own — nothing is invented, reworded or added.
    """
    title = (title or "").strip()
    title = _QTY_RE.sub("", title)
    title = _FOR_RE.sub("", title)
    title = _TAIL_SPAM_RE.sub("", title)
    return re.sub(r"\s+", " ", title).strip()


# Hand-cleaned display titles for the top sellers by sales count.
# Every word comes from the product's own raw title — these only drop
# the keyword-stuffed tail. Keyed by stable product id, so the daily
# finder/refresh runs (which rewrite products.json) cannot wipe them.
TITLE_OVERRIDES = {
    "silicone-suction-phone-holder-mat-multifunctional-suction-cu":
        "Silicone Suction Phone Holder Mat",
    "fashion-winter-soft-sole-women-s-slipper-boots-fuzzy-outdoor":
        "Women's Winter Slipper Boots",
    "autumn-winter-y2k-women-aesthetic-harajuku-faux-fur-collar-h":
        "Y2K Faux Fur Collar Hoodie",
    "salicylic-acid-serum-for-acne-drying-lotion-acne-treatment-s":
        "Salicylic Acid Acne Serum",
    "1-pc-vintage-artistic-metal-bookmark-hollow-painting-design":
        "Vintage Artistic Metal Bookmark",
    "for-magsafe-strong-magnetic-ring-phone-holder-stands-adhesiv":
        "MagSafe Magnetic Phone Ring Holder",
    "cartoon-kids-projection-watch-24-images-digital-electronic-w":
        "Kids Cartoon Projection Watch",
    "1-3pairs-professional-sports-short-socks-men-s-women-thick-t":
        "Professional Sports Short Socks",
    "macaron-desktop-metal-rotating-phone-stand-tablet-phone-stan":
        "Metal Rotating Phone Stand",
    "silicone-earphone-case-for-apple-airpods-4-case-wireless-hea":
        "Silicone Earphone Case for AirPods 4",
}


def display_title(product, lang="en"):
    """The title shown on the page: cleaned, never invented.

    Top sellers use their hand-cleaned override (English only, so an
    Arabic title stays Arabic); everything else goes through
    clean_title(). Falls back to the raw title when there is nothing
    to clean.
    """
    product = product or {}
    if lang == "en":
        override = TITLE_OVERRIDES.get(product.get("id"))
        if override:
            return override
    return clean_title(product.get("title") or product.get("name") or "")


def product_meta_description(product):
    """One-sentence meta description from real product data only.

    Short name + sale price + discount % (only when the product really
    has one) + the was-price (only when it really exceeds the sale
    price) + rating (only when it really has one) + the product's
    category in the closing line (only when it really has one).
    Example:
    "Fountain Pen Filler Ink Pen Syringe — $1.88 (58% off, was $4.50)
    on AliExpress, rated 4.9/5. Top Office deal from Home Shopping."
    The extra was-price + category bring a typical description from
    ~125 chars into the 140-160 range search engines prefer, using
    nothing the product does not already carry.
    """
    product = product or {}
    name = short_title(product.get("title") or product.get("name") or "")
    price = product.get("price_usd")
    old_price = product.get("old_price_usd")
    discount = product.get("discount_percent") or 0
    rating = product.get("rating")
    feedback = product.get("feedback_rate")
    # A rating above 5 is a legacy feedback percentage in the wrong
    # field — never render it as "/5".
    try:
        if rating is not None and float(rating) > 5:
            if not feedback:
                feedback = rating
            rating = None
    except (TypeError, ValueError):
        pass
    sentence = name
    if price is not None:
        try:
            price_f = float(price)
        except (TypeError, ValueError):
            price_f = None
        if price_f is not None:
            sentence += " — $%.2f" % price_f
            if discount:
                try:
                    off = int(discount)
                except (TypeError, ValueError):
                    off = None
                if off:
                    # The was-price, only when it really exceeds the
                    # sale price — a stale or zero old price says
                    # nothing and must not appear.
                    was = ""
                    try:
                        old_f = float(old_price)
                    except (TypeError, ValueError):
                        old_f = None
                    if old_f is not None and old_f > price_f:
                        was = ", was $%.2f" % old_f
                    sentence += " (%d%% off%s)" % (off, was)
            sentence += " on AliExpress"
            if rating:
                try:
                    sentence += ", rated %g/5" % float(rating)
                except (TypeError, ValueError):
                    pass
            elif feedback:
                try:
                    sentence += ", %g%% positive feedback" % float(feedback)
                except (TypeError, ValueError):
                    pass
    # The category comes as "category" on DB rows and "category_en" in
    # products.json — either is real data, never invented.
    category = product.get("category") or product.get("category_en") or ""
    category = str(category).strip()
    tail = "Top %sdeal from Home Shopping." % (
        category + " " if category else "")
    sentence += ". " + tail
    return sentence


def sitemap_date(value):
    """YYYY-MM-DD from an ISO created_at value, or None when absent/invalid.

    Accepts full ISO timestamps ("2026-11-29T07:27:48+00:00",
    "2026-11-28T00:00:00Z") and plain dates ("2026-11-29"). Anything
    else — None, empty, garbage — returns None so the caller omits
    <lastmod> instead of emitting a fake date.
    """
    if not value or not isinstance(value, str):
        return None
    head = value.strip()[:10]
    if not _DATE_RE.match(head):
        return None
    try:
        # Rejects impossible dates ("2026-13-40") that match the shape.
        datetime.strptime(head, "%Y-%m-%d")
    except ValueError:
        return None
    return head


def category_slug(value):
    """Normalize a /category/<slug> path segment to a stored category name.

    Vercel's WSGI adapter passes PATH_INFO still percent-encoded, so a
    category with a space arrives as "Phone%20Accessories" — unquote it
    before the DB lookup. A plain (already decoded) name passes through
    unchanged; "+" is left alone (in a path it is a literal plus, not
    a space — only unquote_plus would change it, and we do not use it).
    """
    if not value:
        return ""
    return urllib.parse.unquote(str(value)).strip()


def category_description(label, products):
    """1–2 sentence description of a category, from real data only.

    `products` are the category's product rows (dicts with price_usd
    and discount_percent). The count, the biggest discount and the
    price range are all computed from those rows — nothing is claimed
    that the data does not show. Returns "" when the category has no
    products (the caller 404s then, so this should not be rendered).
    """
    products = [p for p in (products or []) if p]
    if not products:
        return ""
    label = (label or "").strip() or "Products"
    count = len(products)
    discounts = [p.get("discount_percent") or 0 for p in products]
    max_discount = max(discounts) if discounts else 0
    prices = []
    for p in products:
        try:
            if p.get("price_usd") is not None:
                prices.append(float(p["price_usd"]))
        except (TypeError, ValueError):
            pass
    sentence = "%s deals on Home Shopping: %d hand-picked product%s" % (
        label, count, "" if count == 1 else "s")
    if max_discount:
        sentence += " with discounts up to %d%% off" % int(max_discount)
    if prices:
        sentence += ", priced from $%.2f to $%.2f" % (min(prices),
                                                      max(prices))
    sentence += (". All prices are in USD, and buying goes through "
                 "AliExpress.")
    return sentence
