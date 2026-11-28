#!/usr/bin/env python3
"""E3 exact, step 2: gem5's own L2 data-demand accesses, labelled by array and BFS phase.

  ./py.sh scripts/p2_e3_l2.py <run_dir> [<run_dir> ...]     (runs in runs/e3/)

For every "access for ReadSharedReq|ReadExReq [p:p+63] ... hit|miss" line of the L2 log
(l2.out.gz) inside a measured search's ROI window, excluding instruction fetches (" IF "):
physical line -> virtual line through the input's page map (analysis/e3map_<input>.npz),
-> array through the search-1 extents (parent, index, neighbors; queue = [base, base+4n);
lqueue = [base, base + 64 KiB) (QueueBuffer); bitmap line set; static .tdata..bss; stack; mmap; heap-other; unmapped), and
-> phase (i, td, bu, e, c, gap) through the clock_gettime timer calls in the same log and
the native step list (E5). Wrong-path accesses are included: they are real L2 traffic.

Checks per search (exit 1 on failure): misses == demandMisses::processor.switch.core.data,
hits == demandHits::...data (exact), and >= 99% of misses labelled with a named array
(not heap-other/unmapped). Writes analysis/e3l2_<run>.csv (search x phase x array).
"""

import csv
import gzip
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p2_trace_model import STATIC, e5_ops, graph_info  # noqa: E402

P2 = Path(__file__).resolve().parent.parent / "results" / "phase2"
ACC = re.compile(r"^(\d+): \S+ access for (ReadSharedReq|ReadExReq) \[([0-9a-f]+):[0-9a-f]+\]"
                 r"( IF)?.*? (hit|miss)")
CALL = re.compile(r"^(\d+): \S+ T0 : syscall Calling clock_gettime")
PHASES = ["i", "td", "bu", "e", "c", "gap"]
NAMED = {"parent", "index", "neighbors", "queue", "bitmap", "lqueue", "stack", "static"}


def stat_per_section(path, key):
    sec, out = 0, {}
    for line in open(path):
        if line.startswith("---------- Begin"):
            sec += 1
        elif line.startswith(key + " "):
            out[sec] = int(line.split()[1])
    return out


def main():
    problems = []
    for run in map(Path, sys.argv[1:]):
        m = re.match(r"(kron|urand)-s(\d+)-", run.name)
        graph, scale = m[1], int(m[2])
        n, _, _ = graph_info(graph, scale)
        mp = np.load(P2 / "analysis" / f"e3map_{graph}-s{scale}.npz")
        p2v = dict(zip(mp["ppage"].tolist(), mp["vpage"].tolist()))
        ext = {k: tuple(mp[f"ext_{k}"]) for k in ["parent", "index", "neighbors", "queue",
                                                    "lqueue"]}
        ext["queue"] = (ext["queue"][0], ext["queue"][0] + 4 * n)
        bitmap, lqueue = set(mp["bitmap_lines"].tolist()), set(mp["lqueue_lines"].tolist())
        ops = e5_ops(graph, scale)
        bounds = {}
        for line in open(run / "simout.txt"):
            r = re.match(r"ROI_(BEGIN|END) trial=(\d+) tick=(\d+)", line)
            if r and 1 <= int(r[2]) <= 8:
                bounds.setdefault(int(r[2]), [0, 0])[r[1] == "END"] = int(r[3])

        def label(paddr):
            vp = p2v.get(paddr >> 12)
            if vp is None:
                return "unmapped"
            v = (vp << 12) | (paddr & 0xFFF)
            for k, (lo, hi) in ext.items():
                if lo <= v < hi:
                    return k
            if (v >> 6) in bitmap:
                return "bitmap"
            if (v >> 6) in lqueue:
                return "lqueue"
            if v >= 0x7FFFFF000000:
                return "stack"
            if v >= 0x7F0000000000:
                return "mmap"
            if STATIC[0] <= v < STATIC[1]:
                return "static"
            return "heap-other"

        recs, calls = [], defaultdict(list)
        for line in gzip.open(run / "l2.out.gz", "rt"):
            c = CALL.match(line)
            if c:
                tk = int(c[1])
                for s, (b, e) in bounds.items():
                    if b <= tk <= e:
                        calls[s].append(tk)
                continue
            a = ACC.match(line)
            if not a or a[4]:
                continue
            tk = int(a[1])
            for s, (b, e) in bounds.items():
                if b <= tk <= e:
                    recs.append((s, tk, int(a[3], 16), a[5] == "miss"))
                    break
        agg = defaultdict(lambda: [0, 0])  # (search, phase, array) -> [accesses, misses]
        for s in range(1, 9):
            cs = sorted(calls[s])
            names = [o for o, _ in ops[s - 1]]
            if len(cs) != 2 + 2 * len(names):
                problems.append(f"{run.name} search {s}: {len(cs)} timer calls")
                continue
            edges = [(cs[1 + 2 * k], cs[2 + 2 * k], names[k]) for k in range(len(names))]
            for (ss, tk, pa, miss) in (r for r in recs if r[0] == s):
                ph = next((nm for lo, hi, nm in edges if lo <= tk <= hi), "gap")
                row = agg[(s, ph, label(pa))]
                row[0] += 1
                row[1] += miss
        dm = stat_per_section(run / "stats.txt",
                              "board.cache_hierarchy.l2-cache-0.demandMisses::processor.switch.core.data")
        dh = stat_per_section(run / "stats.txt",
                              "board.cache_hierarchy.l2-cache-0.demandHits::processor.switch.core.data")
        tot_m = unl_m = 0
        for s in range(1, 9):
            mis = sum(v[1] for k, v in agg.items() if k[0] == s)
            hit = sum(v[0] - v[1] for k, v in agg.items() if k[0] == s)
            if mis != dm.get(s, 0) or hit != dh.get(s, 0):
                problems.append(f"{run.name} search {s}: log misses/hits {mis}/{hit} vs stats "
                                f"{dm.get(s, 0)}/{dh.get(s, 0)}")
            tot_m += mis
            unl_m += sum(v[1] for k, v in agg.items() if k[0] == s and k[2] not in NAMED)
        share = unl_m / tot_m if tot_m else 0
        print(f"{run.name}: {tot_m} misses, unlabelled {100 * share:.2f}%")
        if share > 0.01:
            problems.append(f"{run.name}: {100 * share:.2f}% of misses unlabelled (> 1%)")
        with open(P2 / "analysis" / f"e3l2_{run.parent.name}_{run.name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["search", "phase", "array", "accesses", "misses"])
            for (s, ph, ar), (acc, mis) in sorted(agg.items()):
                w.writerow([s, ph, ar, acc, mis])
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
