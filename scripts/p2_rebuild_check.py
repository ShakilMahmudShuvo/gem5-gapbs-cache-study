#!/usr/bin/env python3
"""Check the 'rebuild' reruns against their phase 1 twins.

  python3 scripts/p2_rebuild_check.py

For every run in results/phase2/runs/rebuild/: config.ini must equal
results/phase1/raw/<run>/config.ini line for line; committed instructions
(commitStats0.numInsts) must be equal in each of the 8 measured searches. Prints the largest
per-search cycle difference. Exit 1 on any failure.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEW = ROOT / "results" / "phase2" / "runs" / "rebuild"
OLD = ROOT / "results" / "phase1" / "raw"
CORE = "board.processor.switch.core."


def per_search(path, key):
    return [float(l.split()[1]) for l in open(path) if l.startswith(CORE + key + " ")]


def cfg(path):
    return open(path).read().splitlines()


problems, worst = [], (0.0, "")
for d in sorted(NEW.iterdir()):
    o = OLD / d.name
    if not (d / "DONE").exists() or not (o / "stats.txt").exists():
        problems.append(f"{d.name}: missing run or twin")
        continue
    a, b = cfg(o / "config.ini"), cfg(d / "config.ini")
    if a != b:
        diff = [l.strip() for l in set(a) ^ set(b)][:6]
        problems.append(f"{d.name}: config.ini differs: {diff}")
    io, inew = per_search(o / "stats.txt", "commitStats0.numInsts"), per_search(
        d / "stats.txt", "commitStats0.numInsts")
    co, cn = per_search(o / "stats.txt", "numCycles"), per_search(d / "stats.txt", "numCycles")
    if len(io) != 8 or io != inew:
        problems.append(f"{d.name}: instruction counts differ")
    dmax = max(abs(n / x - 1) for n, x in zip(cn, co))
    worst = max(worst, (dmax, d.name))
    print(f"{d.name:36} insts equal: {io == inew}  max cycle diff {100 * dmax:.3f}%")
print(f"largest per-search cycle difference: {100 * worst[0]:.3f}% ({worst[1]})")
for p in problems:
    print("PROBLEM:", p)
sys.exit(1 if problems else 0)
