#!/usr/bin/env python3
"""Figures and table data for the final report.

  ./py.sh scripts/p2_report_data.py

Reads results/phase2/analysis/*.csv (run p2_parse.py, p2_speedups.py,
p2_phase_speedups.py, p2_startnodes.py and p2_e3_summary.py first) and the graph logs in
E3_degrees/. Writes results/phase2/report_data/:
  fig1_cpi_stack.png ... fig6_start_nodes.png   (300 dpi, 6 in wide)
  data.json        every number the report builder prints
  provenance.md    which CSV, run and gem5 stats.txt key each table and figure uses
Rules: speedups use a baseline from the same gem5 build (see p2_speedups.py). A new-build
result is used when it exists; phase 1 (older build) results fill the gaps and are marked "old".
"""

import csv
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
P2 = ROOT / "results" / "phase2"
A = P2 / "analysis"
OUT = P2 / "report_data"

INPUTS = ["kron-s14", "kron-s16", "kron-s18", "urand-s14", "urand-s16", "urand-s18"]
E3_INPUTS = ["kron-s14", "kron-s16", "urand-s14", "urand-s16"]
NAME = {"kron": "Kronecker", "urand": "Uniform"}
BASE = "l2_256KiB-pf_none"
# Canonical set per build for a run name (traced twins in det/pilot/e3* are identical).
SET_PREF = ["phase1", "e4", "e1", "e2", "ideal", "rebuild"]

# Reference palette (dataviz skill), light mode, categorical slots in fixed order.
SLOT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
INK, INK2, MUTED, GRID, AXIS = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
SURFACE = "#ffffff"
ON_FILL = {SLOT[3]: INK}  # near-black label on yellow, white elsewhere

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8.5,
    "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "legend.fontsize": 7.5, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "axes.linewidth": 0.8,
    "xtick.major.size": 0, "ytick.major.size": 0, "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "legend.frameon": False,
})


def label(inp):
    g, s = inp.split("-s")
    return f"{NAME[g]}, scale {s}"


def short(inp):
    g, s = inp.split("-s")
    return f"{'Kron' if g == 'kron' else 'Unif'} {s}"


def read(name):
    return list(csv.DictReader(open(A / name)))


def fnum(r):
    return {k: (float(v) if v not in ("", None) and k not in
                ("build", "set", "run", "graph", "l1d", "l2", "pf", "pf_degree") else v)
            for k, v in r.items()}


def load_runs():
    runs = {}
    for r in read("runs.csv"):
        if r["set"] not in SET_PREF:
            continue
        key = (r["build"], r["run"])
        if key not in runs or SET_PREF.index(r["set"]) < SET_PREF.index(runs[key]["set"]):
            runs[key] = fnum(r)
    return runs


def graph_sizes():
    out = {}
    for inp in INPUTS:
        w = open(P2 / "E3_degrees" / f"{inp}.log").read().split()
        i = w.index("has")
        n, m = int(w[i + 1]), int(w[i + 4])
        # CSR offsets 8(n+1) + neighbor lists 2m x 4 B + parent 4n + queue 4n + 2 bitmaps n/8
        data = 8 * (n + 1) + 8 * m + 8 * n + n / 4
        out[inp] = {"n": n, "m": m, "avg_degree": m / n, "data_mib": data / 2**20}
    return out


def style(ax, grid="y"):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis=grid, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def hbar_stack(ax, rows, parts, colors, fmt, min_label):
    """Horizontal stacked bars; rows = [(name, [v1, v2, ...])]; labels inside wide parts."""
    for i, (_, vals) in enumerate(rows):
        left = 0
        for v, c in zip(vals, colors):
            ax.barh(i, v, left=left, height=0.62, color=c, edgecolor=SURFACE, linewidth=1.2)
            if v >= min_label:
                ax.text(left + v / 2, i, fmt(v, vals), ha="center", va="center", fontsize=7,
                        color=ON_FILL.get(c, "#ffffff"))
            left += v
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()


def main():
    OUT.mkdir(exist_ok=True)
    runs = load_runs()
    sizes = graph_sizes()
    prov = ["# Provenance of report numbers", "",
            "All CSVs are in results/phase2/analysis/. Run totals (runs.csv) sum "
            "the 8 measured-search sections of each run's stats.txt (p2_parse.py, STATS map). "
            "Build 'new' = runs/<set>/<run>/stats.txt; build 'old' = results/phase1/raw/<run>/stats.txt "
            "(phase 1 gem5 build).", ""]
    data = {"sizes": sizes}

    def run(build, name):
        return runs[(build, name)]

    def base(inp):
        return run("new", f"{inp}-{BASE}")

    # ---------------- Table: baseline metrics (new build) ----------------
    bl = {}
    for inp in INPUTS:
        r = base(inp)
        bl[inp] = {
            "set": r["set"], "insts_m": r["insts"] / 1e6, "cycles": r["cycles"],
            "cpi": r["cpi"], "ipc": 1 / r["cpi"], "l1d_mpki": r["l1d_mpki"],
            "l2_mpki": r["l2_mpki"], "l2_miss_rate": r["l2_misses"] / r["l2_accesses"],
            "branch_mpki": r["branch_mpki"],
            "dtlb_mpki": 1000 * (r["dtlb_misses_rd"] + r["dtlb_misses_wr"]) / r["insts"],
            "dram_lat": r["dram_lat_cycles"], "l2_miss_lat": r["l2_miss_lat_cycles"],
            "bus_util": r["dram_bus_util_pct"], "dram_gbps": r["dram_gbps"],
            "rename_block_pct": r["rename_block_pct"],
            "rename_run_pct": 100 * r["rename_run_cycles"] / r["cycles"],
            "lq_full": r["rename_lq_full"], "iq_full": r["rename_iq_full"],
            "rob_full": r["rename_rob_full"], "sq_full": r["rename_sq_full"],
            "l2_misses": r["l2_misses"], "dram_reads": r["dram_reads"],
        }
    data["baseline"] = bl
    prov += ["## Table: baseline (256 KiB L2, 10 cycles, no prefetcher)",
             "runs.csv, build new, run <input>-l2_256KiB-pf_none, set e4 (scale 14, 16) or e2 "
             "(scale 18). Keys: commitStats0.numInsts, numCycles, l1d demandMshrMisses, l2 "
             "demandMisses/demandAccesses, branchPred.mispredicted_0::total, mmu.dtb.rd/wrMisses, "
             "mem_ctrl.dram.avgMemAccLat (weighted by readReqs), dram.busUtil (weighted by cycles), "
             "dram.bytesRead::total + bytesWritten::total, rename.blockCycles.", ""]

    # ---------------- CPI stack ----------------
    stack = {}
    for inp in INPUTS:
        big = "16MiB" if not inp.endswith("18") else "64MiB"
        name16 = f"{inp}-l2_{big}-pf_none"  # ideal L2 only: new build if it exists
        l2i = run("new", name16) if ("new", name16) in runs else run("old", name16)
        full = run("new", f"{inp}-l1d_{big}-l2_{big}-pf_none")
        b = base(inp)["cpi"]
        dram = b - l2i["cpi"]
        l1 = l2i["cpi"] - full["cpi"]
        core = full["cpi"]
        br = 6 * base(inp)["branch_mispred"] / base(inp)["insts"]
        stack[inp] = {"base": b, "dram": dram, "l1": l1, "core": core, "branch_lb": br,
                      "l2i_build": l2i["build"], "ideal_size": big,
                      "rename_block_ideal": full["rename_block_pct"]}
    data["cpi_stack"] = stack
    prov += ["## CPI stack (Figure 1, table)",
             "L2-miss = CPI(base, new) - CPI(16 MiB L2: old build results/phase1/raw/<input>-l2_16MiB-pf_none "
             "for scale 14/16; 64 MiB L2: new runs/ideal for scale 18). L1-miss = CPI(big L2) - "
             "CPI(big L1D + big L2, new runs/ideal). Core = CPI(big L1D + big L2). Branch lower bound = "
             "6 x branchPred.mispredicted_0::total / insts (baseline).", ""]

    fig, ax = plt.subplots(figsize=(6.0, 2.5))
    rows = [(label(i), [stack[i]["core"], stack[i]["l1"], stack[i]["dram"]]) for i in INPUTS]
    hbar_stack(ax, rows, None, SLOT[:3],
               lambda v, vals: f"{v:.2f} ({100 * v / sum(vals):.0f}%)", 0.3)
    for i, (_, vals) in enumerate(rows):
        ax.text(sum(vals) + 0.03, i, f"CPI {sum(vals):.2f}", va="center", fontsize=7, color=INK2)
    style(ax, "x")
    ax.set_xlim(0, 2.6)
    ax.set_xlabel("Cycles per instruction (baseline: 256 KiB L2, no prefetcher)")
    ax.legend(handles=[Patch(color=c, label=t) for c, t in zip(
        SLOT[:3], ["Core, incl. branches (ideal L1D + L2)", "L1D miss, L2 hit",
                   "L2 miss to DRAM"])], loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=3)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_cpi_stack.png", dpi=300)
    plt.close(fig)

    # ---------------- Phase shares (baseline) and phase speedups ----------------
    ph = {}
    for r in read("phase_cycles.csv"):
        ph[(r["input"], r["config"])] = {k: float(v) for k, v in r.items()
                                        if k not in ("input", "config")}
    data["phases"] = {f"{i}|{c}": v for (i, c), v in ph.items()}
    prov += ["## Phase shares and phase speedups (Figure 2, table)",
             "phase_cycles.csv (p2_phase_speedups.py): per-phase cycles from the clock_gettime timer "
             "calls GAPBS makes around every BFS step (SyscallBase log, runs e1/e4), summed over 8 "
             "searches; exact check: timed + untimed cycles == numCycles per search.", ""]
    fig, ax = plt.subplots(figsize=(6.0, 1.9))
    parts = ["i", "td", "bu", "conv", "untimed"]
    rows = [(label(i), [ph[(i, BASE)][f"{p}_share"] * 100 for p in parts]) for i in E3_INPUTS]
    hbar_stack(ax, rows, None, SLOT[:5], lambda v, vals: f"{v:.0f}%", 6)
    style(ax, "x")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of baseline cycles over 8 searches (%)")
    ax.legend(handles=[Patch(color=c, label=t) for c, t in zip(
        SLOT[:5], ["Init (parent array setup)", "Top-down steps", "Bottom-up steps",
                   "Queue/bitmap conversions", "Untimed (search setup)"])],
        loc="lower center", bbox_to_anchor=(0.42, 1.0), ncol=3)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_phases.png", dpi=300)
    plt.close(fig)

    # ---------------- Exact L2 misses by phase x array (E3) ----------------
    cats = [("BU neighbor lists", [("bu", "neighbors")]), ("BU offsets (index)", [("bu", "index")]),
            ("BU parent", [("bu", "parent")]),
            ("Top-down, all arrays", [("td", "neighbors"), ("td", "index"), ("td", "parent"),
                                      ("td", "queue/lqueue")]),
            ("Init (offsets, parent)", [("i", "index/parent")]), ("Other", [("other", "")])]
    e3 = {}
    for r in read("e3_summary.csv"):
        e3.setdefault(r["run"], {})[(r["phase"], r["array"])] = int(r["misses"])
    cfgs = [("256 KiB", BASE), ("1 MiB", "l2_1MiB-pf_none-lat14"), ("AMPM", "l2_256KiB-pf_ampm")]
    e3d = {}
    for inp in E3_INPUTS:
        for cl, c in cfgs:
            d = e3[f"{inp}-{c}"]
            e3d[f"{inp}|{c}"] = {name: sum(d.get(k, 0) for k in keys) for name, keys in cats}
            e3d[f"{inp}|{c}"]["total"] = sum(d.values())
            e3d[f"{inp}|{c}"]["raw"] = {f"{p} {a}".strip(): v for (p, a), v in d.items()}
    data["e3"] = e3d
    prov += ["## Exact L2 misses by phase and array (Figure 3, table)",
             "e3_summary.csv (p2_e3_summary.py) from e3l2_e3_<run>.csv (p2_e3_l2.py): gem5 L2 "
             "debug log (Cache flag) ReadSharedReq/ReadExReq non-IF misses in the ROI, labelled by "
             "virtual array (TLB page map) and BFS phase (timer calls). Check per search: log misses "
             "== l2-cache-0.demandMisses::processor.switch.core.data and log hits == demandHits::...data "
             "(exact, 96 searches); unlabelled misses 0.01-0.17%.", ""]
    fig, axs = plt.subplots(2, 2, figsize=(6.0, 4.1))
    for ax, inp in zip(axs.flat, E3_INPUTS):
        for j, (cl, c) in enumerate(cfgs):
            d = e3d[f"{inp}|{c}"]
            bottom = 0
            for k, (name, _) in enumerate(cats):
                v = d[name] / 1000
                ax.bar(j, v, bottom=bottom, width=0.6, color=SLOT[k], edgecolor=SURFACE,
                       linewidth=1.0)
                bottom += v
            ax.text(j, bottom, f"{bottom:.0f}k", ha="center", va="bottom", fontsize=7, color=INK2)
        ax.set_xticks(range(3), [c[0] for c in cfgs])
        ax.set_title(label(inp), color=INK)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.08)
        style(ax)
    for ax in axs[:, 0]:
        ax.set_ylabel("L2 demand misses (thousands)")
    fig.legend(handles=[Patch(color=SLOT[k], label=n) for k, (n, _) in enumerate(cats)],
               loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(OUT / "fig3_l2_misses_by_array.png", dpi=300)
    plt.close(fig)

    # ---------------- Speedups ----------------
    sp = {}
    for r in read("speedups.csv"):
        key = f"{r['input']}|{r['config']}"
        if key in sp and sp[key]["build"] == "new":
            continue
        sp[key] = {"build": r["build"], **{k: float(r[k]) for k in ("agg", "geo", "min", "max")}}
    data["speedups"] = sp
    inter = {f"{r['input']}|{r['config']}": {k: float(r[k]) for k in ("min", "geo", "max")}
             for r in read("interaction.csv")}
    data["interaction"] = inter
    prov += ["## Speedups (Figures 4 and 5, tables)",
             "speedups.csv (p2_speedups.py): agg = sum of baseline numCycles / sum of option "
             "numCycles over the 8 searches, geo = geometric mean of per-search ratios, min/max over "
             "searches; baseline from the same build. New build preferred; 'old' marks phase 1 "
             "values (used for 512 KiB @ 12 cycles and Stride at 256 KiB at scales 14 and 16, and the "
             "16 MiB L2). interaction.csv: per search S(L2+PF) / (S(L2) x S(PF)), new build.", ""]

    lat = {"512KiB": "l2_512KiB-pf_none-lat12", "1MiB": "l2_1MiB-pf_none-lat14",
           "2MiB": "l2_2MiB-pf_none-lat16", "4MiB": "l2_4MiB-pf_none-lat18"}
    kib = {"256KiB": 256, "512KiB": 512, "1MiB": 1024, "2MiB": 2048, "4MiB": 4096}
    curves = {}
    for inp in INPUTS:
        pts = [(100 * 256 / 1024 / sizes[inp]["data_mib"], 1.0, "256 KiB", "new")]
        for s, c in lat.items():
            k = f"{inp}|{c}"
            if k in sp:
                pts.append((100 * kib[s] / 1024 / sizes[inp]["data_mib"], sp[k]["agg"],
                            s.replace("KiB", " KiB").replace("MiB", " MiB"), sp[k]["build"]))
        curves[inp] = pts
    data["capacity_curves"] = curves
    fig, axs = plt.subplots(1, 2, figsize=(6.0, 2.9), sharey=True)
    for ax, g in zip(axs, ["kron", "urand"]):
        for k, s in enumerate(["14", "16", "18"]):
            inp = f"{g}-s{s}"
            xs, ys = [p[0] for p in curves[inp]], [p[1] for p in curves[inp]]
            ax.plot(xs, ys, color=SLOT[k], linewidth=1.6, marker="o", markersize=4,
                    markeredgecolor=SURFACE, markeredgewidth=0.8, zorder=3)
            a = sp[f"{inp}|l2_256KiB-pf_ampm"]["agg"]
            # Scale 18 dashes are offset by one dash, so a line that coincides with another
            # (uniform: scales 14 and 18) shows as alternating colors.
            ax.axhline(a, color=SLOT[k], linewidth=1.3, linestyle=(3 if s == "18" else 0, (3, 3)),
                       zorder=2)
        ax.set_xscale("log")
        ax.set_xticks([1, 2, 5, 10, 20, 50, 100], ["1", "2", "5", "10", "20", "50", "100"])
        ax.set_xlim(0.6, 140)
        ax.set_title(NAME[g])
        ax.set_xlabel("L2 capacity as % of graph + BFS data")
        style(ax, "both")
    axs[0].set_ylabel("Speedup over 256 KiB baseline")
    axs[0].set_ylim(0.9, 2.35)
    handles = [Line2D([], [], color=SLOT[k], marker="o", linewidth=1.6, markersize=4,
                      label=f"Scale {s}") for k, s in enumerate(["14", "16", "18"])]
    handles.append(Line2D([], [], color=MUTED, linewidth=1.3, linestyle=(0, (3, 3)),
                          label="AMPM at 256 KiB (same color)"))
    fig.legend(handles=handles, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    fig.savefig(OUT / "fig4_capacity_vs_data.png", dpi=300)
    plt.close(fig)

    # ---------------- Combination: 1 MiB + AMPM ----------------
    combo = {}
    fig, ax = plt.subplots(figsize=(6.0, 2.5))
    w = 0.26
    for i, inp in enumerate(INPUTS):
        s_l2 = sp[f"{inp}|l2_1MiB-pf_none-lat14"]["agg"]
        s_pf = sp[f"{inp}|l2_256KiB-pf_ampm"]["agg"]
        s_both = sp[f"{inp}|l2_1MiB-pf_ampm-lat14"]["agg"]
        combo[inp] = {"l2": s_l2, "pf": s_pf, "both": s_both, "product": s_l2 * s_pf,
                      "interaction_geo": inter[f"{inp}|l2_1MiB-pf_ampm-lat14"]["geo"]}
        for j, v in enumerate([s_l2, s_pf, s_both]):
            ax.bar(i + (j - 1) * w, v, width=w, color=SLOT[j], edgecolor=SURFACE, linewidth=1.0)
        ax.plot([i + w / 2, i + 3 * w / 2], [s_l2 * s_pf] * 2, color=INK, linewidth=1.4)
        ax.text(i + w, max(s_both, s_l2 * s_pf) + 0.04, f"{combo[inp]['interaction_geo']:.2f}",
                ha="center", fontsize=7, color=INK2)
    data["combo"] = combo
    ax.set_xticks(range(len(INPUTS)), [short(i) for i in INPUTS])
    ax.set_ylabel("Speedup over 256 KiB baseline")
    ax.set_ylim(0, 2.75)
    style(ax)
    ax.legend(handles=[Patch(color=SLOT[0], label="1 MiB L2 (14 cycles)"),
                       Patch(color=SLOT[1], label="AMPM (256 KiB L2)"),
                       Patch(color=SLOT[2], label="1 MiB L2 + AMPM"),
                       Line2D([], [], color=INK, linewidth=1.4,
                              label="Product of the separate speedups")],
              loc="upper right", ncol=2)
    fig.tight_layout()
    fig.savefig(OUT / "fig5_combination.png", dpi=300)
    plt.close(fig)

    # ---------------- Start nodes ----------------
    sn = read("startnodes.csv")
    data["startnodes"] = sn
    prov += ["## Start nodes (Figure 6)",
             "startnodes.csv (p2_startnodes.py): per search, S = baseline numCycles / option "
             "numCycles (searches.csv), td/bu share = step cycles / search cycles at the baseline "
             "(steps.csv), largest step = the step with the most vertices in the native -l log "
             "(E5_steps/).", ""]
    fig, axs = plt.subplots(1, 2, figsize=(6.0, 2.6), sharey=True)
    for ax, g in zip(axs, ["kron", "urand"]):
        for k, s in enumerate(["14", "16"]):
            pts = [r for r in sn if r["input"] == f"{g}-s{s}"]
            ax.scatter([100 * float(r["td_share"]) for r in pts],
                       [float(r["S_AMPM"]) / float(r["S_1MiB"]) for r in pts], s=26,
                       color=SLOT[k], edgecolor=SURFACE, linewidth=0.8, zorder=3,
                       label=f"Scale {s}")
        ax.axhline(1.0, color=AXIS, linewidth=1.0, zorder=1)
        ax.set_title(NAME[g])
        ax.set_xlim(-3, 60)
        style(ax, "both")
    axs[0].set_ylabel("Speedup ratio, AMPM / 1 MiB L2")
    axs[0].text(58, 1.02, "AMPM faster", ha="right", va="bottom", fontsize=7, color=INK2)
    axs[0].text(58, 0.98, "1 MiB faster", ha="right", va="top", fontsize=7, color=INK2)
    axs[1].legend(loc="upper right")
    fig.supxlabel("Top-down share of the search's baseline cycles (%)", fontsize=8, color=INK2)
    fig.tight_layout()
    fig.savefig(OUT / "fig6_start_nodes.png", dpi=300)
    plt.close(fig)

    # ---------------- Prefetcher statistics at 256 KiB ----------------
    pf = {}
    for inp in INPUTS:
        for p in ("stride", "ampm"):
            build = "new" if ("new", f"{inp}-l2_256KiB-pf_{p}") in runs else "old"
            r = run(build, f"{inp}-l2_256KiB-pf_{p}")
            b = run(build, f"{inp}-{BASE}") if build == "old" else base(inp)
            sent = r["pf_issued"] - r["pf_late"]
            pf[f"{inp}|{p}"] = {
                "build": build, "speedup": sp[f"{inp}|l2_256KiB-pf_{p}"]["agg"], "sent": sent,
                "base_dram_lat": b["dram_lat_cycles"],
                "used_of_sent": r["pf_useful"] / sent,
                # coverage with the same miss count as the rest of the report (L2 demandMisses);
                # gem5's own stat divides by demandMshrMisses, which leaves out merged misses
                "coverage": r["pf_useful"] / (r["pf_useful"] + r["l2_misses"]),
                "coverage_gem5": r["pf_useful"] / (r["pf_useful"] + r["pf_demand_mshr_misses"]),
                # demand misses that merged into an in-flight request (MSHR hits); about 0 at
                # the baseline, so with a prefetcher these are demands that met a late prefetch
                "late": r["l2_demand_mshr_hits"], "base_late": b["l2_demand_mshr_hits"],
                "l2_misses": r["l2_misses"],
                "dram_reads_change": r["dram_reads"] / b["dram_reads"] - 1,
                "dram_lat": r["dram_lat_cycles"], "bus_util": r["dram_bus_util_pct"],
                "l2_mpki": r["l2_mpki"]}
    data["prefetch"] = pf
    costs = {}
    for inp in INPUTS:
        b = base(inp)
        for cfg in (BASE, "l2_512KiB-pf_none-lat12", "l2_1MiB-pf_none-lat14",
                    "l2_256KiB-pf_stride", "l2_256KiB-pf_ampm"):
            r = run("new", f"{inp}-{cfg}")
            costs[f"{inp}|{cfg}"] = {
                "set": r["set"], "energy_mj": r["dram_energy_mj"],
                "access_mj": r["dram_access_energy_mj"],
                "energy_change": r["dram_energy_mj"] / b["dram_energy_mj"] - 1,
                "access_change": r["dram_access_energy_mj"] / b["dram_access_energy_mj"] - 1,
                "reads_change": r["dram_reads"] / b["dram_reads"] - 1,
                "access_share": r["dram_access_energy_mj"] / r["dram_energy_mj"],
                "bus_util": r["dram_bus_util_pct"]}
    data["costs"] = costs
    prov += ["## Costs: DRAM traffic and energy (Table 11)",
             "runs.csv (new build): dram_energy = sum over rank0/rank1 of mem_ctrl.dram.rankN."
             "totalEnergy; access energy = act + pre + read + write Energy of both ranks "
             "(DRAMPower, pJ), summed over the 8 searches; changes vs the same-build baseline.", ""]
    prov += ["## Prefetcher table",
             "runs.csv: sent = prefetcher.pfIssued - prefetcher.pfLate (candidates dropped because "
             "the line was already in the L2, an MSHR or the write buffer); used/sent = pfUseful / "
             "sent; coverage = pfUseful / (pfUseful + l2 demandMisses::total) (same miss count "
             "as Table A3; gem5's own coverage stat uses prefetcher.demandMshrMisses); late = "
             "l2 demandMshrHits::total (about 0 at the baseline); DRAM reads = mem_ctrl.readReqs vs the same-build baseline. Stride at "
             "scales 14 and 16: old build (phase 1 runs); all else new.", ""]

    # Same configuration in both gem5 builds: per-search cycle difference, instruction equality.
    srch = {}
    for r in read("searches.csv"):
        if r["set"] in SET_PREF:
            srch.setdefault((r["build"], r["run"]), {})[int(r["search"])] = (
                float(r["cycles"]), float(r["insts"]))
    both = [n for (b, n) in srch if b == "old" and ("new", n) in srch]
    diffs = [abs(srch[("new", n)][s][0] / srch[("old", n)][s][0] - 1)
             for n in both for s in range(1, 9)]
    data["build_diff"] = {
        "runs": len(both), "max_cycle_diff": max(diffs),
        "insts_equal": all(srch[("new", n)][s][1] == srch[("old", n)][s][1]
                           for n in both for s in range(1, 9))}
    prov += ["## Build difference (Section 2.1, Limitations)",
             "searches.csv: runs present in both builds; max over searches of |new/old - 1| of "
             "numCycles; instruction counts (commitStats0.numInsts) compared per search.", ""]

    (OUT / "data.json").write_text(json.dumps(data, indent=1, default=str))
    (OUT / "provenance.md").write_text("\n".join(prov) + "\n")

    # Console summary for checking.
    for inp in INPUTS:
        b, s = bl[inp], stack[inp]
        print(f"{inp:10} data {sizes[inp]['data_mib']:6.2f} MiB deg {sizes[inp]['avg_degree']:5.2f} "
              f"CPI {b['cpi']:.2f} dram {s['dram']:.2f} ({100 * s['dram'] / s['base']:.0f}%) "
              f"l1 {s['l1']:.2f} core {s['core']:.2f} brLB {s['branch_lb']:.2f} "
              f"blk {b['rename_block_pct']:.0f}%->{s['rename_block_ideal']:.0f}% "
              f"GB/s {b['dram_gbps']:.2f} bus {b['bus_util']:.1f}% L2lat {b['l2_miss_lat']:.0f}")
    for inp in INPUTS:
        print(inp, [(t, round(x, 1), round(y, 2), bd) for x, y, t, bd in curves[inp]],
              "AMPM", sp[f"{inp}|l2_256KiB-pf_ampm"]["agg"])
    for k, v in pf.items():
        print(k, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in v.items()})
    for k, v in combo.items():
        print(k, {a: round(b, 3) for a, b in v.items()})


if __name__ == "__main__":
    main()
