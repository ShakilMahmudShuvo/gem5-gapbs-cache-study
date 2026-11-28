#!/usr/bin/env python3
"""Sanity checks, summary tables and figures from results/phase1/results.csv and
results/phase1/trials.csv (one row per measured BFS start node).

Speedups use the total time over all measured start nodes; per-start-node
speedups give the min-max range and show whether a winner ever flips.

Run with the project venv: .venv/bin/python scripts/analyze.py
Writes results/summary.md and results/figures/*.png.
"""

import csv
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "results" / "phase1" / "results.csv"
TRIALS_CSV = ROOT / "results" / "phase1" / "trials.csv"
FIGS = ROOT / "results" / "phase1" / "figures"
SUMMARY = ROOT / "results" / "phase1" / "summary.md"

SWEEP_KIB = [128, 256, 512, 1024]
BASE_KIB = 256
IDEAL_KIB = 16384
BASE_LAT = 10
GRAPH_LABEL = {"kron": "Kronecker (power-law)", "urand": "Uniform random"}
PF_LABEL = {"none": "none", "stride": "Stride", "ampm": "AMPM", "bop": "BOP"}
NATIVE = ROOT / "results" / "phase1" / "native"

# Reference categorical palette (slots 1-4), text and grid inks.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e4e3df"
SURFACE = "#fcfcfb"


def load():
    with CSV.open() as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["verify"] = r["verify"] == "True"
        r["scale"] = int(r["scale"]) if r["scale"] else None
        r["l2_kib"] = int(r["l2_kib"])
        r["l2_latency"] = int(r["l2_latency"])
        r["pf_degree"] = int(r["pf_degree"]) if r["pf_degree"] else None
        if not r["verify"]:
            for k in ["sim_seconds", "cpi", "l2_mpki", "l2_mshr_mpki", "l2_miss_rate", "l1d_mpki"]:
                r[k] = float(r[k])
            for k in ["roi_insts", "dram_reads", "trials"]:
                r[k] = int(r[k])
    per_trial = defaultdict(list)
    with TRIALS_CSV.open() as f:
        for t in csv.DictReader(f):
            per_trial[t["run"]].append((int(t["trial"]), float(t["sim_seconds"]), float(t["roi_insts"])))
    for r in rows:
        trials = sorted(per_trial.get(r["run"], []))
        r["trial_seconds"] = [t[1] for t in trials]
        r["trial_insts"] = [int(t[2]) for t in trials]
    return rows


def key(g, s, kib, pf="none", lat=BASE_LAT, deg=None):
    return (g, s, kib, pf, lat, deg)


def index(rows):
    return {
        key(r["graph"], r["scale"], r["l2_kib"], r["pf"], r["l2_latency"], r["pf_degree"]): r
        for r in rows
        if not r["verify"]
    }


def inputs(perf):
    return [(g, s) for g in GRAPH_LABEL for s in sorted({k[1] for k in perf if k[0] == g})]


def speedup(perf, base_key, new_key):
    base, new = perf.get(base_key), perf.get(new_key)
    return base["sim_seconds"] / new["sim_seconds"] if base and new else None


def trial_speedups(perf, base_key, new_key):
    """Per-start-node speedups (same start node in both runs)."""
    base, new = perf.get(base_key), perf.get(new_key)
    if not base or not new or len(base["trial_seconds"]) != len(new["trial_seconds"]):
        return []
    return [b / n for b, n in zip(base["trial_seconds"], new["trial_seconds"])]


def fmt_range(values):
    return f"{min(values):.2f}-{max(values):.2f}x" if values else "n/a"


def fmt_x(value):
    return f"{value:.2f}x" if value is not None else "n/a"


def pf_int(r, field):
    return int(r[field]) if r[field] else 0


def sanity_checks(rows, perf):
    lines = ["## Sanity checks", ""]
    for r in rows:
        if r["verify"]:
            lines.append(f"- {r['run']}: GAPBS verification **{r['verification']}**")
    insts = defaultdict(set)
    trial_counts = set()
    for (g, s, kib, pf, lat, deg), r in perf.items():
        if g == "stream":
            continue
        insts[(g, s)].add(tuple(r["trial_insts"]))
        trial_counts.add(r["trials"])
    lines.append(f"- Measured start nodes per run: {sorted(trial_counts)}")
    for (g, s), counts in sorted(insts.items()):
        status = "identical" if len(counts) == 1 else f"DIFFER ({len(counts)} variants)"
        lines.append(
            f"- {g} s{s}: per-start-node instruction counts across all configs {status} "
            "(same start nodes in every config)"
        )
    for g, s in inputs(perf):
        mpki = [perf[key(g, s, k)]["l2_mpki"] for k in SWEEP_KIB if key(g, s, k) in perf]
        ok = all(a >= b for a, b in zip(mpki, mpki[1:]))
        lines.append(f"- {g} s{s}: L2 MPKI non-increasing with L2 size: {'yes' if ok else 'NO'}")
    return lines + [""]


def stream_check(perf):
    out = ["## Prefetcher check: one sequential pass over a 16 MiB array (L2 = 256 KiB)", ""]
    out.append("| Prefetcher | CPI | Speedup | Candidates | Used | Waited on in-flight prefetch | DRAM reads | Works? |")
    out.append("|---|---|---|---|---|---|---|---|")
    base = key("stream", None, BASE_KIB)
    for pf in ["none", "stride", "ampm", "bop"]:
        r = perf.get(key("stream", None, BASE_KIB, pf))
        if not r:
            continue
        s = speedup(perf, base, key("stream", None, BASE_KIB, pf))
        works = "-" if pf == "none" else ("yes" if s > 1.05 else "**no**")
        out.append(
            f"| {PF_LABEL[pf]} | {r['cpi']:.2f} | {fmt_x(s)} | {pf_int(r, 'pf_issued'):,} | "
            f"{pf_int(r, 'pf_useful'):,} | {pf_int(r, 'l2_demand_mshr_hits'):,} | {r['dram_reads']:,} | {works} |"
        )
    return out + [""]


def graph_bytes(graph, scale):
    """Approximate bytes of graph and BFS data, from GAPBS's data layout.

    Undirected CSR: 8-byte offset pointer per node, 4-byte neighbor ID per
    edge direction; BFS adds a 4-byte parent array, a 4-byte-per-node frontier
    queue and two 1-bit-per-node bitmaps. Node and edge counts come from the
    native run's "Graph has ..." line.
    """
    text = (NATIVE / f"{graph}-s{scale}.txt").read_text()
    words = text.split("Graph has ")[1].split()
    nodes, edges = int(words[0]), int(words[3])
    return 8 * (nodes + 1) + 4 * 2 * edges + 4 * nodes + 4 * nodes + 2 * nodes // 8


def tables(perf):
    out = ["## Data touched by BFS vs L2 capacity", ""]
    out.append("| Graph | Scale | Graph + BFS data (approx.) | 1 MiB L2 holds |")
    out.append("|---|---|---|---|")
    for g, s in inputs(perf):
        size = graph_bytes(g, s)
        out.append(f"| {g} | {s} | {size / 2**20:.2f} MiB | {2**20 / size:.0%} |")

    out += ["", "## Baseline (L2 = 256 KiB, 10-cycle hit, no prefetcher)", ""]
    out.append("| Graph | Scale | ROI insts | CPI | L1D MPKI (MSHR) | L2 MPKI | L2 miss rate | ROI time (us) | L2-miss share of CPI |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        r = perf.get(key(g, s, BASE_KIB))
        if not r:
            continue
        ideal = perf.get(key(g, s, IDEAL_KIB))
        share = f"{(r['cpi'] - ideal['cpi']) / r['cpi']:.0%}" if ideal else "n/a"
        out.append(
            f"| {g} | {s} | {r['roi_insts']:,} | {r['cpi']:.3f} | {r['l1d_mpki']:.1f} | "
            f"{r['l2_mpki']:.2f} | {r['l2_miss_rate']:.3f} | {r['sim_seconds'] * 1e6:.0f} | {share} |"
        )

    out += ["", "## L2 capacity sweep (10-cycle hit at every size, no prefetcher)", ""]
    out.append("| Graph | Scale | L2 | CPI | L2 MPKI | L2 miss rate | Speedup vs 128 KiB |")
    out.append("|---|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        for kib in SWEEP_KIB + [IDEAL_KIB]:
            r = perf.get(key(g, s, kib))
            if not r:
                continue
            label = r["l2"] + (" (ideal ref.)" if kib == IDEAL_KIB else "")
            out.append(
                f"| {g} | {s} | {label} | {r['cpi']:.3f} | {r['l2_mpki']:.2f} | "
                f"{r['l2_miss_rate']:.3f} | {fmt_x(speedup(perf, key(g, s, 128), key(g, s, kib)))} |"
            )

    out += ["", "## L2 hit latency sensitivity (no prefetcher)", ""]
    out.append("| Graph | Scale | L2 | Hit latency | CPI | Speedup vs 128 KiB | Speedup vs 256 KiB baseline |")
    out.append("|---|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        for kib in [512, 1024]:
            for lat in [10, 12, 14]:
                r = perf.get(key(g, s, kib, lat=lat))
                if not r:
                    continue
                out.append(
                    f"| {g} | {s} | {r['l2']} | {lat} cycles | {r['cpi']:.3f} | "
                    f"{fmt_x(speedup(perf, key(g, s, 128), key(g, s, kib, lat=lat)))} | "
                    f"{fmt_x(speedup(perf, key(g, s, BASE_KIB), key(g, s, kib, lat=lat)))} |"
                )

    out += ["", "## L2 prefetchers at 256 KiB", ""]
    out.append(
        "gem5's pfIssued counts every prefetch candidate. Candidates are dropped before being sent "
        "if the line is already cached or already being fetched (gem5 calls these pfLate). "
        "Used / sent is the accuracy of prefetches that actually went to memory. Waited on "
        "in-flight prefetch counts demands that arrived while their prefetch was still in flight "
        "(L2 demand MSHR hits, ~0 without a prefetcher)."
    )
    out.append("")
    out.append("| Graph | Scale | Prefetcher | Degree | Speedup | Candidates | Dropped: cached | Dropped: in flight | Sent | Used | Used / sent | Waited on in-flight prefetch | DRAM reads vs none |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        base = perf.get(key(g, s, BASE_KIB))
        for pf, deg in [("stride", None), ("stride", 8), ("stride", 16), ("ampm", None), ("bop", None)]:
            r = perf.get(key(g, s, BASE_KIB, pf, deg=deg))
            if not r or not base:
                continue
            issued = pf_int(r, "pf_issued")
            sent = issued - pf_int(r, "pf_late")
            used = pf_int(r, "pf_useful")
            accuracy = f"{used / sent:.0%}" if sent else "-"
            traffic = r["dram_reads"] / base["dram_reads"] - 1
            out.append(
                f"| {g} | {s} | {PF_LABEL[pf]} | {deg or 'default'} | "
                f"{fmt_x(speedup(perf, key(g, s, BASE_KIB), key(g, s, BASE_KIB, pf, deg=deg)))} | "
                f"{issued:,} | {pf_int(r, 'pf_hit_in_cache'):,} | {pf_int(r, 'pf_hit_in_mshr'):,} | "
                f"{sent:,} | {used:,} | {accuracy} | {pf_int(r, 'l2_demand_mshr_hits'):,} | {traffic:+.1%} |"
            )

    out += ["", "## Design choice: upgrade from 256 KiB L2, no prefetcher", ""]
    out.append("Speedup over all measured start nodes; range = min-max of per-start-node speedups.")
    out.append("")
    out.append("| Graph | Scale | Option | Added storage | Speedup | Range across start nodes |")
    out.append("|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        base = key(g, s, BASE_KIB)
        for label, storage, k in design_options(g, s, full=True):
            if k in perf:
                out.append(
                    f"| {g} | {s} | {label} | {storage} | {fmt_x(speedup(perf, base, k))} | "
                    f"{fmt_range(trial_speedups(perf, base, k))} |"
                )

    out += ["", "## Does the winner flip between start nodes?", ""]
    out.append(
        "For each pair, the overall winner (total time over all start nodes) and the number of "
        "start nodes on which the larger L2 is faster than the prefetcher."
    )
    out.append("")
    out.append("| Graph | Scale | Larger L2 | Prefetcher | L2 / PF speedup | Overall winner | Larger L2 faster on | Flips? |")
    out.append("|---|---|---|---|---|---|---|---|")
    for g, s in inputs(perf):
        options = {label: k for label, _, k in design_options(g, s, full=True)}
        for l2_label in ["512 KiB L2, 12 cyc", "1 MiB L2, 14 cyc"]:
            for pf_label in ["Stride, degree 4", "AMPM"]:
                l2_key, pf_key = options[l2_label], options[pf_label]
                if l2_key not in perf or pf_key not in perf:
                    continue
                per_node = trial_speedups(perf, pf_key, l2_key)  # >1: larger L2 faster
                overall = speedup(perf, pf_key, l2_key)
                wins = sum(x > 1 for x in per_node)
                winner = "larger L2" if overall > 1 else "prefetcher"
                flips = "no" if wins in (0, len(per_node)) else "**yes**"
                out.append(
                    f"| {g} | {s} | {l2_label} | {pf_label} | {overall:.3f} | {winner} | "
                    f"{wins}/{len(per_node)} | {flips} |"
                )
    return out + [""]


def design_options(g, s, full=False):
    """(label, added storage, run key). The figure uses the latency-adjusted L2s."""
    options = [
        ("512 KiB L2, 10 cyc", "256 KiB", key(g, s, 512)),
        ("512 KiB L2, 12 cyc", "256 KiB", key(g, s, 512, lat=12)),
        ("1 MiB L2, 10 cyc", "768 KiB", key(g, s, 1024)),
        ("1 MiB L2, 14 cyc", "768 KiB", key(g, s, 1024, lat=14)),
        ("Stride, degree 4", "~1 KiB", key(g, s, BASE_KIB, "stride")),
        ("Stride, degree 16", "~1 KiB", key(g, s, BASE_KIB, "stride", deg=16)),
        ("AMPM", "~3 KiB", key(g, s, BASE_KIB, "ampm")),
    ]
    if full:
        return options
    figure = {"512 KiB L2, 12 cyc", "1 MiB L2, 14 cyc", "Stride, degree 4", "AMPM"}
    return [o for o in options if o[0] in figure]


def style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)
    for side in ["left", "bottom"]:
        ax.spines[side].set_color(INK_2)
    ax.tick_params(colors=INK_2, labelsize=9)


def sweep_figure(perf):
    scales = sorted({s for g, s in inputs(perf)})
    fig, axes = plt.subplots(2, 2, figsize=(9, 6.5), sharex=True, facecolor=SURFACE)
    metrics = [("cpi", "CPI"), ("l2_mpki", "L2 demand MPKI")]
    for col, g in enumerate(GRAPH_LABEL):
        for row, (field, ylabel) in enumerate(metrics):
            ax = axes[row][col]
            style(ax)
            for i, s in enumerate(scales):
                pts = [(k, perf[key(g, s, k)][field]) for k in SWEEP_KIB if key(g, s, k) in perf]
                if not pts:
                    continue
                xs, ys = zip(*pts)
                ax.plot(xs, ys, color=SERIES[i], linewidth=2, marker="o", markersize=7,
                        markeredgecolor=SURFACE, markeredgewidth=1.5, label=f"scale {s}")
                ax.annotate(f"scale {s}", (xs[-1], ys[-1]), xytext=(6, 0),
                            textcoords="offset points", va="center", fontsize=8, color=INK_2)
            ax.set_xscale("log", base=2)
            ax.set_xticks(SWEEP_KIB, ["128K", "256K", "512K", "1M"])
            ax.set_ylim(bottom=0)
            if col == 0:
                ax.set_ylabel(ylabel, color=INK, fontsize=10)
            if row == 0:
                ax.set_title(GRAPH_LABEL[g], color=INK, fontsize=11)
            if row == 1:
                ax.set_xlabel("L2 capacity", color=INK, fontsize=10)
    legend = {}
    for ax in axes.flat:
        for handle, label in zip(*ax.get_legend_handles_labels()):
            legend.setdefault(label, handle)
    fig.suptitle("BFS: CPI and L2 MPKI vs L2 capacity (no prefetcher, 10-cycle L2)", color=INK,
                 fontsize=12)
    if legend:
        fig.legend(legend.values(), legend.keys(), loc="upper center", ncol=len(legend),
                   frameon=False, fontsize=9, labelcolor=INK, bbox_to_anchor=(0.5, 0.95))
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(FIGS / "l2_sweep.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def design_figure(perf):
    groups = [(g, s) for g, s in inputs(perf) if key(g, s, BASE_KIB) in perf]
    labels = [label for label, _, _ in design_options("kron", 0)]
    fig, ax = plt.subplots(figsize=(9, 4.2), facecolor=SURFACE)
    style(ax)
    width = 0.2
    offset = (len(labels) - 1) / 2
    for i, label in enumerate(labels):
        xs, ys, lo, hi = [], [], [], []
        for j, (g, s) in enumerate(groups):
            base, k = key(g, s, BASE_KIB), design_options(g, s)[i][2]
            value = speedup(perf, base, k)
            per_node = trial_speedups(perf, base, k)
            if value is not None:
                xs.append(j + (i - offset) * width)
                ys.append(value)
                lo.append(value - min(per_node) if per_node else 0)
                hi.append(max(per_node) - value if per_node else 0)
        ax.bar(xs, ys, width=width - 0.02, color=SERIES[i], label=label)
        ax.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor=INK_2, elinewidth=1, capsize=2)
        for x, y, h in zip(xs, ys, hi):
            ax.annotate(f"{y:.2f}x", (x, y + h), xytext=(0, 3), textcoords="offset points",
                        ha="center", fontsize=7, color=INK_2)
    ax.axhline(1.0, color=INK_2, linewidth=1)
    ax.set_xticks(range(len(groups)), [f"{GRAPH_LABEL[g].split()[0]}\nscale {s}" for g, s in groups])
    ax.set_ylabel("Speedup vs 256 KiB L2, no prefetcher", color=INK, fontsize=10)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower center",
              bbox_to_anchor=(0.5, 1.0), ncol=len(labels))
    ax.set_title("Design choice: larger (slower) L2 vs L2 prefetcher\n"
                 "bars: all start nodes; whiskers: min-max across start nodes",
                 color=INK, fontsize=11, pad=28)
    fig.tight_layout()
    fig.savefig(FIGS / "design_choice.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    FIGS.mkdir(parents=True, exist_ok=True)
    rows = load()
    perf = index(rows)
    lines = ["# Results summary", ""] + sanity_checks(rows, perf) + stream_check(perf) + tables(perf)
    SUMMARY.write_text("\n".join(lines))
    sweep_figure(perf)
    design_figure(perf)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
