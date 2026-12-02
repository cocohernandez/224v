#!/usr/bin/env python3
"""
This program takes a drug, downloads its FDA label from DailyMed, and has Gemini turn the prescribing rules into structured JSON. Each rule has a type, 
the patients it applies to, machine-checkable values, and who can check it (code, an LLM, or a clinician). Pydantic validates the output and sends errors
back to the model to fix. Then every rule’s supporting quote is checked word for word against the label, so made-up rules get flagged automatically. On 
Intuniv (v44, whole-label run) it extracted 9 rules, all with verified quotes (precision 9/9; recall 8/17 core gold rules).

label_to_rules.py — turn a DailyMed drug label into checkable rules.
 
Usage:
    python label_to_rules.py <id> [--id-type setid|rxcui|name] [-o rules.json]
 
Examples:
    python label_to_rules.py Concerta --id-type name
    python label_to_rules.py 1091497 --id-type rxcui
    python label_to_rules.py 8c2b0a3e-...-... --id-type setid
 
Pipeline:
    1. Resolve the id to a DailyMed SPL set ID.
    2. Download the SPL XML and pull the clinically relevant sections
       (by LOINC section code).
    3. Ask Gemini to extract rules into a fixed Pydantic schema (structured
       JSON output), validate the response, and send any validation errors
       back to the model for a fix (up to 3 attempts).
    4. Verify every rule's source_quote appears verbatim in the label text.
       Rules whose quote can't be found are flagged, not silently kept.
 
New options (Nov 2026):
    --per-section     one model call per subsection; tables kept as markdown rows; no 40k cut-off;
                      Pediatric Use sent once (uses spl_sections.py)
    --schema v2       output the grounded schema in rules_schema.py (RxNorm, FHIR dose, LOINC,
                      label subsection). Default v1 = the original schema below, so old runs reproduce.
    --provider hopscotch   call Gemini through Hopscotch's OpenAI-compatible API (settings in .env)
    --dry-run         print what would be sent to the model, no API call
    Cost per run is always printed (PRICES, or --price-in/--price-out in $ per 1M tokens).

Examples:
    python label_to_rules.py b972af81-3a37-40be-9fe1-3ddf59852528 -o runs/v1_whole.json
    python label_to_rules.py b972af81-3a37-40be-9fe1-3ddf59852528 --per-section -o runs/v1_persec.json
    python label_to_rules.py b972af81-3a37-40be-9fe1-3ddf59852528 --per-section --schema v2 \
        --ingredient-rxcui 40114 --product-rxcuis 862006,862013,862019,862025,862010,862015,862021,862027 \
        -o runs/v2_persec.json

Requires: pip install requests google-genai pydantic ; export GEMINI_API_KEY=...
(Use --vertex if your key is a Vertex AI express-mode key that only allows
the Vertex / Agent Platform API.)
"""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from typing import List, Literal, Optional

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DAILYMED = "https://dailymed.nlm.nih.gov/dailymed/services/v2"
NS = {"v3": "urn:hl7-org:v3"}
# Cheapest current Gemini text model (~$0.25 in / $1.50 out per 1M tokens, paid tier).
# If too many quotes fail verification, try gemini-3.5-flash-lite or gemini-3.6-flash.
DEFAULT_MODEL = "gemini-3.1-flash-lite"
MAX_SECTION_CHARS = 40_000   # whole-label (default) mode only; --per-section has no cut-off

# USD per 1M tokens (input, output); thinking tokens bill as output. VERIFY before reporting.
PRICES = {"gemini-3.1-flash-lite": (0.25, 1.50)}


class Usage:
    def __init__(self):
        self.calls = self.inp = self.out = self.think = 0

    def add(self, u):
        self.calls += 1
        if u:
            self.inp += u.prompt_token_count or 0
            self.out += u.candidates_token_count or 0
            self.think += u.thoughts_token_count or 0

    def cost(self, pin, pout):
        return None if pin is None or pout is None else (self.inp * pin + (self.out + self.think) * pout) / 1e6

# LOINC codes for the SPL sections that contain checkable rules.
SECTIONS = {
    "34066-1": "Boxed Warning",
    "34067-9": "Indications and Usage",
    "34068-7": "Dosage and Administration",
    "43678-2": "Dosage Forms and Strengths",
    "34070-3": "Contraindications",
    "43685-7": "Warnings and Precautions",
    "34073-7": "Drug Interactions",
    "43684-0": "Use in Specific Populations",
    "34081-0": "Pediatric Use",
}

# ---------- Rule schema (single source of truth) ----------
# Gemini is given this schema for structured output, and every response is
# re-validated against it. A response that fails is sent back with the errors.

RuleType = Literal[
    "min_age",              # patient must be at least X years old
    "max_age",
    "start_dose",           # recommended initial dose
    "titration_step",       # allowed increase size / interval
    "dose_max",             # maximum daily dose (absolute or per kg)
    "dose_conversion",      # rules when switching from another product
    "taper_required",       # how discontinuation must be done
    "contraindication",     # condition or co-medication that forbids use
    "drug_interaction",     # co-medication requiring dose change / monitoring
    "required_monitoring",  # something that must be assessed/documented
    "other",
]
SectionName = Literal[tuple(SECTIONS.values())]
NUMERIC_TYPES = {"min_age", "max_age", "start_dose", "titration_step", "dose_max"}


class Population(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age_min: Optional[float] = Field(None, ge=0, le=120)
    age_max: Optional[float] = Field(None, ge=0, le=120)
    weight_min_kg: Optional[float] = Field(None, ge=0)
    weight_max_kg: Optional[float] = Field(None, ge=0)
    other: Optional[str] = None

    @model_validator(mode="after")
    def ranges_ordered(self):
        if self.age_min is not None and self.age_max is not None and self.age_min > self.age_max:
            raise ValueError(f"age_min {self.age_min} > age_max {self.age_max}")
        if (self.weight_min_kg is not None and self.weight_max_kg is not None
                and self.weight_min_kg > self.weight_max_kg):
            raise ValueError("weight_min_kg > weight_max_kg")
        return self


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: Optional[str] = Field(None, description="e.g. daily_dose, dose_increase, age, dose_decrease")
    operator: Optional[Literal["<=", ">=", "==", "<", ">", "in", "not_in", "required"]] = None
    value: Optional[float] = Field(None, ge=0, description="numeric threshold, if any")
    value_text: Optional[str] = Field(None, description="non-numeric value, if any")
    unit: Optional[str] = Field(None, description="e.g. mg, mg/kg, mg/day, years")
    interval_days: Optional[float] = Field(None, ge=0, description="for titration/taper steps")
    items: Optional[List[str]] = Field(None, description="for contraindicated drugs/conditions")


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_]+$", description="snake_case unique id")
    rule_type: RuleType
    population: Optional[Population] = Field(None, description="Who the rule applies to.")
    description: str = Field(min_length=10, description="One plain-English sentence.")
    parameters: Optional[Parameters] = Field(None, description="Machine-checkable values.")
    checker: Literal["code", "llm", "clinician"] = Field(
        description="code = checkable from structured meds/demographics; "
                    "llm = needs reading notes for documentation; "
                    "clinician = needs clinical judgment")
    source_section: SectionName
    source_quote: str = Field(
        min_length=15,
        description="EXACT contiguous text copied from the label supporting this rule. "
                    "Do not paraphrase, fix typos, or join separate sentences.")

    @model_validator(mode="after")
    def code_rules_are_checkable(self):
        """A rule routed to code must carry the numbers code needs."""
        if self.checker == "code" and self.rule_type in NUMERIC_TYPES:
            p = self.parameters
            if p is None or p.value is None or not p.unit or not p.operator:
                raise ValueError(f"{self.id}: checker=code {self.rule_type} needs parameters.value, unit and operator "
                                 "(or set checker to clinician if the label gives no number)")
            if self.rule_type == "titration_step" and p.interval_days is None:
                raise ValueError(f"{self.id}: titration_step needs parameters.interval_days")
        return self


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drug: str = Field(description="Generic name + formulation, e.g. 'methylphenidate ER (OROS)'")
    rules: List[Rule] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [r.id for r in self.rules]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate rule ids: {dupes}")
        return self


class SectionRules(BaseModel):
    """Per-section v1 output: a subsection may legitimately contain no rules."""
    model_config = ConfigDict(extra="forbid")
    rules: List[Rule] = Field(default_factory=list)


SYSTEM = """You extract prescribing rules from FDA drug labels into a fixed schema.

Rules:
- Only extract what the label explicitly states. Never add rules from general medical knowledge.
- If the label does not require a taper, do not create a taper_required rule.
- One rule per distinct requirement. Split age bands into separate rules.
- source_quote must be copied character-for-character from the label text provided.
- Prefer checker=code whenever the rule can be evaluated from structured data
  (dose, dates, age, weight, co-prescribed drugs). Use llm for documentation
  requirements, clinician for judgment calls ("based on response and tolerability")."""


# ---------- DailyMed ----------

def resolve_setid(med_id: str, id_type: str) -> str:
    if id_type == "setid":
        return med_id
    param = {"rxcui": "rxcui", "name": "drug_name"}[id_type]
    r = requests.get(f"{DAILYMED}/spls.json", params={param: med_id, "pagesize": 20}, timeout=30)
    r.raise_for_status()
    data = r.json().get("data", [])
    if not data:
        sys.exit(f"No DailyMed labels found for {id_type}={med_id!r}")
    if len(data) > 1:
        print(f"{len(data)} labels matched; using the first. Pass --id-type setid to choose:", file=sys.stderr)
        for d in data[:10]:
            print(f"  {d['setid']}  {d.get('title', '')[:90]}", file=sys.stderr)
    return data[0]["setid"]


def fetch_spl_bytes(setid: str) -> bytes:
    r = requests.get(f"{DAILYMED}/spls/{setid}.xml", timeout=60)
    r.raise_for_status()
    return r.content


def fetch_spl(setid: str) -> ET.Element:
    return ET.fromstring(fetch_spl_bytes(setid))


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def text_without_highlights(el: ET.Element) -> str:
    """Section text, skipping <excerpt> blocks (the duplicated Highlights summary)."""
    parts = [el.text or ""]
    for child in el:
        if child.tag != "{urn:hl7-org:v3}excerpt":
            parts.append(text_without_highlights(child))
        parts.append(child.tail or "")
    return " ".join(parts)


def extract_sections(root: ET.Element) -> dict:
    """Return {section_name: text} for the outermost section with each LOINC code."""
    out = {}
    for sec in root.iter("{urn:hl7-org:v3}section"):
        code_el = sec.find("v3:code", NS)
        if code_el is None:
            continue
        code = code_el.get("code")
        name = SECTIONS.get(code)
        if name and name not in out:  # first hit = outermost, includes subsections
            out[name] = clean(text_without_highlights(sec))[:MAX_SECTION_CHARS]
    return out


def label_metadata(root: ET.Element, setid: str) -> dict:
    product = root.find(".//v3:manufacturedProduct/v3:manufacturedProduct/v3:name", NS)
    eff = root.find("v3:effectiveTime", NS)
    ver = root.find("v3:versionNumber", NS)
    return {
        "setid": setid,
        "product": clean(" ".join(product.itertext())) if product is not None else None,
        "effective_time": eff.get("value") if eff is not None else None,
        "version": ver.get("value") if ver is not None else None,
        "url": f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}",
    }


# ---------- Gemini extraction ----------

MAX_ATTEMPTS = 3


def thinking_config():
    """Low thinking. Older google-genai (e.g. on Python < 3.11) has no thinking_level;
    fall back to a small thinking budget, or to the model default."""
    try:
        return types.ThinkingConfig(thinking_level="low")
    except Exception:
        try:
            return types.ThinkingConfig(thinking_budget=1024)
        except Exception:
            return None


def gemini_schema(model_cls) -> dict:
    """Pydantic's JSON schema minus `additionalProperties`, which Gemini rejects.
    extra="forbid" is still enforced locally when we validate the response."""
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k != "additionalProperties"}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    return strip(model_cls.model_json_schema())


PROVIDER = "google"   # set from --provider in main()


def make_client(vertex: bool):
    if PROVIDER == "hopscotch":
        from llm_client import hopscotch_client
        return hopscotch_client()
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit("Set GEMINI_API_KEY.")
    return genai.Client(api_key=key, vertexai=vertex)


def extract_rules(sections: dict, model: str, vertex: bool, usage: "Usage" = None) -> dict:
    """Call Gemini, validate with Pydantic, and send errors back for a fix (up to MAX_ATTEMPTS)."""
    label_text = "\n\n".join(f"=== {name} ===\n{text}" for name, text in sections.items())
    client = make_client(vertex)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        response_mime_type="application/json",
        response_schema=gemini_schema(RuleSet),
        temperature=0,
        max_output_tokens=32_000,
        # Thinking tokens bill as output; extraction doesn't need much.
        thinking_config=thinking_config(),
    )
    contents = [types.Content(role="user", parts=[types.Part(
        text=f"Extract all checkable rules from this label.\n\n{label_text}")])]

    for attempt in range(1, MAX_ATTEMPTS + 1):
        resp = client.models.generate_content(model=model, contents=contents, config=config)
        u = resp.usage_metadata
        if usage is not None:
            usage.add(u)
        if u:
            print(f"attempt {attempt} tokens: {u.prompt_token_count} in, {u.candidates_token_count} out, "
                  f"{u.thoughts_token_count or 0} thinking", file=sys.stderr)
        try:
            ruleset = RuleSet.model_validate_json(resp.text or "")
            out = ruleset.model_dump(exclude_none=True)
            out["validation_attempts"] = attempt
            return out
        except ValidationError as e:
            errors = "\n".join(f"- {'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
            print(f"attempt {attempt} failed validation:\n{errors}", file=sys.stderr)
            contents += [
                types.Content(role="model", parts=[types.Part(text=resp.text or "")]),
                types.Content(role="user", parts=[types.Part(
                    text=f"Your JSON failed validation:\n{errors}\n"
                         "Return the complete corrected JSON. Change only what the errors require.")]),
            ]
    sys.exit(f"Gave up after {MAX_ATTEMPTS} attempts; last response failed validation.")


# ---------- Per-section extraction (--per-section) ----------

SECTION_PROMPT = """Extract all checkable rules from ONE part of the label: subsection {number} ("{title}")
of the {section} section. Tables are given as markdown rows: treat every cell that states a dose change
as its own rule, and keep the column (clinical scenario) it belongs to in the description.
Copy source_quote from this text only (for a table, copy the cell text).
If this part contains no checkable rule, return {{"rules": []}}.
{extra}
<<<
{text}
>>>"""

V2_EXTRA = """Output schema v2. Fill typed fields: dose.dose_range (UCUM: mg, mg/d, mg/kg/d), dose.step for
titration/taper (max_step + min/max_interval_days), dose.weight_bands for weight tables,
dose.relative_to_recommended for half/double, interaction.scenario, monitoring with LOINC
(SBP 8480-6, DBP 8462-4, HR 8867-4, weight 29463-7, height 8302-2), strength
("Do not"/imperative=required, should=recommended, consider=consider, not evaluated/studied/established=not_established).
rule_type guide: dose_target_range = recommended range (mg/kg/d or weight table); missed_dose = what to do after
missed doses; dose_conversion = switching from another formulation; counseling = tell/advise/instruct the patient or
caregiver; administration = how to take it (food, swallow whole, time of day); caution_population = extra care for
at-risk patients (e.g. titrate slowly, monitor more often in a named group); organ_impairment_adjustment = dose change
for renal/hepatic impairment; indication = approved use (diagnosis, ages). Use other only if nothing fits.
If one sentence contains several instructions (e.g. "taper X; monitor BP"), emit a separate rule for each.
Leave codes you cannot read in the text empty. rule_id: "{prefix}-{number}-<slug>"."""


FAILED_SECTIONS = []   # sections whose API call failed; rerun those


def _generate_validated(client, model, config, prompt, validate, usage, tag):
    """One call + up to MAX_ATTEMPTS-1 repair rounds. validate(dict) -> list of rules or raises."""
    contents = [types.Content(role="user", parts=[types.Part(text=prompt)])]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as e:                      # API/gateway failure after the SDK's own retries
            print(f"  [{tag}] API call failed: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
            FAILED_SECTIONS.append({"section": tag, "error": f"{type(e).__name__}: {str(e)[:300]}"})
            return [], attempt
        usage.add(resp.usage_metadata)
        try:
            return validate(json.loads(resp.text or "{}")), attempt
        except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as e:
            errors = (("\n".join(f"- {'.'.join(map(str, er['loc']))}: {er['msg']}" for er in e.errors()))
                      if isinstance(e, ValidationError) else f"- {e}")
            print(f"  [{tag}] attempt {attempt} failed validation:\n{errors}", file=sys.stderr)
            contents += [types.Content(role="model", parts=[types.Part(text=resp.text or "")]),
                         types.Content(role="user", parts=[types.Part(
                             text=f"Your JSON failed validation:\n{errors}\nReturn the complete corrected JSON.")])]
    print(f"  [{tag}] gave up after {MAX_ATTEMPTS} attempts; section skipped", file=sys.stderr)
    return [], MAX_ATTEMPTS


def extract_rules_per_section(chunks, meta, args, usage) -> dict:
    client = make_client(args.vertex)
    if args.schema == "v2":
        import rules_schema as rs2
        schema = rs2.gemini_schema(rs2.ExtractedRules)
    else:
        schema = gemini_schema(SectionRules)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM, response_mime_type="application/json", response_schema=schema,
        temperature=0, max_output_tokens=32_000, thinking_config=thinking_config())

    all_rules, attempts = [], {}
    for c in chunks:
        extra = V2_EXTRA.format(prefix=args.id_prefix, number=c.number) if args.schema == "v2" else ""
        prompt = SECTION_PROMPT.format(number=c.number, title=c.title, section=c.section_name, extra=extra, text=c.text)

        def validate(data, c=c):
            rules = data.get("rules", [])
            if args.schema == "v2":
                import rules_schema as rs2
                out = []
                for r in rules:   # provenance + RxNorm scope come from code, not the model
                    r.setdefault("provenance", {}).update({
                        "set_id": meta["set_id"], "label_version": meta["label_version"],
                        "label_effective_date": meta["label_effective_date"], "label_subsection": c.number})
                    r["drug_name"] = args.drug_label
                    if args.ingredient_rxcui:
                        r["rxnorm"] = {"ingredient_rxcui": args.ingredient_rxcui, "ingredient_name": args.ingredient_name,
                                       "product_rxcuis": args.product_rxcuis}
                    out.append(json.loads(rs2.Rule(**r).model_dump_json(exclude_none=True)))
                return out
            for r in rules:
                r["source_section"] = c.section_name          # known from the chunk
            sr = SectionRules.model_validate({"rules": rules})
            out = sr.model_dump(exclude_none=True)["rules"]
            for r in out:
                r["label_subsection"] = c.number
            return out

        print(f"  §{c.number:<5} {len(c.text):>6} chars ...", file=sys.stderr)
        rules, n = _generate_validated(client, args.model, config, prompt, validate, usage, f"§{c.number}")
        attempts[c.number] = n
        for r in rules:
            r["_chunk_text"] = c.text
        all_rules += rules

    # unique ids across sections
    key = "rule_id" if args.schema == "v2" else "id"
    seen = set()
    for r in all_rules:
        base, k = r[key], 2
        while r[key] in seen:
            r[key] = f"{base}{'-' if args.schema == 'v2' else '_'}{k}"; k += 1
        seen.add(r[key])
    if FAILED_SECTIONS:
        print(f"WARNING: {len(FAILED_SECTIONS)} section(s) failed at the API and were skipped: "
              + ", ".join(f["section"] for f in FAILED_SECTIONS) + " -- rerun before scoring", file=sys.stderr)
    return {"drug": args.drug_label, "rules": all_rules, "validation_attempts": attempts,
            "failed_sections": FAILED_SECTIONS}


# ---------- Verification ----------

def normalize(s: str) -> str:
    s = s.replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def _tabless(s: str) -> str:
    return re.sub(r"\s*\|\s*", " ", s)


def verify_quotes(result: dict, sections: dict) -> None:
    """Mark each rule quote_verified True/False by exact (normalized) match.
    Per-section runs check against the chunk the rule came from (table pipes ignored)."""
    full = normalize(_tabless(" ".join(sections.values())))
    for rule in result["rules"]:
        chunk = rule.pop("_chunk_text", None)
        prov = rule.get("provenance")
        quote = normalize(_tabless((prov or rule).get("source_quote", "")))
        ok = bool(quote) and (quote in full or (chunk is not None and quote in normalize(_tabless(chunk))))
        if prov is not None:
            prov["quote_verified"] = ok
        else:
            rule["quote_verified"] = ok


# ---------- Main ----------

def guess_id_type(med_id: str) -> str:
    if re.fullmatch(r"[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", med_id):
        return "setid"
    if med_id.isdigit():
        return "rxcui"
    return "name"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("med_id", help="DailyMed set ID, RxCUI, or drug name")
    ap.add_argument("--id-type", choices=["setid", "rxcui", "name"], help="default: guessed from the id")
    ap.add_argument("-o", "--out", help="output JSON path (default: stdout)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model (default: {DEFAULT_MODEL})")
    ap.add_argument("--vertex", action="store_true", help="route through Vertex AI (express-mode keys)")
    ap.add_argument("--provider", choices=["google", "hopscotch"], default="google",
                    help="hopscotch = OpenAI-compatible gateway; reads HOPSCOTCH_BASE_URL/_API_KEY/_MODEL from .env")
    ap.add_argument("--per-section", action="store_true", help="one call per subsection, tables as rows")
    ap.add_argument("--schema", choices=["v1", "v2"], default="v1", help="v2 = rules_schema.py (needs --per-section)")
    ap.add_argument("--dry-run", action="store_true", help="print what would be sent, no API call")
    ap.add_argument("--price-in", type=float); ap.add_argument("--price-out", type=float)
    ap.add_argument("--drug-label", default="guanfacine ER (Intuniv)")
    ap.add_argument("--id-prefix", default="GUAN")
    ap.add_argument("--ingredient-rxcui"); ap.add_argument("--ingredient-name", default="guanfacine")
    ap.add_argument("--product-rxcuis", type=lambda s: [x.strip() for x in s.split(",") if x.strip()], default=[])
    args = ap.parse_args()
    global PROVIDER
    PROVIDER = args.provider
    if args.provider == "hopscotch":
        from llm_client import load_dotenv
        load_dotenv()
        if args.model == DEFAULT_MODEL and os.environ.get("HOPSCOTCH_MODEL"):
            args.model = os.environ["HOPSCOTCH_MODEL"]
        # thinking_config is Google-only; the adapter ignores it
    if args.schema == "v2" and not args.per_section:
        sys.exit("--schema v2 requires --per-section")

    id_type = args.id_type or guess_id_type(args.med_id)
    setid = resolve_setid(args.med_id, id_type)
    xml = fetch_spl_bytes(setid)
    root = ET.fromstring(xml)
    usage = Usage()
    if args.per_section:
        from spl_sections import parse_spl
        meta, chunks = parse_spl(xml)
        sections = {f"{c.number} {c.title}": c.text for c in chunks}
        print(f"{len(chunks)} chunks: " + ", ".join(f"§{c.number}" for c in chunks), file=sys.stderr)
        if args.dry_run:
            for c in chunks:
                print(f"\n## §{c.number} {c.title} [{c.section_name}]\n{c.text}")
            return
        result = extract_rules_per_section(chunks, meta, args, usage)
    else:
        sections = extract_sections(root)
        if not sections:
            sys.exit("No recognized sections in this label.")
        if args.dry_run:
            for k, v in sections.items():
                print(f"\n=== {k} === ({len(v)} chars)\n{v}")
            return
        result = extract_rules(sections, args.model, args.vertex, usage)
    result["model"] = args.model
    verify_quotes(result, sections)
    result["label"] = label_metadata(root, setid)
    result["sections_used"] = list(sections)

    pin, pout = PRICES.get(args.model.split("/")[-1], (None, None))   # "google/gemini-3.1-flash-lite" -> list price
    if args.provider == "hopscotch" and args.price_in is None:
        print("note: cost uses Google list price; Hopscotch's own rate may differ (pass --price-in/--price-out)", file=sys.stderr)
    pin = args.price_in if args.price_in is not None else pin
    pout = args.price_out if args.price_out is not None else pout
    cost = usage.cost(pin, pout)
    result["run"] = {"mode": "per_section" if args.per_section else "whole_label", "schema": args.schema,
                     "calls": usage.calls, "input_tokens": usage.inp, "output_tokens": usage.out,
                     "thinking_tokens": usage.think, "price_per_1M": [pin, pout], "cost_usd": cost}

    n = len(result["rules"])
    rid = lambda r: r.get("id") or r.get("rule_id")
    qv = lambda r: r.get("quote_verified", (r.get("provenance") or {}).get("quote_verified"))
    bad = [rid(r) for r in result["rules"] if not qv(r)]
    print(f"{n} rules extracted; {n - len(bad)} quotes verified.", file=sys.stderr)
    if bad:
        print(f"Unverified (check by hand): {', '.join(bad)}", file=sys.stderr)
    cost_s = f"${cost:.4f}" if cost is not None else "unknown (pass --price-in/--price-out)"
    print(f"{usage.calls} calls, {usage.inp} in / {usage.out + usage.think} out tokens, cost {cost_s}", file=sys.stderr)

    text = json.dumps(result, indent=2)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
    else:
        print(text)


if __name__ == "__main__":
    main()