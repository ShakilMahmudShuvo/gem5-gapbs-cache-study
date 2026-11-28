#!/usr/bin/env python3
"""Build the final report as a Word document from the measured data.

  ./py.sh report/build_report.py [--public] [--template PATH]

Reads results/phase2/report_data/ (data.json and fig*.png, written by
scripts/p2_report_data.py) and analysis/bu_scan.csv (scripts/p2_bu_scan.py). Every number in
the text and tables is computed from those files here, not typed in.

Output: report/build/final_report.docx, built on a report template (report/template/
final_project_template.docx; pass --template to use another) with the team list, simulator
label and AI-use section from report/template/local.json. Neither file is in the repository.
With --public: report/build/final_report_public.docx, with a neutral header and without the
local.json parts; its text is checked against local.json's "forbidden_in_public" words. Without a template the default python-docx styles are used.
"""

import argparse
import csv
import json
import math
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
P2 = ROOT / "results" / "phase2"
RD, AN = P2 / "report_data", P2 / "analysis"
TEMPLATE = ROOT / "report" / "template" / "final_project_template.docx"
LOCAL = ROOT / "report" / "template" / "local.json"  # team, simulator label, AI-use text

INPUTS = ["kron-s14", "kron-s16", "kron-s18", "urand-s14", "urand-s16", "urand-s18"]
E3_INPUTS = ["kron-s14", "kron-s16", "urand-s14", "urand-s16"]
BASE = "l2_256KiB-pf_none"
L1M = "l2_1MiB-pf_none-lat14"
AMPM = "l2_256KiB-pf_ampm"
FIGS = ["cpi", "phases", "misses", "capacity", "combo"]
TABS = ["system", "inputs", "baseline", "speedup", "cost"]
APPX = []
ALLTABS = TABS + APPX


def name(inp):
    g, s = inp.split("-s")
    return f"{'Kronecker' if g == 'kron' else 'Uniform'}, scale {s}"


def tname(inp):
    """Short input name for table cells."""
    g, s = inp.split("-s")
    return f"{'Kronecker' if g == 'kron' else 'Uniform'} {s}"


def check(cond, claim):
    """A qualitative claim in the text must hold in the data, or the build stops."""
    if not cond:
        raise SystemExit(f"claim does not hold in the data: {claim}")


def fx(v, d=2):
    return f"{v:.{d}f}x"


def pc(v, d=0):
    return f"{100 * v:.{d}f}%"


def rng(vals, fmt, sep="-"):
    """'52-71%' from a list: min and max formatted, a shared unit written once."""
    lo, hi = fmt(min(vals)), fmt(max(vals))
    if lo == hi:
        return lo
    if lo[-1] in "%x" and lo[-1] == hi[-1]:
        lo = lo[:-1]
    return f"{lo}{sep}{hi}"


def k(v):
    """Miss counts: 205k, 4.4k, or the exact count below 1000."""
    if v >= 10000:
        return f"{v / 1000:.0f}k"
    return f"{v / 1000:.1f}k" if v >= 1000 else f"{int(v)}"


class Report:
    def __init__(self, template, public):
        self.public = public
        use = template is not None and template.exists()
        self.doc = Document(str(template)) if use else Document()
        body = self.doc.element.body
        first = body[0] if use else None
        for el in list(body):
            if el is not first and not el.tag.endswith("sectPr"):
                body.remove(el)
        if use and public:  # replace the template's header with a neutral one
            p = self.doc.paragraphs[0]
            for r in p.runs[1:]:
                r._element.getparent().remove(r._element)
            p.runs[0].text = "Final Report"
        elif not use:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run("Final Report")
            r.bold, r.font.size = True, Pt(16)
        self.nfig, self.ntab = 0, 0
        for st in ("Heading 1", "Heading 2"):  # black headings instead of the template's blue
            self.doc.styles[st].font.color.rgb = RGBColor(0, 0, 0)

    def fig_no(self, key):
        return f"Figure {FIGS.index(key) + 1}"

    def tab_no(self, key):
        if key in APPX:
            return f"Table A{APPX.index(key) + 1}"
        return f"Table {TABS.index(key) + 1}"

    def h1(self, t):
        self.doc.add_heading(t, level=1)

    def h2(self, t):
        self.doc.add_heading(t, level=2)

    def p(self, t, size=None, italic=False):
        para = self.doc.add_paragraph()
        r = para.add_run(t)
        r.italic = italic
        if size:
            r.font.size = Pt(size)
        para.paragraph_format.space_after = Pt(6)
        return para

    def bullets(self, items):
        for t in items:
            para = self.doc.add_paragraph(t, style="List Bullet")
            para.paragraph_format.space_after = Pt(3)

    def numbered(self, items):
        for i, t in enumerate(items, 1):
            para = self.doc.add_paragraph()
            para.paragraph_format.left_indent = Inches(0.25)
            para.paragraph_format.first_line_indent = Inches(-0.25)
            para.paragraph_format.space_after = Pt(4)
            para.add_run(f"{i}. ")
            para.add_run(t)

    def caption(self, label, t, keep_next):
        para = self.doc.add_paragraph()
        r = para.add_run(f"{label}. ")
        r.bold, r.font.size = True, Pt(9)
        r2 = para.add_run(t)
        r2.font.size = Pt(9)
        para.paragraph_format.keep_with_next = keep_next
        para.paragraph_format.keep_together = True  # never split a caption across pages
        para.paragraph_format.space_after = Pt(8 if not keep_next else 3)
        return para

    def figure(self, key, path, cap, width=6.0):
        assert FIGS.index(key) == self.nfig, f"figure {key} out of order"
        self.nfig += 1
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.keep_with_next = True
        para.add_run().add_picture(str(path), width=Inches(width))
        self.caption(self.fig_no(key), cap, False)

    def table(self, key, cap, header, rows, widths=None, note=None, font=8, left=(0,),
              keep=False):
        assert ALLTABS.index(key) == self.ntab, f"table {key} out of order"
        self.ntab += 1
        self.caption(self.tab_no(key), cap, True)
        t = self.doc.add_table(rows=len(rows) + 1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        mar = OxmlElement("w:tblCellMar")  # narrow cell margins (0.04 in) for numeric columns
        for side in ("left", "right"):
            m = OxmlElement(f"w:{side}")
            m.set(qn("w:w"), "58")
            m.set(qn("w:type"), "dxa")
            mar.append(m)
        t._tbl.tblPr.append(mar)
        for i, row in enumerate([header] + rows):
            tr = t.rows[i]._tr
            trpr = tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            trpr.append(cs)
            if i == 0:
                th = OxmlElement("w:tblHeader")
                trpr.append(th)
            for j, val in enumerate(row):
                cell = t.cell(i, j)
                cell.text = ""
                para = cell.paragraphs[0]
                para.paragraph_format.space_after = Pt(0)
                para.paragraph_format.space_before = Pt(0)
                if j not in left:
                    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = para.add_run(str(val))
                r.font.size = Pt(font)
                if i == 0:
                    r.bold = True
                    shd = OxmlElement("w:shd")
                    shd.set(qn("w:val"), "clear")
                    shd.set(qn("w:color"), "auto")
                    shd.set(qn("w:fill"), "EDEDEA")
                    cell._tc.get_or_add_tcPr().append(shd)
                if (keep or i < 2) and i < len(rows):  # rows together; last row not tied to text
                    para.paragraph_format.keep_with_next = True
        if widths:  # fixed layout, scaled to the 6.0 in text width
            widths = [w * 6.0 / sum(widths) for w in widths]
            layout = OxmlElement("w:tblLayout")
            layout.set(qn("w:type"), "fixed")
            t._tbl.tblPr.append(layout)
            for j, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
                gc.set(qn("w:w"), str(int(widths[j] * 1440)))
            for row in t.rows:
                for j, cell in enumerate(row.cells):
                    cell.width = Inches(widths[j])
        if note:
            para = self.p(note, size=8, italic=True)
            para.paragraph_format.space_before = Pt(2)
        else:
            self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def save(self, path):
        assert self.nfig == len(FIGS) and self.ntab == len(ALLTABS), "missing figure or table"
        cp = self.doc.core_properties  # no names from the template in the file metadata
        cp.author, cp.last_modified_by, cp.comments = "", "", ""
        cp.title = "How Input Data Shapes Cache Design Choices in Graph Workloads"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--template", type=Path, default=TEMPLATE)
    args = ap.parse_args()
    D = json.loads((RD / "data.json").read_text())
    scan = {r["input"]: r for r in csv.DictReader(open(AN / "bu_scan.csv"))}
    SZ, BL, ST, PH, E3, SP, CB, PF, CO, BD = (D[x] for x in (
        "sizes", "baseline", "cpi_stack", "phases", "e3", "speedups", "combo", "prefetch",
        "costs", "build_diff"))
    check(BD["insts_equal"], "both gem5 builds give the same instruction counts")
    L = json.loads(LOCAL.read_text()) if LOCAL.exists() else {}
    C = {} if args.public else L
    R = Report(args.template, args.public)
    F, T = R.fig_no, R.tab_no

    def sp(inp, cfg, kind="agg"):
        return SP[f"{inp}|{cfg}"][kind]

    def ph(inp, cfg, key):
        return PH[f"{inp}|{cfg}"][key]

    def e3(inp, cfg, cat):
        return E3[f"{inp}|{cfg}"][cat]

    def bu_total(inp, cfg):
        return sum(e3(inp, cfg, c) for c in ("BU neighbor lists", "BU offsets (index)",
                                              "BU parent"))

    def x2(v):
        return f"{v:.2f}"

    kron = [i for i in INPUTS if i.startswith("kron")]
    unif = [i for i in INPUTS if i.startswith("urand")]
    s14, s16, s18 = (["kron-s14", "urand-s14"], ["kron-s16", "urand-s16"],
                     ["kron-s18", "urand-s18"])
    cur = D["capacity_curves"]

    def at(inp, size):
        return next(y for x, y, t, _ in cur[inp] if t == size)

    def share(inp, size):
        return next(x for x, y, t, _ in cur[inp] if t == size)

    dram = {i: ST[i]["dram"] / ST[i]["base"] for i in INPUTS}
    amp = [sp(i, AMPM) for i in INPUTS]
    ig = {i: CB[i]["interaction_geo"] for i in INPUTS}
    sc = scan
    kl = [float(sc[i]["lines_per_distinct"]) for i in sc if i.startswith("kron")]
    ul = [float(sc[i]["lines_per_distinct"]) for i in sc if i.startswith("urand")]
    kzero = [float(sc[i]["zero_degree_share_distinct"]) for i in sc if i.startswith("kron")]
    reads = [float(sc[i]["avg_read_per_vertex"]) for i in sc]

    # ------------------------------------------------------------------ title, team
    R.h1("Project Title")
    R.p("How Input Data Shapes Cache Design Choices in Graph Workloads")
    if C.get("team"):
        R.h1("Team Members")
        R.bullets(C["team"])

    # ------------------------------------------------------------------ 1
    R.h1("1. Project Overview")
    R.p("Caches are usually designed and tested with benchmarks that each run on one fixed "
        "input. Graph programs make this risky, because how they use the cache depends on the "
        "shape of the graph they are given. We study breadth-first search (BFS) from the GAP "
        "benchmark suite [3] in the gem5 simulator [1, 2] on two kinds of graph: a Kronecker "
        "graph, where a few vertices own most of the edges [5, 6], and a uniform random graph, "
        "where edges are spread evenly. Each comes in three sizes (scales 14, 16 and 18, that "
        "is 16K, 64K and 262K vertices).")
    R.p("This matters because graph processing is limited by memory, and a cache upgrade that "
        "helps one input may do little for another. Earlier work has shown that the same "
        "program can behave very differently on different input data [11], and that graph "
        "kernels leave much of the available memory bandwidth unused [16].")
    R.p("Our question is simple: starting from a 256 KiB L2 cache, is it better to make the L2 "
        "larger or to add an L2 prefetcher (Stride [8] or AMPM [7]), and does the answer depend "
        "on the input? We expected a larger L2 to help the Kronecker graph sooner, because its "
        "popular vertices could stay in the cache, and a prefetcher to be the cheaper choice for "
        "the uniform graph.")
    R.p(f"In short, BFS spends most of its time waiting for main memory, mostly during one kind "
        f"of BFS step. The AMPM prefetcher speeds up every input by "
        f"{rng(amp, x2)}x, while a larger L2 only wins when it can hold a large share of the "
        f"graph, which in our runs happened only on the scale 14 and 16 graphs.")

    # ------------------------------------------------------------------ 2
    R.h1("2. Workload and Simulation Infrastructure")
    R.h2("2.1 Simulator Configuration")
    R.p(f"{T('system')} lists the simulated system. All runs use the same setup and change only "
        f"the L2 cache.")
    gem5 = C.get("simulator", "gem5 v24.0.0.1, syscall-emulation (SE) mode, X86 ISA")
    R.table("system", "Simulated system.", ["Component", "Configuration"], [
        ["Simulator", gem5],
        ["CPU", "One out-of-order (O3) core at 3 GHz: 8-wide, 192-entry ROB, tournament branch "
                "predictor. A simple fast core builds the graph first"],
        ["L1 caches", "32 KiB instruction + 32 KiB data, 8-way, no prefetcher"],
        ["L2 cache", "Private, 16-way. Baseline 256 KiB with a 10-cycle hit; larger L2s of "
                     "512 KiB to 4 MiB get 2 more cycles per doubling (12 to 18 cycles)"],
        ["L2 prefetcher", "None (baseline), Stride or AMPM, alone and with a 512 KiB or 1 MiB L2"],
        ["Memory", "DDR4-2400, one channel (19.2 GB/s peak)"],
        ["Changes", "GAPBS: two gem5 markers around each search. gem5: no source changes, only "
                    "configuration scripts"],
    ], widths=[1.1, 4.9], left=(0, 1), keep=True, font=8)
    R.h2("2.2 Workloads")
    kd = [SZ[i]["avg_degree"] for i in kron]
    R.p("We use the BFS kernel of GAPBS, the reference code of the GAP benchmark suite, compiled "
        "from source and run on one thread. The code is unchanged except for two gem5 markers "
        "around each search, so that we measure the search and not the graph construction. "
        "GAPBS's BFS is direction-optimizing [4]. While the frontier is small it works top-down, "
        "visiting the neighbors of each frontier vertex. When the frontier is large it switches "
        "to bottom-up steps, in which every unvisited vertex scans its own neighbor list for a "
        "parent on the frontier.")
    R.p(f"The graphs come from GAPBS's own generators, Kronecker (-g) and uniform random (-u). "
        f"These are two of the five official GAP inputs. The official versions have 134 million "
        f"vertices and would take weeks per run in gem5, so we use smaller scales "
        f"({T('inputs')}). The generators let us grow a graph while keeping its structure, which "
        f"is what we need to compare L2 size with data size. The three sizes bracket the L2 "
        f"sizes we test. GAPBS removes duplicate edges, which leaves the Kronecker graphs with "
        f"{rng(kd, lambda v: f'{v:.1f}')} edges per vertex against 16 for uniform. Each run "
        f"does one warm-up search and then 8 measured searches from 8 fixed start nodes, and we "
        f"report totals over the 8 searches. Runs are deterministic.")
    R.table("inputs", "Inputs. Data = the graph plus the BFS arrays (parent, frontier queue, "
            "bitmaps).",
            ["Input", "Vertices", "Edges", "Edges per vertex", "Graph + BFS data"],
            [[tname(i), f"{SZ[i]['n']:,}", f"{SZ[i]['m']:,}", f"{SZ[i]['avg_degree']:.1f}",
              f"{SZ[i]['data_mib']:.1f} MiB"] for i in INPUTS],
            widths=[1.3, 1.1, 1.2, 1.1, 1.3], keep=True)
    R.h2("2.3 Metrics Collected")
    R.bullets([
        "CPI (cycles per instruction), and an approximate CPI stack [10] built by comparing the "
        "baseline with runs whose caches are large enough to hold all data.",
        "Cache misses per 1000 instructions (MPKI) for the L1 data cache and the L2.",
        "Branch mispredictions per 1000 instructions.",
        "Stall cycles: the share of cycles in which the core cannot accept new instructions "
        "because its queues are full (gem5's rename-blocked cycles).",
        "Memory: DRAM bus utilization and the average time an L2 miss takes.",
        "Prefetchers: how many prefetches were used, how many misses they removed, and how "
        "many came too late.",
        "Speedup: baseline cycles divided by the option's cycles, over the 8 searches.",
    ])
    R.p("We added two measurements of our own. GAPBS times every BFS step, so we split each "
        "search's cycles into its steps, and the parts add up to gem5's cycle count exactly. We "
        "also traced every L2 access in gem5's own cache log and matched it to the array and "
        "BFS step it belongs to; the traced miss counts equal gem5's statistics exactly. Both "
        "were done at scales 14 and 16, since the logs at scale 18 would be too large.")

    # ------------------------------------------------------------------ 3
    R.h1("3. Simulation-Driven Bottleneck Analysis")
    R.h2("3.1 Waiting for memory is the main cost")
    R.table("baseline", "Baseline: 256 KiB L2, no prefetcher; totals over 8 searches.",
            ["Input", "CPI", "L1D\nMPKI", "L2\nMPKI", "Branch\nMPKI", "DRAM bus\nbusy",
             "L2 miss\n(cycles)", "Stalled\ncycles"],
            [[tname(i), x2(BL[i]["cpi"]), f"{BL[i]['l1d_mpki']:.1f}", f"{BL[i]['l2_mpki']:.1f}",
              f"{BL[i]['branch_mpki']:.1f}", f"{BL[i]['bus_util']:.1f}%",
              f"{BL[i]['l2_miss_lat']:.0f}", f"{BL[i]['rename_block_pct']:.0f}%"]
             for i in INPUTS],
            widths=[1.15, 0.55, 0.65, 0.65, 0.7, 0.8, 0.75, 0.75], keep=True)
    l1s = [ST[i]["l1"] / ST[i]["base"] for i in INPUTS]
    R.p(f"{T('baseline')} shows the baseline. {F('cpi')} splits its CPI into core time, the time "
        f"lost to L1 misses that hit in the L2, and the time lost to L2 misses that go to DRAM. "
        f"L2 misses are the largest part on every input, an estimated "
        f"{rng(dram.values(), pc)} of CPI, while L1 misses that hit in the L2 cost only "
        f"{rng(l1s, pc)}.")
    R.figure("cpi", RD / "fig1_cpi_stack.png",
             "Approximate CPI stack at the baseline. Core = CPI when the L1D and L2 hold all "
             "data; the other two parts are the CPI drops when first the L2 and then also the "
             "L1D become that large.")
    saved = {i: ST[i]["dram"] * BL[i]["insts_m"] * 1e6 / BL[i]["l2_misses"] for i in INPUTS}
    overlap = {i: BL[i]["l2_miss_lat"] / saved[i] for i in INPUTS}
    R.p(f"The problem is the delay of each miss, not the amount of data. The DRAM bus is busy "
        f"only {rng([BL[i]['bus_util'] for i in INPUTS], lambda v: f'{v:.0f}%')} of the time, "
        f"but every L2 miss takes {rng([BL[i]['l2_miss_lat'] for i in INPUTS], lambda v: f'{v:.0f}')} "
        f"cycles, and the core overlaps only about {rng(overlap.values(), lambda v: f'{v:.1f}')} "
        f"misses at a time. The core is stalled in "
        f"{rng([BL[i]['rename_block_pct'] for i in INPUTS], lambda v: f'{v:.0f}%')} of all "
        f"cycles, against {rng([ST[i]['rename_block_ideal'] for i in INPUTS], lambda v: f'{v:.0f}%')} "
        f"with ideal caches. Branch mispredictions also cost more on the Kronecker graph "
        f"({rng([BL[i]['branch_mpki'] for i in kron], lambda v: f'{v:.0f}')} per 1000 "
        f"instructions, against {rng([BL[i]['branch_mpki'] for i in unif], lambda v: f'{v:.0f}')} "
        f"on uniform), which is part of why its core time is higher.")

    R.h2("3.2 Bottom-up steps cause most of it")
    bu_cyc = [ph(i, BASE, "bu_share") for i in E3_INPUTS]
    bus = {i: bu_total(i, BASE) / e3(i, BASE, "total") for i in E3_INPUTS}
    nb = [e3(i, BASE, "BU neighbor lists") / e3(i, BASE, "total") for i in E3_INPUTS]
    check(all(e3(i, BASE, "BU neighbor lists") > e3(i, BASE, "BU offsets (index)")
              for i in E3_INPUTS), "neighbor lists are the top source")
    R.p(f"{F('phases')} splits the baseline cycles by BFS step. Bottom-up steps take "
        f"{rng(bu_cyc, pc)} of the cycles on every input we timed. {F('misses')} shows where the "
        f"L2 misses come from. At the baseline (left bars), bottom-up steps cause "
        f"{rng(bus.values(), pc)} of all L2 misses, most of them while reading neighbor lists "
        f"({rng(nb, pc)}), followed by the offset array, which says where each list starts, and "
        f"the parent array.")
    R.figure("phases", RD / "fig2_phases.png",
             "Baseline cycles by BFS step, measured with GAPBS's own step timers (8 searches).")
    R.h2("3.3 Why bottom-up steps miss so often")
    R.p("A bottom-up step walks through all vertices in order. For each unvisited vertex it "
        "looks up where the vertex's neighbor list starts, then reads neighbors one by one until "
        "it finds one already on the frontier. The offset and parent arrays are therefore read "
        "in order, and the neighbor lists in short pieces that also move forward through memory. "
        "Each load depends on the one before it, so the core cannot run many misses in parallel, "
        "which explains the idle memory bus.")
    R.p(f"A step usually stops after one or two neighbors ({rng(reads, lambda v: f'{v:.1f}')} "
        f"on average). On Kronecker graphs many of the vertices it examines have short lists, "
        f"and {rng(kzero, pc)} have no edges at all, so several lists share a cache line. In the "
        f"first search, bottom-up steps touch about {rng(kl, lambda v: f'{v:.1f}')} cache lines "
        f"of neighbor list per examined vertex on Kronecker, against about "
        f"{rng(ul, lambda v: f'{v:.1f}')} on uniform. The Kronecker graph's working set is "
        f"therefore smaller, which matters for the larger L2 below.")
    R.figure("misses", RD / "fig3_l2_misses_by_array.png",
             "L2 misses by BFS step and array (8 searches), traced from gem5's cache log. BU = "
             "bottom-up. 1 MiB = 1 MiB L2; AMPM = AMPM prefetcher with the 256 KiB L2.",
             width=5.3)

    # ------------------------------------------------------------------ 4
    R.h1("4. Design Exploration and Optimization")
    R.h2("4.1 Options and why they should help")
    R.p("Section 3 suggests two fixes. If the data a bottom-up step touches fits in the L2, a "
        "larger L2 keeps it between steps and between searches. Since much of that data is read "
        "in order, a prefetcher can also fetch it ahead of time. We tested larger L2s of 512 KiB "
        "to 4 MiB, and two of gem5's L2 prefetchers: Stride [8], which follows a fixed step per "
        "load instruction, and AMPM [7], which tracks which lines of a memory region were used "
        "and fetches the lines that continue the pattern. We also combined each prefetcher with "
        "a 512 KiB or 1 MiB L2. A third prefetcher, Best-Offset [9], sent almost no prefetches "
        "in our setup, so we dropped it.")
    R.h2("4.2 Results")
    cols = [("512 KiB", "l2_512KiB-pf_none-lat12"), ("1 MiB", L1M),
            ("2 MiB", "l2_2MiB-pf_none-lat16"), ("4 MiB", "l2_4MiB-pf_none-lat18"),
            ("Stride", "l2_256KiB-pf_stride"), ("AMPM", AMPM),
            ("1 MiB + AMPM", "l2_1MiB-pf_ampm-lat14")]
    rows = [[tname(i)] + [x2(sp(i, c)) if f"{i}|{c}" in SP else "n/a" for _, c in cols]
            for i in INPUTS]
    R.table("speedup", "Speedup over the 256 KiB baseline (total cycles over 8 searches). "
            "Larger L2s use 12, 14, 16 and 18 cycles of hit latency.",
            ["Input"] + [c for c, _ in cols], rows,
            widths=[1.15, 0.65, 0.65, 0.65, 0.65, 0.65, 0.65, 0.95], keep=True,
            note="n/a: not run (4 MiB is larger than all the data at scale 14).")
    for i in INPUTS:
        check(all(y <= sp(i, AMPM) for x, y, _, _ in cur[i][1:] if x <= 13),
              f"a larger L2 beats AMPM at 13% or less on {i}")
    check(all(sp(i, AMPM) > sp(i, L1M) for i in INPUTS if i not in s14), "AMPM beats 1 MiB")
    removed = 1 - e3("kron-s14", L1M, "total") / e3("kron-s14", BASE, "total")
    R.p(f"{T('speedup')} and {F('capacity')} show the results. A larger L2 helps a lot only on "
        f"the smallest graphs. On the Kronecker graph at scale 14, a 1 MiB L2 holds about half "
        f"the data and gives {fx(sp('kron-s14', L1M))}; the miss trace shows it removes "
        f"{pc(removed)} of the L2 misses. At scale 18, even 4 MiB holds only about "
        f"{rng([share(i, '4 MiB') for i in s18], lambda v: f'{v:.0f}%')} of the data and gives "
        f"{rng([sp(i, 'l2_4MiB-pf_none-lat18') for i in s18], x2)}x. {F('capacity')} plots "
        f"speedup against the share of the data the L2 holds: the larger L2 never beat AMPM at "
        f"13% of the data or less. At the same share the Kronecker graph gains more, which "
        f"fits Section 3.3, though the margins at small shares are small. Part of the gain on "
        f"small graphs comes from the 8 searches running back to back on the same graph, so the "
        f"cache is already warm when a search starts.")
    R.figure("capacity", RD / "fig4_capacity_vs_data.png",
             "Speedup of a larger L2 against the share of the graph and BFS data it can hold. "
             "Dashed lines: AMPM with the 256 KiB L2, in the color of each scale (on uniform, "
             "the scale 14 and 18 lines coincide).")
    loss = [round(sp(i, f"l2_{s}-pf_none"), 2)
            - round(sp(i, f"l2_{s}-pf_none-lat{16 if s == '2MiB' else 18}"), 2)
            for i, s in [("kron-s14", "2MiB"), ("kron-s16", "2MiB"), ("kron-s16", "4MiB"),
                         ("urand-s14", "2MiB"), ("urand-s16", "2MiB"), ("urand-s16", "4MiB")]]
    A_ = [PF[f"{i}|ampm"] for i in INPUTS]
    strd = [sp(i, "l2_256KiB-pf_stride") for i in INPUTS]
    R.p(f"AMPM gives {rng(amp, x2)}x on every input and at every size, because the in-order "
        f"reads of bottom-up steps exist at any size. The miss trace confirms that it mostly "
        f"removes the offset and parent misses of bottom-up steps (right bars of {F('misses')}). "
        f"Many of its prefetches arrive late, though: "
        f"{rng([r['late'] / r['l2_misses'] for r in A_], pc)} of the misses that remain are "
        f"demands that found their prefetch still on its way. Stride helps less "
        f"({rng(strd, x2)}x): its prefetches are accurate, but it covers fewer misses. The extra "
        f"hit latency of the larger L2s matters little; at 10 cycles they would be faster by at "
        f"most {max(loss):.2f}x.")
    check(all(ig[i] < 0.9 for i in s14) and ig["urand-s16"] > 0.99, "interaction pattern")
    sn = [r for r in D["startnodes"] if r["input"] == "urand-s14"]
    tdh = [r for r in sn if float(r["td_share"]) > 0.3]
    buh = [r for r in sn if float(r["td_share"]) <= 0.3]
    check(all(float(r["S_1MiB"]) > float(r["S_AMPM"]) for r in tdh) and
          all(float(r["S_AMPM"]) > float(r["S_1MiB"]) for r in buh), "urand-s14 split")
    R.p(f"Combining the two ({F('combo')}) adds little on the small graphs, where both remove "
        f"the same misses: on Kronecker scale 14 the combination gives "
        f"{fx(CB['kron-s14']['both'])} against {fx(CB['kron-s14']['l2'])} for the 1 MiB L2 "
        f"alone. On larger graphs they remove different misses and the gains add up better. "
        f"The start node matters too. On the uniform graph at scale 14, the {len(tdh)} searches "
        f"that spend most of their time in top-down steps run faster with the 1 MiB L2, while "
        f"the {len(buh)} dominated by bottom-up steps run faster with AMPM, so this input has "
        f"no clear overall winner.")
    R.figure("combo", RD / "fig5_combination.png",
             "The 1 MiB L2, AMPM and both, over the 256 KiB baseline. Bars and the black line "
             "(the product of the two separate speedups) use total cycles; the numbers are the "
             "interaction ratio, the geometric mean over the 8 searches of S(both) / (S(L2) x "
             "S(AMPM)).")
    R.h2("4.3 Trade-offs")
    opts = [("512 KiB L2", "l2_512KiB-pf_none-lat12", "256 KiB"), ("1 MiB L2", L1M, "768 KiB"),
            ("Stride", "l2_256KiB-pf_stride", "~1 KiB"), ("AMPM", AMPM, "~3 KiB")]

    def spct(v):
        return "0%" if round(100 * v) == 0 else f"{100 * v:+.0f}%"

    def srng(vals):
        lo, hi = spct(min(vals)), spct(max(vals))
        if lo == hi == "0%":
            a, b = 100 * min(vals), 100 * max(vals)
            return f"±{max(abs(a), abs(b)):.1f}%" if a < 0 < b else f"{a:+.1f}% to {b:+.1f}%"
        return lo if lo == hi else f"{lo} to {hi}"
    rows = [[lab, kib, f"{rng([sp(i, c) for i in INPUTS], x2)}x",
             srng([CO[f"{i}|{c}"]["reads_change"] for i in INPUTS]),
             srng([CO[f"{i}|{c}"]["energy_change"] for i in INPUTS])] for lab, c, kib in opts]
    a_tot = [CO[f"{i}|{AMPM}"]["energy_change"] for i in INPUTS]
    check(all(v < 0 for v in a_tot), "AMPM lowers total DRAM energy")
    R.table("cost", "Cost of each option over the six inputs, against the 256 KiB baseline. "
            "Prefetcher storage is our estimate from gem5's table sizes.",
            ["Option", "Added storage", "Speedup", "DRAM reads", "DRAM energy"], rows,
            widths=[1.3, 1.1, 1.2, 1.2, 1.2], keep=True)
    R.p(f"{T('cost')} puts the costs side by side. A larger L2 needs hundreds of KiB of extra "
        f"storage and a slower hit, and it pays off only when the data is at most about twice "
        f"its size. AMPM needs about 3 KiB and helps everywhere, but it raises DRAM reads by "
        f"{rng([r['dram_reads_change'] for r in A_], pc)}. On our single core the bus has room "
        f"for that, but on a multicore sharing memory bandwidth it would cost more. In our DRAM "
        f"model, which never enters a power-down state, AMPM still lowers the total DRAM energy "
        f"by {rng([-v for v in a_tot], pc)}, because most DRAM energy is background power and "
        f"the searches finish sooner. Stride is the cautious choice, with no extra traffic and "
        f"smaller gains.")

    # ------------------------------------------------------------------ 5
    R.h1("5. Key Insights and Takeaways")
    R.bullets([
        f"On a single core whose L2 is the last-level cache, BFS is limited by memory latency, "
        f"not bandwidth: L2 misses cost an estimated {rng(dram.values(), pc)} of CPI while the "
        f"memory bus stays mostly idle.",
        f"Bottom-up BFS steps are the bottleneck, with {rng(bu_cyc, pc)} of the cycles and "
        f"{rng(bus.values(), pc)} of the L2 misses at scales 14 and 16.",
        "A larger L2 only pays off when it holds a large share of the graph (with warm caches "
        "across searches); what counts is the share of the data it holds, more than its size.",
        f"AMPM is the robust choice: {rng(amp, x2)}x on every input for about 3 KiB of state.",
        "The input matters. The Kronecker graph gains more from capacity because its bottom-up "
        "steps touch less data, and on one input the best choice even changed with the start "
        "node. Testing a cache design on a single input can mislead.",
    ])

    # ------------------------------------------------------------------ 6
    R.h1("6. Limitations and Future Work")
    R.bullets([
        "We simulate one core whose L2 is the last cache level. Real processors add an L3 of "
        "several MiB, which would hold our smaller graphs and reduce the gains of both options. "
        "Our scale-18 graphs are the closest stand-in for data much larger than the last-level "
        "cache.",
        "Our graphs are far smaller than the official GAP inputs, and synthetic. Real graphs "
        "often number their vertices so that neighbors are close in memory, which ours do not.",
        "The extra hit latency of the larger L2s is an assumption, not taken from a cache model "
        "such as CACTI [15]. gem5's syscall-emulation mode also skips page-table walks.",
        "We study BFS only, with default prefetcher settings and 8 start nodes per input.",
    ])
    R.p("The biggest remaining cost is the stream of neighbor-list reads in bottom-up steps, "
        "which neither option removes on the larger graphs. Their addresses come from the offset "
        "array, which is read in order, so a prefetcher that follows these pointers, like the "
        "graph-aware and indirect prefetchers in [12, 13, 14], could cover most of it. We would "
        "also like to test larger and real-world graphs, other graph kernels and a multicore "
        "system with a shared cache.")

    # ------------------------------------------------------------------ 7
    R.h1("7. References")
    refs = [
        "N. L. Binkert et al. The gem5 simulator. ACM SIGARCH Computer Architecture News, 2011. "
        "doi:10.1145/2024716.2024718.",
        "J. Lowe-Power et al. The gem5 Simulator: Version 20.0+. arXiv:2007.03152, 2020.",
        "S. Beamer, K. Asanović, D. Patterson. The GAP Benchmark Suite. arXiv:1508.03619, 2015.",
        "S. Beamer, K. Asanović, D. A. Patterson. Direction-optimizing breadth-first search. "
        "SC 2012. doi:10.1109/SC.2012.50.",
        "J. Leskovec, D. Chakrabarti, J. Kleinberg, C. Faloutsos, Z. Ghahramani. Kronecker "
        "graphs: an approach to modeling networks. Journal of Machine Learning Research "
        "11(33):985-1042, 2010.",
        "R. C. Murphy, K. B. Wheeler, B. W. Barrett, J. A. Ang. Introducing the Graph 500. Cray "
        "User Group, 2010.",
        "Y. Ishii, M. Inaba, K. Hiraki. Access map pattern matching for data cache prefetch. "
        "ICS 2009. doi:10.1145/1542275.1542349.",
        "T.-F. Chen, J.-L. Baer. Effective hardware-based data prefetching for high-performance "
        "processors. IEEE Transactions on Computers, 1995. doi:10.1109/12.381947.",
        "P. Michaud. Best-offset hardware prefetching. HPCA 2016. "
        "doi:10.1109/HPCA.2016.7446087.",
        "S. Eyerman, L. Eeckhout, T. S. Karkhanis, J. E. Smith. A performance counter "
        "architecture for computing accurate CPI components. ASPLOS 2006. "
        "doi:10.1145/1168857.1168880.",
        "H.-R. Lee, D. Sanchez. Datamime: Generating representative benchmarks by automatically "
        "synthesizing datasets. MICRO 2022.",
        "S. Ainsworth, T. M. Jones. Graph prefetching using data structure knowledge. ICS 2016. "
        "doi:10.1145/2925426.2926254.",
        "X. Yu, C. J. Hughes, N. Satish, S. Devadas. IMP: Indirect memory prefetcher. "
        "MICRO 2015. doi:10.1145/2830772.2830807.",
        "A. Basak et al. Analysis and optimization of the memory hierarchy for graph processing "
        "workloads. HPCA 2019. doi:10.1109/HPCA.2019.00051.",
        "N. Muralimanohar, R. Balasubramonian, N. P. Jouppi. Optimizing NUCA organizations and "
        "wiring alternatives for large caches with CACTI 6.0. MICRO 2007. "
        "doi:10.1109/MICRO.2007.33.",
        "S. Beamer, K. Asanović, D. Patterson. Locality exists in graph processing: Workload "
        "characterization on an Ivy Bridge server. IISWC 2015. doi:10.1109/IISWC.2015.12.",
    ]
    for n_, t in enumerate(refs, 1):
        para = R.p(f"[{n_}] {t}", size=9)
        para.paragraph_format.space_after = Pt(2)

    # ------------------------------------------------------------------ 8
    if C.get("ai_disclosure"):
        R.h1("8. AI Usage Disclosure")
        for t in C["ai_disclosure"]:
            R.p(t)

    if args.public:
        text = "\n".join(p.text for p in R.doc.paragraphs) + "\n".join(
            c.text for t in R.doc.tables for row in t.rows for c in row.cells)
        bad = [w for w in L.get("forbidden_in_public", []) if w in text]
        check(not bad, f"public version contains {bad}")
    out = ROOT / "report" / "build" / ("final_report_public.docx" if args.public
                                       else "final_report.docx")
    R.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
