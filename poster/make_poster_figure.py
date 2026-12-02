"""
poster/make_poster_figure.py — one wide, short rule-extraction figure in the poster's colors (PNG 300 dpi + PDF).

    .venv/bin/python poster/make_poster_figure.py

Rows = methods. Left: which of the 17 gold rules each method found. Right: where every extracted rule went.
Colors match the poster: Stanford cardinal #8c1515 (ours / found), grey #b7b1aa (Yannick's baseline grey).
Data: runs/*.matches.json (hand review).
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
INK, INK2, LINE = "#000000", "#4d4d4d", "#d9d6d0"
CARDINAL, CARDINAL_LIGHT, SKY, POPPY, LIGHT = "#8c1515", "#c98a8a", "#0098db", "#e98300", "#d6d3cc"

RUNS = [("intuniv_rules", "Whole label"), ("v2_persec", "Chunked + schema")]   # before vs. what the pipeline uses
GOLD = [  # label order, short column names
    ("GUAN-2.2-start", "start dose"), ("GUAN-2.2-titration", "titration"), ("GUAN-2.2-target", "mg/kg target"),
    ("GUAN-2.2-max-adjunctive", "max w/ stimulant"), ("GUAN-2.3-no-mg-for-mg", "no mg-for-mg"),
    ("GUAN-2.3-switch-retitrate", "IR switch"), ("GUAN-2.4-max-child", "max 6–12 y"),
    ("GUAN-2.4-max-adolescent", "max 13–17 y"), ("GUAN-2.5-taper", "taper"),
    ("GUAN-2.5-taper-monitor", "BP in taper"), ("GUAN-2.6-missed", "missed doses"),
    ("GUAN-2.7-inhib-start", "inhibitor start"), ("GUAN-2.7-inhib-add", "inhibitor add"),
    ("GUAN-2.7-induc-start", "inducer start"), ("GUAN-2.7-induc-add", "inducer add"),
    ("GUAN-4-hypersensitivity", "allergy"), ("GUAN-5.1-monitor", "BP monitoring"),
]
reviews = {run: json.loads((ROOT / f"runs/{run}.matches.json").read_text()) for run, _ in RUNS}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 13})
fig = plt.figure(figsize=(15, 3.6), dpi=300)

# ------------------------------------------------------------------ left: 3 x 17 gold-rule grid
ax = fig.add_axes([0.172, 0.06, 0.462, 0.50])
n = len(GOLD)
for r, (run, label) in enumerate(RUNS):
    y = len(RUNS) - 1 - r
    found = 0
    for c, (gid, _) in enumerate(GOLD):
        hit = reviews[run]["gold"][gid]["status"] == "matched"
        found += hit
        ax.add_patch(FancyBboxPatch((c + 0.08, y + 0.1), 0.84, 0.8, boxstyle="round,pad=0,rounding_size=0.12",
                                    facecolor=CARDINAL if hit else "white",
                                    edgecolor=CARDINAL if hit else "#c9c5bd", lw=1.4))
    ax.text(-0.3, y + 0.5, label, ha="right", va="center", fontsize=15, fontweight="bold", color=INK)
    ax.text(n + 0.3, y + 0.5, f"{found}/17", ha="left", va="center", fontsize=18, fontweight="bold",
            color=CARDINAL if r else "#8a8580")
for c, (_, name) in enumerate(GOLD):
    ax.text(c + 0.5, len(RUNS) + 0.12, name, ha="left", va="bottom", rotation=50, fontsize=11.5, color=INK2,
            rotation_mode="anchor")
ax.set_xlim(0, n + 2.2)
ax.set_ylim(0, len(RUNS) + 0.1)
ax.axis("off")
fig.text(0.172, 0.94, "Gold rules found", fontsize=17, fontweight="bold", color=CARDINAL)

# ------------------------------------------------------------------ right: where every extracted rule went
axb = fig.add_axes([0.695, 0.06, 0.29, 0.50])
segs = [("gold", "matches gold", CARDINAL), ("split", "", CARDINAL_LIGHT), ("extra", "real rule, not in gold", SKY),
        ("duplicate", "duplicate", POPPY), ("off_target", "off-target", LIGHT)]
for r, (run, _) in enumerate(RUNS):
    y = len(RUNS) - 1 - r + 0.5
    cnt = {k: 0 for k, _, _ in segs}
    for e in reviews[run]["extracted"].values():
        k = e["category"]
        if k == "gold" and e.get("status") != "matched":
            k = "split"          # second rule for an already-matched gold rule (target range split by age)
        cnt[k] += 1
    left = 0
    for k, _, color in segs:
        v = cnt[k]
        if not v:
            continue
        axb.barh(y, v, left=left, height=0.72, color=color, edgecolor="white", linewidth=2)
        txt = f"+{v}" if k == "split" else str(v)
        dark = k in ("gold", "duplicate", "extra")
        if k == "split":
            axb.text(left + v / 2, y + 0.47, txt, ha="center", va="bottom", fontsize=12, fontweight="bold",
                     color=CARDINAL)
        elif v >= 2:
            axb.text(left + v / 2, y, txt, ha="center", va="center", fontsize=13, fontweight="bold",
                     color="white" if dark else INK)
        left += v
    axb.text(left + 0.8, y, str(left), ha="left", va="center", fontsize=16, fontweight="bold", color=INK)
axb.set_xlim(0, 52)
axb.set_ylim(0, len(RUNS))
axb.axis("off")
fig.text(0.695, 0.94, "Where every extracted rule went", fontsize=17, fontweight="bold", color=CARDINAL)
legend = [(n, c) for _, n, c in segs if n]
for j, (name, color) in enumerate(legend):
    lx, ly = 0.695 + (j % 2) * 0.15, 0.82 - (j // 2) * 0.075
    fig.patches.append(Rectangle((lx, ly - 0.018), 0.011, 0.036, transform=fig.transFigure, facecolor=color))
    fig.text(lx + 0.016, ly, name, fontsize=12, color=INK, va="center")

for ext in ("png", "pdf"):
    fig.savefig(OUT / f"rule_extraction_poster.{ext}", facecolor="white")
print("wrote", OUT / "rule_extraction_poster.png")
