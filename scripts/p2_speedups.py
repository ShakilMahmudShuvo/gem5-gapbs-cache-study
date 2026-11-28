#!/usr/bin/env python3
"""Speedups over the 256 KiB baseline from analysis/searches.csv (run p2_parse.py first).

  python3 scripts/p2_speedups.py

Rules: a ratio uses a baseline from the SAME gem5 build as the option (new-build options
use the e4 baseline rerun; phase 1 options use the phase 1 baseline). Aggregate speedup =
sum of baseline cycles / sum of option cycles over the 8 searches; geomean of per-search
ratios; min-max of per-search ratios. Interaction for a combination C = L2 option + PF
(written to analysis/interaction.csv): per search S(C) / (S(L2) * S(PF)), all new build.
Writes analysis/speedups.csv.
"""
import csv
import math
from collections import defaultdict
from pathlib import Path

A = Path(__file__).resolve().parent.parent / "results" / "phase2" / "analysis"
cyc = defaultdict(dict)
for r in csv.DictReader(open(A / "searches.csv")):
    cfg = r["run"].split("-", 2)[2]
    cyc[(r["build"], r["graph"], int(r["scale"]), cfg)][int(r["search"])] = float(r["cycles"])

BASE = "l2_256KiB-pf_none"
rows = []
for (build, g, s, cfg), c in sorted(cyc.items()):
    if cfg == BASE or len(c) != 8:
        continue
    b = cyc.get((build, g, s, BASE))
    if not b or len(b) != 8:
        continue
    per = [b[k] / c[k] for k in range(1, 9)]
    rows.append({"build": build, "input": f"{g}-s{s}", "config": cfg,
                 "agg": round(sum(b.values()) / sum(c.values()), 6),
                 "geo": round(math.exp(sum(map(math.log, per)) / 8), 6),
                 "min": round(min(per), 6), "max": round(max(per), 6)})
# Interaction ratios (new build only).
inter = []
for (build, g, s, cfg), c in cyc.items():
    if build != "new" or "-pf_" not in cfg or cfg.split("-pf_")[1].split("-")[0] == "none":
        continue
    l2 = cfg.split("-pf_")[0]
    pf = cfg.split("-pf_")[1].split("-")[0]
    lat = "-" + cfg.split("-")[-1] if cfg.split("-")[-1].startswith("lat") else ""
    k_l2 = (build, g, s, f"{l2}-pf_none{lat}")
    k_pf = (build, g, s, f"l2_256KiB-pf_{pf}")
    k_b = (build, g, s, BASE)
    if l2 == "l2_256KiB" or not all(k in cyc for k in (k_l2, k_pf, k_b)):
        continue
    b, cl, cp = cyc[k_b], cyc[k_l2], cyc[k_pf]
    ratios = [(b[k] / c[k]) / ((b[k] / cl[k]) * (b[k] / cp[k])) for k in range(1, 9)]
    inter.append((f"{g}-s{s}", cfg, min(ratios), math.exp(sum(map(math.log, ratios)) / 8),
                  max(ratios)))
with open(A / "speedups.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
for r in rows:
    if r["build"] == "new":
        print(f"{r['input']:10} {r['config']:32} agg {r['agg']:.2f} geo {r['geo']:.2f} "
              f"({r['min']:.2f}-{r['max']:.2f})")
print("interaction S(both)/(S(L2)*S(PF)) per search: min / geomean / max")
for i in sorted(inter):
    print(f"{i[0]:10} {i[1]:32} {i[2]:.2f} / {i[3]:.2f} / {i[4]:.2f}")
with open(A / "interaction.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["input", "config", "min", "geo", "max"])
    for i in sorted(inter):
        w.writerow([i[0], i[1], round(i[2], 6), round(i[3], 6), round(i[4], 6)])
