"""
score_rules.py — score an extraction run against a gold rule file.

Reports
  recall    = gold rules matched correctly / gold rules         (core tier; and core+proposed)
  v1 recall = original 10 compound rules with >=1 part matched  (comparable to the old 9/15 number)
  precision = correctly extracted rules / all extracted rules   (strict: matched to gold;
                                                                  lenient: + real label rules not in gold)
  quote-verification failures
  per-rule table: matched / wrong / missed  (gold side)   and   matched / wrong / valid_not_in_gold / invented (extracted side)

Matching is semi-manual: the script proposes the best match for each gold rule; you confirm.
Decisions are saved to a matches file so a rerun is reproducible.

Usage
  python score_rules.py --gold gold/guanfacine_er_gold_v2.json --extracted runs/intuniv_run1.json \
      --label-text data/intuniv_v44_sections.md --interactive
  python score_rules.py ... --matches runs/intuniv_run1.matches.json        # reuse saved decisions
  python score_rules.py ... --auto 0.55                                     # no prompts (draft only)

The extraction file can be: a list of rules, {"rules": [...]}, or a RuleSet. Old-format rules
(flat `source_quote`, `section`, `parameters`) are read too.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

STOP = set("the a an of to and or in for with on at by is be are as it its this that not no than".split())


# ---------------------------------------------------------------- normalising
def norm_text(s: str) -> str:
    s = (s or "").replace("®", "").replace("|", " ")
    s = re.sub(r"\(\s*see Table \d+\s*\)", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9.]+", norm_text(s)) if t not in STOP and len(t) > 1}


def numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", s or ""))


def get(d, *paths, default=None):
    for p in paths:
        cur = d
        for k in p.split("."):
            cur = cur.get(k) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur not in (None, ""):
            return cur
    return default


def normalise_rule(r: dict, i: int) -> dict:
    """Map new-schema or old-format rules onto one flat shape."""
    quote = get(r, "provenance.source_quote", "source_quote", "quote", default="")
    return {
        "id": get(r, "rule_id", "id", default=f"x{i:02d}"),
        "rule_type": str(get(r, "rule_type", "type", default="other")).lower(),
        "statement": get(r, "statement", "description", "rule", "text", default=""),
        "quote": quote,
        "subsection": str(get(r, "provenance.label_subsection", "label_subsection", "section", "source_section", default="")),
        "quote_verified": get(r, "provenance.quote_verified", "quote_verified"),
        "numbers": numbers(json.dumps({k: v for k, v in r.items() if k in ("dose", "population", "parameters")}))
                   | numbers(quote),
        "raw": r,
    }


def load_rules(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    if isinstance(data, dict):
        data = data.get("rules") or get(data, "ruleset.rules") or []
    return [normalise_rule(r, i) for i, r in enumerate(data, 1)]


# ---------------------------------------------------------------- quote check
def verify_quotes(rules: list[dict], label_text: str | None) -> list[str]:
    """Return ids whose quote is not found in the label. Uses the label text if
    given, else the pipeline's own quote_verified flag."""
    failed = []
    L = norm_text(label_text) if label_text else None
    for r in rules:
        ok = (norm_text(r["quote"]) in L) if L is not None and r["quote"] else r["quote_verified"]
        if L is not None and not r["quote"]:
            ok = False
        r["quote_ok"] = ok
        if ok is False:
            failed.append(r["id"])
    return failed


# ---------------------------------------------------------------- matching
def sim(g: dict, x: dict) -> float:
    tg, tx = tokens(g["quote"] + " " + g["statement"]), tokens(x["quote"] + " " + x["statement"])
    jac = len(tg & tx) / max(1, len(tg | tx))
    qg, qx = norm_text(g["quote"]), norm_text(x["quote"])
    contain = 1.0 if qg and qx and (qg in qx or qx in qg) else 0.0
    s = (0.25 * (g["rule_type"] == x["rule_type"]) + 0.15 * (g["subsection"] == x["subsection"]
         or x["subsection"].startswith(g["subsection"] + ".")) + 0.35 * jac + 0.25 * contain)
    return round(s, 3)


def numbers_disagree(g: dict, x: dict) -> bool:
    gn = numbers(g["quote"]) - {"1", "2"} if g["rule_type"] != "titration_step" else numbers(g["quote"])
    return bool(gn) and not gn <= x["numbers"]


def propose(gold, ext):
    """Greedy one-to-one proposal by descending similarity."""
    pairs = sorted(((sim(g, x), gi, xi) for gi, g in enumerate(gold) for xi, x in enumerate(ext)), reverse=True)
    used_g, used_x, out = set(), set(), {}
    for s, gi, xi in pairs:
        if s < 0.30 or gi in used_g or xi in used_x:
            continue
        used_g.add(gi); used_x.add(xi)
        out[gold[gi]["id"]] = (ext[xi]["id"], s)
    return out


def ask(prompt, choices):
    while True:
        a = input(f"{prompt} [{'/'.join(choices)}]: ").strip().lower()
        if a in choices:
            return a


def decide(gold, ext, proposal, mode, threshold, saved):
    by_x = {x["id"]: x for x in ext}
    gold_status, ext_status = {}, {}
    for g in gold:
        gid = g["id"]
        if gid in saved.get("gold", {}):
            gold_status[gid] = saved["gold"][gid]; continue
        cand = proposal.get(gid)
        if not cand:
            gold_status[gid] = {"status": "missed", "extracted_id": None}; continue
        xid, s = cand
        x = by_x[xid]
        warn = " (numbers differ?)" if numbers_disagree(g, x) else ""
        if mode == "interactive":
            print(f"\nGOLD {gid} [{g['rule_type']} §{g['subsection']}]\n   {g['quote']}\n"
                  f"EXTR {xid} [{x['rule_type']} §{x['subsection']}] sim={s}{warn}\n   {x['quote'] or x['statement']}")
            a = ask("match? y=correct  w=matched but wrong  n=not a match", ["y", "w", "n"])
            st = {"y": "matched", "w": "wrong", "n": "missed"}[a]
        else:
            st = ("wrong" if warn else "matched") if s >= threshold else "missed"
        gold_status[gid] = {"status": st, "extracted_id": xid if st != "missed" else None, "sim": s}
    claimed = {v["extracted_id"]: (gid, v["status"]) for gid, v in gold_status.items() if v.get("extracted_id")}
    for x in ext:
        xid = x["id"]
        if xid in claimed:
            ext_status[xid] = {"status": claimed[xid][1], "gold_id": claimed[xid][0]}; continue
        if xid in saved.get("extracted", {}):
            ext_status[xid] = saved["extracted"][xid]; continue
        if mode == "interactive":
            print(f"\nUNMATCHED EXTR {xid} [{x['rule_type']} §{x['subsection']}] quote_ok={x.get('quote_ok')}\n"
                  f"   {x['quote'] or x['statement']}")
            a = ask("v=real label rule, not in gold  i=invented/wrong", ["v", "i"])
            st = "valid_not_in_gold" if a == "v" else "invented"
        else:
            st = "invented" if x.get("quote_ok") is False else "unreviewed"
        ext_status[xid] = {"status": st, "gold_id": None}
    return gold_status, ext_status


# ---------------------------------------------------------------- report
def pct(a, b):
    return f"{a}/{b} = {100*a/b:.0f}%" if b else f"{a}/0"


def report(gold, ext, meta, v1, gs, xs, qfail, out_prefix: Path):
    lines = []
    core = [g for g in gold if meta.get(g["id"], {}).get("tier", "core") == "core"]
    ok = lambda gid: gs[gid]["status"] == "matched"
    r_core = sum(ok(g["id"]) for g in core)
    r_all = sum(ok(g["id"]) for g in gold)
    v1_hit = {k for g in gold if ok(g["id"]) and (k := meta.get(g["id"], {}).get("v1_rule"))}
    strict = sum(v["status"] == "matched" for v in xs.values())
    lenient = strict + sum(v["status"] == "valid_not_in_gold" for v in xs.values())
    unrev = sum(v["status"] == "unreviewed" for v in xs.values())

    lines += ["# Rule extraction score", "",
              f"- Recall, core gold ({len(core)}): **{pct(r_core, len(core))}**",
              f"- Recall, core + proposed ({len(gold)}): {pct(r_all, len(gold))}",
              *( [f"- v1 recall (original {len(v1)} compound rules, any part matched): {pct(len(v1_hit), len(v1))}"] if v1 else []),
              f"- Precision, strict (matched to gold / all extracted): **{pct(strict, len(ext))}**",
              f"- Precision, lenient (+ real label rules not in gold): {pct(lenient, len(ext))}",
              f"- Quote-verification failures: **{len(qfail)}** of {len(ext)}" + (f" ({', '.join(qfail)})" if qfail else ""),
              *( [f"- ⚠ {unrev} extracted rules unreviewed (run with --interactive to classify)"] if unrev else []),
              "", "## Gold rules", "", "| gold rule | tier | type | § | result | extracted | sim |", "|---|---|---|---|---|---|---|"]
    for g in gold:
        s = gs[g["id"]]
        lines.append(f"| {g['id']} | {meta.get(g['id'], {}).get('tier', '')} | {g['rule_type']} | {g['subsection']} | "
                     f"{s['status']} | {s.get('extracted_id') or ''} | {s.get('sim', '')} |")
    lines += ["", "## Extracted rules", "", "| extracted | type | § | result | gold | quote ok |", "|---|---|---|---|---|---|"]
    for x in ext:
        s = xs[x["id"]]
        lines.append(f"| {x['id']} | {x['rule_type']} | {x['subsection']} | {s['status']} | {s.get('gold_id') or ''} | {x.get('quote_ok')} |")
    md = "\n".join(lines)
    out_prefix.with_suffix(".score.md").write_text(md)

    # Task 3: misses template
    with out_prefix.with_suffix(".misses.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["gold_rule_id", "tier", "rule_type", "label_subsection", "source_kind", "status",
                    "category (wrong_section_retrieved | buried_in_table | too_implicit | other)",
                    "suggested_category", "one_line_reason", "gold_quote"])
        for g in gold:
            st = gs[g["id"]]["status"]
            if st in ("missed", "wrong"):
                w.writerow([g["id"], meta.get(g["id"], {}).get("tier", ""), g["rule_type"], g["subsection"],
                            get(g["raw"], "provenance.source_kind", default=""), st, "",
                            meta.get(g["id"], {}).get("miss_hint") or "", "", g["quote"]])
    return md


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", required=True, type=Path)
    ap.add_argument("--extracted", required=True, type=Path)
    ap.add_argument("--label-text", type=Path, help="label text for quote checking (else uses quote_verified flags)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--interactive", action="store_true")
    g.add_argument("--auto", type=float, metavar="THRESHOLD", help="accept proposals with sim >= THRESHOLD")
    ap.add_argument("--matches", type=Path, help="saved decisions (read if exists; written after interactive run)")
    ap.add_argument("--tiers", default="core,proposed", help="which gold tiers to load")
    a = ap.parse_args()

    graw = json.loads(a.gold.read_text())
    meta, v1 = graw.get("gold_meta", {}), graw.get("v1_rules", {})
    tiers = set(a.tiers.split(","))
    gold = [r for r in load_rules(a.gold) if meta.get(r["id"], {}).get("tier", "core") in tiers]
    ext = load_rules(a.extracted)
    label = a.label_text.read_text() if a.label_text else None
    qfail = verify_quotes(ext, label)
    verify_quotes(gold, label)
    bad_gold = [r["id"] for r in gold if r.get("quote_ok") is False]
    if bad_gold:
        print(f"WARNING gold quotes not found in label text: {bad_gold}", file=sys.stderr)

    saved = json.loads(a.matches.read_text()) if a.matches and a.matches.exists() else {}
    mode = "interactive" if a.interactive else "auto"
    gs, xs = decide(gold, ext, propose(gold, ext), mode, a.auto if a.auto is not None else 0.55, saved)
    if a.matches and (a.interactive or not a.matches.exists()):
        a.matches.write_text(json.dumps({"gold": gs, "extracted": xs}, indent=2))
        print(f"saved decisions -> {a.matches}", file=sys.stderr)
    prefix = a.extracted.with_suffix("")
    print(report(gold, ext, meta, v1, gs, xs, qfail, prefix))
    print(f"\nwrote {prefix}.score.md and {prefix}.misses.csv", file=sys.stderr)


if __name__ == "__main__":
    main()
