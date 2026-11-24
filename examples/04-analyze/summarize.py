"""Summarize one CryoXplorer formula_summary.csv by stage."""
import csv
import sys
from collections import Counter, defaultdict

totals = defaultdict(Counter)
with open(sys.argv[1], newline="", encoding="utf-8") as source:
    for row in csv.DictReader(source):
        counts = totals[row["stage"]]
        counts[row["status"]] += 1
        counts["matched"] += int(row["match_count"])
        counts["evaluated"] += int(row["evaluated_count"])

print("stage,matched_comparisons,evaluated_comparisons,successful_groups,failed_groups,unknown_groups")
for stage, counts in totals.items():
    print(stage, *(counts[key] for key in ("matched", "evaluated", "success", "fail", "unknown")), sep=",")
