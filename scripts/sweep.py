#!/usr/bin/env python3
"""Run sets of gem5 BFS simulations in parallel, skipping ones already done.

Each run writes to results/phase1/raw/<name>/ and is marked done by a DONE file
holding the host wall time in seconds. Perf runs build the graph on the ATOMIC
core, run one unmeasured warm-up BFS trial on O3, then measure TRIALS trials
(start nodes) on O3 with one stats section each. Verify runs do a single
verified trial on the ATOMIC core.
"""

import argparse
import itertools
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple, Optional

ROOT = Path(__file__).resolve().parent.parent
GEM5 = ROOT / "gem5" / "build" / "X86" / "gem5.opt"
CONFIG = ROOT / "configs" / "bfs_se.py"
RAW = ROOT / "results" / "phase1" / "raw"

GRAPHS = ["kron", "urand"]
L2_SIZES = ["128KiB", "256KiB", "512KiB", "1MiB"]
BASELINE_L2 = "256KiB"
BASE_L2_LATENCY = 10
WARMUP_TRIALS = 1
TRIALS = 8


class Run(NamedTuple):
    graph: str
    scale: int
    l2: str
    pf: str
    verify: bool = False
    l2_latency: int = BASE_L2_LATENCY
    pf_degree: Optional[int] = None

    @property
    def name(self):
        name = f"{self.graph}-s{self.scale}-l2_{self.l2}-pf_{self.pf}"
        if self.l2_latency != BASE_L2_LATENCY:
            name += f"-lat{self.l2_latency}"
        if self.pf_degree is not None:
            name += f"-deg{self.pf_degree}"
        return name + ("-verify" if self.verify else "")


def run_sets(scales):
    inputs = list(itertools.product(GRAPHS, scales))
    return {
        "verify": [Run(g, s, BASELINE_L2, "none", verify=True) for g, s in inputs],
        "baseline": [Run(g, s, BASELINE_L2, "none") for g, s in inputs],
        "l2": [Run(g, s, l2, "none") for (g, s), l2 in itertools.product(inputs, L2_SIZES)],
        "pf": [Run(g, s, BASELINE_L2, pf) for (g, s), pf in itertools.product(inputs, ["stride", "bop"])],
        "ampm": [Run(g, s, BASELINE_L2, "ampm") for g, s in inputs],
        "ideal": [Run(g, s, "16MiB", "none") for g, s in inputs],
        # Larger L2s with +2 and +4 cycles of hit latency.
        "lat": [
            Run(g, s, l2, "none", l2_latency=lat)
            for (g, s), l2, lat in itertools.product(inputs, ["512KiB", "1MiB"], [12, 14])
        ],
        # Stride prefetcher fetching further ahead (default degree is 4).
        "pfdeg": [
            Run(g, s, BASELINE_L2, "stride", pf_degree=deg)
            for (g, s), deg in itertools.product(inputs, [8, 16])
        ],
    }


def run_one(run):
    outdir = RAW / run.name
    if (outdir / "DONE").exists():
        return run.name, "skipped"
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(GEM5), "-re", "-d", str(outdir), str(CONFIG),
        "--graph", run.graph, "--scale", str(run.scale), "--l2", run.l2, "--pf", run.pf,
        "--l2-latency", str(run.l2_latency),
    ]
    if run.pf_degree is not None:
        cmd += ["--pf-degree", str(run.pf_degree)]
    if run.verify:
        cmd.append("--verify")
    else:
        cmd += ["--warmup-trials", str(WARMUP_TRIALS), "--trials", str(TRIALS)]
    start = time.time()
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wall = time.time() - start
    if proc.returncode != 0:
        return run.name, f"FAILED rc={proc.returncode} after {wall:.0f}s"
    (outdir / "DONE").write_text(f"{wall:.1f}\n")
    return run.name, f"ok {wall:.0f}s"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sets", nargs="+", help="verify baseline l2 pf ampm ideal lat pfdeg")
    parser.add_argument("--scales", type=int, nargs="+", default=[14, 16])
    parser.add_argument("-j", "--jobs", type=int, default=24)
    args = parser.parse_args()

    sets = run_sets(args.scales)
    runs = list(dict.fromkeys(r for s in args.sets for r in sets[s]))
    print(f"{len(runs)} runs, {args.jobs} at a time", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for name, status in pool.map(run_one, runs):
            print(f"{name}: {status}", flush=True)


if __name__ == "__main__":
    main()
