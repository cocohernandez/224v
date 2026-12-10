# Rule translation track (Coco) — CS 224V

Label → grounded, machine-checkable rules. Public DailyMed labels + synthetic data only.

## Files

| file | what it is |
|---|---|
| `rules_schema.py` | Pydantic v2 schema (v2.0.0). **The contract with patient matching.** `python rules_schema.py` prints the Gemini-safe schema. |
| `build_gold.py` → `gold/guanfacine_er_gold_v2.json` | 17 atomic guanfacine ER gold rules = Yannick's original 10-rule table split into single checks. Quotes are verbatim from SPL v44. (`python build_gold.py --with-proposed` adds 8 extra label rules, 25 total; not used for reported results.) |
| `data/intuniv_v44_sections.md` | Label text used to verify every gold quote. |
| `score_rules.py` | Scores a run against gold: recall, precision, quote failures, per-rule table; writes the miss-classification CSV (Task 3). |
| `label_to_rules.py` | Your script, with new flags: `--per-section`, `--schema v2`, `--dry-run`, cost per run. Default run is unchanged (baseline). |
| `llm_client.py` | Hopscotch (OpenAI-compatible) connection for `--provider hopscotch`; reads `.env`. |
| `spl_sections.py` | Splits the label into subsections; tables as markdown rows; Pediatric Use once; no cut-off. |
| `build_demo.py` → `demo/patient1.json`, `demo/patient1b.json`, `demo/demo_table.md` | Mock demo: expected result for each rule at each visit. |
| `runs/intuniv_rules.*` | Your pilot run, scored (`.score.md`) and misses classified (`.misses.csv`). |
| `tests/` | `python -m pytest -q tests` (offline, 13 tests, fake Gemini). |

## Run order

```bash
pip install pydantic google-genai requests openai pytest
cp .env.example .env   # then paste your HOPSCOTCH_API_KEY into .env
python build_gold.py && python build_demo.py && python -m pytest -q tests

SETID=b972af81-3a37-40be-9fe1-3ddf59852528
# Using Hopscotch: add --provider hopscotch to every label_to_rules.py command below.
# Using Google directly instead: export GEMINI_API_KEY=... (and --vertex for a Vertex key)
# 1) see exactly what the model gets (no API call)
python label_to_rules.py $SETID --per-section --dry-run > runs/intuniv_chunks.md

# 2) baseline vs per-section vs per-section + new schema (+ a larger model)
python label_to_rules.py $SETID -o runs/v1_whole.json
python label_to_rules.py $SETID --per-section -o runs/v1_persec.json
python label_to_rules.py $SETID --per-section --schema v2 --ingredient-rxcui 40114 \
   --product-rxcuis 862006,862013,862019,862025,862010,862015,862021,862027 -o runs/v2_persec.json
python label_to_rules.py $SETID --per-section --model <larger-model> --price-in <$/1M> --price-out <$/1M> -o runs/v1_persec_big.json

# 3) score (interactive confirm; decisions saved for reruns)
python score_rules.py --gold gold/guanfacine_er_gold_v2.json --extracted runs/v1_persec.json \
   --label-text data/intuniv_v44_sections.md --interactive --matches runs/v1_persec.matches.json
#    -> runs/v1_persec.score.md and .misses.csv (fill the category + reason columns)
#    old-format output (intuniv_rules.json) works too: --extracted intuniv_rules.json
```

## Field guide for Yannick

One `Rule` = one check. Join to patients on **RxNorm**, read thresholds from typed fields, never parse `statement`.

| field | meaning | how you use it |
|---|---|---|
| `rule_id` | stable ID, `GUAN-<subsection>-<slug>` | key for results |
| `rule_type` | start_dose, titration_step, dose_target_range, dose_max, dose_conversion, taper_required, missed_dose, drug_interaction, required_monitoring, contraindication, min_age, counseling, other (always lowercase) | picks which checker function runs |
| `strength` | required / recommended / consider / not_established | **sets the verdict when violated:** required/recommended → `deviation`; consider/not_established → `needs_clinician` |
| `checker` | code / llm / clinician | who checks it. The validator rejects `code` rules that lack numbers |
| `data_source`, `data_needed` | structured / notes / both, plus the patient facts required | what to pull from OMOP |
| `rxnorm.ingredient_rxcui` | guanfacine = **40114** (RxNorm API) | match any guanfacine product |
| `rxnorm.product_rxcuis` | the 8 ER SCD/SBD codes the label covers | a rule applies only to these. Map OMOP `drug_concept_id` → CONCEPT where `vocabulary_id='RxNorm'` → `concept_code` |
| `dose.dose_range` | FHIR doseRange: `low`/`high` Quantity with UCUM unit `mg`, `mg/d`, `mg/kg/d` | `high` only = ceiling |
| `dose.max_dose_per_period` | FHIR maxDosePerPeriod: dose per `period_days` | |
| `dose.step` | titration/taper: `direction`, `max_step` (mg), `min_interval_days`, `max_interval_days` | titration ≤1 mg per ≥7 d; taper ≤1 mg every 3–7 d |
| `dose.weight_bands` | Table 1 rows: weight range → dose range | resolve the "recommended level" for a patient |
| `dose.relative_to_recommended` | 0.5 = halve, 2.0 = up to double, 1.0 = back to recommended | multiply the weight-band target |
| `dose.adjustment_window_days` | "over 1 to 2 weeks" = 7–14 d | |
| `population` | `age_min/max_years`, `weight_min/max_kg`, `concurrent_therapy[]` (`present`, `drug_class`, `ingredient_rxcuis`) | rule applies only if patient fits, e.g. adjunctive = with stimulant |
| `interaction` | `mechanism_class`, `examples[]` (only drugs named in the label, **not exhaustive**), `scenario` (starting_while_on / adding / stopping modulator) | you need a CYP3A4 class list (source TBD, verify) |
| `monitoring` | `measurements[]` with LOINC (SBP 8480-6, DBP 8462-4, HR 8867-4, weight 29463-7, height 8302-2) + `timing[]` | MEASUREMENT.measurement_source_value / concept by LOINC |
| `conditions[]` | `system` SNOMED CT or RxNorm, `code`, `role` (excludes / requires / allergy_to) | allergy rules use RxNorm 40114 as the allergen (no guessed SNOMED) |
| `provenance` | `set_id`, `label_version`, `label_effective_date`, `label_subsection`, `source_kind` (paragraph / table_cell), exact `source_quote`, `quote_verified` | show this when a rule fires |
| `verify_notes[]` | open questions for a human | read before trusting the check |

Verdicts per rule per visit: `concordant` / `deviation` / `not_applicable` / `needs_clinician` (see `demo/patient1.json`).

## Facts checked today (2026-11-12)

- Intuniv SPL **v44, effectiveTime 2025-06-23** (the DailyMed page date may differ; use the SPL value).
- Guanfacine ingredient RxCUI **40114**; Intuniv brand name 862007 (RxNav `related.json` for 862006).
- All five LOINC codes match the FHIR vital-signs value set.
- Gemini 3.1 Flash-Lite list price $0.25 / $1.50 per 1M in/out (third-party trackers citing ai.google.dev). **Verify** before reporting.

## Verify list

- SNOMED 406506008 (ADHD) in `GUAN-1-indication`.
- CYP3A4 strong/moderate class list: the label examples are not exhaustive.
- IR guanfacine product list for the conversion rules.
- Real OMOP: are vitals, allergies, and meds structured or notes-only? This decides whether `checker` is `code` or `llm`.
- Real OMOP drug_concept_ids are real concepts (per Coco): join CONCEPT (vocabulary_id='RxNorm') → concept_code = RxCUI. Only the synthetic sheet uses placeholders (2000000001/2 for 2 mg and 3 mg); the demo matches those by drug name.

## Demo (`demo_app.py`)

```bash
.venv/bin/pip install streamlit pandas z3-solver openpyxl matplotlib
.venv/bin/streamlit run demo_app.py        # http://localhost:8501
```

Tabs: Abstract → 1 FDA label → 2 Chunking → 3 Chunk → rules → 4 Score vs gold → 5 Duplicates → 6 Full pipeline.
Everything loads from saved results (`runs/`, `demo_cache/`), so no API key is needed to click through.
The two "run live" buttons call Gemini via Hopscotch (`.env`): rule extraction (≈$0.04) and one **synthetic** patient.
Tab 6 runs `concordance_pipeline.py` on synthetic Intuniv patients 1, 2, 9 with `demo_clients.HopscotchNotesClient`
in place of SecureGPT; that swap is for synthetic data only, real notes must go through SecureGPT.

- Hand-review decisions for each run: `runs/*.matches.json` (`score_rules.py --matches` reproduces 8/17, 16/17, 16/17).
- Poster figure: `python poster/make_poster_figure.py` → `poster/rule_extraction_poster.{png,pdf}`.
- Note for `concordance_pipeline.py`: `--rules <file>` skips `adapt_rule`, so a v2 rules file fails in the solver;
  the demo pre-adapts the rules (`demo_cache/v2_rules_adapted.json`).
