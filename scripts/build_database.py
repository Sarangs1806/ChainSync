"""Rebuild data/pds_network.db from the workbooks in data/raw."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pds_resilience.database import build_database, read_table


def main() -> None:
    path = build_database()
    print(f"Built {path} ({path.stat().st_size / 1024:.0f} KB)")
    for table in ("depot", "shop", "monthly_demand", "road_distance_sample", "data_finding"):
        print(f"  {table:<22}{len(read_table(table)):>7,} rows")
    for finding in read_table("data_finding").itertuples():
        print(f"  [{finding.severity}] {finding.title}")


if __name__ == "__main__":
    main()
