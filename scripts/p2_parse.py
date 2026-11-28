#!/usr/bin/env python3
"""Collect per-search stats from the phase 1 runs and the Phase 2 runs.

  python3 scripts/p2_parse.py

Reads (never writes) results/phase1/raw/*/stats.txt (build "old", the gem5 build used in
phase 1) and results/phase2/runs/<set>/*/stats.txt (build "new",
rebuilt gem5). Writes results/phase2/analysis/searches.csv (one row
per measured search) and runs.csv (totals over the 8 searches of each run).

Only finished runs (DONE file present) with 8 stats sections are used. A stat
missing from a section is recorded as 0 only for the stats in ZERO_OK, which gem5
omits when they are zero (e.g. no prefetcher); any other missing stat is an error.
"""

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD = ROOT / "results" / "phase1" / "raw"
NEW = ROOT / "results" / "phase2" / "runs"
OUT = ROOT / "results" / "phase2" / "analysis"
TICKS_PER_CYCLE = 333  # 3 GHz clock: 1 cycle = 333 ticks (1 tick = 1 ps)

CORE = "board.processor.switch.core"
L1D = "board.cache_hierarchy.l1d-cache-0"
L2 = "board.cache_hierarchy.l2-cache-0"
MEM = "board.memory.mem_ctrl"
STATS = {
    "insts": f"{CORE}.commitStats0.numInsts",
    "cycles": f"{CORE}.numCycles",
    "l1d_accesses": f"{L1D}.demandAccesses::total",
    "l1d_misses": f"{L1D}.demandMisses::total",
    "l1d_mshr_misses": f"{L1D}.demandMshrMisses::total",
    "l2_accesses": f"{L2}.demandAccesses::total",
    "l2_misses": f"{L2}.demandMisses::total",
    "l2_miss_latency": f"{L2}.demandMissLatency::total",
    "l2_demand_mshr_hits": f"{L2}.demandMshrHits::total",
    "pf_issued": f"{L2}.prefetcher.pfIssued",
    "pf_useful": f"{L2}.prefetcher.pfUseful",
    "pf_late": f"{L2}.prefetcher.pfLate",
    "pf_unused": f"{L2}.prefetcher.pfUnused",
    "dram_reads": f"{MEM}.readReqs",
    "dram_writes": f"{MEM}.writeReqs",
    "dram_avg_lat_ticks": f"{MEM}.dram.avgMemAccLat",
    "dram_bus_util_pct": f"{MEM}.dram.busUtil",
    "dram_avg_rdq_len": f"{MEM}.avgRdQLen",
    "branches": f"{CORE}.branchPred.committed_0::total",
    "branch_mispred": f"{CORE}.branchPred.mispredicted_0::total",
    "rename_block_cycles": f"{CORE}.rename.blockCycles",
    "dtlb_misses_rd": f"{CORE}.mmu.dtb.rdMisses",
    "dtlb_misses_wr": f"{CORE}.mmu.dtb.wrMisses",
    # Rename-stage state per cycle (run + idle + block + unblock + squash + serialize
    # + core idleCycles == numCycles) and why rename blocked (event counts).
    "rename_run_cycles": f"{CORE}.rename.runCycles",
    "rename_idle_cycles": f"{CORE}.rename.idleCycles",
    "rename_unblock_cycles": f"{CORE}.rename.unblockCycles",
    "rename_squash_cycles": f"{CORE}.rename.squashCycles",
    "rename_serialize_cycles": f"{CORE}.rename.serializeStallCycles",
    "rename_rob_full": f"{CORE}.rename.ROBFullEvents",
    "rename_iq_full": f"{CORE}.rename.IQFullEvents",
    "rename_lq_full": f"{CORE}.rename.LQFullEvents",
    "rename_sq_full": f"{CORE}.rename.SQFullEvents",
    "core_idle_cycles": f"{CORE}.idleCycles",
    # Prefetch candidates dropped because the line was already in the L2 or in an MSHR
    # (pf_late = in cache + in MSHR + in write buffer); sent = pf_issued - pf_late.
    "pf_hit_in_cache": f"{L2}.prefetcher.pfHitInCache",
    "pf_hit_in_mshr": f"{L2}.prefetcher.pfHitInMSHR",
    "pf_demand_mshr_misses": f"{L2}.prefetcher.demandMshrMisses",
    "dram_bytes_read": f"{MEM}.dram.bytesRead::total",
    "dram_bytes_written": f"{MEM}.dram.bytesWritten::total",
    # DRAMPower energy (pJ) of the two ranks: total, and the command part (activate, precharge,
    # read, write) that grows with traffic; the rest (background, refresh) grows with time.
    **{f"dram_e_{k}_r{r}": f"{MEM}.dram.rank{r}.{k}Energy"
       for r in (0, 1) for k in ("total", "act", "pre", "read", "write")},
}
ZERO_OK = {"pf_issued", "pf_useful", "pf_late", "pf_unused", "l2_demand_mshr_hits",
           "l2_misses", "l2_miss_latency", "dram_reads", "dram_writes", "dram_avg_lat_ticks",
           "dram_avg_rdq_len", "dtlb_misses_wr", "dram_bus_util_pct", "pf_hit_in_cache",
           "pf_hit_in_mshr", "pf_demand_mshr_misses", "dram_bytes_read", "dram_bytes_written",
           "core_idle_cycles", "rename_idle_cycles", "rename_unblock_cycles",
           "rename_squash_cycles", "rename_serialize_cycles", "rename_rob_full",
           "rename_iq_full", "rename_lq_full", "rename_sq_full",  # gem5 omits these when 0
           *(f"dram_e_{k}_r{r}" for r in (0, 1) for k in ("act", "pre", "read", "write"))}
AVERAGES = {"dram_avg_lat_ticks": "dram_reads", "dram_bus_util_pct": "cycles",
            "dram_avg_rdq_len": "cycles"}  # weighted by this counter when summing searches

NAME_RE = re.compile(
    r"(?P<graph>kron|urand)-s(?P<scale>\d+)(?:-l1d_(?P<l1d>\w+?))?-l2_(?P<l2>\w+?)"
    r"-pf_(?P<pf>[a-z]+)(?:-lat(?P<lat>\d+))?(?:-deg(?P<deg>\d+))?$")
SECTION = "---------- Begin Simulation Statistics ----------"


def kib(size):
    num, unit = re.match(r"(\d+)(KiB|MiB)", size).groups()
    return int(num) * (1024 if unit == "MiB" else 1)


def sections(path):
    names = {v: k for k, v in STATS.items()}
    out = []
    for chunk in path.read_text().split(SECTION)[1:]:
        vals = {}
        for line in chunk.splitlines():
            p = line.split()
            if len(p) >= 2 and p[0] in names:
                vals[names[p[0]]] = float(p[1])
        out.append(vals)
    return out


def runs():
    for d in sorted(OLD.iterdir()):
        yield "old", "phase1", d
    if NEW.exists():
        for s in sorted(NEW.iterdir()):
            for d in sorted(s.iterdir()):
                yield "new", s.name, d


def main():
    search_rows, run_rows, problems = [], [], []
    for build, rset, d in runs():
        m = NAME_RE.match(d.name)
        if not m or not (d / "DONE").exists():
            continue
        secs = sections(d / "stats.txt")
        if len(secs) != 8:
            problems.append(f"{d}: {len(secs)} sections")
            continue
        meta = {"build": build, "set": rset, "run": d.name, "graph": m["graph"],
                "scale": int(m["scale"]), "l1d": m["l1d"] or "32KiB", "l2": m["l2"],
                "l2_kib": kib(m["l2"]), "l2_latency": int(m["lat"] or 10), "pf": m["pf"],
                "pf_degree": m["deg"] or ""}
        tot = {k: 0.0 for k in STATS}
        for i, s in enumerate(secs, 1):
            # An idealized 16/64 MiB L1D can have no misses at all; gem5 then omits both
            # L1D miss stats. Accept 0 only if demandMisses is absent or 0 as well.
            if "l1d_mshr_misses" not in s and s.get("l1d_misses", 0) == 0:
                s["l1d_mshr_misses"] = s["l1d_misses"] = 0.0
            missing = [k for k in STATS if k not in s and k not in ZERO_OK]
            if missing:
                problems.append(f"{d} section {i}: missing {missing}")
            row = {**meta, "search": i, **{k: s.get(k, 0.0) for k in STATS}}
            search_rows.append(row)
            for k in STATS:
                w = row[AVERAGES[k]] if k in AVERAGES else 1
                tot[k] += row[k] * w
        for k, wk in AVERAGES.items():
            wsum = sum(r[wk] for r in search_rows[-8:])
            tot[k] = tot[k] / wsum if wsum else 0.0
        tot["cpi"] = tot["cycles"] / tot["insts"]
        tot["l2_mpki"] = 1000 * tot["l2_misses"] / tot["insts"]
        tot["l1d_mpki"] = 1000 * tot["l1d_mshr_misses"] / tot["insts"]
        tot["branch_mpki"] = 1000 * tot["branch_mispred"] / tot["insts"]
        tot["dram_lat_cycles"] = tot["dram_avg_lat_ticks"] / TICKS_PER_CYCLE
        # Rename blocked share of cycles; DRAM read+write bandwidth in GB/s.
        tot["rename_block_pct"] = 100 * tot["rename_block_cycles"] / tot["cycles"]
        tot["dram_gbps"] = ((tot["dram_bytes_read"] + tot["dram_bytes_written"])
                            / (tot["cycles"] * TICKS_PER_CYCLE * 1e-12) / 1e9)
        tot["pf_sent"] = tot["pf_issued"] - tot["pf_late"]
        tot["dram_energy_mj"] = (tot["dram_e_total_r0"] + tot["dram_e_total_r1"]) / 1e9
        tot["dram_access_energy_mj"] = sum(tot[f"dram_e_{k}_r{r}"] for r in (0, 1)
                                           for k in ("act", "pre", "read", "write")) / 1e9
        tot["l2_miss_lat_cycles"] = (tot["l2_miss_latency"] / tot["l2_misses"] / TICKS_PER_CYCLE
                                     if tot["l2_misses"] else 0.0)
        run_rows.append({**meta, **tot})
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in [("searches.csv", search_rows), ("runs.csv", run_rows)]:
        with open(OUT / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            w.writeheader()
            w.writerows(rows)
    print(f"{len(run_rows)} runs, {len(search_rows)} searches -> {OUT}")
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
