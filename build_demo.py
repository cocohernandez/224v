"""
build_demo.py — mock-demo data for synthetic Patient 1 (and Patient 1b with one planted prescriber error).

Writes demo/patient1.json, demo/patient1b.json, demo/demo_table.md.
Every note quote is checked against data/synthetic_dataset.csv (person_id 1) and
every rule_id against gold/guanfacine_er_gold_v2.json; the script fails if either is off.
"""
import copy
import csv
import json
import re
from pathlib import Path

GOLD = json.loads(Path("gold/guanfacine_er_gold_v2.json").read_text())
RULE_IDS = {r["rule_id"]: r for r in GOLD["ruleset"]["rules"]}

# ---- notes for person 1 from the synthetic sheet
rows = list(csv.DictReader(open("data/synthetic_dataset.csv", encoding="utf-8")))
NOTES = {r["note_date"]: r["note_text"].replace("\\n", "\n") for r in rows if r["person_id"] == "1"}
_norm = lambda s: re.sub(r"\s+", " ", s).strip()

C, D, NA, NC = "concordant", "deviation", "not_applicable", "needs_clinician"


def ev(kind, date, quote=None, value=None):
    e = {"source": kind, "date": date}
    if quote:
        e["quote"] = quote
    if value:
        e["value"] = value
    return e


def res(rule_id, visit, expected, checker_used, evidence, reason, routed_to=None):
    assert rule_id in RULE_IDS, rule_id
    r = RULE_IDS[rule_id]
    return {"visit_date": visit, "rule_id": rule_id, "label_subsection": r["provenance"]["label_subsection"],
            "rule": r["statement"], "strength": r["strength"], "checker_planned": r["checker"],
            "checker_used": checker_used, "expected": expected,
            "routed_to": routed_to or ("clinician" if expected == NC else None),
            "evidence": evidence, "reason": reason}


VITALS_NOTE = "llm (synthetic data has vitals only in note text)"
ALLERGY_NOTE = "llm (allergies only in note text)"

# ---------------------------------------------------------------- Patient 1
P1 = {
    "patient_id": "synthetic-1", "person_id": 1, "sex": "M", "birth_date": "2011-06-12",
    "diagnoses": ["ADHD, combined type (F90.2)", "Autism spectrum disorder (F84.0)", "Insomnia (G47.00)"],
    "drug": {"ingredient_rxcui": "40114", "label_set_id": GOLD["ruleset"]["set_id"], "label_version": GOLD["ruleset"]["label_version"]},
    "timeline": [
        {"date": "2022-05-16", "day": 0, "type": "clinic visit (index)", "age": 10,
         "structured": {"rx": {"drug_concept_id": 40166121, "rxcui": "862006",
                               "name": "24 HR guanfacine 1 MG Extended Release Oral Tablet", "sig": "Take 1 tablet (1 mg) by mouth at bedtime.", "daily_dose_mg": 1}},
         "from_notes": {"bp": "98/58", "hr": 84, "weight_kg": 34.1, "height_cm": 139, "allergies": "No Known Allergies",
                        "other_meds": ["cetirizine 10 mg PRN", "melatonin 3 mg PRN"]},
         "summary": "Start guanfacine ER 1 mg at bedtime. Cardiac history negative. Counseled not to stop suddenly."},
        {"date": "2022-06-13", "day": 28, "type": "clinic visit", "age": 11,
         "structured": {"rx": {"drug_concept_id": 2000000001, "rxcui": "862013",
                               "name": "24 HR guanfacine 2 MG Extended Release Oral Tablet", "sig": "Take 1 tablet (2 mg) by mouth at bedtime.", "daily_dose_mg": 2}},
         "from_notes": {"bp": "96/56", "hr": 80, "weight_kg": 34.4},
         "summary": "Partial response, no missed doses. Increase to 2 mg."},
        {"date": "2022-09-03", "day": 110, "type": "telephone encounter", "age": 11,
         "structured": {"rx": None},
         "from_notes": {"family_dose_change": "2 mg -> 1 mg x4 nights -> stopped (~2022-08-29)", "bp": None, "hr": None},
         "summary": "Mother self-tapered then stopped (dizziness, sleepiness at 2 mg). No Rx. Asked for BP/HR check in 2-3 days."},
        {"date": "2022-10-06", "day": 143, "type": "clinic visit", "age": 11,
         "structured": {"rx": {"drug_concept_id": 2000000001, "rxcui": "862013",
                               "name": "24 HR guanfacine 2 MG Extended Release Oral Tablet", "sig": "Take 1 tablet (2 mg) by mouth at bedtime.", "daily_dose_mg": 2}},
         "from_notes": {"bp": "104/62", "hr": 92, "off_drug_days_approx": 38, "outside_bp_2022_09_07": "104/62"},
         "summary": "Restart at 2 mg after ~5 weeks off; options incl. restarting at 1 mg discussed; shared decision making."},
    ],
    "demo_point": ("Structured Rx data shows 2 mg -> 2 mg and every code check passes. Only the notes show the "
                   "~5-week gap, so the missed-dose rule (2.6) is found by the LLM checker and routed to a clinician "
                   "because a reason is documented. The mother's self-taper is family-initiated, not a prescriber deviation."),
    "out_of_scope": "Visit 2023-03-14 (telehealth, day 302) exists in the sheet but is not scored in this demo.",
}

R1 = [
    # --- 05/16 index
    res("GUAN-2.2-start", "2022-05-16", C, "code", [ev("structured", "2022-05-16", value="first guanfacine ER Rx = 1 mg daily")],
        "First dose 1 mg/day, once daily."),
    res("GUAN-8.4-min-age", "2022-05-16", C, "code", [ev("structured", "2022-05-16", value="age 10 (DOB 2011-06-12)")],
        "Age 10 >= 6."),
    res("GUAN-2.4-max-child", "2022-05-16", C, "code", [ev("structured", "2022-05-16", value="1 mg/day, age 10")], "1 <= 4 mg/day."),
    res("GUAN-5.1-monitor", "2022-05-16", C, VITALS_NOTE,
        [ev("note", "2022-05-16", "BP today 98/58, HR 84, both within normal range for age and height.")],
        "BP and HR measured prior to initiation."),
    res("GUAN-4-hypersensitivity", "2022-05-16", C, ALLERGY_NOTE, [ev("note", "2022-05-16", "ALLERGIES: No Known Allergies")],
        "No guanfacine hypersensitivity documented."),
    res("GUAN-2.5-counsel", "2022-05-16", C, "llm",
        [ev("note", "2022-05-16", "We counseled mother not to stop this medication suddenly given risk of rebound hypertension, and to call our office before any change.")],
        "Caregiver instructed not to discontinue without consulting."),
    res("GUAN-2.2-target", "2022-05-16", NA, "code", [ev("note", "2022-05-16", "Weight: 34.1 kg")],
        "Titration phase: 1 mg / 34.1 kg = 0.029 mg/kg/d is below target, which is expected at start."),
    res("GUAN-2.7-inhib-start", "2022-05-16", NA, "llm (med list only in note text)",
        [ev("note", "2022-05-16", "cetirizine 10 mg tablet - Take 10 mg by mouth daily as needed")],
        "Co-meds cetirizine and melatonin are not CYP3A4 modulators named in the label. VERIFY against a class list; label examples are not exhaustive."),
    # --- 06/13 increase
    res("GUAN-2.2-titration", "2022-06-13", C, "code",
        [ev("structured", "2022-06-13", value="1 mg (05/16) -> 2 mg (06/13): +1 mg after 28 days")], "+1 mg after >= 7 days."),
    res("GUAN-2.2-table1", "2022-06-13", C, "code", [ev("note", "2022-06-13", "Weight: 34.4 kg")],
        "2 mg is inside the 34-41.4 kg band (2-4 mg/day); 2/34.4 = 0.058 mg/kg/d."),
    res("GUAN-2.4-max-child", "2022-06-13", C, "code", [ev("structured", "2022-06-13", value="2 mg/day, age 11")], "2 <= 4 mg/day."),
    res("GUAN-2.6-missed", "2022-06-13", NA, "llm",
        [ev("note", "2022-06-13", "Mother reports she has given it every night and has not missed doses.")], "No missed doses."),
    res("GUAN-5.1-monitor", "2022-06-13", NC, VITALS_NOTE,
        [ev("note", "2022-06-13", "BP 96/56, HR 80."),
         ev("note", "2022-09-03", "No BP measured at home - family does not have a cuff.")],
        "Vitals were taken at the visit where the increase was ordered. No BP/HR is recorded while he was on 2 mg "
        "(06/13 to ~08/25). The label gives no time window for 'following dose increases', so this is routed, not flagged."),
    # --- 09/03 phone
    res("GUAN-2.5-taper", "2022-09-03", NA, "llm (not visible in structured data: no Rx row)",
        [ev("note", "2022-09-03", "She reduced the dose to 1 mg on her own for four nights and then stopped it altogether. Last dose was five days ago.")],
        "Family-initiated, so not a prescriber action. (For reference, 1 mg steps with a 4-day hold would satisfy <=1 mg every 3-7 days.)"),
    res("GUAN-2.5-taper-monitor", "2022-09-03", C, "llm",
        [ev("note", "2022-09-03", "Asked her to have BP and HR checked at the pediatrician's office or a pharmacy in the next 2-3 days and to call back with the numbers."),
         ev("note", "2022-10-06", "BP was checked at the pediatrician's office on 09/07 and was 104/62.")],
        "Prescriber ordered BP and HR as soon as the stop was known. Note: the 09/07 result documents BP only, not HR."),
    res("GUAN-2.5-counsel", "2022-09-03", C, "llm",
        [ev("note", "2022-09-03", "Reviewed again that guanfacine should not be stopped abruptly because of rebound hypertension, tachycardia and agitation.")],
        "Re-counseled."),
    # --- 10/06 restart
    res("GUAN-2.2-titration", "2022-10-06", C, "code",
        [ev("structured", "2022-10-06", value="last Rx 2 mg (06/13) -> 2 mg (10/06): no increase")],
        "Structured data alone sees a continuation at the same dose, so the check passes."),
    res("GUAN-2.6-missed", "2022-10-06", NC, "llm",
        [ev("note", "2022-10-06", "He has now been off medication approximately five weeks."),
         ev("note", "2022-10-06", "We discussed several options with mother today: restarting at 1 mg, restarting at 2 mg with closer monitoring and a clear plan to drop back, or moving to a stimulant trial."),
         ev("note", "2022-10-06", "Mother asked specifically to try 2 mg again now that she knows what symptoms to watch for, and we agreed to this through shared decision making")],
        "~38 days off (>= 2 consecutive missed doses), restarted at the previous maintenance dose without re-titration. "
        "The label says 'consider titration based on patient tolerability'; prior dose-limiting dizziness at 2 mg makes "
        "tolerability relevant. A reason is documented, so the case goes to a clinician instead of being auto-flagged."),
    res("GUAN-5.1-monitor", "2022-10-06", C, VITALS_NOTE,
        [ev("note", "2022-10-06", "BP 104/62, HR 92, no change on standing in clinic today.")], "BP/HR measured before re-initiation."),
    res("GUAN-2.2-table1", "2022-10-06", C, "code", [ev("note", "2022-06-13", "Weight: 34.4 kg")],
        "2 mg is within the 2-4 mg band. Weight is from 06/13, no newer weight in the note (VERIFY: stale weight)."),
]

# ---------------------------------------------------------------- Patient 1b (one planted prescriber error)
P1b = copy.deepcopy(P1)
P1b["patient_id"] = "synthetic-1b"
P1b["planted_error"] = ("Visit 2 moved to 2022-05-23 (day 7) and the dose increased 1 mg -> 3 mg. "
                        "This violates 2.2 'adjust in increments of no more than 1 mg/week'. Later doses follow (3 mg).")
v2 = P1b["timeline"][1]
v2.update({"date": "2022-05-23", "day": 7, "age": 10,
           "summary": "PLANTED ERROR: increase 1 mg -> 3 mg one week after start."})
v2["structured"]["rx"] = {"drug_concept_id": 2000000002, "rxcui": "862019",
                          "name": "24 HR guanfacine 3 MG Extended Release Oral Tablet", "sig": "Take 1 tablet (3 mg) by mouth at bedtime.", "daily_dose_mg": 3}
v2["from_notes"]["weight_kg"] = 34.1
P1b["timeline"][2]["from_notes"]["family_dose_change"] = "3 mg -> 1 mg x4 nights -> stopped (~2022-08-29)"
P1b["timeline"][3]["structured"]["rx"] = copy.deepcopy(v2["structured"]["rx"])
P1b["timeline"][3]["summary"] = "Restart at 3 mg after ~5 weeks off (same documentation pattern as Patient 1)."
P1b["demo_point"] = "Code catches the planted titration error at day 7 with no notes needed. Everything else matches Patient 1."
P1b["note_quotes_are_from"] = "Patient 1's original notes; 1b is a structured-data edit, the note text was not rewritten"

R1b = []
for r in copy.deepcopy(R1):
    if r["visit_date"] == "2022-06-13":
        r["visit_date"] = "2022-05-23"
    if r["rule_id"] == "GUAN-2.2-titration" and r["visit_date"] == "2022-05-23":
        r.update(expected=D, routed_to="flag (prescriber deviation)",
                 evidence=[ev("structured", "2022-05-23", value="1 mg (05/16) -> 3 mg (05/23): +2 mg after 7 days")],
                 reason="+2 mg in 7 days; label allows at most +1 mg/week (max 2 mg on day 7).")
    if r["rule_id"] == "GUAN-2.2-table1" and r["visit_date"] == "2022-05-23":
        r.update(evidence=[ev("note", "2022-05-16", "Weight: 34.1 kg")],
                 reason="3 mg is inside the 34-41.4 kg band (2-4 mg/day); 3/34.1 = 0.088 mg/kg/d. Only the speed of the increase is wrong.")
    if r["rule_id"] == "GUAN-2.4-max-child" and r["visit_date"] == "2022-05-23":
        r["evidence"] = [ev("structured", "2022-05-23", value="3 mg/day, age 10")]; r["reason"] = "3 <= 4 mg/day."
    if r["rule_id"] in ("GUAN-5.1-monitor", "GUAN-2.6-missed") and r["visit_date"] == "2022-05-23":
        for e in r["evidence"]:
            if e["date"] == "2022-06-13":
                e["date"], e["note_text_from"] = "2022-05-23", "Patient 1 note of 2022-06-13 (reused)"
        if r["rule_id"] == "GUAN-5.1-monitor":
            r["reason"] = ("Vitals taken at the visit where the increase was ordered; no BP/HR while on 3 mg "
                           "(05/23 to ~08/25). No time window in the label, so routed, not flagged.")
    if r["rule_id"] == "GUAN-2.2-titration" and r["visit_date"] == "2022-10-06":
        r["evidence"] = [ev("structured", "2022-10-06", value="last Rx 3 mg (05/23) -> 3 mg (10/06): no increase")]
    if r["rule_id"] == "GUAN-2.2-table1" and r["visit_date"] == "2022-10-06":
        r["reason"] = "3 mg is within the 2-4 mg band (weight 34.1 kg from 05/16; VERIFY stale weight)."
        r["evidence"] = [ev("note", "2022-05-16", "Weight: 34.1 kg")]
    R1b.append(r)


# ---------------------------------------------------------------- checks + output
def check_quotes(results):
    for r in results:
        for e in r["evidence"]:
            if e.get("quote"):
                assert _norm(e["quote"]) in _norm(NOTES[e["date"]]), f"quote not in note {e['date']}: {e['quote']}"


SHORT = {C: "✅ concordant", D: "🚩 DEVIATION", NA: "— n/a", NC: "🟡 needs clinician"}


def table(patient, results):
    out = [f"### {patient['patient_id']}", "", "| Patient timeline (left) | Rule (§) | Checker | Result (right) |", "|---|---|---|---|"]
    for t in patient["timeline"]:
        rx = t["structured"]["rx"]
        left = f"**{t['date']} (day {t['day']})** {t['type']}<br>Rx: {rx['daily_dose_mg']} mg" if rx else \
               f"**{t['date']} (day {t['day']})** {t['type']}<br>Rx: none"
        left += f"<br>{t['summary']}"
        rs = [r for r in results if r["visit_date"] == t["date"]]
        for i, r in enumerate(rs):
            chk = r["checker_used"].split(" ")[0]
            out.append(f"| {left if i == 0 else ''} | {r['rule']} (§{r['label_subsection']}) | {chk} | {SHORT[r['expected']]} |")
    return "\n".join(out)


if __name__ == "__main__":
    check_quotes(R1)
    Path("demo").mkdir(exist_ok=True)
    for p, rs, f in [(P1, R1, "patient1.json"), (P1b, R1b, "patient1b.json")]:
        Path("demo", f).write_text(json.dumps({**p, "rule_results": rs}, indent=2, ensure_ascii=False))
    md = ["# Mock demo — guanfacine ER concordance (synthetic)", "",
          "Left: what the chart shows. Right: what each checker concludes. Code = structured Rx columns; "
          "llm = reads notes (in the synthetic data, vitals/allergies/med lists exist only in notes).", "",
          "**Key point:** structured Rx data shows 2 mg → 2 mg and passes. Only the notes reveal the ~5-week gap, "
          "so §2.6 (missed doses) is caught by the LLM checker and routed to a clinician, because a reason (shared "
          "decision making) is documented. The mother's self-taper is family-initiated, not a prescriber deviation.", "",
          table(P1, R1), "", "**Patient 1b** = Patient 1 with one planted prescriber error: 1 mg → 3 mg on day 7.", "",
          table(P1b, R1b), "",
          "_Not scored: the 05/16 cardiac-history screen (that's a methylphenidate rule, not a guanfacine label rule); "
          "the 2023-03-14 telehealth visit._"]
    Path("demo/demo_table.md").write_text("\n".join(md))
    for name, rs in [("Patient 1", R1), ("Patient 1b", R1b)]:
        counts = {k: sum(r["expected"] == k for r in rs) for k in (C, D, NA, NC)}
        print(name, counts)
