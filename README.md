# gem5-gapbs-cache-study

Does the best cache upgrade depend on the input data?

We simulate breadth-first search (BFS) from [GAPBS](https://github.com/sbeamer/gapbs)
in [gem5](https://github.com/gem5/gem5) on two of GAPBS's standard graph inputs of
the same size: a Kronecker (power-law) graph and a uniform random graph. Starting
from a 256 KiB L2, we compare two upgrades on each input: a larger (and slower) L2,
or an L2 hardware prefetcher (Stride or AMPM).

## Status

Done:
- Setup and verification: GAPBS BFS in gem5, measuring 8 searches per run after a warm-up.
- L2 size sweep (128 KiB-1 MiB), Stride and AMPM prefetchers, slower-L2 (+2/+4 cycle) runs,
  on both graphs at scales 14 and 16.
- So far: AMPM is the best cheap upgrade on every input; a 1 MiB L2 clearly wins only on the
  Kronecker graph at scale 14. Details in [`docs/progress_report.pdf`](docs/progress_report.pdf)
  and [`results/summary.md`](results/summary.md).

To do:
- Split L2 misses by data structure and by BFS step (top-down vs bottom-up).
- CPI stack per input; explain why scale-14 results vary across start nodes.
- Scale 15, to find where prefetching overtakes a larger L2.
- Optional: CPI and misses over time (phase behavior).

## Setup

- gem5 v24.0.0.1, SE mode, X86. One core at 3 GHz: ATOMIC while the graph is
  built, O3 for the searches.
- 32 KiB L1I and L1D (8-way, no prefetcher); private 16-way L2 of 128 KiB to
  1 MiB with a 10-cycle hit (12 and 14 cycles for the latency runs); DDR4-2400.
- GAPBS BFS, unchanged, single-threaded. Inputs: `-g` (Kronecker) and `-u`
  (uniform random), average degree 16, scales 14 and 16.
- `patches/gapbs-roi.patch` adds the gem5 ROI markers (`m5_work_begin`/`m5_work_end`)
  around each BFS trial, so only the search is measured; a start-node print is
  compiled only into the native binary (`bfs_native`), not the simulated one.
  Each run does one unmeasured warm-up search,
  then 8 measured searches from 8 start nodes. GAPBS picks start nodes from a
  fixed seed, so every configuration uses the same ones.

## Reproduce

Needs an X86-64 Linux host with gem5's build dependencies
([list](https://www.gem5.org/documentation/general_docs/building)) and Python 3.

```bash
# Sources
git clone https://github.com/gem5/gem5.git && git -C gem5 checkout v24.0.0.1
git clone https://github.com/sbeamer/gapbs.git && git -C gapbs checkout 941462c
git -C gapbs apply ../patches/gapbs-roi.patch

# Build gem5, the m5ops library and the benchmark binaries
(cd gem5 && scons build/X86/gem5.opt -j"$(nproc)" --ignore-style)
(cd gem5/util/m5 && scons build/x86/out/m5)
scripts/build_gapbs.sh

# Simulate (skips runs that already finished) and analyze
python3 scripts/sweep.py verify l2 ideal pf ampm lat pfdeg -j 32
python3 scripts/parse_stats.py
python3 -m venv .venv && .venv/bin/pip install matplotlib
.venv/bin/python scripts/analyze.py
```

Run sets for `sweep.py`:

| Set | Runs |
|---|---|
| `verify` | GAPBS result verification inside gem5 |
| `l2` | L2 of 128 KiB, 256 KiB, 512 KiB and 1 MiB, no prefetcher |
| `ideal` | 16 MiB L2, used to estimate the time spent on L2 misses |
| `pf` | Stride and BOP prefetchers at 256 KiB |
| `ampm` | AMPM prefetcher at 256 KiB |
| `lat` | 512 KiB and 1 MiB L2 with 12- and 14-cycle hits |
| `pfdeg` | Stride prefetcher at degree 8 and 16 |

Add `--scales 14 15 16` to change graph sizes. A run takes about 1.5-3 minutes at
scale 14 and 6-13 minutes at scale 16, mostly building the graph.

Prefetcher check, a sequential read over a 16 MiB array (`scripts/stream.c`):

```bash
for pf in none stride ampm bop; do
  d=results/raw/stream-l2_256KiB-pf_$pf
  gem5/build/X86/gem5.opt -re -d $d configs/bfs_se.py --workload stream --pf $pf && echo 0 > $d/DONE
done
```

## Layout

| Path | Contents |
|---|---|
| `configs/bfs_se.py` | gem5 configuration: system, workload, warm-up and per-search stats |
| `configs/hierarchy.py` | L1/L2 hierarchy with the L2 prefetcher, its degree and L2 hit latency set per run |
| `patches/` | GAPBS measurement-marker patch and the exact source versions |
| `scripts/` | Build, sweep, stats parsing and analysis scripts |
| `results/results.csv` | One row per run, counters summed over its 8 searches |
| `results/trials.csv` | One row per measured search |
| `results/summary.md` | Sanity checks and result tables |
| `results/figures/` | Plots |
| `results/native/` | Native GAPBS output: graph sizes, start nodes, verification |
| `docs/` | Progress report |

gem5 writes raw output to `results/raw/<run>/` (not tracked).
