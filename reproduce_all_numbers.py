"""Recompute every number in the field note and write all_metrics.json.

Usage:

    BF_USERS_PARQUET=/path/to/users_full.parquet \
    BF_GEOIP_DB=/path/to/dbip-country-lite.mmdb \
    BF_SQL_DUMP=/path/to/databoose.sql \
    python reproduce_all_numbers.py [output.json]

The values come from compute() in metrics.py. The output holds aggregate counts
and rates only. BF_SQL_DUMP is optional and used only for the dump's file size.
The default output path is results/all_metrics.json.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from metrics import compute  # noqa: E402

metrics = compute()
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results" / "all_metrics.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(metrics, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
print(f"{len(metrics)} values written to {out}")
