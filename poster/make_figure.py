"""
poster/make_figure.py — rule-extraction results figure for the poster (print: PNG 300 dpi + PDF).

    .venv/bin/python poster/make_figure.py

Numbers come from the hand-reviewed runs (runs/*.matches.json, score_rules.py):
  gold found:        whole label 8/17 (runs/intuniv_rules)  vs  chunked 16/17 (runs/v1_persec, runs/v2_persec)
  checkable numbers: chunked, old format 10/46 (runs/v1_persec)  vs  chunked, typed schema 22/46 (runs/v2_persec)
"""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
BEFORE, AFTER = "#bdbcb6", "#2a78d6"   # neutral de-emphasis vs accent (one highlighted series)

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 20})

panels = [
    {"title": "Chunking finds the rules", "sub": "gold rules found (of 17)",
     "labels": ["Whole label\n1 request", "Chunked by section\n21 requests"], "values": [8, 16], "max": 17},
    {"title": "Schema makes them checkable", "sub": "rules with solver-ready numbers (of 46)",
     "labels": ["Old rule format", "Typed schema"], "values": [10, 22], "max": 46},
]

fig, axes = plt.subplots(1, 2, figsize=(14, 6.2), dpi=300)
fig.subplots_adjust(left=0.04, right=0.98, top=0.80, bottom=0.22, wspace=0.16)

for ax, p in zip(axes, panels):
    w = 0.56
    for i, (lab, v) in enumerate(zip(p["labels"], p["values"])):
        color = AFTER if i == 1 else BEFORE
        ax.add_patch(FancyBboxPatch((i - w / 2, 0), w, v, boxstyle="round,pad=0,rounding_size=0.06",
                                    mutation_aspect=p["max"] / 6, linewidth=0, facecolor=color))
        ax.text(i, v - p["max"] * 0.035, f"{v}", ha="center", va="top",
                fontsize=34, fontweight="bold", color="white" if i == 1 else INK)
    ax.set_xlim(-0.6, 1.6)
    ax.set_ylim(0, p["max"] * 1.18)
    ax.axhline(p["max"], color=INK2, lw=1.5, ls=(0, (4, 4)))
    ax.text(1.6, p["max"], f"all {p['max']}", ha="right", va="bottom", fontsize=15, color=INK2)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(p["labels"], fontsize=18, color=INK)
    ax.set_yticks([])
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.spines["bottom"].set_linewidth(2)
    ax.tick_params(axis="x", length=0, pad=10)
    ax.set_title(p["title"], fontsize=24, fontweight="bold", color=INK, loc="left", pad=40)
    ax.text(0, 1.065, p["sub"], transform=ax.transAxes, fontsize=17, color=INK2, va="bottom")

fig.text(0.04, 0.015, "Intuniv label · Gemini 3.1 Flash-Lite · gold set = original 10-rule table split into 17 checks · "
         "≈$0.04 per label", fontsize=13, color=INK2)

for ext in ("png", "pdf"):
    fig.savefig(OUT / f"rule_extraction_results.{ext}", facecolor="white")
print("wrote", OUT / "rule_extraction_results.png")
