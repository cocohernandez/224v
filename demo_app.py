"""
demo_app.py — visual demo: FDA label -> chunks -> rules -> scored against the gold set -> patient check.

    .venv/bin/streamlit run demo_app.py

Reads saved runs (no API calls needed):
  runs/intuniv_rules.json   whole label, one request           (baseline)
  runs/v1_persec.json       chunked by label subsection
  runs/v2_persec.json       chunked + typed schema (final)
  runs/*.matches.json       hand review: which gold rule each extracted rule matches, duplicates, off-target
  gold/guanfacine_er_gold_v2.json   17-rule gold set
  demo_cache/               Intuniv label XML + synthetic patient results (concordance_pipeline.py)
Optional live buttons: re-run extraction (Hopscotch, ~$0.04) and re-run a synthetic patient.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import altair as alt
import pandas as pd
import streamlit as st

import spl_sections
from score_rules import load_rules

ROOT = Path(__file__).resolve().parent
SETID = "b972af81-3a37-40be-9fe1-3ddf59852528"
DAILYMED = f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={SETID}"
GOLD_PATH = ROOT / "gold/guanfacine_er_gold_v2.json"
CACHE = ROOT / "demo_cache"

BEFORE, FINAL = "intuniv_rules", "v2_persec"        # whole label (original) vs. chunked + typed schema (pipeline)
RUNS = {"Whole label": BEFORE, "Chunked + schema": FINAL}
# Poster colors: Stanford cardinal (ours / found), sand band, Yannick's baseline grey, Stanford accents
CARDINAL, SAND, GREY = "#8c1515", "#d2c295", "#b7b1aa"
CAT = {  # category -> (label, color); same palette as poster/make_poster_figure.py
    "gold": ("matches gold", CARDINAL),
    "extra": ("real rule, not in gold", "#0098db"),
    "duplicate": ("duplicate", "#e98300"),
    "off_target": ("not about our patient", "#a8a49c"),
}
SECTION_COLORS = {  # Stanford identity palette
    "Indications and Usage": "#620059", "Dosage and Administration": CARDINAL, "Dosage Forms and Strengths": "#007c92",
    "Contraindications": "#e98300", "Warnings and Precautions": "#0098db", "Drug Interactions": "#175e54",
    "Use in Specific Populations": "#7f7776", "Pediatric Use": "#b6a46b",
}
POSTER_FIGURE = ROOT / "poster/rule_extraction_poster.png"
DAILYMED_SHOT = ROOT / "poster/dailymed_intuniv_section2.png"

st.set_page_config(page_title="From Label to Verdict: demo", layout="wide")
st.markdown(f"""<style>
h2, h3 {{color: {CARDINAL};}}
.banner {{background: {CARDINAL}; color: white; padding: 1rem 1.4rem 0.8rem; border-radius: 4px 4px 0 0;}}
.banner h1 {{color: white; font-size: 1.7rem; line-height: 1.25; margin: 0; padding: 0;}}
.banner p {{color: #f3e9e9; margin: 0.2rem 0 0; font-style: italic;}}
.band {{height: 10px; background: {SAND}; border-radius: 0 0 4px 4px; margin-bottom: 0.8rem;}}
.chunk {{white-space: pre-wrap; font-size: 0.92rem; line-height: 1.5; padding: 0.8rem 1rem;
        border: 1px solid #ddd; border-radius: 6px; background: #fafafa; max-height: 520px; overflow-y: auto;}}
.chunk mark {{padding: 0 2px; border-radius: 3px; color: white;}}
.card {{border-left: 5px solid; padding: 0.4rem 0.8rem; margin-bottom: 0.5rem; background: #f7f6f3; border-radius: 4px;}}
.card small {{color: #555;}}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ data loading

@st.cache_data
def label_chunks():
    xml_path = CACHE / "intuniv_spl.xml"
    if not xml_path.exists():
        import label_to_rules as l2r
        CACHE.mkdir(exist_ok=True)
        xml_path.write_bytes(l2r.fetch_spl_bytes(SETID))
    meta, chunks = spl_sections.parse_spl(xml_path.read_bytes())
    import label_to_rules as l2r   # the old whole-label method's view of the same label
    meta["whole_label_sections"] = {k: len(v) for k, v in l2r.extract_sections(l2r.ET.fromstring(xml_path.read_bytes())).items()}
    return meta, [{"number": c.number, "title": c.title, "section": c.section_name, "text": c.text} for c in chunks]


def _pattern(quote: str):
    toks = re.findall(r"[A-Za-z0-9]+", quote or "")
    return re.compile(r"[^A-Za-z0-9]*".join(map(re.escape, toks)), re.I | re.S) if len(toks) >= 3 else None


@st.cache_data
def load_run(run: str):
    raw = json.loads((ROOT / f"runs/{run}.json").read_text())
    review = json.loads((ROOT / f"runs/{run}.matches.json").read_text())
    _, chunks = label_chunks()
    rules = []
    for r, raw_r in zip(load_rules(ROOT / f"runs/{run}.json"), raw["rules"]):
        rv = review["extracted"].get(r["id"], {})
        pat = _pattern(r["quote"])
        chunk = next((c["number"] for c in chunks if pat and pat.search(c["text"])), r["subsection"] or "?")
        rules.append({"id": r["id"], "type": r["rule_type"], "statement": r["statement"], "quote": r["quote"],
                      "chunk": chunk, "category": rv.get("category", "extra"), "gold_id": rv.get("gold_id"),
                      "duplicate_of": rv.get("duplicate_of"), "note": rv.get("note", ""),
                      "strength": raw_r.get("strength", ""), "checker": raw_r.get("checker", ""),
                      "numbers": numbers_summary(raw_r)})
    return raw, review, rules


@st.cache_data
def gold_rules():
    return {g["id"]: g for g in load_rules(GOLD_PATH)}


def numbers_summary(r: dict) -> str:
    """Short plain-English view of the numbers a checker can use."""
    out = []
    p = r.get("parameters") or {}
    if p.get("value") is not None:
        out.append(f"{p.get('operator', '')} {p['value']:g} {p.get('unit', '')}".strip())
    d = r.get("dose") or {}
    rng = d.get("dose_range") or {}
    if rng:
        lo, hi = rng.get("low"), rng.get("high")
        out.append(f"{lo['value']:g}–{hi['value']:g} {hi['unit']}" if lo and hi else
                   f"≤ {hi['value']:g} {hi['unit']}" if hi else f"≥ {lo['value']:g} {lo['unit']}")
    if d.get("max_dose_per_period"):
        q = d["max_dose_per_period"]["dose"]
        out.append(f"max {q['value']:g} {q['unit']}")
    if d.get("step"):
        s = d["step"]
        days = ("every " + "–".join(f"{x:g}" for x in (s.get("min_interval_days"), s.get("max_interval_days")) if x)
                + " days") if s.get("min_interval_days") else ""
        out.append(f"{s['direction']} ≤ {s['max_step']['value']:g} {s['max_step']['unit']} {days}".strip())
    if d.get("weight_bands"):
        out.append(f"{len(d['weight_bands'])} weight bands")
    if d.get("relative_to_recommended") is not None:
        out.append(f"× {d['relative_to_recommended']:g} recommended dose")
    pop = r.get("population") or {}
    if pop.get("age_min_years") is not None or pop.get("age_max_years") is not None:
        out.append(f"ages {pop.get('age_min_years', '')}–{pop.get('age_max_years', '')}".replace(".0", ""))
    m = r.get("monitoring") or {}
    if m:
        out.append(", ".join(x["name"] for x in m.get("measurements", [])) + " @ " +
                   ", ".join(t.replace("_", " ") for t in m.get("timing", [])))
    return "; ".join(out)


def highlight(text: str, rules: list[dict]) -> str:
    """Chunk text as HTML with each rule's source quote marked in its category color."""
    spans = []
    for r in rules:
        pat = _pattern(r["quote"])
        m = pat.search(text) if pat else None
        if m:
            spans.append((m.start(), m.end(), CAT[r["category"]][1], r["id"]))
    spans.sort()
    out, pos = [], 0
    for s, e, color, rid in spans:
        if s < pos:          # overlapping quotes: keep the first
            continue
        out.append(html.escape(text[pos:s]))
        out.append(f'<mark style="background:{color}" title="{html.escape(rid)}">{html.escape(text[s:e])}</mark>')
        pos = e
    out.append(html.escape(text[pos:]))
    return f'<div class="chunk">{"".join(out)}</div>'


def rule_card(r: dict):
    label, color = CAT[r["category"]]
    extra = []
    if r["gold_id"]:
        extra.append(f"gold: {r['gold_id']}")
    if r["duplicate_of"]:
        extra.append(f"duplicate of {r['duplicate_of']}")
    if r["note"]:
        extra.append(r["note"])
    meta = " · ".join(x for x in [r["type"], r["strength"], f"checked by {r['checker']}" if r["checker"] else ""] if x)
    nums = f"<br><small>numbers: {html.escape(r['numbers'])}</small>" if r["numbers"] else ""
    st.markdown(f'<div class="card" style="border-color:{color}"><b>{html.escape(r["statement"])}</b>'
                f'<br><small>{html.escape(meta)} — <span style="color:{color}">{label}</span>'
                f'{(" (" + html.escape("; ".join(extra)) + ")") if extra else ""}</small>{nums}</div>',
                unsafe_allow_html=True)


# ------------------------------------------------------------------ page

meta, chunks = label_chunks()
gold = gold_rules()
_, final_review, final_rules = load_run(FINAL)

st.markdown('<div class="banner"><h1>From Label to Verdict: An Agentic, SMT-Verified Pipeline for Pediatric '
            'Prescribing Concordance</h1>'
            '<p>Yannick Mofor, Coco Hernandez · CS 224V · Stanford Department of Computer Science</p>'
            '</div><div class="band"></div>', unsafe_allow_html=True)
t0, t1, t2, t3, t4, t5, t6 = st.tabs(["Abstract", "1. FDA label", "2. Chunking", "3. Chunk → rules",
                                      "4. Score vs gold", "5. Duplicates", "6. Verdict"])

# ---------------------------------------------------------- abstract
with t0:
    left, right = st.columns([1.6, 1])
    with left:
        st.subheader("Abstract")
        st.markdown(
            "Do pediatric prescribers follow the FDA label, and can we check it accountably? Nearly 1 in 5 pediatric "
            "visits include an off-label prescription, labels change about once a year, and checking concordance "
            "today takes manual chart review.\n\n"
            "We build an agentic pipeline that turns a drug's FDA label into machine-checkable rules and tests a "
            "patient's record against them. The label is split by section (SLIDERS-style chunking) and each rule is "
            "extracted into a typed schema with its exact source quote. An LLM reads the patient's notes into a "
            "medication and vitals timeline, and the Z3 solver decides each rule, so every deviation cites the facts "
            "behind it (VERDICT-style).\n\n"
            "On Intuniv, chunking with the typed schema found **16 of 17** gold rules versus **8 of 17** for the "
            "whole label in one request, at about **$0.04 per label**. On 20 real patients, the timeline + Z3 "
            "pipeline matched hand-judged verdicts **13 points** more often than a zero-shot LLM.")
    with right:
        st.subheader("Setup")
        st.markdown(
            f"- **Drug:** Intuniv (guanfacine ER), FDA label v{meta['label_version']} "
            f"({meta['label_effective_date']}) from DailyMed\n"
            "- **Model:** Gemini 3.1 Flash-Lite for rule extraction; SecureGPT for real patient notes\n"
            "- **Gold set:** 17 rules, the original 10-rule Intuniv table split into single checks, each tied to "
            "an exact label quote")
        st.subheader("In this demo")
        st.markdown(
            "1. **FDA label:** where the rules come from, and the headline result\n"
            "2. **Chunking:** where the label is cut\n"
            "3. **Chunk → rules:** what each chunk turned into\n"
            "4. **Score vs gold:** the 17-rule checklist\n"
            "5. **Duplicates:** why chunking repeats rules\n"
            "6. **Verdict:** checking a synthetic patient against the rules")

# ---------------------------------------------------------- 1. label
with t1:
    st.subheader("Where the rules come from")
    left, right = st.columns([1, 1.15])
    with left:
        if DAILYMED_SHOT.exists():
            st.image(str(DAILYMED_SHOT), caption="Intuniv label on DailyMed, §2 Dosage and Administration")
    with right:
        st.markdown(f"Every drug has an official FDA label. We download it as structured XML (SPL) from "
                    f"**DailyMed**, the NIH's public label site: [Intuniv on DailyMed]({DAILYMED}).")
        by_sec = pd.Series(meta["whole_label_sections"], name="chars").rename_axis("section")
        c1, c2 = st.columns(2)
        c1.metric("Label sections used", len(by_sec))
        c2.metric("Characters of label text", f"{by_sec.sum():,}")
        chart = alt.Chart(by_sec.reset_index()).mark_bar(cornerRadiusEnd=3).encode(
            x=alt.X("chars:Q", title="characters"), y=alt.Y("section:N", sort=None, title=None),
            color=alt.Color("section:N", scale=alt.Scale(domain=list(SECTION_COLORS),
                                                          range=list(SECTION_COLORS.values())), legend=None),
            tooltip=["section", "chars"]).properties(height=260)
        st.altair_chart(chart, use_container_width=True)
    st.subheader("Result: whole label vs. chunked + schema")
    if POSTER_FIGURE.exists():   # same figure as the poster (poster/make_poster_figure.py)
        st.image(str(POSTER_FIGURE), use_container_width=True)

# ---------------------------------------------------------- 2. chunking
with t2:
    st.subheader("Where we cut the label")
    st.markdown("Instead of one big request, we cut the label at its **numbered subsections** (2.1, 2.2, … 8.7) and "
                "send **one request per chunk**, similar to SLIDERS-style chunking. Each chunk keeps its section title.")
    rows = [{"method": "Before: 1 request", "chunk": "whole label", "section": "whole label",
             "chars": sum(meta["whole_label_sections"].values())}]
    rows += [{"method": f"After: {len(chunks)} requests", "chunk": c["number"], "section": c["section"],
              "chars": len(c["text"])} for c in chunks]
    df = pd.DataFrame(rows)
    domain = ["whole label"] + list(SECTION_COLORS)
    colors = [GREY] + list(SECTION_COLORS.values())
    bars = alt.Chart(df).mark_bar(stroke="white", strokeWidth=2).encode(
        y=alt.Y("method:N", title=None, sort=None), x=alt.X("sum(chars):Q", title="characters"),
        color=alt.Color("section:N", scale=alt.Scale(domain=domain, range=colors), title="label section"),
        order=alt.Order("chunk:N"), tooltip=["chunk", "section", "chars"]).properties(height=170)
    st.altair_chart(bars, use_container_width=True)

    a, b, c = st.columns(3)
    a.markdown("**Cut points**\n\nOne chunk per numbered subsection. Short unnumbered headings are folded into the "
               "chunk they belong to.")
    b.markdown("**Tables kept intact**\n\nTables become rows (`| 25 to 33.9 kg | 2 to 3 mg/day |`), so the "
               "weight-based dose table and its header are not lost.")
    c.markdown("**No cut-off**\n\nThe old method trimmed long sections at 40k characters. Each chunk now goes in "
               "full; Pediatric Use is sent once.")

    st.divider()
    pick = st.selectbox("Look inside a chunk", [f"{c['number']}  {c['title']}" for c in chunks], index=2)
    ch = chunks[[f"{c['number']}  {c['title']}" for c in chunks].index(pick)]
    st.caption(f"{ch['section']} · {len(ch['text']):,} characters · this exact text is what the model receives")
    st.markdown(f'<div class="chunk">{html.escape(ch["text"])}</div>', unsafe_allow_html=True)

# ---------------------------------------------------------- 3. chunk -> rules
with t3:
    st.subheader("What each chunk turned into")
    st.markdown("Chunked + typed schema: each chunk goes to the model on its own, and every rule comes back with its "
                "type, strength, checker, the numbers a solver can use, and an exact label quote.")
    counts = pd.DataFrame([{"chunk": r["chunk"], "category": CAT[r["category"]][0]} for r in final_rules])
    order = [c["number"] for c in chunks]
    st.altair_chart(alt.Chart(counts).mark_bar().encode(
        x=alt.X("chunk:N", sort=order, title="label chunk"), y=alt.Y("count():Q", title="rules"),
        color=alt.Color("category:N", scale=alt.Scale(domain=[v[0] for v in CAT.values()],
                                                      range=[v[1] for v in CAT.values()]), title=None),
        tooltip=["chunk", "category", "count()"]).properties(height=220), use_container_width=True)

    pick = st.selectbox("Pick a chunk", [f"{c['number']}  {c['title']}" for c in chunks], index=5, key="c3")
    ch = chunks[[f"{c['number']}  {c['title']}" for c in chunks].index(pick)]
    mine = [r for r in final_rules if r["chunk"] == ch["number"]]
    left, right = st.columns([1.1, 1])
    with left:
        st.markdown(f"**Label text, §{ch['number']}** (highlighted = quoted by a rule)")
        st.markdown(highlight(ch["text"], mine), unsafe_allow_html=True)
    with right:
        st.markdown(f"**{len(mine)} rule(s) extracted**")
        if not mine:
            st.write("No checkable rule in this chunk.")
        for r in mine:
            rule_card(r)
    st.caption("Every rule must quote the label word for word; the script checks that the quote is really there.")

# ---------------------------------------------------------- 4. score
with t4:
    st.subheader("Gold checklist: whole label vs. chunked + schema")
    reviews = {name: load_run(run)[1] for name, run in RUNS.items()}
    m = st.columns(len(RUNS) + 2)
    for col, (name, rv) in zip(m, reviews.items()):
        col.metric(name, f"{sum(v['status'] == 'matched' for v in rv['gold'].values())} / 17 gold rules")
    rows = []
    for gid in final_review["gold"]:
        row = {"gold rule": gold[gid]["statement"], "§": gold[gid]["subsection"]}
        for name, rv in reviews.items():
            row[name] = "✓" if rv["gold"][gid]["status"] == "matched" else "✗"
        row["note"] = final_review["gold"][gid].get("note", "")
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=640,
                 column_config={name: st.column_config.TextColumn(name, width="small") for name in RUNS})
    st.caption("Hand-checked against the 17-rule gold set (runs/*.matches.json).")

    with st.expander("Run the extraction live (Gemini via Hopscotch, about 1 min, ≈$0.04)"):
        st.write("Re-runs chunked extraction with the typed schema. The result is scored automatically "
                 "(not hand-checked), so its numbers can differ slightly from the checklist above.")
        if st.button("Run now"):
            out = ROOT / "runs/live_v2.json"
            cmd = [sys.executable, "label_to_rules.py", SETID, "--per-section", "--schema", "v2", "--provider",
                   "hopscotch", "--ingredient-rxcui", "40114", "--product-rxcuis",
                   "862006,862013,862019,862025,862010,862015,862021,862027", "-o", str(out)]
            with st.spinner("Extracting rules chunk by chunk…"):
                p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            st.code((p.stdout + p.stderr)[-1500:])
            if out.exists():
                subprocess.run([sys.executable, "score_rules.py", "--gold", str(GOLD_PATH), "--extracted", str(out),
                                "--auto", "0.55"], cwd=ROOT, capture_output=True, text=True)
                st.markdown((ROOT / "runs/live_v2.score.md").read_text().split("## Gold rules")[0])

# ---------------------------------------------------------- 5. duplicates
with t5:
    st.subheader("Why chunking creates duplicates")
    st.markdown("The label repeats itself on purpose: §2 says *what to do*, then §5 (Warnings) and §7 (Interactions) "
                "explain *why* and restate the instruction. Each chunk is read on its own, so the model makes the "
                "rule again. SLIDERS handles this with a **reconciliation** step; that is our next step.")
    by_id = {r["id"]: r for r in final_rules}
    dups = [r for r in final_rules if r["category"] == "duplicate"]
    st.metric("Duplicate rules (chunked + schema)", len(dups))
    for d in dups:
        o = by_id[d["duplicate_of"]]
        a, b = st.columns(2)
        for col, r in ((a, o), (b, d)):
            with col:
                ch = next(c for c in chunks if c["number"] == r["chunk"])
                st.markdown(f"**§{ch['number']} {ch['title'].split(' ', 1)[-1]}**")
                st.markdown(f'<div class="card" style="border-color:{CAT[r["category"]][1]}">'
                            f'“{html.escape(r["quote"])}”<br><small>{html.escape(r["id"])}</small></div>',
                            unsafe_allow_html=True)
        st.divider()

# ---------------------------------------------------------- 6. verdict
VERDICT_LABELS = [("deviation", "Deviation"), ("needs_clinician", "Needs clinician"), ("concordant", "Concordant"),
                  ("insufficient_information", "Not enough info"), ("not_applicable", "Not applicable")]
with t6:
    st.subheader("Verdict: checking a patient against the rules")
    st.markdown("The final rules feed the verdict step (VERDICT-style). An LLM reads the patient's notes into a "
                "medication and vitals timeline; **Z3** checks every rule that has numbers, and an LLM judges the rest. "
                "Each verdict cites the facts and notes behind it. Shown on **synthetic** Intuniv patients (no PHI); "
                "real notes run only through SecureGPT.")
    pid = st.radio("Synthetic patient", ["1", "2", "9"], horizontal=True)
    res_path = CACHE / f"patient{pid}_result.json"
    if st.button("Re-run this patient live (Gemini via Hopscotch, synthetic data only)"):
        with st.spinner("Reading notes, building timeline, checking rules…"):
            import concordance_pipeline as cp
            from demo_clients import HopscotchNotesClient, SYNTHETIC_PATH
            cp.SecureGPT = HopscotchNotesClient          # synthetic data only; real notes must use SecureGPT
            cp.CACHE_DIR = CACHE
            adapted = CACHE / "v2_rules_adapted.json"
            v2 = json.loads((ROOT / "runs/v2_persec.json").read_text())
            adapted.write_text(json.dumps({"rules": [cp.adapt_rule(r) for r in v2["rules"]], "label": v2.get("label", {})}))
            res = cp.run_patient(cp.load_notes(ROOT / SYNTHETIC_PATH), pid, use_cache=False,
                                 rules_override=str(adapted))
            res_path.write_text(json.dumps(res))
    if not res_path.exists():
        st.warning("No saved result for this patient yet; press the button above.")
    else:
        res = json.loads(res_path.read_text())
        s = res["summary"]
        st.caption(f"Index medication: {res['index_medication']['concept_name']} · "
                   f"{s['n_solver']} rules checked by Z3, {s['n_llm']} by the LLM")
        k = st.columns(len(VERDICT_LABELS))
        for col, (key, label) in zip(k, VERDICT_LABELS):
            col.metric(label, s[key])

        st.markdown("**Rule verdicts**")
        rank = {key: i for i, (key, _) in enumerate(VERDICT_LABELS)}
        vt = pd.DataFrame(res["verdicts"])
        vt["checked by"] = vt["source"].map({"solver": "Z3", "llm": "LLM"}).fillna(vt["source"])
        vt["facts"] = vt["decisive_facts"].apply(lambda f: "; ".join(f) if isinstance(f, list) else "")
        vt = vt.assign(_r=vt["verdict"].map(rank)).sort_values(["_r", "section"])
        show_na = st.toggle("Show rules that don't apply to this patient", value=False)
        if not show_na:
            vt = vt[vt["verdict"] != "not_applicable"]
        st.dataframe(vt[["verdict", "checked by", "section", "rule", "reason", "facts"]], hide_index=True,
                     width="stretch", height=420)

        with st.expander("Timeline read from the notes"):
            cols = ["note_date", "age_at_visit", "visit_type", "target_drug_daily_dose_mg", "dose_action", "weight_kg",
                    "sbp", "dbp", "hr"]
            tl = pd.DataFrame(res["timeline"])
            st.dataframe(tl[[c for c in cols if c in tl.columns]], hide_index=True, width="stretch")
