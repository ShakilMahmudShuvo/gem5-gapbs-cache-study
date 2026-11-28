#!/usr/bin/env python3
"""Collect ROI stats from results/phase1/raw/*/ into results/phase1/results.csv and
results/phase1/trials.csv.

Each perf run has one stats.txt section per measured BFS trial (start node).
results.csv sums the counters over all trials of a run; trials.csv keeps one
row per trial. Verify runs are reported only by their GAPBS verification
result. stream-* runs are the sequential-read prefetcher check, not a study
input.
"""

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "phase1" / "raw"
OUT = ROOT / "results" / "phase1" / "results.csv"
TRIALS_OUT = ROOT / "results" / "phase1" / "trials.csv"

CORE = "board.processor.switch.core"
L1D = "board.cache_hierarchy.l1d-cache-0"
L2 = "board.cache_hierarchy.l2-cache-0"

# Counters summed over trials.
STATS = {
    "sim_seconds": "simSeconds",
    "roi_insts": f"{CORE}.commitStats0.numInsts",
    "cycles": f"{CORE}.numCycles",
    "l1d_accesses": f"{L1D}.demandAccesses::total",
    "l1d_misses": f"{L1D}.demandMisses::total",
    # Misses that allocate an MSHR; excludes repeat misses to a line already
    # being fetched, so this is the L1D miss count we report.
    "l1d_mshr_misses": f"{L1D}.demandMshrMisses::total",
    "l2_accesses": f"{L2}.demandAccesses::total",
    "l2_misses": f"{L2}.demandMisses::total",
    "l2_mshr_misses": f"{L2}.demandMshrMisses::total",
    # Demands that found the line already being fetched. Without a prefetcher
    # this is ~0, so with one it counts demands that waited on an in-flight
    # (late) prefetch.
    "l2_demand_mshr_hits": f"{L2}.demandMshrHits::total",
    "pf_issued": f"{L2}.prefetcher.pfIssued",
    "pf_useful": f"{L2}.prefetcher.pfUseful",
    # gem5's pfLate = pfHitInCache + pfHitInMSHR + pfHitInWB: candidates
    # dropped before being sent because the line was already cached or
    # already being fetched. pfIssued includes them.
    "pf_late": f"{L2}.prefetcher.pfLate",
    "pf_hit_in_mshr": f"{L2}.prefetcher.pfHitInMSHR",
    "pf_hit_in_cache": f"{L2}.prefetcher.pfHitInCache",
    "pf_hit_in_wb": f"{L2}.prefetcher.pfHitInWB",
    "pf_unused": f"{L2}.prefetcher.pfUnused",
    "dram_reads": "board.memory.mem_ctrl.readReqs",
    "rename_block_cycles": f"{CORE}.rename.blockCycles",
    "rob_full_events": f"{CORE}.rename.ROBFullEvents",
    "iq_full_events": f"{CORE}.rename.IQFullEvents",
    "lq_full_events": f"{CORE}.rename.LQFullEvents",
    "sq_full_events": f"{CORE}.rename.SQFullEvents",
}
TRIAL_FIELDS = ["sim_seconds", "roi_insts", "cycles", "l2_misses", "l2_mshr_misses", "dram_reads"]

NAME_RE = re.compile(
    r"(?P<graph>kron|urand|stream)(?:-s(?P<scale>\d+))?-l2_(?P<l2>\w+?)-pf_(?P<pf>[a-z]+)"
    r"(?:-lat(?P<lat>\d+))?(?:-deg(?P<deg>\d+))?(?P<verify>-verify)?$"
)
BASE_L2_LATENCY = 10
SIZE_KIB = {"KiB": 1, "MiB": 1024}
SECTION = "---------- Begin Simulation Statistics ----------"


def l2_kib(size):
    num, unit = re.match(r"(\d+)(KiB|MiB)", size).groups()
    return int(num) * SIZE_KIB[unit]


def read_sections(path):
    """One {stat: float} dict per stats.txt section."""
    names = set(STATS.values())
    sections = []
    for chunk in path.read_text().split(SECTION)[1:]:
        values = {}
        for line in chunk.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in names:
                values[parts[0]] = float(parts[1])
        sections.append(values)
    return sections


def parse_run(run_dir):
    match = NAME_RE.match(run_dir.name)
    if not match or not (run_dir / "DONE").exists():
        return None, []
    row = {
        "run": run_dir.name,
        "graph": match["graph"],
        "scale": int(match["scale"]) if match["scale"] else "",
        "l2": match["l2"],
        "l2_kib": l2_kib(match["l2"]),
        "l2_latency": int(match["lat"] or BASE_L2_LATENCY),
        "pf": match["pf"],
        "pf_degree": int(match["deg"]) if match["deg"] else "",
        "verify": bool(match["verify"]),
        "host_seconds": float((run_dir / "DONE").read_text()),
    }
    simout = (run_dir / "simout.txt").read_text()
    verdict = re.search(r"Verification:\s+(PASS|FAIL)", simout)
    row["verification"] = verdict.group(1) if verdict else ""
    if row["verify"]:
        return row, []

    trials = [
        {key: section.get(name, 0.0) for key, name in STATS.items()}
        for section in read_sections(run_dir / "stats.txt")
    ]
    row["trials"] = len(trials)
    for key in STATS:
        total = sum(t[key] for t in trials)
        row[key] = total if key == "sim_seconds" else int(total)
    insts = row["roi_insts"]
    row["cpi"] = row["cycles"] / insts
    row["l2_miss_rate"] = row["l2_misses"] / row["l2_accesses"] if row["l2_accesses"] else 0
    row["l2_mpki"] = 1000 * row["l2_misses"] / insts
    row["l2_mshr_mpki"] = 1000 * row["l2_mshr_misses"] / insts
    row["l1d_mpki"] = 1000 * row["l1d_mshr_misses"] / insts
    trial_rows = [
        {"run": row["run"], "trial": i + 1, **{k: t[k] for k in TRIAL_FIELDS}}
        for i, t in enumerate(trials)
    ]
    return row, trial_rows


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    rows, trial_rows = [], []
    for run_dir in sorted(RAW.iterdir()):
        row, trials = parse_run(run_dir)
        if row:
            rows.append(row)
            trial_rows += trials
    write_csv(OUT, rows)
    write_csv(TRIALS_OUT, trial_rows)
    print(f"wrote {len(rows)} runs to {OUT} and {len(trial_rows)} trials to {TRIALS_OUT}")


if __name__ == "__main__":
    main()
