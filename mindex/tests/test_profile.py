import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from profile_data import profile


def test_profile_empty_dataframe():
    df = pd.DataFrame(columns=["a", "b"])
    result = profile(df, "empty")

    assert result["name"] == "empty"
    assert result["row_count"] == 0
    assert result["column_count"] == 2
    assert result["duplicate_row_count"] == 0
    assert result["columns"]["a"]["null_count"] == 0
    assert result["columns"]["a"]["null_percentage"] is None


def test_profile_numeric_and_date_summaries():
    df = pd.DataFrame(
        {
            "a": [None, None, None],
            "b": [0, 2, -1],
            "c": ["2025-01-01", "2025-02-02", None],
        }
    )
    result = profile(df, "mixed")

    assert result["columns"]["a"]["null_percentage"] == 100.0
    assert result["columns"]["b"]["min"] == -1
    assert result["columns"]["b"]["max"] == 2
    assert result["columns"]["b"]["mean"] == pytest.approx(0.3333333, rel=1e-6)
    assert result["columns"]["b"]["zero_count"] == 1
    assert result["columns"]["b"]["negative_count"] == 1
    assert result["columns"]["c"]["min_date"] == "2025-01-01T00:00:00"
    assert result["columns"]["c"]["max_date"] == "2025-02-02T00:00:00"
