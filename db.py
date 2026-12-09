"""Database layer for Home Shopping (Flask store) — dual backend.

Postgres-first (Render + free Neon Postgres): when the DATABASE_URL
environment variable is set, every query goes through psycopg2 to
Postgres. Otherwise the local SQLite file is used: data/store.db for
local development, or /tmp/store.db on Vercel (env VERCEL=1), because
Vercel's filesystem is read-only except /tmp. The rest of the app
(app.py, seed.py, scripts/refresh_prices.py) uses this module only,
so it never has to know which backend is active.

Tables (system 2 of the spec):
  products  - the catalog. Only products seeded from data/products.json
              (the owner's own AliExpress affiliate links) ever exist here.
  clicks    - one row per explicit "Continue to AliExpress" press on the
              /go/<id> page. Stores an IP *hash*, never the full IP.
  settings  - simple key/value store.

Every table has created_at / updated_at. Indexes exist on the columns the
storefront queries (category, price, created_at, product_id).

Dialect differences handled here (callers always write SQLite-style SQL):
  - placeholders: ``?`` (positional) and ``:name`` (named) are translated
    to psycopg2's ``%s`` / ``%(name)s`` on Postgres.
  - ``INTEGER PRIMARY KEY AUTOINCREMENT`` (SQLite) becomes
    ``BIGSERIAL PRIMARY KEY`` on Postgres.
  - ``INSERT OR REPLACE`` (SQLite) becomes ``INSERT ... ON CONFLICT ...
    DO UPDATE`` on Postgres.
"""

import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.parse
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")


def _default_db_path():
    """SQLite file location for the fallback backend.

    An explicit STORE_DB_PATH always wins. On Vercel (env VERCEL=1)
    the deployment filesystem is read-only except /tmp, so the SQLite
    file must live in /tmp — writing to data/store.db there would fail.
    Local runs keep data/store.db exactly as before.
    """
    explicit = os.environ.get("STORE_DB_PATH")
    if explicit:
        return explicit
    if os.environ.get("VERCEL") == "1":
        return os.path.join("/tmp", "store.db")
    return os.path.join(DATA_DIR, "store.db")


DB_PATH = _default_db_path()
DATABASE_URL = os.environ.get("DATABASE_URL") or ""
SEED_PATH = os.path.join(DATA_DIR, "products.json")

# Bump when the schema or the seed migrations in this module change:
# the stored seed fingerprint then mismatches and the next seed
# re-runs init_db() + the full upsert loop instead of skipping.
SCHEMA_VERSION = 1


def _seed_fingerprint(seed_path):
    """Short hash of the catalog file (+ schema version).

    Lets a seed skip the whole upsert loop when products.json has not
    changed since the last successful seed: the hash is stored in the
    settings table at the end of a full seed and compared on the next
    one. Any byte change in the file (a price refresh, a new product,
    a removal) changes the hash and forces a full re-seed.
    """
    digest = hashlib.sha256()
    digest.update(("schema-v%d|" % SCHEMA_VERSION).encode("utf-8"))
    with open(seed_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()

USE_POSTGRES = bool(DATABASE_URL)


def backend():
    """'postgres' when DATABASE_URL is set, otherwise 'sqlite'."""
    return "postgres" if USE_POSTGRES else "sqlite"


def describe():
    """Human-readable backend description (never includes credentials)."""
    if USE_POSTGRES:
        parsed = urllib.parse.urlparse(DATABASE_URL)
        host = parsed.hostname or "?"
        dbname = (parsed.path or "").lstrip("/") or "?"
        return f"Postgres ({host}/{dbname})"
    return f"SQLite ({DB_PATH})"


def _schema_sql(postgres):
    """Schema, equivalent on both backends (same columns, same indexes)."""
    clicks_id = (
        "BIGSERIAL PRIMARY KEY" if postgres
        else "INTEGER PRIMARY KEY AUTOINCREMENT"
    )
    return """
CREATE TABLE IF NOT EXISTS products (
    id                  TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    title_ar            TEXT,
    description         TEXT,
    description_ar      TEXT,
    category            TEXT NOT NULL,
    category_ar         TEXT,
    price_usd           REAL NOT NULL,
    old_price_usd       REAL,
    currency            TEXT NOT NULL DEFAULT 'USD',
    image_url           TEXT,
    video_url           TEXT,
    images              TEXT,
    affiliate_url       TEXT NOT NULL,
    aliexpress_item_id  TEXT,
    rating              REAL,
    feedback_rate       REAL,
    reviews             TEXT,
    reviews_ar          TEXT,
    discount_percent    INTEGER,
    clicks              INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_products_price ON products(price_usd);
CREATE INDEX IF NOT EXISTS idx_products_created ON products(created_at);
CREATE INDEX IF NOT EXISTS idx_products_discount ON products(discount_percent);

CREATE TABLE IF NOT EXISTS clicks (
    id          %(id)s,
    product_id  TEXT NOT NULL,
    ref         TEXT,
    ip_hash     TEXT,
    country     TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clicks_product ON clicks(product_id);
CREATE INDEX IF NOT EXISTS idx_clicks_created ON clicks(created_at);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT,
    updated_at  TEXT NOT NULL
);

-- System 7/8: application errors + failed admin logins (see errors table).
CREATE TABLE IF NOT EXISTS errors (
    id          %(id)s,
    level       TEXT NOT NULL,
    message     TEXT NOT NULL,
    context     TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_errors_created ON errors(created_at);

-- System 11: email subscribers (double opt-in). Only the token *hash*
-- is stored, never the raw token. No mail is sent to unconfirmed rows.
CREATE TABLE IF NOT EXISTS subscribers (
    id               %(id)s,
    email            TEXT NOT NULL UNIQUE,
    confirmed        INTEGER NOT NULL DEFAULT 0,
    token_hash       TEXT,
    token_expires_at TEXT,
    created_at       TEXT NOT NULL,
    confirmed_at     TEXT,
    unsubscribed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_subscribers_email ON subscribers(email);
CREATE INDEX IF NOT EXISTS idx_subscribers_token ON subscribers(token_hash);

-- System 10: web-push subscriptions. Endpoint + keys only — no
-- personal data, no email, no name.
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id          %(id)s,
    endpoint    TEXT NOT NULL UNIQUE,
    p256dh      TEXT,
    auth        TEXT,
    country     TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_push_endpoint ON push_subscriptions(endpoint);
""" % {"id": clicks_id}


class Connection:
    """Thin wrapper making sqlite3 and psycopg2 look identical.

    Exposes .execute(sql, params=None) -> cursor with .fetchone() /
    .fetchall(), .executescript(sql), .commit(), .close(). Rows support
    access by column name (row["title"]) on both backends.
    """

    def __init__(self, raw, postgres):
        self._raw = raw
        self.postgres = postgres

    def _adapt(self, sql, params):
        """Translate SQLite-style placeholders to psycopg2 style."""
        if not self.postgres:
            return sql, params
        if isinstance(params, dict):
            sql = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", r"%(\1)s", sql)
        elif params is not None:
            sql = sql.replace("?", "%s")
        return sql, params

    def execute(self, sql, params=None):
        sql, params = self._adapt(sql, params)
        if self.postgres:
            cur = self._raw.cursor()
            cur.execute(sql, params)
            return cur
        if params is None:
            return self._raw.execute(sql)
        return self._raw.execute(sql, params)

    def executescript(self, sql):
        if self.postgres:
            cur = self._raw.cursor()
            for stmt in sql.split(";"):
                if stmt.strip():
                    cur.execute(stmt)
            return cur
        return self._raw.executescript(sql)

    def commit(self):
        return self._raw.commit()

    def rollback(self):
        return self._raw.rollback()

    def close(self):
        return self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect(db_path=DB_PATH, connect_timeout=10, retries=1):
    """Open a connection to the active backend.

    Postgres when DATABASE_URL is set (db_path is ignored), otherwise
    the local SQLite file. Rows are accessible by column name.

    Postgres (Neon) sleeps after a few idle minutes, so the first
    connect on a cold serverless start wakes it — that can take seconds
    and can fail outright. Bound the wait with connect_timeout and
    retry: the first attempt wakes the database, the retry then
    connects. Without this, a cold start could hang 20-30s+ or raise
    here and 500 the request (seen Dec 8-9, 2026).

    connect_timeout / retries are overridable so a cheap probe (e.g.
    the lazy catalog seed) can fail fast instead of burning the whole
    budget on a sleeping database.
    """
    if USE_POSTGRES:
        import psycopg2
        from psycopg2.extras import RealDictCursor

        last_exc = None
        for attempt in range(retries + 1):
            try:
                raw = psycopg2.connect(
                    DATABASE_URL, cursor_factory=RealDictCursor,
                    connect_timeout=connect_timeout)
                return Connection(raw, postgres=True)
            except Exception as exc:  # noqa: BLE001 - retry, then raise
                last_exc = exc
                if attempt < retries:
                    time.sleep(1)
        raise last_exc
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    raw = sqlite3.connect(db_path)
    raw.row_factory = sqlite3.Row
    return Connection(raw, postgres=False)


def _ensure_i18n_columns(conn):
    """Add the Arabic product-content columns to an existing products
    table (fresh tables already have them via the schema above).

    Postgres supports ADD COLUMN IF NOT EXISTS; SQLite needs a PRAGMA
    check first. Runs inside init_db(), before any seed or query, so
    the storefront can always rely on the columns existing.
    """
    cols = (("description_ar", "TEXT"), ("category_ar", "TEXT"),
            ("reviews_ar", "TEXT"))
    if conn.postgres:
        for name, typ in cols:
            conn.execute(
                "ALTER TABLE products ADD COLUMN IF NOT EXISTS %s %s"
                % (name, typ))
    else:
        existing = {r[1] for r in conn.execute(
            "PRAGMA table_info(products)").fetchall()}
        for name, typ in cols:
            if name not in existing:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN %s %s" % (name, typ))


def _ensure_media_columns(conn):
    """Add the product-video columns to an existing products table.

    Same pattern as _ensure_i18n_columns: fresh tables already have
    them via the schema above; older tables get them here at import,
    so the storefront can always rely on the columns existing.

    video_url: the seller's own video (AliExpress product_video_url),
        or NULL when the seller provides none.
    images: JSON list of gallery image URLs (main image first), or
        NULL when only the main image is known.
    """
    cols = (("video_url", "TEXT"), ("images", "TEXT"))
    if conn.postgres:
        for name, typ in cols:
            conn.execute(
                "ALTER TABLE products ADD COLUMN IF NOT EXISTS %s %s"
                % (name, typ))
    else:
        existing = {r[1] for r in conn.execute(
            "PRAGMA table_info(products)").fetchall()}
        for name, typ in cols:
            if name not in existing:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN %s %s" % (name, typ))


def _ensure_feedback_column(conn):
    """Add the positive-feedback column to an existing products table.

    Same pattern as _ensure_media_columns: fresh tables already have
    it via the schema above; older tables get it here at import, so
    the storefront can always rely on the column existing.

    feedback_rate: AliExpress positive-feedback percentage (e.g. 98.7)
    for products whose evaluate_rate arrived as a percentage. It is
    NEVER a star rating — templates show it as "% positive feedback"
    and the star-rating column stays NULL for those products.
    """
    cols = (("feedback_rate", "REAL"),)
    if conn.postgres:
        for name, typ in cols:
            conn.execute(
                "ALTER TABLE products ADD COLUMN IF NOT EXISTS %s %s"
                % (name, typ))
    else:
        existing = {r[1] for r in conn.execute(
            "PRAGMA table_info(products)").fetchall()}
        for name, typ in cols:
            if name not in existing:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN %s %s" % (name, typ))


def init_db(db_path=DB_PATH, connect_timeout=10, retries=1, conn=None):
    """Create all tables and indexes (safe to run repeatedly).

    When `conn` is given it is used (and left open for the caller);
    otherwise a connection is opened with the given timeout budget
    and closed here.
    """
    own_conn = conn is None
    if own_conn:
        conn = connect(db_path, connect_timeout=connect_timeout,
                       retries=retries)
    try:
        conn.executescript(_schema_sql(conn.postgres))
        _ensure_i18n_columns(conn)
        _ensure_media_columns(conn)
        _ensure_feedback_column(conn)
        conn.commit()
    finally:
        if own_conn:
            conn.close()


def _seed_created(product, stamp):
    """created_at for a newly inserted product.

    products.json carries the real first-seen date (the finder stamps
    `created_at` when it adds a product), so a fresh seed — e.g. on a
    serverless host with an ephemeral database — keeps the true date
    instead of stamping every product with today. That is what the
    storefront NEW badge reads; without it every deploy made the whole
    catalog "new". Falls back to `stamp` when the entry has no date.
    """
    raw = (product.get("created_at") or "").strip()
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw
    return stamp


def seed_from_json(seed_path=SEED_PATH, db_path=DB_PATH, stamp=None,
                   connect_timeout=10, retries=1, skip_if_unchanged=False):
    """Seed products from products.json.

    Idempotent: re-running updates the product fields but preserves the
    existing clicks count and original created_at. Products the owner
    removed from products.json are pruned from the DB too — otherwise
    a deleted duplicate keeps serving forever (the seed used to never
    delete rows, so the live store kept serving the two duplicates
    removed from the JSON). Pruning only runs when the JSON actually
    loaded products: an empty or unreadable file never wipes the
    catalog.
    Returns (inserted, updated) counts.

    `stamp` defaults to the current UTC time, so a product first inserted
    today carries today's real date (used by the storefront NEW badge).
    An explicit stamp may be passed for reproducible seeds.

    `skip_if_unchanged` (lazy-seed path only): when the stored
    fingerprint of products.json matches the file, the whole upsert
    loop is skipped and (0, 0) is returned — a single cheap setting
    lookup instead of 134 upserts. Any change in the file (price
    refresh, new/removed product) changes the fingerprint and forces
    a full re-seed, so price propagation is unaffected. Defaults to
    False so explicit seeds (seed.py, admin, tests) always run the
    full loop and keep their (inserted, updated) counts.
    """
    if stamp is None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fingerprint = _seed_fingerprint(seed_path) if skip_if_unchanged else None
    with open(seed_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    conn = connect(db_path, connect_timeout=connect_timeout, retries=retries)
    inserted = updated = 0
    try:
        if skip_if_unchanged:
            try:
                stored = get_setting(conn, "seed_fingerprint")
            except Exception:  # noqa: BLE001 - no settings table yet
                stored = None
                # A failed statement aborts the Postgres transaction;
                # reset it before running init_db() on this connection.
                conn.rollback()
            if stored is not None and stored == fingerprint:
                return (0, 0)
        init_db(db_path, connect_timeout=connect_timeout, retries=retries,
                conn=conn)
        # One lookup for all existing ids instead of a SELECT per
        # product: halves the round trips of the upsert loop.
        existing = {r["id"] for r in conn.execute(
            "SELECT id FROM products").fetchall()}
        for p in data.get("products", []):
            values = {
                "id": p["id"],
                "title": p.get("name_en") or p.get("name"),
                "title_ar": p.get("name"),
                "description": p.get("description_en") or p.get("description", ""),
                # Arabic product content (shown only in the Arabic UI;
                # absent for finder-added products -> English fallback).
                "description_ar": p.get("description"),
                "category": p.get("category_en") or p.get("category", ""),
                "category_ar": p.get("category_ar"),
                "price_usd": p.get("price_usd"),
                "old_price_usd": p.get("old_price_usd"),
                "currency": "USD",
                "image_url": p.get("image"),
                # Seller video (AliExpress product_video_url) and the
                # image gallery, when the finder captured them. images
                # is stored as a JSON list; NULL means "main image only".
                "video_url": p.get("video_url"),
                "images": (json.dumps(p["images"], ensure_ascii=False)
                           if p.get("images") else None),
                "affiliate_url": p.get("affiliate_link"),
                "aliexpress_item_id": p.get("aliexpress_item_id"),
                "rating": p.get("rating"),
                "feedback_rate": p.get("feedback_rate"),
                "reviews": p.get("sales_note_en") or p.get("sales_note"),
                "reviews_ar": p.get("sales_note"),
                "discount_percent": p.get("discount_percent"),
            }
            if p["id"] not in existing:
                conn.execute(
                    """INSERT INTO products
                       (id, title, title_ar, description, description_ar,
                        category, category_ar, price_usd,
                        old_price_usd, currency, image_url, video_url,
                        images, affiliate_url,
                        aliexpress_item_id, rating, feedback_rate,
                        reviews, reviews_ar,
                        discount_percent,
                        clicks, created_at, updated_at)
                       VALUES (:id, :title, :title_ar, :description,
                        :description_ar,
                        :category, :category_ar, :price_usd,
                        :old_price_usd, :currency, :image_url, :video_url,
                        :images,
                        :affiliate_url, :aliexpress_item_id, :rating,
                        :feedback_rate,
                        :reviews, :reviews_ar,
                        :discount_percent, 0, :created, :stamp)""",
                    {**values, "stamp": stamp,
                     "created": _seed_created(p, stamp)},
                )
                existing.add(p["id"])
                inserted += 1
            else:
                conn.execute(
                    """UPDATE products SET
                           title=:title, title_ar=:title_ar,
                           description=:description,
                           description_ar=:description_ar,
                           category=:category, category_ar=:category_ar,
                           price_usd=:price_usd, old_price_usd=:old_price_usd,
                           currency=:currency, image_url=:image_url,
                           video_url=:video_url, images=:images,
                           affiliate_url=:affiliate_url,
                           aliexpress_item_id=:aliexpress_item_id,
                           rating=:rating, feedback_rate=:feedback_rate,
                           reviews=:reviews,
                           reviews_ar=:reviews_ar,
                           discount_percent=:discount_percent,
                           updated_at=:stamp
                       WHERE id=:id""",
                    {**values, "stamp": stamp},
                )
                updated += 1
        # Prune rows the owner removed from products.json (see
        # docstring). Only when the file loaded products — an empty
        # list must never wipe the catalog.
        products = data.get("products", [])
        if products:
            keep = {p["id"] for p in products}
            for row in conn.execute("SELECT id FROM products").fetchall():
                if row["id"] not in keep:
                    conn.execute("DELETE FROM products WHERE id = ?",
                                 (row["id"],))
                    conn.execute("DELETE FROM clicks WHERE product_id = ?",
                                 (row["id"],))
        set_setting(conn, "seed_source", "data/products.json", stamp)
        if skip_if_unchanged:
            set_setting(conn, "seed_fingerprint", fingerprint, stamp)
        conn.commit()
    finally:
        conn.close()
    return inserted, updated


def get_all_products(conn, q=None, category=None, sort="featured",
                     max_price=None, min_rating=None, deals_only=False):
    """Storefront catalog query: search, category filter, sort, max price.

    sort: featured (default order) | newest | discount | price-asc | price-desc
    | popular (most /go clicks first — real visitor interest, never
    invented; ties fall back to catalog order)
    min_rating: only products rated at least this (real star ratings,
    or the equivalent positive-feedback percentage: 4.5 == 90%).
    deals_only: only products with a real discount (discount_percent > 0).
    """
    sql = "SELECT * FROM products WHERE 1=1"
    params = []
    if q:
        # Search matches English AND Arabic product fields, so an Arabic
        # visitor searching in Arabic finds the products too.
        sql += (" AND (title LIKE ? OR description LIKE ? OR category LIKE ?"
                " OR title_ar LIKE ? OR description_ar LIKE ?"
                " OR category_ar LIKE ?)")
        like = "%" + q + "%"
        params += [like] * 6
    if category and category != "all":
        sql += " AND category = ?"
        params.append(category)
    if max_price is not None:
        sql += " AND price_usd <= ?"
        params.append(max_price)
    if min_rating is not None:
        # A star rating meets the bar directly; a product with only a
        # positive-feedback percentage meets it at the equivalent bar
        # (4.5 stars == 90% feedback — the same bar the finder uses).
        sql += " AND (rating >= ? OR feedback_rate >= ?)"
        params.append(min_rating)
        params.append(min_rating * 20)
    if deals_only:
        sql += " AND discount_percent > 0"

    order = {
        "newest": "created_at DESC, id ASC",
        "discount": "discount_percent DESC, id ASC",
        "price-asc": "price_usd ASC",
        "price-desc": "price_usd DESC",
        "popular": "clicks DESC, id ASC",
    }.get(sort, "created_at DESC, id ASC")
    sql += " ORDER BY " + order
    return conn.execute(sql, params).fetchall()


def get_product(conn, product_id):
    return conn.execute(
        "SELECT * FROM products WHERE id = ?", (product_id,)
    ).fetchone()


def get_categories(conn):
    rows = conn.execute(
        "SELECT DISTINCT category FROM products ORDER BY category"
    ).fetchall()
    return [r["category"] for r in rows]


def max_discount_percent(conn):
    """Highest stored discount_percent in the catalog (0 when empty).

    The finder/refresh keep discount_percent in sync with the live
    price/old-price pair (same rounding as pricing.display_price), so
    this MAX matches the homepage's computed max_discount — and it is
    an indexed lookup, not a full catalog scan. Used for the
    announcement bar + hero eyebrow so the "up to N% off" claim can
    never go stale when the daily price refresh moves the maximum.
    """
    row = conn.execute(
        "SELECT MAX(discount_percent) AS m FROM products"
        " WHERE discount_percent > 0"
    ).fetchone()
    return int(row["m"]) if row and row["m"] else 0


def record_click(conn, product_id, ref, ip_hash, country, stamp):
    """Record one explicit outbound click and bump the product counter."""
    conn.execute(
        "INSERT INTO clicks (product_id, ref, ip_hash, country, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (product_id, ref, ip_hash, country, stamp),
    )
    conn.execute(
        "UPDATE products SET clicks = clicks + 1, updated_at = ? WHERE id = ?",
        (stamp, product_id),
    )
    conn.commit()


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value, stamp):
    if conn.postgres:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
            "updated_at = EXCLUDED.updated_at",
            (key, value, stamp),
        )
    else:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) "
            "VALUES (?, ?, ?)",
            (key, value, stamp),
        )
    conn.commit()


# --- Systems 7/8/18: errors, analytics -------------------------------------

def log_error(conn, level, message, context=None, stamp=None):
    """Write one row to the errors table (system 7 dashboard + 8 login log).

    `level` is one of info/warning/error/security. `context` is a short
    free-text tag (e.g. an ip_hash or a route name) — never a full IP.
    """
    from datetime import datetime, timezone

    stamp = stamp or datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO errors (level, message, context, created_at) "
        "VALUES (?, ?, ?, ?)",
        (level, message, context, stamp),
    )
    conn.commit()


def get_recent_errors(conn, limit=20):
    return conn.execute(
        "SELECT * FROM errors ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()


def get_error_count(conn):
    row = conn.execute("SELECT COUNT(*) AS n FROM errors").fetchone()
    return row["n"] if row else 0


def total_clicks(conn):
    row = conn.execute("SELECT COUNT(*) AS n FROM clicks").fetchone()
    return row["n"] if row else 0


def clicks_per_product(conn):
    """[(product_id, title, clicks)] ordered by clicks desc."""
    return conn.execute(
        "SELECT p.id AS product_id, p.title AS title, "
        "COUNT(c.id) AS n FROM products p "
        "LEFT JOIN clicks c ON c.product_id = p.id "
        "GROUP BY p.id, p.title ORDER BY n DESC, p.id ASC"
    ).fetchall()


def clicks_per_day(conn, days=30):
    """[(day YYYY-MM-DD, clicks)] for the last `days` days, newest first."""
    return conn.execute(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS n "
        "FROM clicks GROUP BY day ORDER BY day DESC LIMIT ?",
        (days,),
    ).fetchall()


def clicks_per_product_day(conn, days=30):
    """[(day, product_id, title, clicks)] newest day first."""
    return conn.execute(
        "SELECT substr(c.created_at, 1, 10) AS day, "
        "p.id AS product_id, p.title AS title, COUNT(*) AS n "
        "FROM clicks c JOIN products p ON p.id = c.product_id "
        "GROUP BY day, p.id, p.title ORDER BY day DESC, n DESC LIMIT ?",
        (days * 10,),
    ).fetchall()


def top_countries(conn, limit=10):
    """[(country, clicks)] — country codes only, never IPs."""
    return conn.execute(
        "SELECT country, COUNT(*) AS n FROM clicks "
        "WHERE country IS NOT NULL AND country <> '' "
        "GROUP BY country ORDER BY n DESC LIMIT ?",
        (limit,),
    ).fetchall()


# --- System 11: email subscribers (double opt-in) --------------------------

def get_subscriber_by_email(conn, email):
    return conn.execute(
        "SELECT * FROM subscribers WHERE email = ?", (email,)
    ).fetchone()


def get_subscriber_by_token_hash(conn, token_hash):
    return conn.execute(
        "SELECT * FROM subscribers WHERE token_hash = ?", (token_hash,)
    ).fetchone()


def upsert_pending_subscriber(conn, email, token_hash, token_expires_at, stamp):
    """Create (or refresh) a pending subscriber. Returns the row."""
    row = get_subscriber_by_email(conn, email)
    if row is None:
        conn.execute(
            "INSERT INTO subscribers (email, confirmed, token_hash, "
            "token_expires_at, created_at) VALUES (?, 0, ?, ?, ?)",
            (email, token_hash, token_expires_at, stamp),
        )
    else:
        conn.execute(
            "UPDATE subscribers SET token_hash = ?, token_expires_at = ?, "
            "confirmed = 0, unsubscribed_at = NULL WHERE email = ?",
            (token_hash, token_expires_at, email),
        )
    conn.commit()
    return get_subscriber_by_email(conn, email)


def add_direct_subscriber(conn, email, stamp):
    """FREE capture mode (no SMTP): save an address as confirmed.

    No confirmation mail can be sent without SMTP, so the address is
    stored confirmed=1 straight away with no token (token_hash NULL).
    An existing pending/unsubscribed row for the same email is
    re-confirmed instead of duplicated. Returns ("confirmed", row)
    or ("already", row) when the address is already confirmed.
    """
    row = get_subscriber_by_email(conn, email)
    if row is not None and row["confirmed"]:
        return "already", row
    if row is None:
        conn.execute(
            "INSERT INTO subscribers (email, confirmed, token_hash, "
            "token_expires_at, created_at, confirmed_at) "
            "VALUES (?, 1, NULL, NULL, ?, ?)",
            (email, stamp, stamp),
        )
    else:
        conn.execute(
            "UPDATE subscribers SET confirmed = 1, confirmed_at = ?, "
            "unsubscribed_at = NULL, token_hash = NULL WHERE email = ?",
            (stamp, email),
        )
    conn.commit()
    return "confirmed", get_subscriber_by_email(conn, email)


def confirm_subscriber(conn, token_hash, stamp):
    """Confirm a pending subscriber by token hash. Returns True on success.

    The token hash is KEPT after confirmation: the same token doubles
    as the one-click unsubscribe token (it is printed in every mail the
    store sends). It is cleared when the subscriber unsubscribes or
    re-subscribes (which issues a fresh token).
    """
    row = get_subscriber_by_token_hash(conn, token_hash)
    if row is None or row["confirmed"]:
        return False
    if row["token_expires_at"] and row["token_expires_at"] < stamp:
        return False
    conn.execute(
        "UPDATE subscribers SET confirmed = 1, confirmed_at = ? WHERE id = ?",
        (stamp, row["id"]),
    )
    conn.commit()
    return True


def unsubscribe_subscriber(conn, token_hash, stamp):
    """One-click unsubscribe by token hash. Returns True on success."""
    row = get_subscriber_by_token_hash(conn, token_hash)
    if row is None:
        return False
    conn.execute(
        "UPDATE subscribers SET confirmed = 0, unsubscribed_at = ?, "
        "token_hash = NULL WHERE id = ?",
        (stamp, row["id"]),
    )
    conn.commit()
    return True


def set_unsubscribe_token(conn, email, token_hash, token_expires_at):
    """Refresh only the unsubscribe token for a subscriber.

    Used when a newsletter is sent: each mailing carries a fresh
    one-click unsubscribe link. The ``confirmed`` flag is NEVER
    touched here — a confirmed subscriber stays confirmed.
    Returns the row, or None when the address is unknown.
    """
    row = get_subscriber_by_email(conn, email)
    if row is None:
        return None
    conn.execute(
        "UPDATE subscribers SET token_hash = ?, token_expires_at = ? "
        "WHERE email = ?",
        (token_hash, token_expires_at, email),
    )
    conn.commit()
    return get_subscriber_by_email(conn, email)


def count_subscribers(conn, confirmed_only=False):
    sql = "SELECT COUNT(*) AS n FROM subscribers"
    if confirmed_only:
        sql += " WHERE confirmed = 1"
    row = conn.execute(sql).fetchone()
    return row["n"] if row else 0


def get_pending_subscribers(conn, limit=50):
    return conn.execute(
        "SELECT * FROM subscribers WHERE confirmed = 0 "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()


# --- System 10: web-push subscriptions --------------------------------------

def save_push_subscription(conn, endpoint, p256dh, auth, country, stamp):
    if conn.postgres:
        conn.execute(
            "INSERT INTO push_subscriptions (endpoint, p256dh, auth, country, "
            "created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (endpoint) DO UPDATE SET p256dh = EXCLUDED.p256dh, "
            "auth = EXCLUDED.auth, country = EXCLUDED.country, "
            "created_at = EXCLUDED.created_at",
            (endpoint, p256dh, auth, country, stamp),
        )
    else:
        conn.execute(
            "INSERT OR REPLACE INTO push_subscriptions (endpoint, p256dh, auth, "
            "country, created_at) VALUES (?, ?, ?, ?, ?)",
            (endpoint, p256dh, auth, country, stamp),
        )
    conn.commit()


def delete_push_subscription(conn, endpoint):
    conn.execute(
        "DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,)
    )
    conn.commit()


def get_push_subscriptions(conn):
    return conn.execute(
        "SELECT * FROM push_subscriptions ORDER BY created_at DESC"
    ).fetchall()


def count_push_subscriptions(conn):
    row = conn.execute("SELECT COUNT(*) AS n FROM push_subscriptions").fetchone()
    return row["n"] if row else 0
