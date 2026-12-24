"""Download the monthly shop quantities from the public ePOS portal to data/raw.

Usage: python scripts/fetch_epos_demand.py 2024-09 2025-08

Afterwards run scripts/build_database.py. A year takes about ten minutes: the reports are large, and
they are requested one at a time so as not to burden the portal.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pds_resilience.config import RAW_DATA_DIR
from pds_resilience.database import EPOS_FILE
from pds_resilience.epos import OFFICE_CODES, fetch_offtake


def main() -> None:
    parser = argparse.ArgumentParser(description="Download monthly shop quantities from ePOS.")
    parser.add_argument("first", help="First month, YYYY-MM")
    parser.add_argument("last", help="Last month, YYYY-MM")
    arguments = parser.parse_args()
    reports = []
    for period in pd.period_range(arguments.first, arguments.last, freq="M").astype(str):
        for office, depot in OFFICE_CODES.items():
            reports.append(fetch_offtake(office, period))
            print(f"{period} {depot}: {len(reports[-1])} shops", flush=True)
    columns = ["period", "office_code", "epos_id", "issued_kg", "delivered_kg"]
    table = pd.concat(reports)[columns].sort_values(["period", "office_code", "epos_id"])
    table.to_csv(RAW_DATA_DIR / EPOS_FILE, index=False, lineterminator="\n")
    print(f"Wrote {RAW_DATA_DIR / EPOS_FILE} ({len(table):,} rows)")


if __name__ == "__main__":
    main()
