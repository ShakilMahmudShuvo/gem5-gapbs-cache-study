# Provenance of report numbers

All CSVs are in results/phase2/analysis/. Run totals (runs.csv) sum the 8 measured-search sections of each run's stats.txt (p2_parse.py, STATS map). Build 'new' = runs/<set>/<run>/stats.txt; build 'old' = results/phase1/raw/<run>/stats.txt (phase 1 gem5 build).

## Table: baseline (256 KiB L2, 10 cycles, no prefetcher)
runs.csv, build new, run <input>-l2_256KiB-pf_none, set e4 (scale 14, 16) or e2 (scale 18). Keys: commitStats0.numInsts, numCycles, l1d demandMshrMisses, l2 demandMisses/demandAccesses, branchPred.mispredicted_0::total, mmu.dtb.rd/wrMisses, mem_ctrl.dram.avgMemAccLat (weighted by readReqs), dram.busUtil (weighted by cycles), dram.bytesRead::total + bytesWritten::total, rename.blockCycles.

## CPI stack (Figure 1, table)
L2-miss = CPI(base, new) - CPI(16 MiB L2: old build results/phase1/raw/<input>-l2_16MiB-pf_none for scale 14/16; 64 MiB L2: new runs/ideal for scale 18). L1-miss = CPI(big L2) - CPI(big L1D + big L2, new runs/ideal). Core = CPI(big L1D + big L2). Branch lower bound = 6 x branchPred.mispredicted_0::total / insts (baseline).

## Phase shares and phase speedups (Figure 2, table)
phase_cycles.csv (p2_phase_speedups.py): per-phase cycles from the clock_gettime timer calls GAPBS makes around every BFS step (SyscallBase log, runs e1/e4), summed over 8 searches; exact check: timed + untimed cycles == numCycles per search.

## Exact L2 misses by phase and array (Figure 3, table)
e3_summary.csv (p2_e3_summary.py) from e3l2_e3_<run>.csv (p2_e3_l2.py): gem5 L2 debug log (Cache flag) ReadSharedReq/ReadExReq non-IF misses in the ROI, labelled by virtual array (TLB page map) and BFS phase (timer calls). Check per search: log misses == l2-cache-0.demandMisses::processor.switch.core.data and log hits == demandHits::...data (exact, 96 searches); unlabelled misses 0.01-0.17%.

## Speedups (Figures 4 and 5, tables)
speedups.csv (p2_speedups.py): agg = sum of baseline numCycles / sum of option numCycles over the 8 searches, geo = geometric mean of per-search ratios, min/max over searches; baseline from the same build. New build preferred; 'old' marks phase 1 values (used for 512 KiB @ 12 cycles and Stride at 256 KiB at scales 14 and 16, and the 16 MiB L2). interaction.csv: per search S(L2+PF) / (S(L2) x S(PF)), new build.

## Start nodes (Figure 6)
startnodes.csv (p2_startnodes.py): per search, S = baseline numCycles / option numCycles (searches.csv), td/bu share = step cycles / search cycles at the baseline (steps.csv), largest step = the step with the most vertices in the native -l log (E5_steps/).

## Costs: DRAM traffic and energy (Table 11)
runs.csv (new build): dram_energy = sum over rank0/rank1 of mem_ctrl.dram.rankN.totalEnergy; access energy = act + pre + read + write Energy of both ranks (DRAMPower, pJ), summed over the 8 searches; changes vs the same-build baseline.

## Prefetcher table
runs.csv: sent = prefetcher.pfIssued - prefetcher.pfLate (candidates dropped because the line was already in the L2, an MSHR or the write buffer); used/sent = pfUseful / sent; coverage = pfUseful / (pfUseful + l2 demandMisses::total) (same miss count as Table A3; gem5's own coverage stat uses prefetcher.demandMshrMisses); late = l2 demandMshrHits::total (about 0 at the baseline); DRAM reads = mem_ctrl.readReqs vs the same-build baseline. Stride at scales 14 and 16: old build (phase 1 runs); all else new.

## Build difference (Section 2.1, Limitations)
searches.csv: runs present in both builds; max over searches of |new/old - 1| of numCycles; instruction counts (commitStats0.numInsts) compared per search.

