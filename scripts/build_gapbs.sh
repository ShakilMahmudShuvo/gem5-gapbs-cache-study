#!/bin/bash
# Builds serial, static GAPBS BFS: bfs_native (real hardware) and bfs_gem5 (with m5ops ROI markers).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GEM5="$ROOT/gem5"
FLAGS="-std=c++11 -O3 -Wall -Wno-unknown-pragmas -static"
mkdir -p "$ROOT/bin"
g++ $FLAGS "$ROOT/gapbs/src/bfs.cc" -o "$ROOT/bin/bfs_native"
g++ $FLAGS -DGEM5 -I"$GEM5/include" "$ROOT/gapbs/src/bfs.cc" -o "$ROOT/bin/bfs_gem5" \
    "$GEM5/util/m5/build/x86/out/libm5.a"
# GAPBS converter: writes a graph's edge list (degree data for the analysis).
g++ $FLAGS "$ROOT/gapbs/src/converter.cc" -o "$ROOT/bin/converter_native"
file "$ROOT/bin/bfs_native" "$ROOT/bin/bfs_gem5" "$ROOT/bin/converter_native"

# Prefetcher check program (not a study input).
gcc -O2 -static -DGEM5 -I"$GEM5/include" "$ROOT/scripts/stream.c" -o "$ROOT/bin/stream_gem5" \
    "$GEM5/util/m5/build/x86/out/libm5.a"
