import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from analytics import run_analytics


def test_run_analytics_computes_expected_metrics(tmp_path):
    db_path = tmp_path / "warehouse.db"
    out_path = tmp_path / "analytics.json"

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "CREATE TABLE dim_store (store_id TEXT PRIMARY KEY, store_name TEXT, city TEXT, state TEXT, zip_code TEXT, region TEXT, opened_date DATE)"
    )
    cursor.execute(
        "CREATE TABLE dim_product (id INTEGER PRIMARY KEY, product_id TEXT, product_name TEXT, category TEXT, unit_price REAL, supplier_id TEXT)"
    )
    cursor.execute(
        "CREATE TABLE fact_sales (transaction_id TEXT PRIMARY KEY, transaction_date DATE, store_id TEXT, product_id INTEGER, customer_id TEXT, quantity INTEGER, unit_price REAL, total_amount REAL, returns INTEGER)"
    )
    cursor.execute(
        "INSERT INTO dim_store VALUES ('S1','Store 1','City','ST','12345','North','2020-01-01')"
    )
    cursor.execute(
        "INSERT INTO dim_store VALUES ('S2','Store 2','City','ST','12345','South','2020-01-01')"
    )
    cursor.execute(
        "INSERT INTO dim_product VALUES (1,'P1','Product 1','CatA',10.0,'SUP1')"
    )
    cursor.executemany(
        "INSERT INTO fact_sales VALUES (?,?,?,?,?,?,?,?,?)",
        [
            ("T1", "2026-06-01", "S1", 1, "C1", 1, 10.0, 10.0, 0),
            ("T2", "2026-06-02", "S2", 1, "C2", 2, 10.0, 20.0, 0),
            ("T3", "2026-06-03", "S1", 1, "-1", -1, 10.0, -10.0, 1),
        ],
    )
    conn.commit()
    conn.close()

    run_analytics(str(db_path), str(out_path))

    analytics = json.loads(out_path.read_text(encoding="utf-8"))

    assert analytics["top5_stores_net_revenue"][0]["store_id"] == "S2"
    assert analytics["top5_stores_net_revenue"][0]["net_revenue"] == 20.0

    store_s1 = next(item for item in analytics["return_rate_by_store"] if item["store_id"] == "S1")
    store_s2 = next(item for item in analytics["return_rate_by_store"] if item["store_id"] == "S2")
    assert store_s1["return_rate"] == 0.5
    assert store_s1["flag_high_return_rate"] is True
    assert store_s2["return_rate"] == 0.0
    assert store_s2["flag_high_return_rate"] is False

    north = next(item for item in analytics["avg_transaction_value_by_region"] if item["region"] == "North")
    south = next(item for item in analytics["avg_transaction_value_by_region"] if item["region"] == "South")
    assert north["avg_transaction_value"] == 10.0
    assert south["avg_transaction_value"] == 20.0

    customer_c1 = next(item for item in analytics["top10_customers_by_lifetime_spend"] if item["customer_id"] == "C1")
    customer_c2 = next(item for item in analytics["top10_customers_by_lifetime_spend"] if item["customer_id"] == "C2")
    assert customer_c1["lifetime_spend"] == 10.0
    assert customer_c1["transaction_count"] == 1
    assert customer_c2["lifetime_spend"] == 20.0
    assert customer_c2["avg_order_value"] == 20.0
