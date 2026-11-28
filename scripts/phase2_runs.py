"""Phase 2 gem5 runs (final report). Writes only to results/phase2/runs/.

  python3 scripts/phase2_runs.py SET [SET ...] [-j 32] [--dry-run]

Sets:
  det    rerun of kron-s14 baseline to check the rebuilt gem5 is deterministic
  rebuild  phase 1 configurations the report uses that ran only on the older build:
         512 KiB @ 12 cycles, Stride at 256 KiB, 16 MiB L2 (scales 14 and 16; 12 runs)
         (compare with 0_env_check/kron-s14-l2_256KiB-pf_none)
  e1     larger L2 combined with a prefetcher, scales 14 and 16 (16 runs, step log)
  e4     baseline, 1 MiB@14 and AMPM at scales 14 and 16 on the rebuilt gem5, with the
         syscall log in the ROI (gettimeofday at every BFS step gives step timing)
  e2     L2 capacity relative to data size: 2/4 MiB at scales 14/16 and a scale-18 set
  ideal  idealized runs for the CPI stack (16 MiB L1D + 16 MiB L2 at scales 14/16,
         64 MiB L2 and 64 MiB L1D + 64 MiB L2 at scale 18)
  pilot  E3 pilot: kron-s14 baseline with a committed-instruction trace (micro-ops with
         effective addresses and symbols) plus the syscall log, in the ROI only
  e3map  per input, measured search 1 only: instruction trace + data-TLB translations
  e3exec per input without an Exec trace, search 1 only: instruction trace + timer calls
  e3map8 kron-s14/s16: data-TLB translations over all 8 searches (complete page map)
  e3pilot  kron-s16 baseline, search 1 only: L2 access log (volume check)
  e3     L2 access log (Cache flag on the L2 only, MMU, syscalls) for 8 searches:
         baseline, 1 MiB@14, AMPM x 4 inputs

Run names follow scripts/sweep.py: <graph>-s<scale>-l2_<size>-pf_<pf>[-lat<N>], plus
-l1d_<size> for a non-default L1D. Debug output never changes timing. A run is skipped if
its DONE file exists. Same warm-up/measured trials as phase 1 (1 + 8).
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
OUT = ROOT / "results" / "phase2" / "runs"

GRAPHS = ["kron", "urand"]
BASE_L2_LATENCY = 10
WARMUP_TRIALS = 1
TRIALS = 8
# +2 cycles of L2 hit latency per doubling above 256 KiB (phase 1 convention).
SLOW_LAT = {"512KiB": 12, "1MiB": 14, "2MiB": 16, "4MiB": 18}


class Run(NamedTuple):
    graph: str
    scale: int
    l2: str
    pf: str = "none"
    l2_latency: int = BASE_L2_LATENCY
    l1d: Optional[str] = None
    snoop: Optional[str] = None
    roi_flags: Optional[str] = None  # gem5 debug flags enabled from the first measured trial
    roi_searches: Optional[int] = None  # flags off again after this many measured searches
    ignore: Optional[str] = None  # --debug-ignore list (":"-separated SimObject names)
    dfile: Optional[str] = None  # debug output file name

    @property
    def name(self):
        name = f"{self.graph}-s{self.scale}"
        if self.l1d:
            name += f"-l1d_{self.l1d}"
        name += f"-l2_{self.l2}-pf_{self.pf}"
        if self.l2_latency != BASE_L2_LATENCY:
            name += f"-lat{self.l2_latency}"
        return name


STEPLOG = "SyscallBase"
L1S = "board.cache_hierarchy.l1d-cache-0:board.cache_hierarchy.l1i-cache-0"
ITB = "board.processor.switch.core.mmu.itb"
MAPFLAGS = "SyscallBase,ExecEnable,ExecUser,ExecMicro,ExecEffAddr,ExecSymbol,TLB"
L2FLAGS = "SyscallBase,Cache,MMU"
EXEC = "SyscallBase,ExecEnable,ExecUser,ExecMicro,ExecEffAddr,ExecSymbol"


def slow(g, s, l2, pf="none", roi_flags=None):
    return Run(g, s, l2, pf, SLOW_LAT[l2], roi_flags=roi_flags)


def run_sets():
    e1 = [slow(g, s, l2, pf, STEPLOG) for g, s, l2, pf in
          itertools.product(GRAPHS, [14, 16], ["512KiB", "1MiB"], ["stride", "ampm"])]
    e2 = []
    for g in GRAPHS:
        e2 += [Run(g, 14, "2MiB"), slow(g, 14, "2MiB")]
        e2 += [Run(g, 16, "2MiB"), slow(g, 16, "2MiB"), Run(g, 16, "4MiB"), slow(g, 16, "4MiB")]
        e2 += [Run(g, 18, "256KiB"), slow(g, 18, "512KiB"), slow(g, 18, "1MiB"),
               slow(g, 18, "2MiB"), slow(g, 18, "4MiB"),
               Run(g, 18, "256KiB", "stride"), Run(g, 18, "256KiB", "ampm"),
               slow(g, 18, "1MiB", "ampm")]
    ideal = []
    for g in GRAPHS:
        for s in [14, 16]:
            ideal.append(Run(g, s, "16MiB", l1d="16MiB", snoop="32MiB"))
        ideal.append(Run(g, 18, "64MiB", snoop="256MiB"))  # >8 MiB of lines tracked
        ideal.append(Run(g, 18, "64MiB", l1d="64MiB", snoop="256MiB"))
    return {
        "det": [Run("kron", 14, "256KiB")],
        # phase 1 configurations used in the report that exist only on the older gem5 build
        "rebuild": [r for g, s in itertools.product(GRAPHS, [14, 16]) for r in (
            slow(g, s, "512KiB"), Run(g, s, "256KiB", "stride"), Run(g, s, "16MiB"))],
        "e1": e1,
        "e4": [r for g, s in itertools.product(GRAPHS, [14, 16]) for r in (
            Run(g, s, "256KiB", roi_flags=STEPLOG), slow(g, s, "1MiB", roi_flags=STEPLOG),
            Run(g, s, "256KiB", "ampm", roi_flags=STEPLOG))],
        "e2": e2,
        "ideal": ideal,
        "pilot": [Run("kron", 14, "256KiB", roi_flags=EXEC)],
        # E3 exact (reviewer round 2): per input, one search with the instruction trace and
        # the data-TLB translations (virtual layout + virtual->physical map) ...
        "e3map": [Run(g, s, "256KiB", roi_flags=MAPFLAGS, roi_searches=1, ignore=ITB,
                      dfile="map.out.gz") for g, s in itertools.product(GRAPHS, [14, 16])],
        # e3map's --debug-ignore of the ITB also silenced board.processor.switch.core (gem5
        # ignores every object whose name is a prefix of the expression), so its map.out.gz
        # holds only the data-TLB lines. e3exec adds the instruction trace + timer calls for
        # search 1, without any ignore (kron-s14 already has runs/pilot).
        "e3exec": [Run(g, s, "256KiB", roi_flags=EXEC, roi_searches=1, dfile="exec.out.gz")
                   for g, s in [("urand", 14), ("kron", 16), ("urand", 16)]],
        # Kronecker searches touch pages that search 1 does not, so map pages over all 8
        # searches (data-TLB lines only; with only TLB on, ignoring the ITB is harmless).
        "e3map8": [Run("kron", s, "256KiB", roi_flags="TLB", ignore=ITB, dfile="map.out.gz")
                   for s in [14, 16]],
        # ... a one-search volume pilot of the L2 access log ...
        "e3pilot": [Run("kron", 16, "256KiB", roi_flags=L2FLAGS, roi_searches=1, ignore=L1S,
                        dfile="l2.out.gz")],
        # ... and the L2 access log (L2 only) for 8 searches: baseline, 1 MiB@14, AMPM.
        "e3": [r for g, s in itertools.product(GRAPHS, [14, 16]) for r in (
            Run(g, s, "256KiB", roi_flags=L2FLAGS, ignore=L1S, dfile="l2.out.gz"),
            Run(g, s, "1MiB", l2_latency=14, roi_flags=L2FLAGS, ignore=L1S, dfile="l2.out.gz"),
            Run(g, s, "256KiB", "ampm", roi_flags=L2FLAGS, ignore=L1S, dfile="l2.out.gz"))],
    }


def command(run, outdir):
    cmd = [str(GEM5), "-re", "-d", str(outdir)]
    if run.roi_flags:
        cmd.append("--debug-file=" + (run.dfile or ("trace.out.gz" if "Exec" in run.roi_flags
                                                    else "steps.out.gz")))
    if run.ignore:
        cmd.append("--debug-ignore=" + run.ignore)
    cmd += [str(CONFIG), "--graph", run.graph, "--scale", str(run.scale), "--l2", run.l2,
            "--pf", run.pf, "--l2-latency", str(run.l2_latency),
            "--warmup-trials", str(WARMUP_TRIALS), "--trials", str(TRIALS)]
    if run.l1d:
        cmd += ["--l1d", run.l1d]
    if run.snoop:
        cmd += ["--snoop-filter-capacity", run.snoop]
    if run.roi_flags:
        cmd += ["--roi-debug-flags", run.roi_flags]
    if run.roi_searches:
        cmd += ["--roi-debug-searches", str(run.roi_searches)]
    return cmd


def run_one(run, sub):
    outdir = OUT / sub / run.name
    if (outdir / "DONE").exists():
        return run.name, "skipped"
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = command(run, outdir)
    (outdir / "cmd.txt").write_text(" ".join(cmd) + "\n")
    start = time.time()
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wall = time.time() - start
    if proc.returncode != 0:
        return run.name, f"FAILED rc={proc.returncode} after {wall:.0f}s"
    (outdir / "DONE").write_text(f"{wall:.1f}\n")
    return run.name, f"ok {wall:.0f}s"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sets", nargs="+", help="det rebuild e1 e4 e2 ideal pilot e3map e3exec e3map8 e3pilot e3")
    parser.add_argument("-j", "--jobs", type=int, default=32)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    sets = run_sets()
    jobs = [(r, s) for s in args.sets for r in sets[s]]
    # Longest first: scale 18, then 16, then 14.
    jobs.sort(key=lambda rs: -rs[0].scale)
    print(f"{len(jobs)} runs, {args.jobs} at a time", flush=True)
    if args.dry_run:
        for r, s in jobs:
            print(f"[{s}] " + " ".join(command(r, OUT / s / r.name)))
        return
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for name, status in pool.map(lambda rs: run_one(*rs), jobs):
            print(f"{name}: {status}", flush=True)


if __name__ == "__main__":
    main()
