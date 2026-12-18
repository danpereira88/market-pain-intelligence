"""Filter locally downloaded Anthropic Economic Index v1.0 CSVs, without paid APIs.

This is a usage-evidence sidecar, not an MPI pain scorer. Keep source/product,
date, geography, category, hierarchy and metric dimensions intact. See the
dataset's release-specific metric documentation before comparing values.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path

FIELDS = (
    "date_start", "date_end", "geo_id", "geo_level", "category_name",
    "hierarchy_level", "metric_id", "value", "node_name", "node_external_id",
)
TERMS = (
    "marketing", "market research", "competitor", "competitive analysis",
    "customer research", "customer survey", "customer feedback", "user research",
    "product or service offerings", "sales forecasting", "sales trends",
    "product development", "product positioning", "promotional writing",
    "advertising", "search engine optimi", "web metrics",
)


def iso_month(value: str) -> date:
    return date.fromisoformat(value.strip()[:10])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path,
                        help="Local v1.0 CSV(s): claude_ai, 1p_api, claude_code")
    parser.add_argument("--out", type=Path, required=True, help="New extracted CSV")
    parser.add_argument("--geo", default="GLOBAL", help="Exact geo_id, case-insensitive")
    parser.add_argument("--start", type=iso_month, help="Inclusive date_start")
    parser.add_argument("--end", type=iso_month, help="Inclusive date_start")
    parser.add_argument("--term", action="append", help="Repeat to replace default substring filter")
    parser.add_argument("--metric", action="append", help="Repeat exact metric_id filter")
    parser.add_argument("--category", action="append", help="Repeat exact category_name filter")
    args = parser.parse_args()
    if args.start and args.end and args.start > args.end:
        parser.error("--start must be on or before --end")
    if any(args.out.resolve() == p.resolve() for p in args.inputs):
        parser.error("--out must be different from all input paths")
    terms = tuple(t.casefold() for t in (args.term or TERMS))
    if not all(t.strip() for t in terms):
        parser.error("--term cannot be blank")
    metrics = set(args.metric or [])
    categories = set(args.category or [])
    observed: Counter[tuple[str, str, str]] = Counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create prevents destroying an earlier research snapshot.
    with args.out.open("x", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=("source_file", *FIELDS),
                                extrasaction="ignore")
        writer.writeheader()
        for source in args.inputs:
            with source.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                missing = set(FIELDS) - set(reader.fieldnames or [])
                if missing:
                    raise ValueError(f"{source.name}: missing v1.0 fields {sorted(missing)}")
                for row in reader:
                    if row["geo_id"].casefold() != args.geo.casefold():
                        continue
                    if not any(t in row["node_name"].casefold() for t in terms):
                        continue
                    if metrics and row["metric_id"] not in metrics:
                        continue
                    if categories and row["category_name"] not in categories:
                        continue
                    month = iso_month(row["date_start"])
                    if args.start and month < args.start:
                        continue
                    if args.end and month > args.end:
                        continue
                    writer.writerow({"source_file": source.name, **row})
                    observed[source.name, row["category_name"], row["metric_id"]] += 1
    print(f"Extracted {sum(observed.values()):,} published rows to {args.out}", file=sys.stderr)
    for (source, category, metric), count in sorted(observed.items()):
        print(f"{source} | {category} | {metric} | {count}", file=sys.stderr)
    if not observed:
        print("No matching rows; inspect source schema and geography/term filters. "
              "Missing data is not zero.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
