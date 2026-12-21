"""Build the Olist SQLite database from the raw Kaggle CSVs.

Usage (from the project folder):
    python db/build_db.py

Reads the 9 CSVs in data/raw/brazilian-ecommerce/ and writes data/olist.db.
Run it as often as you like: it builds a fresh copy and swaps it in at the end,
so rows are never doubled.

Why the column types are written out by hand instead of guessed:
- postcode prefixes such as 01151 must stay text, or they lose the leading zero;
- prices must be numbers, or 999.99 sorts above 6735.00;
- blank cells must become NULL (empty), not empty text, so "has no delivery date" works.
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from pathlib import Path

import yaml  # pip install -r requirements.txt

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RAW = PROJECT_DIR / "data" / "raw" / "brazilian-ecommerce"
DEFAULT_OUT = PROJECT_DIR / "data" / "olist.db"
DESCRIPTIONS = Path(__file__).resolve().parent / "descriptions.yaml"

# Each table: source file, columns as (name in the CSV, name in the database, type, extra),
# and table-level constraints. TEXT dates stay as "YYYY-MM-DD HH:MM:SS", which SQLite's
# date functions understand directly.
TABLES: dict[str, dict] = {
    "customers": {
        "file": "olist_customers_dataset.csv",
        "columns": [
            ("customer_id", "customer_id", "TEXT", "PRIMARY KEY"),
            ("customer_unique_id", "customer_unique_id", "TEXT", "NOT NULL"),
            ("customer_zip_code_prefix", "customer_zip_code_prefix", "TEXT", ""),
            ("customer_city", "customer_city", "TEXT", ""),
            ("customer_state", "customer_state", "TEXT", ""),
        ],
        "constraints": [],
    },
    "sellers": {
        "file": "olist_sellers_dataset.csv",
        "columns": [
            ("seller_id", "seller_id", "TEXT", "PRIMARY KEY"),
            ("seller_zip_code_prefix", "seller_zip_code_prefix", "TEXT", ""),
            ("seller_city", "seller_city", "TEXT", ""),
            ("seller_state", "seller_state", "TEXT", ""),
        ],
        "constraints": [],
    },
    "category_translation": {
        "file": "product_category_name_translation.csv",
        "columns": [
            ("product_category_name", "product_category_name", "TEXT", "PRIMARY KEY"),
            ("product_category_name_english", "product_category_name_english", "TEXT", "NOT NULL"),
        ],
        "constraints": [],
    },
    "products": {
        "file": "olist_products_dataset.csv",
        "columns": [
            ("product_id", "product_id", "TEXT", "PRIMARY KEY"),
            ("product_category_name", "product_category_name", "TEXT", ""),
            # The source misspells "length" as "lenght"; fixed here (agreed 2026-12-21).
            ("product_name_lenght", "product_name_length", "INTEGER", ""),
            ("product_description_lenght", "product_description_length", "INTEGER", ""),
            ("product_photos_qty", "product_photos_qty", "INTEGER", ""),
            ("product_weight_g", "product_weight_g", "INTEGER", ""),
            ("product_length_cm", "product_length_cm", "INTEGER", ""),
            ("product_height_cm", "product_height_cm", "INTEGER", ""),
            ("product_width_cm", "product_width_cm", "INTEGER", ""),
        ],
        # No foreign key to category_translation: two categories have no English name.
        "constraints": [],
    },
    "orders": {
        "file": "olist_orders_dataset.csv",
        "columns": [
            ("order_id", "order_id", "TEXT", "PRIMARY KEY"),
            ("customer_id", "customer_id", "TEXT", "NOT NULL REFERENCES customers(customer_id)"),
            ("order_status", "order_status", "TEXT", "NOT NULL"),
            ("order_purchase_timestamp", "order_purchase_timestamp", "TEXT", "NOT NULL"),
            ("order_approved_at", "order_approved_at", "TEXT", ""),
            ("order_delivered_carrier_date", "order_delivered_carrier_date", "TEXT", ""),
            ("order_delivered_customer_date", "order_delivered_customer_date", "TEXT", ""),
            ("order_estimated_delivery_date", "order_estimated_delivery_date", "TEXT", ""),
        ],
        "constraints": [],
    },
    "order_items": {
        "file": "olist_order_items_dataset.csv",
        "columns": [
            ("order_id", "order_id", "TEXT", "NOT NULL REFERENCES orders(order_id)"),
            ("order_item_id", "order_item_id", "INTEGER", "NOT NULL"),
            ("product_id", "product_id", "TEXT", "NOT NULL REFERENCES products(product_id)"),
            ("seller_id", "seller_id", "TEXT", "NOT NULL REFERENCES sellers(seller_id)"),
            ("shipping_limit_date", "shipping_limit_date", "TEXT", ""),
            ("price", "price", "REAL", "NOT NULL"),
            ("freight_value", "freight_value", "REAL", "NOT NULL"),
        ],
        "constraints": ["PRIMARY KEY (order_id, order_item_id)"],
    },
    "order_payments": {
        "file": "olist_order_payments_dataset.csv",
        "columns": [
            ("order_id", "order_id", "TEXT", "NOT NULL REFERENCES orders(order_id)"),
            ("payment_sequential", "payment_sequential", "INTEGER", "NOT NULL"),
            ("payment_type", "payment_type", "TEXT", "NOT NULL"),
            ("payment_installments", "payment_installments", "INTEGER", "NOT NULL"),
            ("payment_value", "payment_value", "REAL", "NOT NULL"),
        ],
        "constraints": ["PRIMARY KEY (order_id, payment_sequential)"],
    },
    "order_reviews": {
        "file": "olist_order_reviews_dataset.csv",
        "columns": [
            # review_id is not unique in the source (789 ids repeat across orders),
            # so this table has no primary key.
            ("review_id", "review_id", "TEXT", "NOT NULL"),
            ("order_id", "order_id", "TEXT", "NOT NULL REFERENCES orders(order_id)"),
            ("review_score", "review_score", "INTEGER", "NOT NULL CHECK (review_score BETWEEN 1 AND 5)"),
            ("review_comment_title", "review_comment_title", "TEXT", ""),
            ("review_comment_message", "review_comment_message", "TEXT", ""),
            ("review_creation_date", "review_creation_date", "TEXT", ""),
            ("review_answer_timestamp", "review_answer_timestamp", "TEXT", ""),
        ],
        "constraints": [],
    },
    "geolocation": {
        "file": "olist_geolocation_dataset.csv",
        "columns": [
            # Many rows per postcode prefix, so no primary key.
            ("geolocation_zip_code_prefix", "geolocation_zip_code_prefix", "TEXT", "NOT NULL"),
            ("geolocation_lat", "geolocation_lat", "REAL", ""),
            ("geolocation_lng", "geolocation_lng", "REAL", ""),
            ("geolocation_city", "geolocation_city", "TEXT", ""),
            ("geolocation_state", "geolocation_state", "TEXT", ""),
        ],
        "constraints": [],
    },
}

# Indexes on the columns used for joins and common filters, so questions answer quickly.
INDEXES = [
    ("orders", "customer_id"),
    ("orders", "order_purchase_timestamp"),
    ("customers", "customer_unique_id"),
    ("customers", "customer_zip_code_prefix"),
    ("sellers", "seller_zip_code_prefix"),
    ("products", "product_category_name"),
    ("order_items", "product_id"),
    ("order_items", "seller_id"),
    ("order_reviews", "order_id"),
    ("geolocation", "geolocation_zip_code_prefix"),
]

# Row counts from acceptance.md, test L1.
EXPECTED_ROWS = {
    "orders": 99_441,
    "order_items": 112_650,
    "order_payments": 103_886,
    "order_reviews": 99_224,
    "customers": 99_441,
    "products": 32_951,
    "sellers": 3_095,
    "category_translation": 71,
    "geolocation": 1_000_163,
}

# Spot checks for the data traps, from acceptance.md tests L2 to L11:
# (test id, what it checks, SQL, expected result rows).
TRAP_CHECKS = [
    ("L2", "review scores (comments kept inside their row)",
     "SELECT review_score, COUNT(*) FROM order_reviews GROUP BY 1 ORDER BY 1",
     [(1, 11_424), (2, 3_151), (3, 8_179), (4, 19_142), (5, 57_328)]),
    ("L3", "reviews with a written comment",
     "SELECT COUNT(*) FROM order_reviews WHERE review_comment_message IS NOT NULL",
     [(40_977,)]),
    ("L4", "customer postcodes starting with 0 (leading zeros kept)",
     "SELECT COUNT(*) FROM customers WHERE customer_zip_code_prefix LIKE '0%'",
     [(23_995,)]),
    ("L4", "every customer postcode has five digits",
     "SELECT COUNT(*) FROM customers WHERE length(customer_zip_code_prefix) <> 5",
     [(0,)]),
    ("L5", "translation file's hidden byte-order mark removed",
     "SELECT product_category_name_english FROM category_translation "
     "WHERE product_category_name = 'beleza_saude'",
     [("health_beauty",)]),
    ("L6", "orders with no customer delivery date (blanks are NULL)",
     "SELECT COUNT(*) FROM orders WHERE order_delivered_customer_date IS NULL",
     [(2_965,)]),
    ("L7", "products with no category",
     "SELECT COUNT(*) FROM products WHERE product_category_name IS NULL",
     [(610,)]),
    ("L8", "highest single item price (prices are numbers)",
     "SELECT MAX(price) FROM order_items",
     [(6735.0,)]),
    ("L9", "total of all payments",
     "SELECT ROUND(SUM(payment_value), 2) FROM order_payments",
     [(16_008_872.12,)]),
    ("L10", "first and last order",
     "SELECT MIN(order_purchase_timestamp), MAX(order_purchase_timestamp) FROM orders",
     [("2016-09-04 21:15:19", "2018-10-17 17:30:18")]),
    ("L11", "accented city names read correctly",
     "SELECT COUNT(*) FROM geolocation WHERE geolocation_city = 'são paulo'",
     None),  # only needs to be more than 0, checked below
]


def convert(value: str, col_type: str):
    """Turn one CSV cell into the right Python value. Only an empty cell becomes NULL."""
    if value == "":
        return None
    if col_type == "INTEGER":
        return int(value)
    if col_type == "REAL":
        return float(value)
    return value


def read_rows(path: Path, columns: list[tuple]):
    """Yield converted rows. newline='' keeps line breaks inside quoted comments in
    their row; utf-8-sig strips the byte-order mark at the start of a file."""
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        wanted = [c[0] for c in columns]
        if header != wanted:
            raise SystemExit(f"{path.name}: unexpected header {header}, expected {wanted}")
        types = [c[2] for c in columns]
        for row in reader:
            if len(row) != len(types):
                raise SystemExit(
                    f"{path.name} line {reader.line_num}: {len(row)} values, expected {len(types)}"
                )
            try:
                yield tuple(convert(v, t) for v, t in zip(row, types))
            except ValueError as err:
                raise SystemExit(f"{path.name} line {reader.line_num}: {err}") from err


def create_sql(name: str, spec: dict) -> str:
    parts = [f"{db_name} {col_type} {extra}".strip() for _, db_name, col_type, extra in spec["columns"]]
    parts += spec["constraints"]
    body = ",\n    ".join(parts)
    # STRICT makes SQLite refuse a value of the wrong type instead of storing it silently.
    return f"CREATE TABLE {name} (\n    {body}\n) STRICT"


def build(raw_dir: Path, out_path: Path) -> None:
    tmp_path = out_path.with_suffix(".db.tmp")
    tmp_path.unlink(missing_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(tmp_path)
    problems: list[str] = []
    try:
        con.execute("PRAGMA journal_mode = OFF")  # faster bulk load; the file is rebuilt anyway
        con.execute("PRAGMA synchronous = OFF")
        for name, spec in TABLES.items():
            con.execute(create_sql(name, spec))
            placeholders = ", ".join("?" for _ in spec["columns"])
            with con:
                con.executemany(
                    f"INSERT INTO {name} VALUES ({placeholders})",
                    read_rows(raw_dir / spec["file"], spec["columns"]),
                )
            count = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            print(f"  loaded {name:<22} {count:>10,} rows")
        for table, column in INDEXES:
            con.execute(f"CREATE INDEX idx_{table}_{column} ON {table}({column})")
        con.execute("ANALYZE")
        con.commit()

        problems = check(con)
    except BaseException:
        con.close()
        tmp_path.unlink(missing_ok=True)
        raise
    con.close()

    if problems:
        tmp_path.unlink(missing_ok=True)
        print("\nBuild FAILED, the existing database was left as it was:")
        for p in problems:
            print("  -", p)
        sys.exit(1)

    # Swap the finished copy in only now, so a failed run never leaves half a database.
    try:
        os.replace(tmp_path, out_path)
    except PermissionError:
        tmp_path.unlink(missing_ok=True)
        raise SystemExit(f"Could not replace {out_path}: close any program that has it open, then re-run.")
    print(f"\nDone: {out_path}")


def check(con: sqlite3.Connection) -> list[str]:
    """Run the acceptance.md loading checks and return a list of problems (empty if all pass)."""
    problems = []
    print("\nChecking row counts (L1):")
    for table, expected in EXPECTED_ROWS.items():
        got = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        ok = got == expected
        print(f"  {'ok ' if ok else 'BAD'} {table:<22} {got:>10,}  (expected {expected:,})")
        if not ok:
            problems.append(f"L1 {table}: {got:,} rows, expected {expected:,}")

    print("\nChecking data traps (L2-L11):")
    for test_id, label, sql, expected in TRAP_CHECKS:
        got = con.execute(sql).fetchall()
        ok = (got[0][0] > 0) if expected is None else got == expected
        print(f"  {'ok ' if ok else 'BAD'} {test_id:<4} {label}")
        if not ok:
            problems.append(f"{test_id} {label}: got {got}, expected {expected}")

    bad_links = con.execute("PRAGMA foreign_key_check").fetchall()
    print(f"  {'ok ' if not bad_links else 'BAD'} links between tables all point to real rows")
    if bad_links:
        problems.append(f"{len(bad_links)} rows point to a missing row in another table")

    problems += check_descriptions(con)
    return problems


def check_descriptions(con: sqlite3.Connection) -> list[str]:
    """L13: every table and column has a non-empty description, and nothing extra is described."""
    print("\nChecking descriptions (L13):")
    try:
        data = yaml.safe_load(DESCRIPTIONS.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        return [f"L13 could not read {DESCRIPTIONS.name}: {err}"]
    described = data.get("tables", {})
    problems = []
    n_tables = n_columns = 0
    for name in TABLES:
        table = described.get(name) or {}
        if not str(table.get("description", "")).strip():
            problems.append(f"L13 table {name} has no description")
        n_tables += 1
        cols = table.get("columns") or {}
        real_cols = [row[1] for row in con.execute(f"PRAGMA table_info({name})")]
        for col in real_cols:
            n_columns += 1
            if not str(cols.get(col, "")).strip():
                problems.append(f"L13 column {name}.{col} has no description")
        for col in cols:
            if col not in real_cols:
                problems.append(f"L13 {name}.{col} is described but is not a column")
    for name in described:
        if name not in TABLES:
            problems.append(f"L13 table {name} is described but does not exist")
    print(f"  {'ok ' if not problems else 'BAD'} {n_tables} tables and {n_columns} columns checked")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW, help="folder holding the 9 Olist CSVs")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="database file to write")
    args = parser.parse_args()
    print(f"Building {args.out} from {args.raw}\n")
    build(args.raw, args.out)


if __name__ == "__main__":
    main()
