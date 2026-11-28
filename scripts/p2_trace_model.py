#!/usr/bin/env python3
"""E3 step 2: label every data access with its GAPBS array, replay the access
stream through an L1D + L2 cache model, and check the model against gem5.

  ./py.sh scripts/p2_trace_model.py <graph> <scale> <trace npz> <gem5 run dirs...>

Array labels (per search, from anchor instructions of bin/bfs_gem5; InitParent and
QueueToBitmap are inlined into DOBFS in this binary):
  parent     extent of the inlined InitParent stores parent[u] = ...  (0x4076eb, 0x407af8)
  index      CSR offset loads (InitParent, BUStep, TDStep)  (0x4076d0 0x4076d5 0x407189
             0x40718d 0x40727e 0x407282)
  neighbors  neighbor-list loads in BUStep and TDStep             (0x4071a9, 0x407299)
  queue      SlidingQueue reads in TDStep and QueueToBitmap        (0x407270, 0x4078b8)
  bitmap     lines touched by bitmap accesses        (0x4071b3 0x4071da 0x4078cc 0x407467)
  lqueue     lines touched by QueueBuffer local-queue stores        (0x4072ca, 0x407486)
Every other access: containment in those extents/lines, else static (.tdata..bss of the
ELF, 0x5de700-0x5f4398), stack (>= 0x7fffff000000), mmap (other >= 0x7f0000000000) or
heap-other (malloc metadata, graph/pvector objects).
Each access also gets its BFS phase from the GAPBS timer calls (clock_gettime ticks in the
trace) and the native -l step list (E5): i (InitParent), td, bu, e (queue->bitmap),
c (bitmap->queue) or gap (between timed operations).
Checks (printed, exit 1 on failure): parent extent == 4n bytes, index extent == 8(n+1),
neighbors extent <= 8m (m undirected edges), queue extent <= 4n, heap-other <= 1% of accesses.

Cache model: L1D 32 KiB 8-way, L2 <size> 16-way, 64 B lines, LRU, write-back,
write-allocate; dirty L1 victims are written back into the L2 (allocating). No
prefetcher, no timing, no wrong-path accesses. The trace starts at measured search 1,
so the model is warmed by one pass over searches 1..8; validation uses searches 2..8.

Writes analysis/e3_<graph>-s<scale>_*.csv.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ANCH = {
    "parent": [0x4076EB, 0x407AF8],
    "index": [0x4076D0, 0x4076D5, 0x407189, 0x40718D, 0x40727E, 0x407282],
    "neighbors": [0x4071A9, 0x407299],
    "queue": [0x407270, 0x4078B8],
}
BITMAP_PCS = [0x4071B3, 0x4071DA, 0x4078CC, 0x407467]
LQUEUE_PCS = [0x4072CA, 0x407486]
STATIC = (0x5DE700, 0x5F4398)
ARRAYS = ["parent", "index", "neighbors", "queue", "bitmap", "lqueue", "stack", "static",
          "mmap", "heap-other"]
PHASES = ["i", "td", "bu", "e", "c", "gap"]
L2_SIZES_KIB = [256, 512, 1024, 2048, 4096, 16384]
CTXS = ["BUStep", "TDStep", "QueueToBitmap", "BitmapToQueue", "InitParent", "DOBFS", "other"]
P2 = Path(__file__).resolve().parent.parent / "results" / "phase2"


def graph_info(graph, scale):
    words = open(P2 / "E3_degrees" / f"{graph}-s{scale}.log").read().split()
    i = words.index("has")
    n, m = int(words[i + 1]), int(words[i + 4])
    el = np.loadtxt(P2 / "E3_degrees" / f"{graph}-s{scale}.el", dtype=np.int64)
    deg = np.bincount(el[:, 0], minlength=n)
    return n, m, deg


def label(t, n, m, problems):
    addr, pc, search, ctx = t["addr"], t["pc"], t["search"], t["ctx"]
    lab = np.full(len(addr), -1, np.int8)
    extents = {}
    for s in range(1, 9):
        ins = search == s
        for k, name in enumerate(["parent", "index", "neighbors", "queue"]):
            sel = ins & np.isin(pc, ANCH[name])
            if not sel.any():
                continue
            lo, hi = addr[sel].min(), addr[sel].max() + 4
            if name == "index":
                hi = addr[sel].max() + 8
            extents[(s, name)] = (lo, hi)
            lab[ins & (addr >= lo) & (addr < hi) & (lab < 0)] = ARRAYS.index(name)
        bl = np.unique(addr[ins & np.isin(pc, BITMAP_PCS)] >> 6)
        lab[ins & np.isin(addr >> 6, bl) & (lab < 0)] = ARRAYS.index("bitmap")
        extents[(s, "bitmap_lines")] = (0, len(bl))
        ql = np.unique(addr[ins & np.isin(pc, LQUEUE_PCS)] >> 6)
        lab[ins & np.isin(addr >> 6, ql) & (lab < 0)] = ARRAYS.index("lqueue")
        extents[(s, "lqueue_lines")] = (0, len(ql))
    rest = lab < 0
    lab[rest & (addr >= 0x7FFFFF000000)] = ARRAYS.index("stack")
    lab[rest & (addr >= 0x7F0000000000) & (addr < 0x7FFFFF000000)] = ARRAYS.index("mmap")
    lab[rest & (addr >= STATIC[0]) & (addr < STATIC[1])] = ARRAYS.index("static")
    lab[lab < 0] = ARRAYS.index("heap-other")
    # Checks.
    for s in range(1, 9):
        for name, limit, exact in [("parent", 4 * n, True), ("index", 8 * (n + 1), True),
                                   ("neighbors", 8 * m, False), ("queue", 4 * n, False)]:
            if (s, name) not in extents:
                continue
            lo, hi = extents[(s, name)]
            size = hi - lo
            if (exact and size != limit) or size > limit:
                problems.append(f"search {s} {name}: extent {size} B, expected "
                                f"{'==' if exact else '<='} {limit}")
        if extents.get((s, "bitmap_lines"), (0, 0))[1] > 2 * (-(-n // 512)) + 2:
            problems.append(f"search {s}: {extents[(s, 'bitmap_lines')][1]} bitmap lines")
    other = (lab == ARRAYS.index("heap-other")).mean()
    if extents.get((1, "lqueue_lines"), (0, 0))[1] > 16384 * 4 // 64 + 1:
        problems.append("lqueue lines exceed one 64 KiB QueueBuffer")
    if other > 0.01:
        problems.append(f"heap-other is {100 * other:.2f}% of accesses (> 1%)")
    return lab, extents, other


def phases(t, ops):
    """Phase index per access from the timer-call ticks of each search."""
    ph = np.full(len(t["addr"]), PHASES.index("gap"), np.int8)
    for s in range(1, 9):
        calls = np.sort(t["call_tick"][t["call_search"] == s])
        names = [o for o, _ in ops[s - 1]]
        assert len(calls) == 2 + 2 * len(names), (s, len(calls), len(names))
        ins = np.where(t["search"] == s)[0]
        tk = t["tick"][ins]
        for k, name in enumerate(names):
            lo, hi = calls[1 + 2 * k], calls[2 + 2 * k]
            ph[ins[(tk >= lo) & (tk <= hi)]] = PHASES.index(name)
    return ph


def e5_ops(graph, scale):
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
            cur.append((p[0], int(p[1]) if p[0] in ("td", "bu") else 0))
    return searches[1:]  # drop the warm-up search


def l1_stream(lines, stores, search):
    """L1D 32 KiB 8-way LRU. Returns indices of L1-missing accesses and the L2 request
    stream as (line, is_writeback, access index or -1, search)."""
    sets = [dict() for _ in range(64)]  # line -> dirty; dict order = LRU order
    reqs = []
    for i in range(len(lines)):
        ln = int(lines[i])
        st = bool(stores[i])
        s = sets[ln & 63]
        if ln in s:
            d = s.pop(ln)
            s[ln] = d or st
            continue
        reqs.append((ln, False, i, int(search[i])))
        if len(s) >= 8:
            victim = next(iter(s))
            if s.pop(victim):
                reqs.append((victim, True, -1, int(search[i])))
        s[ln] = st
    return reqs


def l2_run(reqs, size_kib):
    nsets = size_kib * 1024 // 64 // 16
    sets = [dict() for _ in range(nsets)]
    hit = {}
    for ln, wb, i, _ in reqs:
        s = sets[ln % nsets]
        if ln in s:
            d = s.pop(ln)
            s[ln] = d or wb
            if not wb:
                hit[i] = True
            continue
        if not wb:
            hit[i] = False
        if len(s) >= 16:
            s.pop(next(iter(s)))
        s[ln] = wb
    return hit


def gem5_l2(run_dir):
    key = "board.cache_hierarchy.l2-cache-0.demandMisses::processor.switch.core.data "
    key1 = "board.cache_hierarchy.l1d-cache-0.demandMshrMisses::processor.switch.core.data "
    sec, l2, l1 = 0, {}, {}
    for line in open(Path(run_dir) / "stats.txt"):
        if line.startswith("---------- Begin"):
            sec += 1
        elif line.startswith(key):
            l2[sec] = int(line.split()[1])
        elif line.startswith(key1):
            l1[sec] = int(line.split()[1])
    return l1, l2


def main():
    graph, scale, npz = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    gem5_runs = sys.argv[4:]
    tag = f"{graph}-s{scale}"
    n, m, deg = graph_info(graph, scale)
    t = dict(np.load(npz))
    problems = []
    lab, extents, other = label(t, n, m, problems)
    ph = phases(t, e5_ops(graph, scale))
    print(f"{tag}: n={n} m={m}, {len(lab)} accesses, heap-other {100 * other:.3f}%")
    for (s, name), (lo, hi) in sorted(extents.items()):
        if s == 1:
            print(f"  search 1 {name}: {hi - lo}" + (" lines" if "lines" in name else " B"))
    # Warm the model with one pass over searches 1..8 (gem5's caches are warm from the
    # graph build and the warm-up search), then replay 1..8 and count.
    order = np.concatenate([np.arange(len(lab)), np.arange(len(lab))])
    warm = len(lab)
    lines = t["addr"][order] >> 6
    reqs = l1_stream(lines, t["store"][order], t["search"][order])
    reqs = [(ln, wb, (i - warm) if i >= warm else -2, s) for ln, wb, i, s in reqs]
    l1_miss = np.zeros(len(lab), bool)
    for ln, wb, i, s in reqs:
        if not wb and i >= 0:
            l1_miss[i] = True
    l2hit = {}
    for kib in L2_SIZES_KIB:
        h = l2_run(reqs, kib)
        arr = np.ones(len(lab), np.int8)  # 1 = hit or no L2 access
        for i, v in h.items():
            if i >= 0 and not v:
                arr[i] = 0
        l2hit[kib] = arr
    # Validation against gem5 per search.
    out = P2 / "analysis"
    val = []
    for run in gem5_runs:
        name = Path(run).name
        kib = int(name.split("l2_")[1].split("-")[0].replace("KiB", "").replace("MiB", "")) * \
            (1024 if "MiB" in name.split("l2_")[1].split("-")[0] else 1)
        if kib not in l2hit:
            continue
        g1, g2 = gem5_l2(run)
        for s in range(1, 9):
            ins = t["search"] == s
            mod2 = int((l2hit[kib][ins] == 0).sum())
            mod1 = int(l1_miss[ins].sum())
            val.append({"run": f"{Path(run).parent.name}/{name}", "l2_kib": kib, "search": s,
                        "model_l1_misses": mod1, "gem5_l1_mshr_misses": g1.get(s, 0),
                        "model_l2_misses": mod2, "gem5_l2_misses": g2.get(s, 0),
                        "l2_err_pct": round(100 * (mod2 - g2.get(s, 0)) / max(g2.get(s, 1), 1),
                                            2)})
    write(out / f"e3_{tag}_validation.csv", val)
    for kib in sorted({v["l2_kib"] for v in val}):
        rows = [v for v in val if v["l2_kib"] == kib and v["search"] >= 2]
        mm = sum(r["model_l2_misses"] for r in rows)
        gm = sum(r["gem5_l2_misses"] for r in rows)
        m1 = sum(r["model_l1_misses"] for r in rows)
        g1 = sum(r["gem5_l1_mshr_misses"] for r in rows)
        print(f"  validation L2 {kib} KiB, searches 2-8: model L2 misses {mm}, gem5 {gm} "
              f"({100 * (mm - gm) / gm:+.1f}%); model L1 misses {m1}, gem5 {g1} "
              f"({100 * (m1 - g1) / g1:+.1f}%)")
    # Breakdown: accesses, L1 misses, L2 misses per size, by search x phase x array.
    agg = defaultdict(lambda: defaultdict(int))
    for s in range(1, 9):
        ins = t["search"] == s
        for c in range(len(PHASES)):
            ic = ins & (ph == c)
            for a in range(len(ARRAYS)):
                sel = ic & (lab == a)
                k = sel.sum()
                if not k:
                    continue
                row = agg[(s, PHASES[c], ARRAYS[a])]
                row["accesses"] = int(k)
                row["l1_misses"] = int(l1_miss[sel].sum())
                for kib in L2_SIZES_KIB:
                    row[f"l2_miss_{kib}k"] = int((l2hit[kib][sel] == 0).sum())
    write(out / f"e3_{tag}_breakdown.csv",
          [{"search": s, "phase": c, "array": a, **v} for (s, c, a), v in sorted(agg.items())])
    np.savez_compressed(out / f"e3_{tag}_labels.npz", label=lab, phase=ph, l1_miss=l1_miss,
                        **{f"l2hit_{k}": v for k, v in l2hit.items()})
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


def write(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
