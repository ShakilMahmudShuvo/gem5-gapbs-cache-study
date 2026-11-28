#!/usr/bin/env python3
"""How much of each neighbor list a bottom-up step reads, and how many array lines it touches.

  ./py.sh scripts/p2_bu_scan.py <graph> <scale>

Input: the committed-instruction trace of measured search 1 (runs/e3exec/<input>-l2_256KiB-
pf_none/exec.out.gz, or runs/pilot/kron-s14-.../trace.out.gz), the array extents in
analysis/e3map_<input>.npz and the degree list in E3_degrees/. No new simulation.

In BUStep, every unvisited vertex u loads index[u+1] (PC 0x407189) and index[u] (PC 0x40718D) and
then reads neighbors (PC 0x4071A9) until one is in the frontier. Per search 1 this prints:
vertex examinations (and distinct vertices), neighbor entries read, the share of the examined vertices' neighbor entries
that were read (read / sum of their degrees), and the distinct 64 B lines of the neighbor array
read in bottom-up steps (as MiB and as share of the array).
Checks: the degree list sums to 2m; every BU index and neighbor address lies in its array
extent. Writes (or replaces) the input's row of analysis/bu_scan.csv.
"""

import csv
import gzip
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p2_trace_model import graph_info  # noqa: E402

P2 = Path(__file__).resolve().parent.parent / "results" / "phase2"
LINE = re.compile(r"^(\d+): \S+ (0x[0-9a-f]+) @\S*?(?:\+\d+)?\.\s*\d+ : +\S+ : (\S+)")
ADDR = re.compile(r" A=0x([0-9a-f]+)")
BU_INDEX_LO, BU_NEIGH = 0x40718D, 0x4071A9  # index[u] (mov rax,[rax+rsi*8]), neighbor load


def main():
    graph, scale = sys.argv[1], int(sys.argv[2])
    tag = f"{graph}-s{scale}"
    if tag == "kron-s14":
        exe = P2 / "runs" / "pilot" / f"{tag}-l2_256KiB-pf_none" / "trace.out.gz"
    else:
        exe = P2 / "runs" / "e3exec" / f"{tag}-l2_256KiB-pf_none" / "exec.out.gz"
    n, m, deg = graph_info(graph, scale)
    mp = np.load(P2 / "analysis" / f"e3map_{tag}.npz")
    ilo, ihi = (int(x) for x in mp["ext_index"])
    nlo, nhi = (int(x) for x in mp["ext_neighbors"])
    begin = end = None
    for line in open(exe.parent / "simout.txt"):
        if line.startswith("ROI_BEGIN trial=1 "):
            begin = int(line.split("tick=")[1])
        elif line.startswith("ROI_END trial=1 "):
            end = int(line.split("tick=")[1])
    idx_addrs, nb_addrs = [], []
    for line in gzip.open(exe, "rt"):
        mm = LINE.match(line)
        if not mm:
            continue
        tk = int(mm[1])
        if tk < begin:
            continue
        if tk > end:
            break
        pc = int(mm[2], 16)
        if pc not in (BU_INDEX_LO, BU_NEIGH):
            continue
        a = ADDR.search(line)
        if a:
            (idx_addrs if pc == BU_INDEX_LO else nb_addrs).append(int(a[1], 16))
    ia, na = np.array(idx_addrs), np.array(nb_addrs)
    problems = []
    if deg.sum() != 2 * m:
        problems.append(f"degree sum {deg.sum()} != 2m {2 * m}")
    if ((ia < ilo) | (ia >= ihi)).any() or ((na < nlo) | (na >= nhi)).any():
        problems.append("access outside the array extent")
    u = (ia - ilo) // 8
    read_share = len(na) / deg[u].sum()
    ud = np.unique(u)  # a vertex unvisited in several bottom-up steps is examined in each
    nb_lines = len(np.unique(na >> 6))
    nb_total = (nhi - nlo + 63) // 64
    row = {"input": tag, "search": 1, "vertices_examined": len(u), "n": n,
           "neighbors_read": len(na), "deg_sum_examined": int(deg[u].sum()),
           "read_share": round(read_share, 4),
           "avg_read_per_vertex": round(len(na) / len(u), 2),
           "avg_degree_examined": round(deg[u].mean(), 2),
           "distinct_examined": len(ud), "mean_degree_distinct": round(deg[ud].mean(), 2),
           "zero_degree_share_distinct": round(float((deg[ud] == 0).mean()), 4),
           "lines_per_distinct": round(nb_lines / len(ud), 3),
           "nb_lines_touched": nb_lines, "nb_lines_total": nb_total,
           "nb_touched_mib": round(nb_lines * 64 / 2**20, 3),
           "nb_touched_share": round(nb_lines / nb_total, 4)}
    print(row)
    out = P2 / "analysis" / "bu_scan.csv"  # one row per input; a rerun replaces its row
    rows = [r for r in csv.DictReader(open(out)) if r["input"] != tag] if out.exists() else []
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        w.writeheader()
        w.writerows(rows + [row])
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
