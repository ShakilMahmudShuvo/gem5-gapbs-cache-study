#!/bin/bash
# Native (not simulated) inputs for the analysis, from the same GAPBS source as the simulated
# binary: per-step BFS logs (E5_steps, `-l`) and the graphs' edge lists (E3_degrees).
#   bfs_native -g|-u <scale> -k 16 -n 9 -l : trial 1 = warm-up, trials 2-9 = the 8 measured
#     searches (same start nodes as bfs_gem5). Step lines: td <frontier size>, bu <vertices
#     visited>, e/c = queue/bitmap conversions, i = init.
#   converter_native -g|-u <scale> -k 16 -e <file>.el : edge list; the log has n and m.
# Existing output files are kept (never overwritten).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
P="$ROOT/results/phase2"
mkdir -p "$P/E5_steps" "$P/E3_degrees"
for g in kron urand; do
  f=$([ "$g" = kron ] && echo -g || echo -u)
  for s in 14 16 18; do
    out="$P/E5_steps/$g-s$s.txt"
    [ -e "$out" ] || "$ROOT/bin/bfs_native" "$f" "$s" -k 16 -n 9 -l > "$out"
    el="$P/E3_degrees/$g-s$s.el"
    [ -e "$el" ] || "$ROOT/bin/converter_native" "$f" "$s" -k 16 -e "$el" \
      > "$P/E3_degrees/$g-s$s.log" 2>&1
  done
done
ls -la "$P/E5_steps" "$P/E3_degrees"
