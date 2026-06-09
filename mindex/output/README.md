# Output Issue Documentation

This file records data quality issues discovered while preparing the warehouse.

| Issue | File | Count | Decision | Rationale |
|---|---|---|---|---|
| Duplicate store_id | stores.csv | 1 | Kept first occurrence and dropped duplicate store rows | dim_store requires unique store_id primary key. |
| Duplicate product_id | products.csv | 1 | Kept first occurrence and dropped duplicate product rows with identical product_id and unit_price | dim_product enforces unique product_id + unit_price combinations. |
| European date order parsed (DD-MM-YYYY) | transactions.csv | 7 | Parsed hyphenated/slash dates using day-first (DD-MM-YYYY) | Some transaction_date values matched DD-MM-YYYY and were parsed using day-first=True; verify these rows for correctness. |
| Total amount mismatch | transactions.csv | 20 | Recalculated total_amount from quantity * unit_price | Original total_amount values may be misformatted or incorrect; derived total is used for clean fact data. |
| Duplicate transaction_id | transactions.csv | 15 | Kept first occurrence and dropped duplicates | fact_sales requires a unique transaction_id primary key. |
| Missing customer_id | transactions.csv | 40 | Replaced blank/null customer_id with '-1' | Guest transactions are preserved with a sentinel customer_id. |
| Created dim_product for unmatched product_id/unit_price | transactions.csv | 4 | Inserted placeholder dim_product rows and kept transactions | Transactions referenced product/price combos not present in products.csv; created placeholder dimension rows to preserve facts. |
