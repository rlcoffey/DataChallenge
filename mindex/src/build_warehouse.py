"""
build_warehouse.py  —  Build and populate the data warehouse (SQLite)

Usage:
    python src/build_warehouse.py
"""

import re
import sqlite3
from pathlib import Path

import pandas as pd


# Clean and normalize raw store records from stores.csv.
# Removes duplicate store IDs and coerces opened_date into a date type.
def clean_stores(path: Path):
    df = pd.read_csv(path, dtype=str)
    df = df.copy()
    issues = []
    df["opened_date"] = pd.to_datetime(df["opened_date"], errors="coerce").dt.date

    duplicate_count = int(df["store_id"].duplicated(keep="first").sum())
    issues = []
    if duplicate_count:
        issues.append(
            (
                "Duplicate store_id",
                "stores.csv",
                duplicate_count,
                "Kept first occurrence and dropped duplicate store rows",
                "dim_store requires unique store_id primary key.",
            )
        )
        df = df.loc[~df["store_id"].duplicated(keep="first")]

    return df, issues


# Clean and normalize raw product records from products.csv.
# Deduplicates on product_id + unit_price to preserve unique catalog rows.
def clean_products(path: Path):
    df = pd.read_csv(path, dtype=str)
    df = df.copy()
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    duplicate_count = int(
        df.duplicated(subset=["product_id", "unit_price"], keep="first").sum()
    )
    issues = []
    if duplicate_count:
        issues.append(
            (
                "Duplicate product_id",
                "products.csv",
                duplicate_count,
                "Kept first occurrence and dropped duplicate product rows with identical product_id and unit_price",
                "dim_product enforces unique product_id + unit_price combinations.",
            )
        )
        df = df.loc[~df.duplicated(subset=["product_id", "unit_price"], keep="first")]

    return df, issues


# Clean raw transactions from transactions.csv.
# Parses dates, handles ambiguous formats, recalculates totals, flags returns, and captures data quality issues.
def clean_transactions(path: Path):
    df = pd.read_csv(path, dtype=str)
    df = df.copy()
    issues = []

    raw_dates = df["transaction_date"].astype(str)
    # First, try parsing common ISO-like and unambiguous formats with default parsing
    parsed_dates = pd.to_datetime(raw_dates, errors="coerce", dayfirst=False)

    # Explicitly parse MM/DD/YYYY where present to avoid ambiguity
    mm_mask = raw_dates.str.match(r'^\d{1,2}/\d{1,2}/\d{4}$', na=False)
    if mm_mask.any():
        mm_parsed = pd.to_datetime(raw_dates[mm_mask], format="%m/%d/%Y", errors="coerce")
        parsed_dates.loc[mm_mask] = mm_parsed

    # For remaining slash-based dates that failed US parsing, try day-first (DD/MM/YYYY)
    remaining_slash_mask = parsed_dates.isna() & raw_dates.str.contains(r"/", regex=True)
    slash_fallback = pd.Series(pd.NaT, index=parsed_dates.index)
    if remaining_slash_mask.any():
        slash_fallback = pd.to_datetime(raw_dates[remaining_slash_mask], errors="coerce", dayfirst=True)
        parsed_dates.loc[remaining_slash_mask] = slash_fallback

    # For hyphenated forms (e.g., DD-MM-YYYY), prefer US parsing when the first segment is a valid month
    hyphen_mask = parsed_dates.isna() & raw_dates.str.contains(r"-", regex=True)
    hyphen_us_mask = hyphen_mask & raw_dates.str.match(r'^(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])-\d{4}$', na=False)
    hyphen_us_parsed = pd.Series(pd.NaT, index=parsed_dates.index)
    if hyphen_us_mask.any():
        hyphen_us_parsed = pd.to_datetime(raw_dates[hyphen_us_mask], format="%m-%d-%Y", errors="coerce")
        parsed_dates.loc[hyphen_us_mask] = hyphen_us_parsed
        hyphen_mask = hyphen_mask & ~hyphen_us_mask

    hyphen_fallback = pd.Series(pd.NaT, index=parsed_dates.index)
    if hyphen_mask.any():
        hyphen_fallback = pd.to_datetime(raw_dates[hyphen_mask], errors="coerce", dayfirst=True)
        parsed_dates.loc[hyphen_mask] = hyphen_fallback

    # Detect rows that were parsed only by using day-first (European) interpretation (slash or hyphen)
    euro_parsed_mask = pd.Series(False, index=parsed_dates.index)
    try:
        euro_parsed_mask.loc[hyphen_mask] = hyphen_fallback.notna()
    except Exception:
        pass
    try:
        euro_parsed_mask.loc[remaining_slash_mask] = slash_fallback.notna()
    except Exception:
        pass
    euro_count = int(euro_parsed_mask.sum())
    if euro_count:
        issues.append(
            (
                "European date order parsed (DD-MM-YYYY)",
                "transactions.csv",
                euro_count,
                "Parsed hyphenated/slash dates using day-first (DD-MM-YYYY)",
                "Some transaction_date values matched DD-MM-YYYY and were parsed using day-first=True; verify these rows for correctness.",
            )
        )

    df["transaction_date"] = parsed_dates
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").astype("Int64")
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    df["total_amount"] = (
        df["total_amount"].fillna("")
        .astype(str)
        .str.replace(r"[^0-9.\-]+", "", regex=True)
    )
    df["total_amount"] = pd.to_numeric(df["total_amount"], errors="coerce")

    original_df = pd.read_csv(path, dtype=str)
    original_amount = (
        original_df["total_amount"].fillna("")
        .astype(str)
        .str.replace(r"[^0-9.\-]+", "", regex=True)
    )
    original_amount = pd.to_numeric(original_amount, errors="coerce")

    df["customer_id"] = df["customer_id"].fillna("").astype(str).str.strip()
    blank_customers = int((df["customer_id"] == "").sum())
    df.loc[df["customer_id"] == "", "customer_id"] = "-1"

    df["returns"] = (df["quantity"].fillna(0) < 0).astype(int)
    recalculated_total = df["quantity"].astype(float) * df["unit_price"].astype(float)
    df["total_amount"] = recalculated_total

    mismatch_mask = original_amount.isna() | ((original_amount - recalculated_total).abs() > 0.01)
    mismatch_count = int(mismatch_mask.sum())

    if mismatch_count:
        issues.append(
            (
                "Total amount mismatch",
                "transactions.csv",
                mismatch_count,
                "Recalculated total_amount from quantity * unit_price",
                "Original total_amount values may be misformatted or incorrect; derived total is used for clean fact data.",
            )
        )

    invalid_dates = int(df["transaction_date"].isna().sum())
    if invalid_dates:
        issues.append(
            (
                "Invalid transaction_date",
                "transactions.csv",
                invalid_dates,
                "Set transaction_date to 1900-01-01 for unparseable dates",
                "Unparseable dates preserved as sentinel date 1900-01-01 so transactions remain in the warehouse.",
            )
        )
        # Preserve transactions by setting a sentinel date for invalid/malformed dates
        df.loc[df["transaction_date"].isna(), "transaction_date"] = pd.Timestamp(1900, 1, 1)

    duplicate_count = int(df["transaction_id"].duplicated(keep="first").sum())
    if duplicate_count:
        issues.append(
            (
                "Duplicate transaction_id",
                "transactions.csv",
                duplicate_count,
                "Kept first occurrence and dropped duplicates",
                "fact_sales requires a unique transaction_id primary key.",
            )
        )
        df = df.loc[~df["transaction_id"].duplicated(keep="first")]

    if blank_customers:
        issues.append(
            (
                "Missing customer_id",
                "transactions.csv",
                blank_customers,
                "Replaced blank/null customer_id with '-1'",
                "Guest transactions are preserved with a sentinel customer_id.",
            )
        )

    df["transaction_id"] = df["transaction_id"].astype(str)
    df["store_id"] = df["store_id"].astype(str)
    df["product_id"] = df["product_id"].astype(str)

    return df, issues


# Write a Markdown issue report summarizing discovered data quality issues.
def write_issue_documentation(path: Path, issues):
    text = "# Output Issue Documentation\n\n"
    text += "This file records data quality issues discovered while preparing the warehouse.\n\n"
    text += "| Issue | File | Count | Decision | Rationale |\n"
    text += "|---|---|---|---|---|\n"
    for issue, file, count, decision, rationale in issues:
        text += f"| {issue} | {file} | {count} | {decision} | {rationale} |\n"
    path.write_text(text, encoding="utf-8")


# Orchestrate the full warehouse build.
# Reads raw sources, cleans data, builds the star schema, writes SQLite tables, and emits issue documentation.
def build_warehouse() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    input_dir = base_dir / "data" / "raw"
    output_dir = base_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    stores_df, store_issues = clean_stores(input_dir / "stores.csv")
    products_df, product_issues = clean_products(input_dir / "products.csv")
    transactions_df, transaction_issues = clean_transactions(input_dir / "transactions.csv")
    issues = store_issues + product_issues + transaction_issues

    db_path = output_dir / "warehouse.db"
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    cursor.execute("DROP TABLE IF EXISTS dim_date")
    cursor.execute("DROP TABLE IF EXISTS dim_store")
    cursor.execute("DROP TABLE IF EXISTS dim_product")
    cursor.execute("DROP TABLE IF EXISTS fact_sales")

    cursor.execute("""
        CREATE TABLE dim_date (
            date_id DATE PRIMARY KEY,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            dayofmonth INTEGER NOT NULL,
            dayofweek INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE dim_store (
            store_id TEXT PRIMARY KEY,
            store_name TEXT NOT NULL,
            city TEXT NOT NULL,
            state TEXT NOT NULL,
            zip_code TEXT NOT NULL,
            region TEXT,
            opened_date DATE NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE dim_product (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            category TEXT,
            unit_price REAL,
            supplier_id TEXT,
            UNIQUE(product_id, unit_price)
        )
    """)

    cursor.execute("""
        CREATE TABLE fact_sales (
            transaction_id TEXT PRIMARY KEY,
            transaction_date DATE NOT NULL,
            store_id TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            customer_id TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            total_amount REAL NOT NULL,
            returns INTEGER NOT NULL,
            FOREIGN KEY(store_id) REFERENCES dim_store(store_id),
            FOREIGN KEY(product_id) REFERENCES dim_product(id),
            FOREIGN KEY(transaction_date) REFERENCES dim_date(date_id)
        )
    """)

    min_transaction_date = transactions_df["transaction_date"].min()
    max_transaction_date = transactions_df["transaction_date"].max()
    min_opened_date = pd.to_datetime(stores_df["opened_date"], errors="coerce").min()
    max_opened_date = pd.to_datetime(stores_df["opened_date"], errors="coerce").max()

    min_date = min(min_transaction_date, min_opened_date)
    max_date = max(max_transaction_date, max_opened_date)
    date_range = pd.date_range(min_date.normalize(), max_date.normalize(), freq="D")
    dim_date = pd.DataFrame(
        {
            "date_id": date_range.date,
            "year": date_range.year,
            "month": date_range.month,
            "dayofmonth": date_range.day,
            "dayofweek": ((date_range.weekday + 1) % 7),
        }
    )
    # Ensure sentinel date 1900-01-01 is present in the date dimension
    sentinel = pd.Timestamp(1900, 1, 1).date()
    if sentinel not in dim_date["date_id"].values:
        w = pd.Timestamp(sentinel).weekday()
        sentinel_row = pd.DataFrame(
            {
                "date_id": [sentinel],
                "year": [sentinel.year],
                "month": [sentinel.month],
                "dayofmonth": [sentinel.day],
                "dayofweek": [((w + 1) % 7)],
            }
        )
        dim_date = pd.concat([sentinel_row, dim_date], ignore_index=True)
    dim_date.to_sql("dim_date", conn, if_exists="append", index=False)
    stores_df.to_sql("dim_store", conn, if_exists="append", index=False)

    # Ensure products are unique by (product_id, unit_price)
    products_df = products_df.drop_duplicates(subset=["product_id", "unit_price"]).reset_index(drop=True).copy()

    # Find product_id+unit_price combos referenced by transactions that are missing from products
    tx_combos = transactions_df[["product_id", "unit_price"]].drop_duplicates().copy()
    combo_merged = tx_combos.merge(
        products_df[["product_id", "unit_price"]],
        on=["product_id", "unit_price"],
        how="left",
        indicator=True,
    )
    unmatched = combo_merged[combo_merged["_merge"] == "left_only"][["product_id", "unit_price"]]
    if not unmatched.empty:
        # Create placeholder dim_product rows for unmatched combos and record issue
        new_rows = []
        for _, r in unmatched.iterrows():
            try:
                up = float(r["unit_price"]) if pd.notna(r["unit_price"]) and r["unit_price"] != "" else None
            except Exception:
                up = None
            new_rows.append(
                {
                    "product_id": r["product_id"],
                    "product_name": f"UNKNOWN {r['product_id']}",
                    "category": None,
                    "unit_price": up,
                    "supplier_id": None,
                }
            )
        new_df = pd.DataFrame(new_rows)
        products_df = pd.concat([products_df, new_df], ignore_index=True)
        issues.append(
            (
                "Created dim_product for unmatched product_id/unit_price",
                "transactions.csv",
                int(len(new_df)),
                "Inserted placeholder dim_product rows and kept transactions",
                "Transactions referenced product/price combos not present in products.csv; created placeholder dimension rows to preserve facts.",
            )
        )

    # Assign surrogate ids in-memory then write dim_product
    products_df = products_df.reset_index(drop=True).copy()
    products_df["id"] = products_df.index + 1
    products_df.to_sql("dim_product", conn, if_exists="append", index=False)

    # Map transaction product rows to dim_product surrogate keys based on product_id + unit_price
    product_map = products_df[["id", "product_id", "unit_price"]].copy()
    mapped = transactions_df.merge(
        product_map,
        on=["product_id", "unit_price"],
        how="left",
        validate="many_to_one",
    )
    unmatched_mask = mapped["id"].isna()
    unmatched_count = int(unmatched_mask.sum())
    if unmatched_count:
        # This should be rare since we inserted placeholders; record as issue but keep rows if possible
        issues.append(
            (
                "Unmatched product_id/unit_price after insertion",
                "transactions.csv",
                unmatched_count,
                "Kept transactions but product mapping missing",
                "Unexpected: mapping still failed after creating placeholders; these rows will be dropped.",
            )
        )
        mapped = mapped.loc[~unmatched_mask]

    fact_df = mapped[
        [
            "transaction_id",
            "transaction_date",
            "store_id",
            "id",
            "customer_id",
            "quantity",
            "unit_price",
            "total_amount",
            "returns",
        ]
    ]
    fact_df = fact_df.rename(columns={"id": "product_id"})
    fact_df.to_sql("fact_sales", conn, if_exists="append", index=False)

    conn.commit()
    conn.close()

    write_issue_documentation(output_dir / "README.md", issues)
    print(f"Wrote warehouse to: {db_path}")
    print(f"Wrote issue documentation to: {output_dir / 'README.md'}")


if __name__ == "__main__":
    build_warehouse()
