#!/usr/bin/env python3
"""Summarize analysis/e3l2_e3_*.csv: L2 data-demand misses by phase x array per run,
and the misses each option removes relative to the baseline (same input, new build).

  python3 scripts/p2_e3_summary.py      -> analysis/e3_summary.csv and printed table
"""
import csv
from collections import defaultdict
from pathlib import Path

A = Path(__file__).resolve().parent.parent / "results" / "phase2" / "analysis"
GROUPS = [("bu", "neighbors"), ("bu", "index"), ("bu", "parent"), ("td", "neighbors"),
          ("td", "index"), ("td", "parent"), ("td", "queue/lqueue"), ("i", "index/parent")]


def group(ph, ar):
    if ar in ("queue", "lqueue"):
        ar = "queue/lqueue"
    if ph == "i" and ar in ("index", "parent"):
        ar = "index/parent"
    return (ph, ar) if (ph, ar) in GROUPS else ("other", "")


data = {}
for f in sorted(A.glob("e3l2_e3_*.csv")):
    run = f.stem.replace("e3l2_e3_", "")
    d = defaultdict(int)
    for r in csv.DictReader(open(f)):
        d[group(r["phase"], r["array"])] += int(r["misses"])
    data[run] = d
rows = []
cols = GROUPS + [("other", "")]
print(f"{'run':34}" + "".join(f"{p + ' ' + a:>16}" for p, a in cols) + f"{'total':>10}")
for run, d in data.items():
    tot = sum(d.values())
    inp = "-".join(run.split("-")[:2])
    base = data.get(f"{inp}-l2_256KiB-pf_none")
    print(f"{run:34}" + "".join(f"{d[c]:>9} {100 * d[c] / tot:4.0f}%" for c in cols) + f"{tot:>10}")
    for c in cols:
        rows.append({"run": run, "phase": c[0], "array": c[1], "misses": d[c],
                     "share": round(d[c] / tot, 4),
                     "removed_vs_base": (base[c] - d[c]) if base else ""})
with open(A / "e3_summary.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
