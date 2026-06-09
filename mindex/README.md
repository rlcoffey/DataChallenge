# Warehouse Pipeline Documentation

## Architecture Overview

The pipeline ingests raw CSV data from `data/raw/` and produces a cleaned star-schema warehouse in `output/warehouse.db`.

```
data/raw/
  ├─ stores.csv
  ├─ products.csv
  └─ transactions.csv
        │
        ▼
scripts/build_warehouse.py
        │
        ├─ clean_stores()      --> dim_store
        ├─ clean_products()    --> dim_product
        └─ clean_transactions() --> fact_sales + dim_date
        │
        ▼
output/
  ├─ warehouse.db
  ├─ README.md
  └─ analytics.json
```

- `clean_stores()` normalizes store-level data and deduplicates `store_id`.
- `clean_products()` normalizes product data and deduplicates by `(product_id, unit_price)`.
- `clean_transactions()` normalizes transactions, parses dates, recalculates totals, handles returns, and preserves incomplete dimensions.

## Data Quality Findings

| Issue | File | Count | Decision | Rationale |
|---|---|---|---|---|
| Duplicate `store_id` | `stores.csv` | 1 | Kept first occurrence and dropped duplicate store rows | `dim_store` requires unique `store_id` primary key. |
| Duplicate `product_id` | `products.csv` | 1 | Kept first occurrence and dropped duplicate product rows with identical `product_id` and `unit_price` | `dim_product` enforces unique `(product_id, unit_price)` combinations. |
| European date order parsed | `transactions.csv` | 7 | Parsed hyphenated/slash dates using day-first (DD-MM-YYYY) | Some `transaction_date` values were ambiguous and were successfully parsed using European date order; these rows should be reviewed. |
| Total amount mismatch | `transactions.csv` | 20 | Recalculated `total_amount` from `quantity * unit_price` | Original values appeared inconsistent or malformed; derived totals ensure fact integrity. |
| Duplicate `transaction_id` | `transactions.csv` | 15 | Kept first occurrence and dropped duplicates | `fact_sales` requires a unique `transaction_id` primary key. |
| Missing `customer_id` | `transactions.csv` | 40 | Replaced blank/null `customer_id` with `-1` | Guest or anonymous transactions are preserved with a sentinel customer ID. |
| Created `dim_product` for unmatched `product_id`/`unit_price` | `transactions.csv` | 4 | Inserted placeholder `dim_product` rows and kept transactions | Transactions referenced product/price combinations missing from `products.csv`; placeholders preserve referential integrity. |

## Schema Design and Modeling Decisions

### Schema

- `dim_date`
  - `date_id` (PK)
  - `year`
  - `month`
  - `dayofmonth`
  - `dayofweek`

- `dim_store`
  - `store_id` (PK)
  - `store_name`
  - `city`
  - `state`
  - `zip_code`
  - `region`
  - `opened_date`

- `dim_product`
  - `id` (surrogate PK)
  - `product_id`
  - `product_name`
  - `category`
  - `unit_price`
  - `supplier_id`
  - unique constraint on `(product_id, unit_price)`

- `fact_sales`
  - `transaction_id` (PK)
  - `transaction_date` (FK to `dim_date`)
  - `store_id` (FK to `dim_store`)
  - `product_id` (FK to `dim_product`)
  - `customer_id`
  - `quantity`
  - `unit_price`
  - `total_amount`
  - `returns`

### Modeling decisions

- Used a surrogate key for `dim_product` because the same `product_id` can appear with multiple prices.
- Recalculated `total_amount` from `quantity * unit_price` to avoid persisting malformed source figures.
- Derived `returns` from negative `quantity` so return-aware analytics work without special-case logic.
- Normalized blank `customer_id` values to `-1` for guest/anonymous transactions.
- Created placeholder `dim_product` rows for unmatched transaction `(product_id, unit_price)` combos, preserving transaction history and referential integrity.

## Productionization Plan

### Orchestration

- Run the pipeline under an orchestrator such as Airflow, Prefect, or Dagster.
- Break the flow into tasks: ingest raw files, validate schema, clean each source, build dimension tables, load facts, and publish artifacts.
- Add file existence checks and dependency enforcement so downstream tasks only run when upstream success is confirmed.

### Incremental loads

- Add watermarking for source ingestion to process only new or changed rows.
- Maintain a staging layer for incremental transaction loads.
- Implement slowly changing dimensions for `dim_store` and `dim_product` changes.

### Observability

- Capture metrics for row counts, parse failures, duplicate counts, and load duration.
- Log row-level data quality issues and schema mismatches.
- Alert on high failure rates, missing source files, or unexpected schema drift.

### Validation and testing

- Add regression tests with representative fixture datasets.
- Validate foreign key relationships and row counts after each load.
- Compare analytics outputs against known expected results for canonical samples.

## What I'd Do Differently with More Time

- Build a dedicated staging layer and separate raw ingestion from warehouse loading.
- Add a configuration-driven source mapping layer to support additional inputs more easily.
- Improve date parsing coverage for ambiguous international formats and document format rules clearly.
- Create a data quality dashboard with issue tracking and time-series trend monitoring.
- Wrap the ETL logic into a reusable command-line package with better error handling and retry semantics.

## Setup and Run

```bash
pip install -r requirements.txt
python src/pipeline.py
pytest tests/
```

If you want to regenerate the raw CSV inputs first, run:

```bash
python src/seed_data.py
```
