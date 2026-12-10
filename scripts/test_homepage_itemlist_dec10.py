#!/usr/bin/env python3
"""Tests for the homepage ItemList coverage fix (store-skills-daily,
Dec 10).

What the Dec 10 skills check found on the live store: the homepage
ItemList JSON-LD listed only the 24 grid products, while the page
visibly shows ~48 unique products (Deal of the Day + New arrivals +
grid + Top Deals / Under $10 / also-viewed / collections rails) —
the same product appears in several rails, so the visible set is 48
unique ids out of ~220 product links. A search engine reading the
schema saw less than half the page.

The fix: app.py builds `itemlist_products` — the deduped union of
every product list the template actually renders, in render order
(deal, newest, grid, rails) — and index.html's ItemList iterates it
instead of `products`. Rails/newest are included only when the
template renders them (show_rails / show_newest), so a filtered or
paged homepage lists exactly what it shows, never a product that
isn't on the page. No prices, links, /go flow or commission logic
touched — the same dicts, the same rendering, only the schema list.

Same worker-subprocess pattern as test_homepage_meta_dec4.py:
importing app/db binds db.DB_PATH at import time, so render checks
run in a worker with a fresh temp SQLite DB seeded from the real
products.json (never live data, never the real store.db).

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets, no live hosts.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

SCENARIOS = ("render", "filtered")


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB."""
    tmp = tempfile.mkdtemp(prefix="hs-itemlist-dec10-test-")
    env = dict(os.environ)
    env["HS_ITEMLIST_DEC10_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


def _itemlist(html):
    """The homepage ItemList JSON-LD block, parsed."""
    blocks = []
    for raw in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            html, re.S):
        try:
            blocks.append(json.loads(raw))
        except ValueError:
            pass
    lists = [b for b in blocks if b.get("@type") == "ItemList"]
    assert len(lists) == 1, "ItemList blocks: %d" % len(lists)
    return lists[0]


def _visible_product_ids(html):
    """Unique product ids linked from the page body (hrefs only, so
    the JSON-LD block itself is not counted)."""
    return set(re.findall(r'href="[^"]*/product/([a-z0-9-]+)"', html))


def _check_itemlist_matches_page(html):
    """ItemList == exactly the products visibly linked on the page:
    no duplicates, positions 1..N sequential, every entry a real
    Product with a price and a matching product URL."""
    data = _itemlist(html)
    elements = data["itemListElement"]
    # The product URL lives in offers.url (the template puts it there,
    # not on the Product entry itself).
    ids = [e.get("offers", {}).get("url", "").rsplit("/product/", 1)[-1]
           for e in elements]
    assert len(ids) == len(set(ids)), \
        "ItemList has duplicate ids: %s" % [i for i in ids
                                            if ids.count(i) > 1][:3]
    assert [e.get("position") for e in elements] == \
        list(range(1, len(elements) + 1)), \
        "ItemList positions are not 1..N sequential"
    for e in elements:
        assert e.get("@type") == "Product", e
        assert e.get("name"), "ItemList entry without a name: %r" % e
        price = e.get("offers", {}).get("price")
        assert re.match(r"^\d+\.\d{2}$", str(price)), \
            "ItemList price not %.2f: %r" % (price, e.get("url"))
        assert e["offers"].get("priceCurrency") == "USD"
    visible = _visible_product_ids(html)
    assert set(ids) == visible, (
        "ItemList (%d) != visible products (%d); missing from schema: %s; "
        "in schema but not visible: %s" % (
            len(ids), len(visible),
            sorted(visible - set(ids))[:3],
            sorted(set(ids) - visible)[:3]))
    return len(ids)


class TestHomepageItemListRender(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_default_homepage_itemlist_covers_all_visible(self):
        self._assert_worker("render")

    def test_filtered_homepage_itemlist_matches_page(self):
        self._assert_worker("filtered")


# ---------------------------------------------------------------------------
# Workers: run in the subprocess (HS_ITEMLIST_DEC10_WORKER=<scenario>).
# The first request seeds the temp DB (lazy seed).
# ---------------------------------------------------------------------------

def _worker_render():
    from app import app as flask_app

    client = flask_app.test_client()
    html = client.get("/?lang=en").get_data(as_text=True)
    n = _check_itemlist_matches_page(html)
    # The grid alone is 24; the rails add real products, so the list
    # must be strictly longer than the grid — otherwise the fix did
    # nothing (or the rails stopped rendering).
    assert n > 24, \
        "ItemList has only %d entries — expected grid (24) + rails" % n
    print("ItemList covers %d visible products" % n)


def _worker_filtered():
    from app import app as flask_app

    client = flask_app.test_client()
    # A search page: no rails, page grid + Deal of the Day only.
    html = client.get("/?q=ring&lang=en").get_data(as_text=True)
    n = _check_itemlist_matches_page(html)
    assert n <= 25, \
        "filtered ItemList has %d entries — rails leaked in?" % n
    # Page 2 of the unfiltered homepage: grid + deal + newest rail.
    html2 = client.get("/?page=2&lang=en").get_data(as_text=True)
    _check_itemlist_matches_page(html2)
    print("filtered ItemList covers %d visible products" % n)


_WORKERS = {
    "render": _worker_render,
    "filtered": _worker_filtered,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if __name__ == "__main__":
    worker = os.environ.get("HS_ITEMLIST_DEC10_WORKER")
    if worker:
        _worker_main(worker)
    else:
        unittest.main()
