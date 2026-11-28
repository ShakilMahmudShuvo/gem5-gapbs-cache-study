#!/usr/bin/env python3
"""E5: does a search's phase mix predict whether AMPM or the 1 MiB L2 wins on it?

  python3 scripts/p2_startnodes.py   (after p2_parse.py and p2_steps.py)

Per search (new build): S(1 MiB@14) and S(AMPM) from total cycles vs the e4 baseline,
the baseline's top-down and bottom-up cycle shares, and the largest step of the native
-l log (direction and vertices). Writes analysis/startnodes.csv.
"""
import csv
from pathlib import Path

A = Path(__file__).resolve().parent.parent / "results" / "phase2" / "analysis"
P2 = A.parent
cyc, steps = {}, {}
for r in csv.DictReader(open(A / "searches.csv")):
    if r["build"] == "new":
        cyc[(r["run"], int(r["search"]))] = float(r["cycles"])
for r in csv.DictReader(open(A / "step_summary.csv")):
    steps[(r["run"], int(r["search"]))] = r


def e5(graph, scale):
    out, cur = [], None
    for line in open(P2 / "E5_steps" / f"{graph}-s{scale}.txt"):
        p = line.split()
        if p[:1] == ["Source:"] and len(p) == 2 and cur is None:
            cur = {"source": int(p[1]), "steps": []}
        elif p[:1] == ["Trial"] and cur is not None:
            out.append(cur)
            cur = None
        elif cur is not None and p and p[0] in ("td", "bu"):
            cur["steps"].append((p[0], int(p[1])))
    return out[1:]


rows = []
for g in ["kron", "urand"]:
    for s in [14, 16]:
        b, m1, am = (f"{g}-s{s}-l2_256KiB-pf_none", f"{g}-s{s}-l2_1MiB-pf_none-lat14",
                     f"{g}-s{s}-l2_256KiB-pf_ampm")
        nat = e5(g, s)
        for k in range(1, 9):
            st = steps[(b, k)]
            big = max(nat[k - 1]["steps"], key=lambda x: x[1])
            s1, sa = cyc[(b, k)] / cyc[(m1, k)], cyc[(b, k)] / cyc[(am, k)]
            rows.append({"input": f"{g}-s{s}", "search": k, "source": nat[k - 1]["source"],
                         "S_1MiB": round(s1, 3), "S_AMPM": round(sa, 3),
                         "winner": "1MiB" if s1 > sa else "AMPM",
                         "td_share": round(float(st["td_cycles"]) / float(st["search_cycles"]), 3),
                         "bu_share": round(float(st["bu_cycles"]) / float(st["search_cycles"]), 3),
                         "largest_step": f"{big[0]} {big[1]}",
                         "base_cycles": int(cyc[(b, k)])})
with open(A / "startnodes.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
for r in rows:
    print(f"{r['input']:9} {r['search']} src {r['source']:6} S1M {r['S_1MiB']:.2f} "
          f"SAMPM {r['S_AMPM']:.2f} {r['winner']:5} td {r['td_share']:.0%} bu {r['bu_share']:.0%} "
          f"largest {r['largest_step']:12} cycles {r['base_cycles']}")
