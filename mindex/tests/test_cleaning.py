import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from build_warehouse import clean_transactions


def test_clean_transactions_recalcs_total_and_replaces_blank_customer(tmp_path):
    csv_path = tmp_path / "transactions.csv"
    csv_path.write_text(
        "transaction_id,transaction_date,store_id,product_id,customer_id,quantity,unit_price,total_amount\n"
        "T1,03/19/2026,S1,P1,,1,10,9\n"
        "T2,24-03-2026,S1,P2,C1,2,5,10\n",
        encoding="utf-8",
    )

    df, issues = clean_transactions(csv_path)

    assert df.loc[df["transaction_id"] == "T1", "customer_id"].iloc[0] == "-1"
    assert df.loc[df["transaction_id"] == "T1", "total_amount"].iloc[0] == 10.0
    assert df.loc[df["transaction_id"] == "T1", "returns"].iloc[0] == 0
    assert df.loc[df["transaction_id"] == "T2", "transaction_date"].iloc[0] == pd.Timestamp("2026-03-24")
    assert any(issue[0] == "Missing customer_id" for issue in issues)
    assert any(issue[0] == "Total amount mismatch" for issue in issues)


def test_clean_transactions_invalid_dates_get_sentinal(tmp_path):
    csv_path = tmp_path / "transactions.csv"
    csv_path.write_text(
        "transaction_id,transaction_date,store_id,product_id,customer_id,quantity,unit_price,total_amount\n"
        "T3,not-a-date,S1,P1,C1,1,10,10\n",
        encoding="utf-8",
    )

    df, issues = clean_transactions(csv_path)

    assert df.loc[0, "transaction_date"] == pd.Timestamp("1900-01-01")
    assert any(issue[0] == "Invalid transaction_date" for issue in issues)
