"""
poster/make_results_figure.py — detailed rule-extraction results figure (PNG 300 dpi + PDF).

    .venv/bin/python poster/make_results_figure.py

A  which of the 17 gold rules each method found, and why the whole-label run missed it
B  where every extracted rule went (matches gold / real but not in gold / duplicate / off-target)
C  headline numbers for the final method
Data: runs/*.matches.json (hand review), runs/*.json, git HEAD:runs/intuniv_rules.misses.csv (miss reasons).
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
INK, INK2, MUTED, LINE, SURF = "#0b0b0b", "#52514e", "#8a8984", "#e4e3df", "#ffffff"
GOLD, EXTRA, DUP, OFF = "#2a78d6", "#1baf7a", "#eb6834", "#bdbcb6"   # validated categorical slots + neutral

RUNS = [("intuniv_rules", "Whole label\n1 call"), ("v1_persec", "Chunked\n21 calls"),
        ("v2_persec", "Chunked +\ntyped schema")]

# 17 gold rules in label order, short poster names, and why the whole-label run missed it (from misses.csv)
GOLD_ROWS = [
    ("GUAN-2.2-start", "2.2", "Start at 1 mg/day", ""),
    ("GUAN-2.2-titration", "2.2", "Increase ≤ 1 mg/week", ""),
    ("GUAN-2.2-target", "2.2", "Target 0.05–0.12 mg/kg/day", "no slot in schema"),
    ("GUAN-2.2-max-adjunctive", "2.2", "≤ 4 mg/day with a stimulant", "implicit"),
    ("GUAN-2.3-no-mg-for-mg", "2.3", "No mg-for-mg switch from IR", "implicit"),
    ("GUAN-2.3-switch-retitrate", "2.3", "Stop IR, then re-titrate", "implicit"),
    ("GUAN-2.4-max-child", "2.4", "≤ 4 mg/day, ages 6–12", ""),
    ("GUAN-2.4-max-adolescent", "2.4", "≤ 7 mg/day, ages 13–17", ""),
    ("GUAN-2.5-taper", "2.5", "Taper ≤ 1 mg every 3–7 days", ""),
    ("GUAN-2.5-taper-monitor", "2.5", "Check BP/HR while tapering", "implicit"),
    ("GUAN-2.6-missed", "2.6", "Re-titrate after ≥ 2 missed doses", "no slot in schema"),
    ("GUAN-2.7-inhib-start", "2.7", "CYP3A4 inhibitor at start: ½ dose", "inside a table"),
    ("GUAN-2.7-inhib-add", "2.7", "CYP3A4 inhibitor added: ½ dose", ""),
    ("GUAN-2.7-induc-start", "2.7", "CYP3A4 inducer at start: ≤ 2×", ""),
    ("GUAN-2.7-induc-add", "2.7", "CYP3A4 inducer added: ≤ 2×", "inside a table"),
    ("GUAN-4-hypersensitivity", "4", "Not with guanfacine allergy", ""),
    ("GUAN-5.1-monitor", "5.1", "Check BP/HR at start & increases", "implicit"),
]

reviews = {run: json.loads((ROOT / f"runs/{run}.matches.json").read_text()) for run, _ in RUNS}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 14})
fig = plt.figure(figsize=(17, 9.6), dpi=300)
fig.patch.set_facecolor(SURF)

# ------------------------------------------------------------------ A: gold-rule matrix
axA = fig.add_axes([0.235, 0.10, 0.36, 0.76])
n = len(GOLD_ROWS)
col_x = [0, 1.2, 2.4]
for r, (gid, sec, name, why) in enumerate(GOLD_ROWS):
    y = n - 1 - r
    if r % 2 == 0:
        axA.add_patch(Rectangle((-0.55, y - 0.5), 5.75, 1, facecolor="#f6f5f2", lw=0, zorder=0))
    axA.text(-0.62, y, name, ha="right", va="center", fontsize=13.5, color=INK)
    for c, (run, _) in enumerate(RUNS):
        found = reviews[run]["gold"][gid]["status"] == "matched"
        axA.add_patch(FancyBboxPatch((col_x[c] - 0.3, y - 0.32), 0.6, 0.64, boxstyle="round,pad=0,rounding_size=0.12",
                                     facecolor=GOLD if found else SURF, edgecolor=GOLD if found else "#c9c8c2",
                                     lw=1.6, zorder=2))
        if found:
            axA.text(col_x[c], y, "✓", ha="center", va="center", fontsize=15, color="white", fontweight="bold", zorder=3)
    if why:
        axA.text(3.2, y, why, ha="left", va="center", fontsize=12, color=INK2, style="italic")
for c, (run, label) in enumerate(RUNS):
    axA.text(col_x[c], n - 0.15, label, ha="center", va="bottom", fontsize=13, color=INK, fontweight="bold")
    total = sum(v["status"] == "matched" for v in reviews[run]["gold"].values())
    axA.text(col_x[c], -1.15, f"{total}/17", ha="center", va="center", fontsize=22, fontweight="bold",
             color=GOLD if c else INK2)
axA.text(3.2, n - 0.15, "why the whole-label\nrun missed it", ha="left", va="bottom", fontsize=12,
         color=INK2, style="italic")
axA.axhline(-0.55, xmin=0, xmax=1, color=LINE, lw=1.5)
axA.set_xlim(-0.55, 5.2)
axA.set_ylim(-1.7, n + 1.2)
axA.axis("off")
fig.text(0.015, 0.955, "A   Which of the 17 gold rules each method found", fontsize=19, fontweight="bold", color=INK)
fig.text(0.04, 0.925, "gold set = original 10-rule Intuniv table, split into single checks; hand-checked",
         fontsize=13, color=INK2)

# ------------------------------------------------------------------ B: where extracted rules went
axB = fig.add_axes([0.715, 0.52, 0.27, 0.32])
cats = [("gold", "matches gold", GOLD), ("extra", "real rule, not in gold", EXTRA),
        ("duplicate", "duplicate", DUP), ("off_target", "not about patient", OFF)]
for i, (run, label) in enumerate(RUNS):
    y = len(RUNS) - 1 - i
    counts = {k: 0 for k, _, _ in cats}
    for e in reviews[run]["extracted"].values():
        counts[e["category"]] += 1
    left = 0
    for k, _, color in cats:
        v = counts[k]
        if v:
            axB.barh(y, v, left=left, height=0.58, color=color, edgecolor=SURF, linewidth=2)
            if v >= 3:
                axB.text(left + v / 2, y, str(v), ha="center", va="center", fontsize=13, fontweight="bold",
                         color="white" if k in ("gold", "duplicate") else INK)
        left += v
    axB.text(left + 0.8, y, f"{left}", ha="left", va="center", fontsize=14, color=INK, fontweight="bold")
    axB.text(-1, y, label.replace("\n", " "), ha="right", va="center", fontsize=12.5, color=INK)
axB.set_xlim(0, 52)
axB.set_ylim(-0.6, len(RUNS) - 0.4)
axB.axis("off")
for j, (_, name, color) in enumerate(cats):
    xx, yy = (j % 2) * 0.52, -0.16 - (j // 2) * 0.11
    axB.add_patch(Rectangle((xx, yy - 0.025), 0.035, 0.05, transform=axB.transAxes, facecolor=color,
                            clip_on=False))
    axB.text(xx + 0.05, yy, name, transform=axB.transAxes, va="center", fontsize=12, color=INK)
fig.text(0.585, 0.955, "B   Where every extracted rule went", fontsize=19, fontweight="bold", color=INK)
fig.text(0.61, 0.925, "duplicates: the label restates §2 rules in §5 and §7", fontsize=13, color=INK2)
fig.text(0.61, 0.897, "final run: 17 rules cover 16 gold rules (target range split by age)", fontsize=13, color=INK2)

# ------------------------------------------------------------------ C: headline numbers (final method)
fig.text(0.585, 0.335, "C   Final method: chunked + typed schema", fontsize=19, fontweight="bold", color=INK)
tiles = [("17 → 1", "rules typed 'other'"), ("10 → 22", "rules with solver-ready numbers"),
         ("46 / 46", "quotes verified in the label"), ("≈ $0.04", "per label (Gemini 3.1 Flash-Lite)")]
for j, (big, small) in enumerate(tiles):
    x, y = 0.61 + (j % 2) * 0.19, 0.24 - (j // 2) * 0.12
    fig.text(x, y, big, fontsize=26, fontweight="bold", color=GOLD if j < 2 else INK)
    fig.text(x, y - 0.035, small, fontsize=13, color=INK2)

for ext in ("png", "pdf"):
    fig.savefig(OUT / f"rule_extraction_detail.{ext}", facecolor=SURF)
print("wrote", OUT / "rule_extraction_detail.png")
