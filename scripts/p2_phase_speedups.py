#!/usr/bin/env python3
"""E4: cycles per BFS phase and per-phase speedup over the baseline (new build only).

  python3 scripts/p2_phase_speedups.py   (after p2_steps.py)

Phases: i (InitParent), td, bu, conv (e + c frontier conversions), untimed (rest of the
search: loop control between timed operations). Totals over the 8 searches.
Writes analysis/phase_cycles.csv.
"""
import csv
from collections import defaultdict
from pathlib import Path

A = Path(__file__).resolve().parent.parent / "results" / "phase2" / "analysis"
tot = defaultdict(lambda: defaultdict(float))
for r in csv.DictReader(open(A / "step_summary.csv")):
    g, s, cfg = r["run"].split("-", 2)
    k = (f"{g}-{s}", cfg)
    tot[k]["i"] += float(r["i_cycles"])
    tot[k]["td"] += float(r["td_cycles"])
    tot[k]["bu"] += float(r["bu_cycles"])
    tot[k]["conv"] += float(r["e_cycles"]) + float(r["c_cycles"])
    tot[k]["untimed"] += float(r["untimed_cycles"])
    tot[k]["total"] += float(r["search_cycles"])
rows = []
PH = ["i", "td", "bu", "conv", "untimed", "total"]
for (inp, cfg), v in sorted(tot.items()):
    base = tot.get((inp, "l2_256KiB-pf_none"))
    row = {"input": inp, "config": cfg, **{f"{p}_cycles": round(v[p]) for p in PH}}
    if base:
        for p in PH:
            row[f"{p}_speedup"] = round(base[p] / v[p], 3) if v[p] else ""
            row[f"{p}_share"] = round(v[p] / v["total"], 3)
    rows.append(row)
with open(A / "phase_cycles.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    w.writerows(rows)
print(f"{'input':10} {'config':28} " + " ".join(f"{p:>16}" for p in PH))
for r in rows:
    print(f"{r['input']:10} {r['config']:28} " + " ".join(
        f"{r[p + '_share']:6.0%} x{r[p + '_speedup']:<5} " if r.get(p + "_speedup") != "" and
        p + "_speedup" in r else f"{'':16}" for p in PH))
