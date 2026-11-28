#!/usr/bin/env python3
"""Cycles per BFS step from the ROI syscall log (E4).

  python3 scripts/p2_steps.py

GAPBS's Timer brackets every timed operation of a search with clock_gettime:
BenchmarkKernel times the whole search, and DOBFS times InitParent ("i") and
every step ("td", "bu") and frontier conversion ("e" queue->bitmap, "c"
bitmap->queue), whether or not -l is given. Runs with --roi-debug-flags
SyscallBase log each call with its tick from the first measured search on.

The step sequence of each search comes from the native -l logs in E5_steps/
(same binary code, same SourcePicker seed). Check: per search, the number of
clock_gettime calls must equal 2 + 2 x (timed operations in the E5 log) (the
search timer stops before m5_work_end, so every search has all its calls).
Also checks that (ROI_END - ROI_BEGIN) / 333 equals stats.txt numCycles exactly.

Writes analysis/steps.csv (one row per timed operation) and
analysis/step_summary.csv (cycles per operation type per search).
"""

import csv
import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P2 = ROOT / "results" / "phase2"
TPC = 333  # ticks per cycle
CALL = re.compile(r"^(\d+): \S+ T0 : syscall Calling clock_gettime")
NAME = re.compile(r"(?P<graph>kron|urand)-s(?P<scale>\d+)-")
CYC = "board.processor.switch.core.numCycles"


def e5_steps(graph, scale):
    """List of searches (warm-up first), each a list of (op, count)."""
    searches, cur = [], None
    for line in open(P2 / "E5_steps" / f"{graph}-s{scale}.txt"):
        p = line.split()
        if not p:
            continue
        if p[0] == "Source:" and len(p) == 2 and cur is None:
            cur = []
        elif p[0] == "Trial" and cur is not None:
            searches.append(cur)
            cur = None
        elif cur is not None and p[0] in ("i", "td", "bu", "e", "c"):
            cur.append((p[0], int(p[1]) if p[0] in ("td", "bu") else ""))
    return searches


def stats_cycles(path):
    out = []
    for line in open(path):
        if line.startswith(CYC + " "):
            out.append(int(line.split()[1]))
    return out


def roi_ticks(simout):
    begins, ends = {}, {}
    for line in open(simout):
        m = re.match(r"ROI_(BEGIN|END) trial=(\d+) tick=(\d+)", line)
        if m:
            (begins if m[1] == "BEGIN" else ends)[int(m[2])] = int(m[3])
    return begins, ends


def main():
    rows, summary, problems = [], [], []
    for log in sorted(P2.glob("runs/*/*/steps.out.gz")):
        d = log.parent
        if not (d / "DONE").exists():
            continue
        m = NAME.match(d.name)
        ops = e5_steps(m["graph"], m["scale"])[1:]  # drop the warm-up search
        calls = [int(c[1]) for c in (CALL.match(l) for l in gzip.open(log, "rt")) if c]
        begins, ends = roi_ticks(d / "simout.txt")
        cyc = stats_cycles(d / "stats.txt")
        # Split calls by search using the ROI ticks (measured trials are 1..8).
        for s in range(1, 9):
            lo, hi = begins[s], ends.get(s, float("inf"))
            c = [t for t in calls if lo <= t <= hi]
            want = 2 + 2 * len(ops[s - 1])
            if len(c) != want:
                problems.append(f"{d.name} search {s}: {len(c)} calls, expected {want}")
                continue
            search_cycles = (hi - lo) / TPC
            if abs(search_cycles - cyc[s - 1]) > 1:  # exact (reviewer round 2)
                problems.append(f"{d.name} search {s}: ROI {search_cycles:.0f} cycles vs "
                                f"stats {cyc[s - 1]}")
            per = {"i": 0.0, "td": 0.0, "bu": 0.0, "e": 0.0, "c": 0.0}
            for k, (op, count) in enumerate(ops[s - 1]):
                start, stop = c[1 + 2 * k], c[2 + 2 * k]
                cycles = (stop - start) / TPC
                per[op] += cycles
                rows.append({"set": d.parent.name, "run": d.name, "search": s, "step": k,
                             "op": op, "count": count, "start_tick": start,
                             "cycles": round(cycles, 1)})
            total = cyc[s - 1]
            summary.append({"set": d.parent.name, "run": d.name, "search": s,
                            "search_cycles": total, **{f"{k}_cycles": round(v, 1)
                                                        for k, v in per.items()},
                            "untimed_cycles": round(total - sum(per.values()), 1),
                            "n_td": sum(o == "td" for o, _ in ops[s - 1]),
                            "n_bu": sum(o == "bu" for o, _ in ops[s - 1])})
    out = P2 / "analysis"
    out.mkdir(exist_ok=True)
    for name, data in [("steps.csv", rows), ("step_summary.csv", summary)]:
        if data:
            with open(out / name, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(data[0]))
                w.writeheader()
                w.writerows(data)
    print(f"{len(summary)} searches, {len(rows)} timed operations")
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
