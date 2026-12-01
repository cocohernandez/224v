#!/usr/bin/env python3
"""
concordance_pipeline.py — FDA-label concordance check for one patient, end to end.

    patient id
      -> index medication (from the notes table)
      -> FDA label on DailyMed -> checkable rules          (partner's label_to_rules.py, Gemini; public data)
      -> medication + vitals timeline from the notes      (SecureGPT; PHI stays inside Stanford)
      -> data-validity checks + Z3 rule checks            (deterministic)
      -> LLM verdict only for rules the solver can't formalize
      -> one JSON-serializable result (verdicts, deviations, timeline, evidence)

Use from Python (e.g. a Streamlit / Flask front end):

    from concordance_pipeline import load_notes, list_patients, run_patient
    df = load_notes("ADHD_IDD_annotation_set_notes_vYM.xlsx")
    result = run_patient(df, 30624816, progress=print)
    result["deviations"]          # list of rule verdicts with verdict == "deviation"

Command line:

    python concordance_pipeline.py notes.xlsx 30624816 -o result.json
    python concordance_pipeline.py --sample -o sample_result.json     # fake result, no API calls, for UI work

Needs: pandas, requests, pydantic, z3-solver, openpyxl, google-genai (for label_to_rules.py).
Environment: SECUREGPT_API_KEY (Stanford Medicine VPN required); GEMINI_API_KEY for label extraction
(or run label_to_rules with --provider hopscotch settings in .env). label_to_rules.py (and spl_sections.py for
per-section mode) must be in the same folder. See concordance_pipeline_README.txt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import pandas as pd
import requests
from z3 import And, Bool, Real, RealVal, Solver, sat, unsat

# ============================================================================ configuration

HUB = "https://aihubapi.stanfordhealthcare.org"
NOTES_MODEL_ID = "google/gemini-4-argon"                                     # model that reads patient notes (PHI)
NOTES_MODEL_URL = f"{HUB}/gcp-vertex-ai/endpoints/openapi/chat/completions"
TIMELINE_EFFORT = "low"            # extraction is reading, not reasoning
FALLBACK_EFFORT = "medium"         # LLM verdicts for rules the solver can't check

LABEL_MODEL = "gemini-3.1-flash-lite"   # label -> rules (public label text only); passed to label_to_rules.py
LABEL_MODE = "per_section"              # "per_section" (needs spl_sections.py) or "whole_label"
LABEL_SCHEMA = "v2"                     # "v2" = rules_schema.py (grounded: weight bands, strength, LOINC); needs per_section.
                                        # Falls back to "v1" automatically if rules_schema.py / spl_sections.py are missing.
RXNAV = "https://rxnav.nlm.nih.gov/REST/rxcui.json"   # public RxNorm lookup for ingredient RxCUIs (v2 needs one)
KNOWN_RXCUI = {"guanfacine": "40114"}   # pinned; others are looked up on RxNav and cached

CACHE_DIR = Path("concordance_cache")   # rules per label, timelines per patient, fallback verdicts
REMOTE_FOLLOWUP_DAYS = 45               # remote visit: vitals may come from the next in-person visit within this window
CARRY_FORWARD_WEIGHT_REMOTE = True      # remote visit: reuse the last reliable in-person weight (flagged)
PLAUSIBILITY = [("hr", 40, 200), ("sbp", 60, 200), ("dbp", 30, 130), ("weight_kg", 8, 150), ("bmi", 10, 50)]

REQUIRED_COLUMNS = ["person_id", "note_id", "note_date", "note_text", "index_drug_concept_name"]
OPTIONAL_COLUMNS = ["age_at_visit", "visit_modality", "note_type", "note_role", "prescription_index_date"]
VERDICTS = ["concordant", "deviation", "needs_clinician", "not_applicable", "insufficient_information"]
# needs_clinician = care falls outside a rule whose label strength is "consider" or "not_established"
# (e.g. "doses above 4 mg/day have not been evaluated") -> worth a look, not a deviation

# ---------------------------------------------------------------------------- medication registry
# ingredient + formulation -> which DailyMed label to use. A pinned set ID always wins; otherwise the label
# is looked up by name (a bracketed brand in the concept name, e.g. "[Concerta]", is tried first).
# VERIFY each set ID on dailymed.nlm.nih.gov before the demo and pin it here.
REGISTRY = {
    ("guanfacine", "ER"):         {"label": "Intuniv", "setid": "b972af81-3a37-40be-9fe1-3ddf59852528"},
    ("guanfacine", "IR"):         {"label": "guanfacine hydrochloride tablets", "setid": None},
    ("clonidine", "ER"):          {"label": "clonidine hydrochloride extended-release", "setid": None},
    ("clonidine", "IR"):          {"label": "clonidine hydrochloride tablets", "setid": None},
    ("methylphenidate", "ER"):    {"label": "Concerta", "setid": None},
    ("methylphenidate", "IR"):    {"label": "Ritalin", "setid": None},
    ("dexmethylphenidate", "ER"): {"label": "Focalin XR", "setid": None},
    ("dexmethylphenidate", "IR"): {"label": "Focalin", "setid": None},
    ("lisdexamfetamine", "ER"):   {"label": "Vyvanse", "setid": None},
    ("amphetamine salts", "ER"):  {"label": "Adderall XR", "setid": None},
    ("amphetamine salts", "IR"):  {"label": "Adderall", "setid": None},
    ("dextroamphetamine", "ER"):  {"label": "dextroamphetamine sulfate extended-release", "setid": None},
    ("dextroamphetamine", "IR"):  {"label": "Zenzedi", "setid": None},
}
SYNONYMS = {
    "guanfacine": ["guanfacine", "Intuniv", "Tenex"],
    "clonidine": ["clonidine", "Kapvay", "Catapres"],
    "methylphenidate": ["methylphenidate", "Concerta", "Ritalin", "Metadate", "Quillivant", "Quillichew", "Jornay", "Aptensio", "Daytrana"],
    "dexmethylphenidate": ["dexmethylphenidate", "Focalin"],
    "lisdexamfetamine": ["lisdexamfetamine", "Vyvanse"],
    "amphetamine salts": ["mixed amphetamine salts", "Adderall", "Mydayis"],
    "dextroamphetamine": ["dextroamphetamine", "Dexedrine", "Zenzedi", "ProCentra"],
}
ER_WORDS = re.compile(r"extended|24 ?hr|12 ?hr|\bER\b|\bXR\b|\bLA\b|\bCD\b|\bSR\b|intuniv|concerta|vyvanse|kapvay|"
                      r"focalin xr|adderall xr|mydayis|jornay|aptensio|quilli|daytrana|lisdexamfetamine", re.I)


def _progress_noop(stage: str, message: str) -> None:
    pass


# ============================================================================ data loading

def load_notes(path_or_df) -> pd.DataFrame:
    """Read the notes table (xlsx/csv path or a DataFrame) and check the columns the pipeline needs."""
    if isinstance(path_or_df, pd.DataFrame):
        df = path_or_df.copy()
    elif hasattr(path_or_df, "read"):   # uploaded file object (e.g. Streamlit file_uploader)
        name = getattr(path_or_df, "name", "")
        df = pd.read_csv(path_or_df) if str(name).lower().endswith(".csv") else pd.read_excel(path_or_df)
    else:
        p = Path(path_or_df)
        df = pd.read_csv(p) if p.suffix.lower() == ".csv" else pd.read_excel(p)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"notes table is missing required columns: {missing}")
    df["person_id"] = df["person_id"].astype(str).str.replace(r"\.0$", "", regex=True)
    df["note_date"] = pd.to_datetime(df["note_date"], errors="coerce")
    return df


def list_patients(df: pd.DataFrame) -> pd.DataFrame:
    """One row per patient: id, index medication, ingredient, formulation, number of notes (for a picker)."""
    rows = []
    for pid, g in df.groupby("person_id"):
        concept = _index_concept(g)
        ing, form = parse_medication(concept)
        rows.append({"person_id": pid, "index_medication": concept, "ingredient": ing, "formulation": form,
                     "n_notes": int(g["note_id"].nunique()), "supported": (ing, form) in REGISTRY})
    return pd.DataFrame(rows).sort_values(["supported", "ingredient", "person_id"], ascending=[False, True, True])


# ============================================================================ step 1: index medication

def _index_concept(g: pd.DataFrame) -> Optional[str]:
    g = g.sort_values("note_date")
    if "note_role" in g.columns:
        idx = g[g["note_role"].astype(str).str.strip().str.lower().eq("index_note")]
        if len(idx) and idx["index_drug_concept_name"].notna().any():
            return str(idx["index_drug_concept_name"].dropna().iloc[0])
    vals = g["index_drug_concept_name"].dropna()
    return str(vals.iloc[0]) if len(vals) else None


def parse_medication(concept: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """'24 HR guanfacine 1 MG Extended Release Oral Tablet [Intuniv]' -> ('guanfacine', 'ER')."""
    if not concept:
        return None, None
    c = concept.lower()
    if "lisdexamfetamine" in c:
        ing = "lisdexamfetamine"
    elif "dexmethylphenidate" in c:
        ing = "dexmethylphenidate"
    elif "methylphenidate" in c:
        ing = "methylphenidate"
    elif "amphetamine aspartate" in c or "amphetamine sulfate" in c or "adderall" in c or "mydayis" in c:
        ing = "amphetamine salts"
    elif "dextroamphetamine" in c:
        ing = "dextroamphetamine"
    elif "amphetamine" in c:
        ing = "amphetamine salts"
    elif "guanfacine" in c or "intuniv" in c:
        ing = "guanfacine"
    elif "clonidine" in c or "kapvay" in c:
        ing = "clonidine"
    else:
        return None, None
    return ing, ("ER" if ER_WORDS.search(concept) else "IR")


def identify_index_medication(df: pd.DataFrame, person_id) -> dict:
    pid = str(person_id)
    g = df[df["person_id"] == pid]
    if g.empty:
        raise ValueError(f"no notes for patient {pid}")
    concept = _index_concept(g)
    distinct = sorted({str(x) for x in g["index_drug_concept_name"].dropna()})
    ing, form = parse_medication(concept)
    if ing is None:
        raise ValueError(f"patient {pid}: index medication {concept!r} is not a supported ADHD medication")
    reg = REGISTRY.get((ing, form))
    if reg is None:
        raise ValueError(f"patient {pid}: no label configured for {ing} {form} — add it to REGISTRY")
    brand = re.search(r"\[([^\]]+)\]", concept or "")
    label_query = reg["label"] if reg["setid"] else (brand.group(1) if brand else reg["label"])
    return {"concept_name": concept, "all_index_values": distinct, "ingredient": ing, "formulation": form,
            "label_query": label_query, "pinned_setid": reg["setid"]}


def drug_config(med: dict) -> dict:
    """Describes the target drug to the timeline extractor."""
    ing = med["ingredient"]
    return {"name": ing, "synonyms": SYNONYMS.get(ing, [ing]),
            "formulations": {"ER": ["extended-release", "ER", "XR", "LA", "24 HR"], "IR": ["immediate-release", "IR"]}}


# ============================================================================ step 2: label -> rules

def _import_label_to_rules():
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import label_to_rules as l2r   # partner's module
    return l2r


def _label_mode() -> tuple[str, str]:
    """(mode, schema) actually usable given which of the partner's files are present."""
    import importlib.util
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    def _has(name):
        if name in sys.modules:
            return True
        try:
            return importlib.util.find_spec(name) is not None
        except (ValueError, ImportError):
            return False
    has_sections, has_v2 = _has("spl_sections"), _has("rules_schema")
    mode = LABEL_MODE if (LABEL_MODE == "whole_label" or has_sections) else "whole_label"
    schema = "v2" if (LABEL_SCHEMA == "v2" and mode == "per_section" and has_v2) else "v1"
    return mode, schema


def ingredient_rxcui(name: str) -> Optional[str]:
    """RxNorm ingredient RxCUI (needed by schema v2). Pinned values first, then RxNav, cached on disk."""
    if name in KNOWN_RXCUI:
        return KNOWN_RXCUI[name]
    cache = CACHE_DIR / "rxcui.json"
    known = json.loads(cache.read_text()) if cache.exists() else {}
    if name not in known:
        try:
            r = requests.get(RXNAV, params={"name": name, "search": 0}, timeout=20)
            ids = (r.json().get("idGroup") or {}).get("rxnormId") or []
            known[name] = ids[0] if ids else None
        except Exception:
            known[name] = None
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(known))
    return known[name]


def get_rules(med: dict, progress: Callable = _progress_noop, use_cache: bool = True,
              rules_override: Optional[str] = None) -> dict:
    """Returns {"rules": [matcher-format rules], "label": {...}, "source": ..., "stats": {...}}."""
    if rules_override:   # e.g. the hand-built gold JSON, for comparison
        data = json.loads(Path(rules_override).read_text())
        rules = data["rules"] if isinstance(data, dict) else data
        progress("rules", f"using rule file {rules_override} ({len(rules)} rules)")
        return {"rules": rules, "label": data.get("label", {}) if isinstance(data, dict) else {},
                "source": f"file:{rules_override}", "stats": {"n_rules": len(rules)}}

    l2r = _import_label_to_rules()
    if med["pinned_setid"]:
        setid = med["pinned_setid"]
    else:
        progress("rules", f"looking up the '{med['label_query']}' label on DailyMed")
        setid = l2r.resolve_setid(med["label_query"], "name")
    mode, schema = _label_mode()
    cache = CACHE_DIR / "rules" / f"{setid}_{mode}_{schema}.json"
    if use_cache and cache.exists():
        progress("rules", f"loaded cached rules for label {setid}")
        raw = json.loads(cache.read_text())
    else:
        progress("rules", "downloading the label from DailyMed")
        xml = l2r.fetch_spl_bytes(setid)
        root = l2r.ET.fromstring(xml)
        usage = l2r.Usage()
        if mode == "per_section":
            from spl_sections import parse_spl
            meta, chunks = parse_spl(xml)
            sections = {f"{c.number} {c.title}": c.text for c in chunks}
            l2r.FAILED_SECTIONS.clear()
            progress("rules", f"extracting rules from {len(chunks)} label subsections (Gemini)")
            rx_name = "amphetamine" if med["ingredient"] == "amphetamine salts" else med["ingredient"]
            args = Namespace(vertex=False, schema=schema, model=LABEL_MODEL, id_prefix=med["ingredient"][:4].upper(),
                             drug_label=f"{med['ingredient']} {med['formulation']}",
                             ingredient_rxcui=ingredient_rxcui(rx_name) if schema == "v2" else None,
                             ingredient_name=rx_name, product_rxcuis=[])
            raw = l2r.extract_rules_per_section(chunks, meta, args, usage)
        else:
            sections = l2r.extract_sections(root)
            progress("rules", f"extracting rules from {len(sections)} label sections (Gemini)")
            raw = l2r.extract_rules(sections, LABEL_MODEL, False, usage)
        l2r.verify_quotes(raw, sections)
        raw["label"] = l2r.label_metadata(root, setid)
        raw["run"] = {"calls": usage.calls, "input_tokens": usage.inp, "output_tokens": usage.out + usage.think}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(raw, indent=2))
    rules = [adapt_rule(r) for r in raw["rules"]]
    raw_schema = "v2" if any("provenance" in r for r in raw["rules"]) else "v1"
    n_code = sum(r["checker"] == "code" for r in rules)
    progress("rules", f"{len(rules)} rules ({n_code} checkable by the solver)")
    return {"rules": rules, "label": raw.get("label", {}), "source": f"extracted (schema {raw_schema})",
            "stats": {"n_rules": len(rules), "n_solver_checkable": n_code,
                      "n_quote_verified": sum(bool(r.get("quote_verified")) for r in rules),
                      "failed_sections": raw.get("failed_sections", [])}}


# ---------------------------------------------------------------------------- v1 rule -> matcher format

def _unit(u: Optional[str]) -> str:
    u = (u or "").lower().replace(" ", "").replace("perday", "/d").replace("/day", "/d")
    if "kg" in u:
        return "mg/kg/d"
    return "mg/d" if u.startswith("mg") else u


def _timings(text: str) -> list[str]:
    t = text.lower()
    out = []
    if re.search(r"before|prior to|baseline|initiat", t): out.append("before_start")
    if re.search(r"increase|titrat", t): out.append("after_each_increase")
    if re.search(r"taper|reduc|decreas", t): out.append("during_dose_reduction")
    if re.search(r"discontinu|stopp", t): out.append("at_discontinuation")
    return out


def _daily_range(dose: dict) -> dict:
    """v2 doses may be per administration ('mg' + frequency_per_day) or a maxDosePerPeriod; checkers want mg/d."""
    dose = json.loads(json.dumps(dose or {}))
    dose.setdefault("weight_bands", [])
    freq = dose.get("frequency_per_day")
    rng = dose.get("dose_range")
    if rng and freq:
        for k in ("low", "high"):
            q = rng.get(k)
            if q and q.get("unit") == "mg":
                rng[k] = {"value": q["value"] * freq, "unit": "mg/d"}
    mdp = dose.get("max_dose_per_period")
    if mdp and not (rng and rng.get("high")):
        q, days = mdp["dose"], mdp.get("period_days") or 1
        if "kg" not in q.get("unit", ""):
            dose["dose_range"] = {**(rng or {}), "high": {"value": q["value"] / days, "unit": "mg/d"}}
    return dose


def _adapt_v2(r: dict) -> dict:
    prov = r.get("provenance") or {}
    rtype = r.get("rule_type")
    values = {"dose": _daily_range(r.get("dose")), "population": r.get("population") or {}}
    if r.get("monitoring"):
        values["monitoring"] = r["monitoring"]
    if r.get("interaction"):
        values["interaction"] = r["interaction"]
    checker = "code" if (r.get("checker") == "code" and rtype in CHECKER_TYPES) else "llm"
    return {"id": r.get("rule_id"), "type": rtype, "rule": r.get("statement", ""),
            "label_quote": prov.get("source_quote", ""), "section": prov.get("label_subsection", ""),
            "strength": r.get("strength", "unspecified"), "quote_verified": prov.get("quote_verified"),
            "checker": checker, "values": values, "original": r}


def adapt_rule(r: dict) -> dict:
    """Partner's v1 schema (id, rule_type, population, parameters, source_quote...) -> the gold format the
    checkers read (id, type, checker, values{dose, population, monitoring}). Anything that can't be expressed
    numerically becomes checker='llm' and is judged by the LLM fallback."""
    if "values" in r and "type" in r:   # already matcher format (gold JSON)
        return r
    if "provenance" in r:               # schema v2 (rules_schema.py): same building blocks as the gold format
        return _adapt_v2(r)
    p, pop = r.get("parameters") or {}, r.get("population") or {}
    rtype, val, unit = r.get("rule_type"), p.get("value"), _unit(p.get("unit"))
    population = {k2: pop[k1] for k1, k2 in [("age_min", "age_min_years"), ("age_max", "age_max_years")] if pop.get(k1) is not None}
    if pop.get("other"):   # e.g. "adjunctive to a stimulant": needs co-medication judgment -> LLM
        population["concurrent_therapy"] = [{"description": pop["other"], "present": True}]
    values, mtype = {}, None
    if rtype == "min_age" and val is not None:
        mtype, values = "min_age", {"population": {"age_min_years": val / 12 if "month" in str(p.get("unit")) else val}}
    elif rtype == "max_age" and val is not None:
        mtype, values = "max_age", {"population": {"age_max_years": val / 12 if "month" in str(p.get("unit")) else val}}
    elif rtype in ("start_dose", "dose_max") and val is not None:
        op = p.get("operator") or ("<=" if rtype == "dose_max" else "==")
        lo = val if op in ("==", ">=", ">") else (0 if rtype == "start_dose" else None)
        hi = val if op in ("==", "<=", "<") else None
        rng = {k: {"value": v, "unit": unit} for k, v in (("low", lo), ("high", hi)) if v is not None}
        mtype = rtype
        values = {"dose": {"dose_range": rng, "weight_bands": []}, "population": population}
    elif rtype in ("titration_step", "taper_required") and val is not None:
        mtype = rtype
        values = {"dose": {"step": {"direction": "increase" if rtype == "titration_step" else "decrease",
                                    "max_step": {"value": val, "unit": "mg"},
                                    "min_interval_days": p.get("interval_days")}, "weight_bands": []}}
    elif rtype == "required_monitoring":
        text = " ".join([r.get("description", ""), p.get("value_text") or "", " ".join(p.get("items") or [])])
        names = [n for n, k in [("Systolic blood pressure", "blood pressure"), ("Diastolic blood pressure", "blood pressure"),
                                ("Heart rate", "heart rate"), ("Heart rate", "pulse")] if k in text.lower()]
        timing = _timings(text)
        if names and timing:
            mtype = "required_monitoring"
            values = {"monitoring": {"measurements": [{"name": n} for n in dict.fromkeys(names)], "timing": timing},
                      "population": population}
    return {"id": r.get("id") or r.get("rule_id"), "type": mtype or rtype, "rule": r.get("description", ""),
            "label_quote": r.get("source_quote", ""), "section": r.get("label_subsection") or r.get("source_section", ""),
            "strength": r.get("strength", "unspecified"), "quote_verified": r.get("quote_verified"),
            "checker": "code" if mtype in CHECKER_TYPES else "llm", "values": values, "original": r}


# ============================================================================ SecureGPT client (PHI)

class SecureGPT:
    def __init__(self, api_key: Optional[str] = None, model_id: str = NOTES_MODEL_ID, url: str = NOTES_MODEL_URL):
        self.api_key = api_key or os.environ.get("SECUREGPT_API_KEY")
        if not self.api_key:
            raise RuntimeError("Set SECUREGPT_API_KEY (and connect to the Stanford Medicine VPN).")
        self.model_id, self.url = model_id, url

    def _post(self, payload, retries=4):
        headers = {"api-key": self.api_key, "Content-Type": "application/json"}
        for attempt in range(retries + 1):
            try:
                resp = requests.post(self.url, headers=headers, json=payload, timeout=(15, 600))
                if resp.ok:
                    return resp.json()
                if not (resp.status_code == 429 or resp.status_code >= 500) or attempt == retries:
                    raise RuntimeError(f"API error {resp.status_code}: {resp.text[:300]}")
            except requests.ConnectTimeout:
                raise RuntimeError("Can't reach aihubapi.stanfordhealthcare.org — connect to the Stanford Medicine VPN.") from None
            except (requests.ReadTimeout, requests.ConnectionError):
                if attempt == retries:
                    raise
            time.sleep(2 ** (attempt + 1))

    def json_call(self, prompt: str, schema: dict, name: str, effort: str) -> dict:
        body = self._post({"model": self.model_id, "messages": [{"role": "user", "content": prompt}],
                           "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
                           "reasoning_effort": effort})
        text = body["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0) if m else text)


# ============================================================================ step 3: timeline extraction

def _timeline_schema(drug):
    forms = list(drug["formulations"]) + ["unknown"]
    num = {"type": ["number", "null"]}
    return {"type": "object", "properties": {"events": {"type": "array", "items": {
        "type": "object",
        "properties": {"note_id": {"type": "integer"},
                       "visit_type": {"type": "string", "enum": ["in_person", "telehealth", "phone", "unknown"]},
                       "weight_kg": num, "height_cm": num, "sbp": num, "dbp": num, "hr": num,
                       "target_drug_daily_dose_mg": num,
                       "formulation": {"type": "string", "enum": forms},
                       "dose_action": {"type": "string", "enum": ["start", "increase", "decrease", "continue", "stop", "none"]},
                       "co_medications": {"type": "array", "items": {"type": "string"}},
                       "evidence": {"type": "string"}},
        "required": ["note_id", "visit_type", "weight_kg", "height_cm", "sbp", "dbp", "hr", "target_drug_daily_dose_mg",
                     "formulation", "dose_action", "co_medications", "evidence"],
        "additionalProperties": False}}}, "required": ["events"], "additionalProperties": False}


def _timeline_prompt(drug, notes_text):
    forms = "; ".join(f"{k} = {', '.join(v)}" for k, v in drug["formulations"].items())
    return f"""You are extracting a medication-and-vitals timeline from a patient's clinical notes.
TARGET DRUG: {drug['name']} (also written as: {', '.join(drug['synonyms'])}).
Return exactly ONE event per note_id below. Use ONLY what that note states; use null when a value is not stated in that note.
- visit_type: in_person, telehealth (video), phone, or unknown — as described in the note.
- weight_kg (convert lb x 0.4536), height_cm (convert in x 2.54), sbp/dbp/hr: values MEASURED at this visit, not historical.
- target_drug_daily_dose_mg: total daily dose of the target drug in effect after this visit (0 if stopped).
- formulation: {forms}; otherwise unknown.
- dose_action: start / increase / decrease / continue / stop of the target drug relative to its previous dose; none if not addressed.
- co_medications: other medications the patient is taking per this note (names only).
- evidence: the exact sentence(s) supporting the dose, visit type and vitals, copied word for word.

=== NOTES ===
{notes_text}"""


def _notes_text(g: pd.DataFrame, with_metadata: bool) -> str:
    parts = []
    for r in g.sort_values(["note_date", "note_id"]).itertuples():
        hdr = f"--- note_id {int(r.note_id)}"
        if with_metadata:
            if pd.notna(r.note_date):
                hdr += f" | date {pd.Timestamp(r.note_date).date()}"
            age = getattr(r, "age_at_visit", None)
            if age is not None and pd.notna(age):
                hdr += f" | age {float(age):.1f} y"
        parts.append(f"{hdr}\n{str(r.note_text).strip()}")
    return "\n\n".join(parts)


def extract_timeline(df, person_id, drug, client: SecureGPT, use_cache=True, progress=_progress_noop) -> pd.DataFrame:
    pid = str(person_id)
    g = df[df["person_id"] == pid]
    cache = CACHE_DIR / "timelines" / f"{pid}_{drug['name'].replace(' ', '_')}.json"
    if use_cache and cache.exists():
        progress("timeline", "loaded cached timeline")
        tl = pd.DataFrame(json.loads(cache.read_text()))
    else:
        progress("timeline", f"reading {g['note_id'].nunique()} notes (SecureGPT)")
        out = client.json_call(_timeline_prompt(drug, _notes_text(g, with_metadata=False)),
                               _timeline_schema(drug), "timeline", TIMELINE_EFFORT)
        tl = pd.DataFrame(out["events"])
        meta = g[[c for c in ["note_id", "note_date", "age_at_visit", "visit_modality", "note_type"] if c in g.columns]]
        meta = meta.drop_duplicates("note_id").assign(note_id=lambda m: m["note_id"].astype(int))
        tl = tl.merge(meta, on="note_id", how="left")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(tl.to_json(orient="records", date_format="iso"))
    tl["note_date"] = pd.to_datetime(tl["note_date"])
    if "age_at_visit" not in tl:
        tl["age_at_visit"] = float("nan")
    return tl.sort_values(["note_date", "note_id"]).reset_index(drop=True)


REMOTE_WORDS = re.compile(r"tele|video|virtual|phone|telephone|no matching", re.I)


def mark_remote(tl: pd.DataFrame) -> pd.DataFrame:
    structured = tl.get("visit_modality", pd.Series("", index=tl.index)).astype(str) + " " + \
                 tl.get("note_type", pd.Series("", index=tl.index)).astype(str)
    tl["remote"] = tl["visit_type"].isin(["telehealth", "phone"]) | structured.str.contains(REMOTE_WORDS)
    return tl


# ============================================================================ step 4: data validity (Z3)

def z3_check(rule_label, facts, build):
    """facts: {name: value}; build(vars) -> z3 constraint. Returns (satisfied, unsat_core)."""
    s = Solver()
    names = list(facts)
    v = [Real(k) for k in names]
    for k, var in zip(names, v):
        s.assert_and_track(var == RealVal(str(round(float(facts[k]), 4))), Bool(f"fact {k}={round(float(facts[k]), 2)}"))
    s.assert_and_track(build(v), Bool(f"rule {rule_label}"))
    res = s.check()
    return res == sat, ([str(c) for c in s.unsat_core()] if res == unsat else [])


def consistency_check(tl: pd.DataFrame):
    tl = tl.copy()
    tl["bmi"] = tl["weight_kg"] / (tl["height_cm"] / 100) ** 2
    tl["unreliable"] = [[] for _ in range(len(tl))]
    issues = []
    for i, r in tl.iterrows():
        if r["remote"] and any(pd.notna(r[f]) for f in ("sbp", "dbp", "hr")):
            issues.append({"note_id": int(r.note_id), "check": "vitals at remote visit (likely copied forward)", "core": ["remote visit"]})
            tl.at[i, "unreliable"] = tl.at[i, "unreliable"] + ["sbp", "dbp", "hr"]
        for f, lo, hi in PLAUSIBILITY:
            if pd.notna(r[f]):
                ok, core = z3_check(f"{lo}<{f}<{hi}", {f"n{r.note_id}_{f}": r[f]},
                                    lambda v, lo=lo, hi=hi: And(v[0] > lo, v[0] < hi))
                if not ok:
                    issues.append({"note_id": int(r.note_id), "check": f"{f} plausible", "core": core})
                    tl.at[i, "unreliable"] = tl.at[i, "unreliable"] + ([f] if f != "bmi" else ["weight_kg", "height_cm"])
    prev = None
    for i, b in tl.iterrows():
        if pd.isna(b.weight_kg) or "weight_kg" in tl.at[i, "unreliable"]:
            continue
        if prev is not None:
            ok, core = z3_check("0.8*w_prev <= w <= 1.5*w_prev",
                                {f"n{prev.note_id}_weight": prev.weight_kg, f"n{b.note_id}_weight": b.weight_kg},
                                lambda v: And(v[1] >= 0.8 * v[0], v[1] <= 1.5 * v[0]))
            if not ok:
                issues.append({"note_id": int(b.note_id), "check": "weight trajectory", "core": core})
                tl.at[i, "unreliable"] = tl.at[i, "unreliable"] + ["weight_kg"]
                continue
        prev = b
    for i, r in tl.iterrows():
        for f in set(r["unreliable"]):
            tl.at[i, f] = None
    tl["weight_source"] = tl["weight_kg"].notna().map({True: "measured", False: None})
    if CARRY_FORWARD_WEIGHT_REMOTE:
        last = None
        for i, r in tl.iterrows():
            if pd.notna(r["weight_kg"]) and not r["remote"]:
                last = (r["weight_kg"], r["note_id"])
            elif r["remote"] and pd.isna(r["weight_kg"]) and last:
                tl.at[i, "weight_kg"] = last[0]
                tl.at[i, "weight_source"] = f"carried from note {last[1]} (remote visit)"
    return tl, issues


# ============================================================================ step 5: rule checks (Z3)

MEAS_MAP = {"systolic": "sbp", "diastolic": "dbp", "heart rate": "hr", "pulse": "hr"}


def _v(rule, verdict, reason, core=(), notes=(), source="solver"):
    return {"rule_id": rule["id"], "type": rule.get("type"), "verdict": verdict, "reason": reason,
            "decisive_facts": list(core), "note_ids": [int(n) for n in notes], "source": source}


def _dose(tl):
    return tl[tl["target_drug_daily_dose_mg"].notna()]


def _range(vals):
    dr = (vals.get("dose") or {}).get("dose_range") or {}
    lo, hi = dr.get("low"), dr.get("high")
    return (lo or {}).get("value"), (hi or {}).get("value"), ((lo or hi) or {}).get("unit", "mg/d")


def _age_ok(r, pop):
    a = r.get("age_at_visit")
    if pd.isna(a):
        return None
    return (pop.get("age_min_years") is None or a >= pop["age_min_years"]) and \
           (pop.get("age_max_years") is None or a <= pop["age_max_years"])


def chk_age(rule, tl, bound):
    pop = rule["values"]["population"]
    lim = pop["age_min_years"] if bound == "min" else pop["age_max_years"]
    dosed = _dose(tl)[_dose(tl)["target_drug_daily_dose_mg"] > 0]
    if dosed.empty or dosed["age_at_visit"].isna().all():
        return _v(rule, "insufficient_information", "no age recorded at dosed visits")
    for r in dosed.dropna(subset=["age_at_visit"]).itertuples():
        ok, core = z3_check(f"age{'>=' if bound == 'min' else '<='}{lim}", {f"n{r.note_id}_age": r.age_at_visit},
                            (lambda v: v[0] >= lim) if bound == "min" else (lambda v: v[0] <= lim))
        if not ok:
            return _v(rule, "deviation", f"dosed at age {r.age_at_visit:.1f}", core, [r.note_id])
    return _v(rule, "concordant", f"all dosed visits at age {'>=' if bound == 'min' else '<='} {lim}")


def chk_start_dose(rule, tl):
    if (rule["values"].get("population") or {}).get("concurrent_therapy"):
        return None
    d = _dose(tl)
    starts = d[d["dose_action"] == "start"]
    if starts.empty:
        return _v(rule, "insufficient_information", "no documented start visit")
    r = starts.iloc[0]
    lo, hi, unit = _range(rule["values"])
    if "kg" in str(unit):
        if pd.isna(r.weight_kg):
            return _v(rule, "insufficient_information", "no weight at the start visit", notes=[r.note_id])
        lo, hi = (lo or 0) * r.weight_kg, (hi * r.weight_kg if hi is not None else None)
    lo, hi = (lo if lo is not None else 0), (hi if hi is not None else 1e9)
    ok, core = z3_check(f"{lo:g}<=start<={hi:g}", {f"n{r.note_id}_start_dose": r.target_drug_daily_dose_mg},
                        lambda v: And(v[0] >= lo, v[0] <= hi))
    return _v(rule, "concordant" if ok else "deviation", f"started at {r.target_drug_daily_dose_mg} mg/day", core, [r.note_id])


def _taper_pairs(tl):
    """Only the dose decreases leading up to the stop count as the taper."""
    d = _dose(tl).reset_index(drop=True)
    stops = d.index[d["dose_action"] == "stop"]
    if not len(stops):
        return []
    k, pairs = stops[0], []
    while k > 0 and d.loc[k, "target_drug_daily_dose_mg"] < d.loc[k - 1, "target_drug_daily_dose_mg"]:
        pairs.insert(0, (d.loc[k - 1], d.loc[k]))
        k -= 1
    return pairs


def chk_step(rule, tl, direction):
    """Max step size + min interval. A gap longer than the label's max interval is not a deviation (slower is
    never less safe, and notes are sparse). A jump bigger than the max step is a deviation only if a
    label-concordant schedule could NOT fit between the two notes; otherwise insufficient_information."""
    step = rule["values"]["dose"]["step"]
    max_step, dmin = step["max_step"]["value"], step.get("min_interval_days")
    d = _dose(tl).reset_index(drop=True)
    if direction == "decrease":
        if not (d["dose_action"] == "stop").any():
            return _v(rule, "not_applicable", "drug never stopped")
        pairs = _taper_pairs(tl)
    else:
        pairs = [(d.loc[k - 1], d.loc[k]) for k in range(1, len(d))
                 if d.loc[k, "target_drug_daily_dose_mg"] > d.loc[k - 1, "target_drug_daily_dose_mg"]]
    if not pairs:
        return _v(rule, "not_applicable" if direction == "increase" else "deviation",
                  "no dose increases" if direction == "increase" else "stopped with no step-down (abrupt)")
    unresolved = []
    for a, b in pairs:
        gap = (b.note_date - a.note_date).days
        jump = abs(b.target_drug_daily_dose_mg - a.target_drug_daily_dose_mg)
        cons = [lambda v: abs(v[1] - v[0]) <= max_step]
        if dmin is not None:
            cons.append(lambda v: v[2] >= dmin)
        ok, core = z3_check(f"|step|<={max_step}" + (f", days>={dmin}" if dmin else ""),
                            {f"n{a.note_id}_dose": a.target_drug_daily_dose_mg, f"n{b.note_id}_dose": b.target_drug_daily_dose_mg,
                             f"days_n{a.note_id}_to_n{b.note_id}": gap},
                            lambda v: And([c(v) for c in cons]))
        if ok:
            continue
        n_steps = max(1, math.ceil(jump / max_step - 1e-9))
        if n_steps > 1 and gap >= (dmin or 0) * n_steps:
            unresolved.append((a, b, gap, n_steps))
            continue
        return _v(rule, "deviation", f"{a.target_drug_daily_dose_mg}->{b.target_drug_daily_dose_mg} mg over {gap} days",
                  core, [a.note_id, b.note_id])
    if unresolved:
        a, b, gap, n = unresolved[0]
        return _v(rule, "insufficient_information",
                  f"{a.target_drug_daily_dose_mg}->{b.target_drug_daily_dose_mg} mg over {gap} days: {n} label-sized steps "
                  f"could fit between these notes, but none are documented", [], [a.note_id, b.note_id])
    return _v(rule, "concordant", f"all {direction}s within {max_step} mg steps" + (f" and >= {dmin} days apart" if dmin else ""))


def chk_dose_range(rule, tl):
    vals = rule["values"]
    pop = vals.get("population") or {}
    if pop.get("concurrent_therapy"):
        return None
    bands = (vals.get("dose") or {}).get("weight_bands") or []
    lo, hi, unit = _range(vals)
    maint = _dose(tl)[(_dose(tl)["dose_action"].isin(["continue"] if rule.get("type") == "dose_target_range"
                                                     else ["start", "increase", "decrease", "continue"]))
                      & (_dose(tl)["target_drug_daily_dose_mg"] > 0)]
    if pop.get("age_min_years") is not None or pop.get("age_max_years") is not None:
        maint = maint[[bool(_age_ok(r, pop)) for _, r in maint.iterrows()]]
    if maint.empty:
        return _v(rule, "not_applicable", "no dosed visits in this rule's population")
    needs_w = bool(bands) or "kg" in str(unit)
    if needs_w:
        no_w = maint[maint["weight_kg"].isna()]
        if len(no_w):
            return _v(rule, "insufficient_information", f"no reliable weight at visits {list(no_w.note_id)}", notes=list(no_w.note_id))
    for r in maint.itertuples():
        if bands:
            band = next((b for b in bands if b["weight_min_kg"] <= r.weight_kg <= (b.get("weight_max_kg") or 1e9)), None)
            if band is None:
                return _v(rule, "insufficient_information", f"weight {r.weight_kg} kg outside table bands", notes=[r.note_id])
            blo, bhi = band["dose_range"]["low"]["value"], band["dose_range"]["high"]["value"]
        elif "kg" in str(unit):
            blo, bhi = (lo or 0) * r.weight_kg, (hi * r.weight_kg if hi is not None else 1e9)
        else:
            blo, bhi = (lo or 0), (hi if hi is not None else 1e9)
        ok, core = z3_check(f"{blo:.2f}<=dose<={bhi:.2f}",
                            {f"n{r.note_id}_dose": r.target_drug_daily_dose_mg, **({f"n{r.note_id}_weight": r.weight_kg} if needs_w else {})},
                            lambda v: And(v[0] >= blo, v[0] <= bhi))
        if not ok:
            src = "" if r.weight_source == "measured" else f" (weight {r.weight_source})"
            return _v(rule, "deviation", f"{r.target_drug_daily_dose_mg} mg/day outside {blo:.2f}-{bhi:.2f}{src}", core, [r.note_id])
    return _v(rule, "concordant", "every dose in range", notes=list(maint.note_id))


def _vitals_at_or_after(tl, idx, fields):
    r = tl.loc[idx]
    if not r["remote"]:
        return ("ok" if tl.loc[idx, fields].notna().all() else "missing"), r.note_id
    nxt = tl[(tl.index > idx) & (~tl["remote"]) & ((tl["note_date"] - r.note_date).dt.days <= REMOTE_FOLLOWUP_DAYS)]
    if nxt.empty:
        return "remote_no_followup", r.note_id
    j = nxt.index[0]
    return ("ok" if tl.loc[j, fields].notna().all() else "missing"), tl.loc[j, "note_id"]


def chk_monitoring(rule, tl):
    vals = rule["values"]
    if (vals.get("population") or {}).get("concurrent_therapy"):
        return None
    mon = vals["monitoring"]
    fields = sorted({f for m in mon["measurements"] for k, f in MEAS_MAP.items() if k in m["name"].lower()})
    if not fields:
        return None
    triggers = {"before_start": tl.index[:1],
                "after_each_increase": tl.index[tl["dose_action"] == "increase"],
                "during_dose_reduction": tl.index[tl["dose_action"] == "decrease"],
                "at_discontinuation": tl.index[tl["dose_action"] == "stop"]}
    checked, deferred = [], []
    for timing in mon["timing"]:
        for idx in triggers.get(timing, []):
            status, nid = _vitals_at_or_after(tl, idx, fields)
            if status == "missing":
                return _v(rule, "deviation", f"{'/'.join(fields)} missing or unreliable for '{timing}' (note {nid})",
                          [f"n{nid}: {'/'.join(fields)} missing/unreliable", f"timing {timing}"], [nid])
            (deferred if status == "remote_no_followup" else checked).append(nid)
    if deferred and not checked:
        return _v(rule, "insufficient_information", f"required timepoints were remote visits {deferred} with no in-person follow-up",
                  notes=deferred)
    if not checked and not deferred:
        return _v(rule, "not_applicable", "no triggering visits")
    return _v(rule, "concordant", "vitals present at required timepoints", notes=checked + deferred)


CHECKERS = {
    "min_age": lambda r, t: chk_age(r, t, "min"), "max_age": lambda r, t: chk_age(r, t, "max"),
    "start_dose": chk_start_dose,
    "titration_step": lambda r, t: chk_step(r, t, "increase"), "taper_required": lambda r, t: chk_step(r, t, "decrease"),
    "dose_target_range": chk_dose_range, "dose_max": chk_dose_range, "required_monitoring": chk_monitoring,
}
CHECKER_TYPES = set(CHECKERS)


def solver_verdicts(rules, tl):
    """Solver verdict per rule, or None where the rule needs the LLM."""
    out = {}
    for rule in rules:
        fn = CHECKERS.get(rule.get("type")) if rule.get("checker") == "code" else None
        try:
            out[rule["id"]] = fn(rule, tl) if fn else None
        except (KeyError, TypeError, ValueError):   # malformed extracted rule -> let the LLM judge it
            out[rule["id"]] = None
    return out


# ============================================================================ step 6: LLM fallback

def _render_rule(r):
    lines = [f"[{r['id']}] {r.get('rule', '')}"]
    if r.get("strength") and r["strength"] != "unspecified":
        lines.append(f"  strength: {r['strength']}")
    if r.get("label_quote"):
        lines.append(f"  label text (section {r.get('section', '')}): \"{r['label_quote']}\"")
    params = (r.get("original") or {}).get("parameters") or r.get("values")
    if params:
        lines.append(f"  parameters: {json.dumps(params, default=str)}")
    return "\n".join(lines)


FALLBACK_PROMPT = """You are a clinical pharmacist auditing whether a pediatric patient's {drug} treatment followed the FDA label.

You will receive (1) label rules and (2) this patient's clinical notes in chronological order. Judge every rule using ONLY what the notes document.

For each rule, assign exactly one verdict:
- "concordant": the notes document care that satisfies the rule.
- "deviation": the notes document care that departs from the rule.
- "not_applicable": the notes show the situation the rule covers did not happen to this patient.
- "insufficient_information": the rule may apply, but the notes lack the facts needed to judge it.

Rules with strength "not_established" or "consider" describe evidence limits or optional actions; mark "deviation" only when documented care clearly falls outside them. Evidence quotes must be copied word for word from the notes, with the note_id they come from.

=== LABEL RULES ===
{rules}

=== PATIENT NOTES ===
{notes}

Return one verdict for every rule listed above, using the exact rule_id values."""


def llm_fallback(df, person_id, drug, rules, client: SecureGPT, use_cache=True, progress=_progress_noop) -> dict:
    if not rules:
        return {}
    ids = [r["id"] for r in rules]
    rules_text = "\n\n".join(_render_rule(r) for r in rules)
    key = hashlib.sha256((rules_text + str(person_id)).encode()).hexdigest()[:12]
    cache = CACHE_DIR / "fallback" / f"{person_id}_{key}.json"
    if use_cache and cache.exists():
        progress("llm", "loaded cached LLM verdicts")
        return json.loads(cache.read_text())
    schema = {"type": "object", "properties": {"rule_verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"rule_id": {"type": "string", "enum": ids}, "reasoning": {"type": "string"},
                       "verdict": {"type": "string", "enum": [x for x in VERDICTS if x != "needs_clinician"]},
                       "evidence_note_ids": {"type": "array", "items": {"type": "integer"}},
                       "evidence_quotes": {"type": "array", "items": {"type": "string"}}},
        "required": ["rule_id", "reasoning", "verdict", "evidence_note_ids", "evidence_quotes"],
        "additionalProperties": False}}}, "required": ["rule_verdicts"], "additionalProperties": False}
    g = df[df["person_id"] == str(person_id)]
    prompt = FALLBACK_PROMPT.format(drug=drug["name"], rules=rules_text, notes=_notes_text(g, with_metadata=True))
    progress("llm", f"judging {len(rules)} rules the solver can't check (SecureGPT)")
    out = {}
    for _ in range(2):   # one retry for missing rules
        res = client.json_call(prompt, schema, "label_audit", FALLBACK_EFFORT)
        out.update({v["rule_id"]: v for v in res.get("rule_verdicts", []) if v.get("rule_id") in ids})
        if set(ids) <= set(out):
            break
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


# ============================================================================ orchestration

def _age_propagation(verdicts):
    age = next((v for v in verdicts if v["type"] == "min_age" and v["source"] == "solver"), None)
    if age and age["verdict"] == "deviation":
        for v in verdicts:
            if v["type"] in ("dose_target_range", "dose_max", "start_dose", "titration_step") and v["source"] == "solver" \
                    and v["verdict"] not in ("not_applicable", "deviation"):
                v.update(verdict="deviation", reason=f"outside labeled age range; {v['reason']}",
                         decisive_facts=v["decisive_facts"] + age["decisive_facts"])


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, pd.Timestamp):
        return None if pd.isna(x) else x.date().isoformat()
    if isinstance(x, float) and math.isnan(x):
        return None
    if hasattr(x, "item"):   # numpy scalar
        return _jsonable(x.item())
    return x


def run_patient(df: pd.DataFrame, person_id, progress: Callable = _progress_noop, use_cache: bool = True,
                rules_override: Optional[str] = None, securegpt_key: Optional[str] = None) -> dict:
    """Full pipeline for one patient. Returns a JSON-serializable dict (see README for the fields)."""
    t0 = time.time()
    timing, warnings = {}, []
    df = load_notes(df)
    pid = str(person_id)

    progress("medication", "identifying the index medication")
    med = identify_index_medication(df, pid)
    if len(med["all_index_values"]) > 1:
        warnings.append(f"patient has more than one index medication value: {med['all_index_values']}; used {med['concept_name']!r}")
    timing["medication"] = round(time.time() - t0, 1)

    t = time.time()
    rs = get_rules(med, progress, use_cache, rules_override)
    rules = rs["rules"]
    if rs["stats"].get("failed_sections"):
        warnings.append(f"label sections that failed extraction: {[f['section'] for f in rs['stats']['failed_sections']]}")
    timing["rules"] = round(time.time() - t, 1)

    client = SecureGPT(securegpt_key)
    drug = drug_config(med)
    t = time.time()
    tl = mark_remote(extract_timeline(df, pid, drug, client, use_cache, progress))
    timing["timeline"] = round(time.time() - t, 1)

    t = time.time()
    progress("solver", "checking data validity and rules (Z3)")
    clean, issues = consistency_check(tl)
    solved = solver_verdicts(rules, clean)
    timing["solver"] = round(time.time() - t, 1)

    t = time.time()
    need_llm = [r for r in rules if solved.get(r["id"]) is None]
    fb = llm_fallback(df, pid, drug, need_llm, client, use_cache, progress)
    timing["llm_fallback"] = round(time.time() - t, 1)

    by_id = {r["id"]: r for r in rules}
    verdicts = []
    for r in rules:
        v = solved.get(r["id"])
        if v is None:
            f = fb.get(r["id"], {})
            v = _v(r, f.get("verdict", "insufficient_information"), f.get("reasoning", "no LLM verdict returned"),
                   notes=f.get("evidence_note_ids", []), source="llm")
            v["evidence_quotes"] = f.get("evidence_quotes", [])
        verdicts.append(v)
    _age_propagation(verdicts)
    for v in verdicts:   # label strength decides how binding a departure is (rules_schema.py Strength)
        if v["verdict"] == "deviation" and by_id[v["rule_id"]].get("strength") in ("consider", "not_established"):
            v["verdict"] = "needs_clinician"
    for v in verdicts:
        r = by_id[v["rule_id"]]
        v.update(rule=r.get("rule", ""), label_quote=r.get("label_quote", ""), section=r.get("section", ""),
                 strength=r.get("strength"), quote_verified=r.get("quote_verified"))
        v.setdefault("evidence_quotes", [])

    note_lookup = {int(n): t for n, t in df[df["person_id"] == pid][["note_id", "note_text"]].drop_duplicates("note_id").values}
    for v in verdicts:   # solver verdicts: attach the timeline evidence for the notes they cite
        if v["source"] == "solver" and not v["evidence_quotes"]:
            ev = clean.set_index("note_id")["evidence"].to_dict()
            v["evidence_quotes"] = [ev.get(n, "") for n in v["note_ids"] if ev.get(n)]

    summary = {k: sum(v["verdict"] == k for v in verdicts) for k in VERDICTS}
    summary.update(n_rules=len(verdicts), n_solver=sum(v["source"] == "solver" for v in verdicts),
                   n_llm=sum(v["source"] == "llm" for v in verdicts), n_data_issues=len(issues))
    timeline_cols = ["note_id", "note_date", "age_at_visit", "visit_type", "remote", "target_drug_daily_dose_mg",
                     "formulation", "dose_action", "weight_kg", "weight_source", "height_cm", "sbp", "dbp", "hr",
                     "co_medications", "evidence"]
    result = {
        "person_id": pid,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "index_medication": {**{k: med[k] for k in ("concept_name", "ingredient", "formulation")},
                             "label": rs["label"], "rules_source": rs["source"], "rule_stats": rs["stats"]},
        "summary": summary,
        "deviations": [v for v in verdicts if v["verdict"] == "deviation"],
        "needs_clinician": [v for v in verdicts if v["verdict"] == "needs_clinician"],
        "verdicts": verdicts,
        "data_validity_issues": issues,
        "timeline": clean[[c for c in timeline_cols if c in clean.columns]].to_dict(orient="records"),
        "notes": {str(k): v for k, v in note_lookup.items()},
        "warnings": warnings,
        "timing_seconds": {**timing, "total": round(time.time() - t0, 1)},
    }
    progress("done", f"{summary['deviation']} deviation(s) across {summary['n_rules']} rules")
    return _jsonable(result)


# ============================================================================ sample output (no API, fake data)

def sample_result() -> dict:
    """A fabricated result with the real structure, for building the UI without VPN, keys or PHI."""
    v = lambda rid, typ, verdict, reason, src="solver", notes=(), facts=(), quote="", rule="": {
        "rule_id": rid, "type": typ, "verdict": verdict, "reason": reason, "decisive_facts": list(facts),
        "note_ids": list(notes), "source": src, "evidence_quotes": [quote] if quote else [], "rule": rule,
        "label_quote": "(label text here)", "section": "2.2", "strength": "required", "quote_verified": True}
    verdicts = [
        v("GUAN-2.2-start", "start_dose", "concordant", "started at 1.0 mg/day", notes=[101], rule="Start at 1 mg once daily.",
          quote="Start Intuniv 1 mg daily."),
        v("GUAN-2.2-titration", "titration_step", "deviation", "1.0->3.0 mg over 4 days", notes=[101, 102],
          facts=["fact n101_dose=1.0", "fact n102_dose=3.0", "fact days_n101_to_n102=4", "rule |step|<=1.0, days>=7.0"],
          rule="Increase by no more than 1 mg per week.", quote="Increase to 3 mg daily."),
        v("GUAN-8.4-min-age", "min_age", "concordant", "all dosed visits at age >= 6.0", rule="Not studied under age 6."),
        v("GUAN-2.5-taper", "taper_required", "not_applicable", "drug never stopped", rule="Taper by <=1 mg every 3-7 days."),
        v("GUAN-7-cyp3a4", "drug_interaction", "not_applicable", "No CYP3A4 inhibitors documented.", src="llm",
          rule="Halve the dose with strong CYP3A4 inhibitors."),
        v("GUAN-2.4-max-child", "dose_max", "needs_clinician", "5.0 mg/day outside 0.00-4.00", notes=[103],
          facts=["fact n103_dose=5.0", "rule 0.00<=dose<=4.00"], rule="Doses above 4 mg/day not evaluated in ages 6-12.",
          quote="Increase to 5 mg."),
    ]
    verdicts[-1]["strength"] = "not_established"
    summary = {k: sum(x["verdict"] == k for x in verdicts) for k in VERDICTS}
    summary.update(n_rules=len(verdicts), n_solver=5, n_llm=1, n_data_issues=1)
    return {
        "person_id": "SAMPLE-0001", "run_at": "2026-12-01T00:00:00+00:00",
        "index_medication": {"concept_name": "24 HR guanfacine 1 MG Extended Release Oral Tablet [Intuniv]",
                             "ingredient": "guanfacine", "formulation": "ER",
                             "label": {"setid": "b972af81-3a37-40be-9fe1-3ddf59852528", "product": "INTUNIV",
                                       "version": "00", "url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=b972af81-3a37-40be-9fe1-3ddf59852528"},
                             "rules_source": "extracted", "rule_stats": {"n_rules": 6, "n_solver_checkable": 5, "n_quote_verified": 6}},
        "summary": summary,
        "deviations": [x for x in verdicts if x["verdict"] == "deviation"],
        "needs_clinician": [x for x in verdicts if x["verdict"] == "needs_clinician"],
        "verdicts": verdicts,
        "data_validity_issues": [{"note_id": 103, "check": "vitals at remote visit (likely copied forward)", "core": ["remote visit"]}],
        "timeline": [
            {"note_id": 101, "note_date": "2025-01-06", "age_at_visit": 8.2, "visit_type": "in_person", "remote": False,
             "target_drug_daily_dose_mg": 1.0, "formulation": "ER", "dose_action": "start", "weight_kg": 28.0,
             "weight_source": "measured", "height_cm": 130.0, "sbp": 102, "dbp": 64, "hr": 88, "co_medications": [],
             "evidence": "Start Intuniv 1 mg daily."},
            {"note_id": 102, "note_date": "2025-01-10", "age_at_visit": 8.2, "visit_type": "phone", "remote": True,
             "target_drug_daily_dose_mg": 3.0, "formulation": "ER", "dose_action": "increase", "weight_kg": 28.0,
             "weight_source": "carried from note 101 (remote visit)", "height_cm": None, "sbp": None, "dbp": None, "hr": None,
             "co_medications": [], "evidence": "Increase to 3 mg daily."},
            {"note_id": 103, "note_date": "2025-02-14", "age_at_visit": 8.3, "visit_type": "telehealth", "remote": True,
             "target_drug_daily_dose_mg": 3.0, "formulation": "ER", "dose_action": "continue", "weight_kg": 28.0,
             "weight_source": "carried from note 101 (remote visit)", "height_cm": None, "sbp": None, "dbp": None, "hr": None,
             "co_medications": ["melatonin"], "evidence": "Continue 3 mg."}],
        "notes": {"101": "FAKE NOTE. Start Intuniv 1 mg daily. BP 102/64, HR 88, wt 28 kg.",
                  "102": "FAKE PHONE NOTE. Increase to 3 mg daily.",
                  "103": "FAKE VIDEO VISIT. Continue 3 mg. BP 104/66 (copied)."},
        "warnings": [],
        "timing_seconds": {"medication": 0.0, "rules": 0.1, "timeline": 41.0, "solver": 0.3, "llm_fallback": 38.0, "total": 79.4},
    }


# ============================================================================ CLI

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("notes", nargs="?", help="notes table (.xlsx or .csv)")
    ap.add_argument("person_id", nargs="?", help="patient id")
    ap.add_argument("-o", "--out", help="write the result JSON here (default: stdout)")
    ap.add_argument("--rules", help="use this rule JSON instead of extracting from the label (e.g. the gold set)")
    ap.add_argument("--no-cache", action="store_true", help="ignore cached rules / timelines / LLM verdicts")
    ap.add_argument("--list", action="store_true", help="list patients and their index medications, then exit")
    ap.add_argument("--sample", action="store_true", help="write a fake sample result (no API calls)")
    a = ap.parse_args()
    if a.sample:
        res = sample_result()
    else:
        if not a.notes:
            ap.error("notes file required (or use --sample)")
        df = load_notes(a.notes)
        if a.list:
            print(list_patients(df).to_string(index=False))
            return
        if not a.person_id:
            ap.error("person_id required")
        res = run_patient(df, a.person_id, progress=lambda s, m: print(f"[{s}] {m}", file=sys.stderr),
                          use_cache=not a.no_cache, rules_override=a.rules)
    text = json.dumps(res, indent=2, default=str)
    if a.out:
        Path(a.out).write_text(text)
        print(f"wrote {a.out}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
