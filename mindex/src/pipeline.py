"""Run the full Mindex pipeline end-to-end.

This entrypoint profiles the raw inputs, builds the SQLite warehouse,
and writes the analytics summary.

Usage:
    python src/pipeline.py
"""

from profile_data import main as profile_data_main
from build_warehouse import build_warehouse
from analytics import run_analytics


def main() -> None:
    profile_data_main()
    build_warehouse()
    run_analytics()


if __name__ == "__main__":
    main()