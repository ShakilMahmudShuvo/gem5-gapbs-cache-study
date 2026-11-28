#!/usr/bin/env python3
"""E3 exact, step 1: per input, the virtual array layout and the virtual->physical page map.

  ./py.sh scripts/p2_e3_map.py <graph> <scale>

Inputs (measured search 1 of the baseline config, deterministic across runs):
  page map:  runs/e3map8/<input>-l2_256KiB-pf_none/map.out.gz if present (all 8 searches),
             else runs/e3map/... (search 1)  (data-TLB "Translated V -> P")
  layout:    runs/e3exec/<input>-l2_256KiB-pf_none/exec.out.gz, or for kron-s14
             runs/pilot/kron-s14-l2_256KiB-pf_none/trace.out.gz (committed micro-ops with
             virtual addresses, and clock_gettime timer calls)
The array extents come from the same anchor instructions as p2_trace_model.py; parent,
index and bitmaps keep their addresses in all 8 searches and queue/QueueBuffer keep their
base (reviewer round 2), so search-1 extents label all searches.

Checks (exit 1 on failure):
  - parent extent == 4n bytes, index extent == 8(n+1), neighbors <= 8m, queue <= 4n
  - parent stores per step (TD 0x4072ad, BU 0x4071c0) == E5 td/bu counts for search 1
  - every virtual page maps to exactly one physical page and vice versa
Writes analysis/e3map_<graph>-s<scale>.npz (array extents, line sets, page map).
"""

import gzip
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p2_trace_model import ANCH, BITMAP_PCS, LQUEUE_PCS, e5_ops, graph_info  # noqa: E402

P2 = Path(__file__).resolve().parent.parent / "results" / "phase2"
LINE = re.compile(r"^(\d+): \S+ (0x[0-9a-f]+) @\S*?(?:\+\d+)?\.\s*\d+ : +\S+ : (\S+)")
ADDR = re.compile(r" A=0x([0-9a-f]+)")
TRANS = re.compile(r"^\d+: \S+ Translated (0x[0-9a-f]+) -> (0x[0-9a-f]+)\.")
CALL = re.compile(r"^(\d+): \S+ T0 : syscall Calling clock_gettime")
TD_PARENT_ST, BU_PARENT_ST = 0x4072AD, 0x4071C0


def main():
    graph, scale = sys.argv[1], int(sys.argv[2])
    tag = f"{graph}-s{scale}"
    run = P2 / "runs" / "e3map" / f"{tag}-l2_256KiB-pf_none"
    if (P2 / "runs" / "e3map8" / run.name / "DONE").exists():
        run = P2 / "runs" / "e3map8" / run.name  # page map over all 8 searches
    print(f"{tag}: page map from {run.parent.name}/{run.name}")
    exe = P2 / "runs" / "e3exec" / f"{tag}-l2_256KiB-pf_none" / "exec.out.gz"
    if tag == "kron-s14":
        exe = P2 / "runs" / "pilot" / "kron-s14-l2_256KiB-pf_none" / "trace.out.gz"
    n, m, _ = graph_info(graph, scale)
    begin = end = None
    for line in open(exe.parent / "simout.txt"):
        if line.startswith("ROI_BEGIN trial=1 "):
            begin = int(line.split("tick=")[1])
        elif line.startswith("ROI_END trial=1 "):
            end = int(line.split("tick=")[1])
    pcs, addrs, ticks, calls = [], [], [], []
    v2p = {}
    p2v = {}
    problems = []
    for line in gzip.open(run / "map.out.gz", "rt"):
        t = TRANS.match(line)
        if t:
            vp, pp = int(t[1], 16) >> 12, int(t[2], 16) >> 12
            if v2p.setdefault(vp, pp) != pp or p2v.setdefault(pp, vp) != vp:
                problems.append(f"page map not one-to-one at vpage {vp:#x}")
    for line in gzip.open(exe, "rt"):
        c = CALL.match(line)
        if c:
            tk = int(c[1])
            if begin <= tk <= end:
                calls.append(tk)
            continue
        mm = LINE.match(line)
        if not mm:
            continue
        a = ADDR.search(line)
        if a and begin <= int(mm[1]) <= end:
            pcs.append(int(mm[2], 16))
            addrs.append(int(a[1], 16))
            ticks.append(int(mm[1]))
    pc, addr, tick = np.array(pcs), np.array(addrs), np.array(ticks)
    ext = {}
    for name in ["parent", "index", "neighbors", "queue"]:
        sel = np.isin(pc, ANCH[name])
        lo, hi = int(addr[sel].min()), int(addr[sel].max()) + (8 if name == "index" else 4)
        ext[name] = (lo, hi)
    for name, limit, exact in [("parent", 4 * n, True), ("index", 8 * (n + 1), True),
                               ("neighbors", 8 * m, False), ("queue", 4 * n, False)]:
        size = ext[name][1] - ext[name][0]
        print(f"{tag} {name}: {size} B (expected {'==' if exact else '<='} {limit})")
        if (exact and size != limit) or size > limit:
            problems.append(f"{name} extent {size} vs {limit}")
    bitmap_lines = np.unique(addr[np.isin(pc, BITMAP_PCS)] >> 6)
    lqueue_lines = np.unique(addr[np.isin(pc, LQUEUE_PCS)] >> 6)
    # QueueBuffer local queue: new T[16384] (sliding_queue.h), pushes start at element 0,
    # so its allocation is [lowest store address, + 64 KiB); same base in every search.
    lq = addr[np.isin(pc, LQUEUE_PCS)]
    ext["lqueue"] = (int(lq.min()), int(lq.min()) + 16384 * 4)
    if lq.max() + 4 > ext["lqueue"][1]:
        problems.append("lqueue stores beyond one 64 KiB QueueBuffer")
    # Parent stores per step vs the native step list (search 1).
    ops = e5_ops(graph, scale)[0]
    calls = sorted(calls)
    if len(calls) != 2 + 2 * len(ops):
        problems.append(f"{len(calls)} timer calls for {len(ops)} timed operations")
    else:
        for k, (op, count) in enumerate(ops):
            if op not in ("td", "bu"):
                continue
            lo, hi = calls[1 + 2 * k], calls[2 + 2 * k]
            pcst = TD_PARENT_ST if op == "td" else BU_PARENT_ST
            got = int(((pc == pcst) & (tick >= lo) & (tick <= hi)).sum())
            if got != count:
                problems.append(f"step {k} {op}: {got} parent stores vs E5 {count}")
    print(f"{tag}: {len(addr)} accesses, {len(v2p)} pages mapped, {len(bitmap_lines)} bitmap "
          f"lines, {len(lqueue_lines)} lqueue lines, {len(ops)} timed operations")
    np.savez(P2 / "analysis" / f"e3map_{tag}.npz",
             **{f"ext_{k}": np.array(v) for k, v in ext.items()},
             bitmap_lines=bitmap_lines, lqueue_lines=lqueue_lines,
             vpage=np.array(list(v2p.keys())), ppage=np.array(list(v2p.values())))
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
