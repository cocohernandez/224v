# CS 224V project context (handoff from a Claude chat, 2026-11-12)

Coco (rule translation) + Yannick (patient matching). Project: "Building an Agentic LLM Pipeline to Assess
Clinical Concordance of ADHD Prescribing in Pediatric Patients." Mentor: Jeongyeon Kim.
Progress update due **Mon Nov 16, 12:00 noon** (progress doc "Completed" column).

## Pipeline (plain English)
1. Rules are built **once per drug, ahead of time**: `label_to_rules.py` takes a DailyMed set ID / RxCUI,
   pulls the FDA label, and an LLM turns it into rules (one JSON file per drug).
2. Per patient (Yannick): the drug comes from **structured prescription data** (OMOP DRUG_EXPOSURE →
   CONCEPT → RxNorm code), not from notes. That picks the rules file.
3. Checking: code for structured data (doses, dates, age); LLM reads notes for what structured data lacks
   (in the synthetic data vitals, allergies, med lists exist ONLY in note text); clinician for judgment.
Coco only uses public labels + the synthetic dataset. Real notes (PHI) must use a local model on GCP.

## Files
- `label_to_rules.py` — Yannick's original script + new flags: `--per-section` (structure-based chunking:
  one call per label subsection, tables kept as markdown rows, unnumbered headings folded in, no 40k cut-off,
  Pediatric Use sent once), `--schema v2`, `--dry-run`, `--provider hopscotch`, cost per run, API retries.
  Default run (no new flags) = original behavior = baseline.
- `spl_sections.py` — SPL XML → subsection chunks. `llm_client.py` — Hopscotch (OpenAI-compatible) adapter.
- `rules_schema.py` — new grounded schema v2 (RxNorm, FHIR-style dose fields w/ UCUM, LOINC, SNOMED,
  label subsection + exact quote, `strength` = required/recommended/consider/not_established). Contract with Yannick.
- `build_gold.py` → `gold/guanfacine_er_gold_v2.json` — 17 gold rules (original 10-row table split). Agreed with
  Yannick 2026-12-01: report against 17 only; `--with-proposed` gives the old 25. All quotes verbatim from Intuniv SPL v44 (effectiveTime 2025-06-23), see
  `data/intuniv_v44_sections.md`.
- `score_rules.py` — recall / precision / quote failures / per-rule table + `*.misses.csv` (Task 3).
- `view_rules.py` — renders any rules JSON as a filterable HTML page (`--gold` adds closest-gold column).
- `build_demo.py` → `demo/` — Patient 1 / 1b mock demo (expected verdict per rule per visit).
- `tests/` — `python -m pytest -q tests` (14 offline tests, fake LLM). Coco's Mac: Python 3.9 + google-genai 1.47 works.

## Results so far (Intuniv)
- **The old "9/15" was never a real count**: the script docstring said "9 accurate rules out of about 15" (an estimate).
- Pilot run `runs/intuniv_rules.json` (whole label, Gemini 3.1 Flash-Lite, old schema): 9 rules extracted,
  **precision 9/9**, **recall 8/17 core** (9/25 all), 0 quote failures.
  Misses (`runs/intuniv_rules.misses.csv`): 8 too implicit, 5 buried in table, 3 no slot in old schema
  (no type for target range / missed dose / counseling), 0 wrong section.
- Yannick's finding: Table 1 header ("Target dose range (0.05 to 0.12 mg/kg/day)") was lost because
  `clean()` flattened the table. Fixed by markdown tables + per-section + v2 `weight_bands`.
- Per-section run `runs/v1_persec.json` (Gemini direct): **46 rules, 46/46 quotes verified, 22 calls,
  $0.0386**. NOT YET SCORED. Expected mix: real new rules (recall↑) + duplicates across repeated label
  sections (2.5/5.4 taper, 2.2/2.4 dose ceilings, 2.7/7 CYP3A4) + non-rules (e.g. §8.1 pregnancy) (precision↓).
  Likely next step to propose: a cross-section dedup/merge step.
- 2026-11-12 updates: gold now = 17 core only (`build_gold.py --with-proposed` restores 25). Hand review of the
  46 in `runs/v1_persec_audit.md` (16/17 found, 6 dups, 17/46 typed other). Added 4 v2 types (administration,
  caution_population, organ_impairment_adjustment, indication) + type guide/compound-split in V2_EXTRA.
  `runs/v2_persec.json` (per-section, v2, Hopscotch): 46 rules, 46 quotes ok, $0.040; other 17→1; mg/kg target
  now extracted (§2.4, scorer misses it); adjunctive >4 mg rule now MISSED; "not evaluated" max doses still
  strength=required; 4 dups (2.5/5.4, 2.7/7).

## Corrections made during the chat (don't repeat these mistakes)
- Coco's/Yannick's script already skips Highlights `<excerpt>` blocks — no Highlights-duplication bug.
- Quote checking and DailyMed retrieval were already in the original script; what's new is codes,
  dose ranges/steps, exact subsection, strictness, per-section chunking, table structure.
- No literature search has been done. Grounding = official standards (FDA label, RxNorm, LOINC, SNOMED, FHIR).
  Coco's friend is doing the literature review (rule-type taxonomy, label→computable rules, LLM note
  extraction, EHR concordance checking).

## Next steps
1. Score the 46: `python score_rules.py --gold gold/guanfacine_er_gold_v2.json --extracted runs/v1_persec.json --label-text data/intuniv_v44_sections.md --interactive --matches runs/v1_persec.matches.json`
2. Optional runs: `--per-section --schema v2 --ingredient-rxcui 40114 --product-rxcuis 862006,862013,862019,862025,862010,862015,862021,862027`;
   larger model (`gemini-3.8-flash`, needs `--price-in/--price-out`).
3. Write the Nov 16 "Completed" lines from the scored numbers (5 lines).
4. Questions for Yannick: structured vs notes-only vitals/allergies/meds in real OMOP; which ADHD drugs are
   most common in the cohort (next gold sets); is `rules_schema.py` usable as-is; which local model reads real notes.

## Verify list
SNOMED 406506008 (ADHD); a CYP3A4 strong/moderate class list (label examples aren't exhaustive);
IR guanfacine product list; Gemini/Hopscotch prices before reporting cost.

## Coco's preferences
Plain-English explanations, minimal jargon, short answers. Commits: conventional commits, lowercase,
present tense, no period (feat/fix/docs/refactor/chore/style), keep Claude as co-author.
Never commit `.env` (keys) or `.venv/`. Repo is private.