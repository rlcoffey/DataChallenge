from __future__ import annotations

import json
import warnings
from datetime import datetime
from pathlib import Path

import pandas as pd
from pandas import CategoricalDtype
from pandas.api.types import (
    is_bool_dtype,
    is_datetime64_any_dtype,
    is_numeric_dtype,
    is_string_dtype,
)


def profile(df: pd.DataFrame, name: str) -> dict:
    """Return a reusable data quality profile summary for any DataFrame."""
    row_count = len(df)
    column_count = len(df.columns)
    null_counts = df.isna().sum()
    null_percentages = {
        col: round(100.0 * int(null_counts[col]) / row_count, 2) if row_count else None
        for col in df.columns
    }

    duplicate_row_count = int(df.duplicated(keep="first").sum())
    today = pd.Timestamp(datetime.now().date())

    columns: dict[str, dict] = {}
    for column in df.columns:
        series = df[column]
        summary: dict[str, object] = {
            "null_count": int(null_counts[column]),
            "null_percentage": null_percentages[column],
        }

        if is_numeric_dtype(series) and not is_bool_dtype(series):
            numeric = pd.to_numeric(series, errors="coerce")
            valid = numeric.dropna()
            summary.update(
                {
                    "min": None if valid.empty else valid.min().item(),
                    "max": None if valid.empty else valid.max().item(),
                    "mean": None if valid.empty else float(valid.mean()),
                    "zero_count": int((valid == 0).sum()),
                    "negative_count": int((valid < 0).sum()),
                }
            )

        parsed_dates = None
        if is_datetime64_any_dtype(series):
            parsed_dates = pd.to_datetime(series, errors="coerce")
        elif (
            is_string_dtype(series)
            or isinstance(series.dtype, CategoricalDtype)
            or series.dtype == object
        ):
            non_null = series.dropna()
            if not non_null.empty:
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message="Could not infer format, so each element will be parsed individually",
                        category=UserWarning,
                    )
                    candidate = pd.to_datetime(non_null, errors="coerce")
                parsed_fraction = int(candidate.notna().sum()) / len(non_null)
                if parsed_fraction >= 0.7:
                    parsed_dates = pd.to_datetime(series, errors="coerce")

        if parsed_dates is not None and parsed_dates.notna().any():
            parsed_dates = parsed_dates.dt.normalize()
            valid_dates = parsed_dates.dropna()
            if not valid_dates.empty:
                summary.update(
                    {
                        "min_date": valid_dates.min().isoformat(),
                        "max_date": valid_dates.max().isoformat(),
                        "future_date_count": int((valid_dates > today).sum()),
                    }
                )

        columns[column] = summary

    return {
        "name": name,
        "row_count": row_count,
        "column_count": column_count,
        "duplicate_row_count": duplicate_row_count,
        "columns": columns,
    }


def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    input_dir = base_dir / "data" / "raw"
    output_dir = base_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    sources = ["stores.csv", "products.csv", "transactions.csv"]
    report: dict[str, dict] = {}

    for source in sources:
        path = input_dir / source
        if not path.exists():
            raise FileNotFoundError(f"Missing source file: {path}")

        df = pd.read_csv(path)
        report[source] = profile(df, source)

    report_path = output_dir / "profiling_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote profiling report to: {report_path}")


if __name__ == "__main__":
    main()
