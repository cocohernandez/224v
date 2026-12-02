"""
build_gold.py — writes gold/guanfacine_er_gold_v2.json (atomic, schema-validated).

Every source_quote below was copied from the Intuniv SPL XML, set ID
b972af81-3a37-40be-9fe1-3ddf59852528, version 44, effectiveTime 20250623,
retrieved 2026-11-12 from the DailyMed v2 web service.
Run:  python build_gold.py      (validates every rule against rules_schema.py)
"""
import json
from pathlib import Path

from rules_schema import RuleSet

SET_ID = "b972af81-3a37-40be-9fe1-3ddf59852528"
VERSION, EFF = "44", "2025-06-23"
RX = {"ingredient_rxcui": "40114", "ingredient_name": "guanfacine",
      # generic 24 HR ER 1/2/3/4 mg, then Intuniv brand 1/2/3/4 mg (from the DailyMed page)
      "product_rxcuis": ["862006", "862013", "862019", "862025", "862010", "862015", "862021", "862027"]}
BP_HR = [{"name": "Systolic blood pressure", "loinc_code": "8480-6", "unit": "mm[Hg]"},
         {"name": "Diastolic blood pressure", "loinc_code": "8462-4", "unit": "mm[Hg]"},
         {"name": "Heart rate", "loinc_code": "8867-4", "unit": "/min"}]
INHIB = {"mechanism_class": "strong or moderate CYP3A4 inhibitor",
         "examples": [{"name": "ketoconazole"}, {"name": "fluconazole"}]}   # 2.7 names ketoconazole; 7 adds fluconazole
INDUC = {"mechanism_class": "strong or moderate CYP3A4 inducer",
         "examples": [{"name": "carbamazepine"}, {"name": "rifampin"}, {"name": "efavirenz"}]}  # 2.7: carbamazepine; 7: rifampin, efavirenz
STIM = {"description": "with psychostimulant (adjunctive therapy)", "present": True, "drug_class": "CNS stimulant"}


def q(n): return {"value": n, "unit": "mg"}
def qd(n): return {"value": n, "unit": "mg/d"}
def days(lo, hi): return {"low": {"value": lo, "unit": "d"}, "high": {"value": hi, "unit": "d"}}


def prov(sub, quote, kind="paragraph"):
    return {"set_id": SET_ID, "label_version": VERSION, "label_effective_date": EFF,
            "label_subsection": sub, "source_kind": kind, "source_quote": quote}


def R(rid, rtype, statement, strength, checker, source, sub, quote, *, kind="paragraph",
      data=(), tier="core", v1=None, hint=None, **extra):
    rule = {"rule_id": rid, "drug_name": "guanfacine ER (Intuniv)", "rule_type": rtype,
            "statement": statement, "strength": strength, "checker": checker, "data_source": source,
            "data_needed": list(data), "rxnorm": RX, "provenance": prov(sub, quote, kind), **extra}
    meta = {"tier": tier, "v1_rule": v1, "miss_hint": hint}
    return rule, meta


INTERACTION_NOTE = ("'recommended level' = the Table 1 weight-based target; checker must resolve it "
                    "from weight before applying the multiplier")

RULES = [
    R("GUAN-2.2-start", "start_dose", "Start at 1 mg/day, once daily.", "recommended", "code", "structured",
      "2.2", "Begin at a dose of 1 mg/day", data=["first Rx dose"], v1=1,
      dose={"dose_range": {"low": qd(1), "high": qd(1)}, "frequency_per_day": 1}),
    R("GUAN-2.2-titration", "titration_step", "Increase by no more than 1 mg per week.", "recommended", "code",
      "structured", "2.2", "adjust in increments of no more than 1 mg/week", data=["Rx dose history with dates"], v1=2,
      dose={"step": {"direction": "increase", "max_step": q(1), "min_interval_days": 7}}),
    R("GUAN-2.2-target", "dose_target_range", "Maintenance target 0.05-0.12 mg/kg/day (1-7 mg/day total).",
      "recommended", "code", "structured_and_notes", "2.2",
      "the recommended target dose range depending on clinical response and tolerability for INTUNIV is 0.05 to 0.12 mg/kg/day (total daily dose between 1 to 7 mg)",
      data=["daily dose", "weight"], v1=3,
      dose={"dose_range": {"low": {"value": 0.05, "unit": "mg/kg/d"}, "high": {"value": 0.12, "unit": "mg/kg/d"}}},
      verify_notes=["Applies to maintenance; doses below target during titration are expected, not deviations"]),
    R("GUAN-2.2-table1", "dose_target_range", "Weight-band target ranges from Table 1.", "recommended", "code",
      "structured_and_notes", "2.2", "Target dose range (0.05 to 0.12 mg/kg/day)", kind="table_cell",
      data=["daily dose", "weight"], tier="proposed", v1=3, hint="buried_in_table",
      dose={"weight_bands": [
          {"weight_min_kg": 25, "weight_max_kg": 33.9, "dose_range": {"low": qd(2), "high": qd(3)}},
          {"weight_min_kg": 34, "weight_max_kg": 41.4, "dose_range": {"low": qd(2), "high": qd(4)}},
          {"weight_min_kg": 41.5, "weight_max_kg": 49.4, "dose_range": {"low": qd(3), "high": qd(5)}},
          {"weight_min_kg": 49.5, "weight_max_kg": 58.4, "dose_range": {"low": qd(3), "high": qd(6)}},
          {"weight_min_kg": 58.5, "weight_max_kg": 91, "dose_range": {"low": qd(4), "high": qd(7)}},
          {"weight_min_kg": 91.01, "weight_max_kg": None, "dose_range": {"low": qd(5), "high": qd(7)}}]},
      verify_notes=["Label row is '>91 kg'; encoded as weight_min 91.01"]),
    R("GUAN-2.4-max-child", "dose_max", "Doses >4 mg/day not evaluated in ages 6-12.", "not_established", "code",
      "structured", "2.4", "Doses above 4 mg/day have not been evaluated in children (ages 6 to 12 years)",
      data=["daily dose", "age"], v1=3, hint="too_implicit",
      dose={"dose_range": {"high": qd(4)}}, population={"age_min_years": 6, "age_max_years": 12}),
    R("GUAN-2.4-max-adolescent", "dose_max", "Doses >7 mg/day not evaluated in ages 13-17.", "not_established",
      "code", "structured", "2.4", "above 7 mg/day have not been evaluated in adolescents (ages 13 to 17 years)",
      data=["daily dose", "age"], v1=3, hint="too_implicit",
      dose={"dose_range": {"high": qd(7)}}, population={"age_min_years": 13, "age_max_years": 17}),
    R("GUAN-2.2-max-adjunctive", "dose_max", "With a stimulant, doses >4 mg/day not studied.", "not_established",
      "code", "structured", "2.2", "Doses above 4 mg/day have not been studied in adjunctive trials.",
      data=["daily dose", "concurrent stimulant Rx"], v1=3, hint="too_implicit",
      dose={"dose_range": {"high": qd(4)}}, population={"concurrent_therapy": [STIM]}),
    R("GUAN-2.3-no-mg-for-mg", "dose_conversion", "Do not convert from IR guanfacine mg-for-mg.", "required",
      "code", "structured", "2.3",
      "Do not substitute for immediate-release guanfacine tablets on a milligram-per-milligram basis",
      data=["prior IR guanfacine Rx", "first ER dose"], v1=4,
      verify_notes=["IR = guanfacine (40114) products NOT in product_rxcuis; Yannick to confirm the IR SCD list"]),
    R("GUAN-2.3-switch-retitrate", "dose_conversion", "When switching from IR: stop IR, then titrate ER per 2.2.",
      "required", "code", "structured", "2.3",
      "If switching from immediate-release guanfacine, discontinue that treatment, and titrate with INTUNIV following above recommended schedule.",
      data=["prior IR guanfacine Rx", "ER Rx history"], v1=4),
    R("GUAN-2.5-taper", "taper_required", "When stopping, taper by <=1 mg every 3-7 days.", "required", "code",
      "structured_and_notes", "2.5", "Taper the daily dose in decrements of no more than 1 mg every 3 to 7 days",
      data=["Rx dose history at stop"], v1=5,
      dose={"step": {"direction": "decrease", "max_step": q(1), "min_interval_days": 3, "max_interval_days": 7}},
      verify_notes=["Applies to prescriber-directed stops; a family-initiated stop is not a prescriber deviation"]),
    R("GUAN-2.5-taper-monitor", "required_monitoring", "Monitor BP and pulse when reducing or stopping.",
      "required", "code", "structured_and_notes", "2.5",
      "Monitor blood pressure and pulse when reducing the dose or discontinuing the drug.", data=["vitals with dates"],
      v1=5, monitoring={"measurements": BP_HR, "timing": ["during_dose_reduction", "at_discontinuation"]}),
    R("GUAN-2.5-counsel", "counseling", "Instruct patient/caregiver not to stop without consulting the provider.",
      "recommended", "llm", "notes", "2.5",
      "Patients/caregivers should be instructed not to discontinue INTUNIV without consulting their health care provider.",
      data=["counseling documentation"], tier="proposed"),
    R("GUAN-2.6-missed", "missed_dose", "After >=2 consecutive missed doses, consider re-titrating.", "consider",
      "llm", "structured_and_notes", "2.6",
      "When reinitiating patients to the previous maintenance dose after two or more missed consecutive doses, consider titration based on patient tolerability.",
      data=["adherence / gap documentation", "restart dose"], v1=10, hint="too_implicit"),
    R("GUAN-2.7-inhib-start", "drug_interaction", "Starting while on a CYP3A4 inhibitor: half the recommended dose.",
      "recommended", "code", "structured", "2.7", "Decrease INTUNIV dosage to half the recommended level.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], v1=6, hint="buried_in_table",
      dose={"relative_to_recommended": 0.5}, interaction={**INHIB, "scenario": "starting_while_on_modulator"},
      verify_notes=[INTERACTION_NOTE, "Example list is not exhaustive; Yannick needs a CYP3A4 class list (verify source)"]),
    R("GUAN-2.7-inhib-add", "drug_interaction", "Adding a CYP3A4 inhibitor: half the recommended dose.",
      "recommended", "code", "structured", "2.7", "Decrease INTUNIV dosage to half the recommended level.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], v1=6, hint="buried_in_table",
      dose={"relative_to_recommended": 0.5}, interaction={**INHIB, "scenario": "adding_modulator"},
      verify_notes=[INTERACTION_NOTE]),
    R("GUAN-2.7-inhib-stop", "drug_interaction", "Stopping a CYP3A4 inhibitor: return to recommended dose.",
      "recommended", "code", "structured", "2.7", "Increase INTUNIV dosage to recommended level.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], tier="proposed", hint="buried_in_table",
      dose={"relative_to_recommended": 1.0}, interaction={**INHIB, "scenario": "stopping_modulator"},
      verify_notes=[INTERACTION_NOTE]),
    R("GUAN-2.7-induc-start", "drug_interaction", "Starting while on a CYP3A4 inducer: consider up to 2x dose.",
      "consider", "code", "structured", "2.7", "Consider increasing INTUNIV dosage up to double the recommended level.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], v1=7, hint="buried_in_table",
      dose={"relative_to_recommended": 2.0}, interaction={**INDUC, "scenario": "starting_while_on_modulator"},
      verify_notes=[INTERACTION_NOTE, "2.0 is a ceiling ('up to double'), not a target"]),
    R("GUAN-2.7-induc-add", "drug_interaction", "Adding a CYP3A4 inducer: consider up to 2x over 1-2 weeks.",
      "consider", "code", "structured", "2.7",
      "Consider increasing INTUNIV dosage up to double the recommended level over 1 to 2 weeks.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], v1=7, hint="buried_in_table",
      dose={"relative_to_recommended": 2.0, "adjustment_window_days": days(7, 14)},
      interaction={**INDUC, "scenario": "adding_modulator"}, verify_notes=[INTERACTION_NOTE]),
    R("GUAN-2.7-induc-stop", "drug_interaction", "Stopping a CYP3A4 inducer: back to recommended over 1-2 weeks.",
      "recommended", "code", "structured", "2.7", "Decrease INTUNIV dosage to recommended level over 1 to 2 weeks.",
      kind="table_cell", data=["co-medications with dates", "dose", "weight"], tier="proposed", hint="buried_in_table",
      dose={"relative_to_recommended": 1.0, "adjustment_window_days": days(7, 14)},
      interaction={**INDUC, "scenario": "stopping_modulator"}, verify_notes=[INTERACTION_NOTE]),
    R("GUAN-5.1-monitor", "required_monitoring", "Measure BP and HR before start, after increases, and periodically.",
      "required", "code", "structured_and_notes", "5.1",
      "Measure heart rate and blood pressure prior to initiation of therapy, following dose increases, and periodically while on therapy.",
      data=["vitals with dates", "Rx dose history"], v1=8,
      monitoring={"measurements": BP_HR, "timing": ["before_start", "after_each_increase", "periodic"]},
      verify_notes=["Label gives no time window for 'following dose increases' or 'periodically'; "
                    "a missing measurement is routed to clinician, not auto-flagged as deviation"]),
    R("GUAN-5.1-antihypertensive", "required_monitoring", "With BP/HR-lowering co-meds: monitor BP/HR, adjust dose.",
      "required", "code", "structured_and_notes", "5.1",
      "Monitor blood pressure and heart rate, and adjust dosages accordingly in patients treated concomitantly with antihypertensives or other drugs that can reduce blood pressure or heart rate or increase the risk of syncope.",
      data=["co-medications", "vitals with dates"], tier="proposed",
      population={"concurrent_therapy": [{"description": "with antihypertensive or BP/HR-lowering drug",
                                          "present": True, "drug_class": "antihypertensive"}]},
      monitoring={"measurements": BP_HR, "timing": ["periodic"]}),
    R("GUAN-5.4-abrupt-followup", "required_monitoring", "After an abrupt stop, follow closely for rebound hypertension.",
      "required", "llm", "structured_and_notes", "5.4",
      "If abrupt discontinuation occurs (especially with concomitant stimulant use), patients should be closely followed for rebound hypertension.",
      data=["discontinuation documentation", "vitals after stop"], tier="proposed",
      monitoring={"measurements": BP_HR, "timing": ["after_discontinuation"]}),
    R("GUAN-4-hypersensitivity", "contraindication", "Contraindicated with prior hypersensitivity to guanfacine products.",
      "required", "code", "structured_and_notes", "4",
      "INTUNIV is contraindicated in patients with a history of a hypersensitivity reaction to INTUNIV or its inactive ingredients, or other products containing guanfacine.",
      data=["allergy list"], v1=9,
      conditions=[{"system": "RxNorm", "code": "40114", "display": "guanfacine", "role": "allergy_to"}],
      verify_notes=["'inactive ingredients' cannot be coded from the allergy list; checker covers the guanfacine part only"]),
    R("GUAN-8.4-min-age", "min_age", "Safety/efficacy not established under age 6.", "not_established", "code",
      "structured", "8.4", "Safety and efficacy of INTUNIV in pediatric patients less than 6 years of age have not been established.",
      data=["birth date", "Rx date"], tier="proposed", hint="too_implicit",
      population={"age_min_years": 6}),
    R("GUAN-1-indication", "other", "Indicated for ADHD, as monotherapy or adjunct to stimulants.", "recommended",
      "code", "structured", "1",
      "INTUNIV® is indicated for the treatment of Attention Deficit Hyperactivity Disorder (ADHD) as monotherapy and as adjunctive therapy to stimulant medications",
      data=["diagnosis list"], tier="proposed",
      conditions=[{"system": "SNOMED CT", "code": "406506008", "display": "Attention deficit hyperactivity disorder",
                   "role": "requires"}],
      verify_notes=["VERIFY SNOMED 406506008; synthetic data carries ICD-10 F90.2 in notes and names only in condition_concept_names"]),
]

V1_TABLE = {1: "start_dose: start at 1 mg once daily", 2: "titration_step: increase by <=1 mg per week",
            3: "dose_max: 0.05-0.12 mg/kg/day; >4 mg 6-12y; >7 mg 13-17y; adjunctive >4 mg",
            4: "dose_conversion: no mg-for-mg from IR; stop IR and re-titrate",
            5: "taper_required: <=1 mg every 3-7 days; monitor BP/HR", 6: "drug_interaction: CYP3A4 inhibitor halve dose",
            7: "drug_interaction: CYP3A4 inducer up to 2x over 1-2 weeks", 8: "required_monitoring: BP/HR",
            9: "contraindication: hypersensitivity", 10: "other: re-titrate after >=2 missed doses"}

if __name__ == "__main__":
    import sys
    # Default: only the 17 core rules (Yannick's original 10-rule table, split into atomic checks).
    # The 8 "proposed" extras stay defined above but are left out unless --with-proposed is given.
    keep = RULES if "--with-proposed" in sys.argv else [(r, m) for r, m in RULES if m["tier"] == "core"]
    rules = [r for r, _ in keep]
    meta = {r["rule_id"]: m for r, m in keep}
    rs = RuleSet(drug_name="guanfacine ER (Intuniv)", set_id=SET_ID, label_version=VERSION,
                 label_effective_date=EFF, rules=rules)          # raises if anything is invalid
    out = {"ruleset": json.loads(rs.model_dump_json(exclude_none=True)), "gold_meta": meta,
           "v1_rules": {str(k): v for k, v in V1_TABLE.items()}}
    Path("gold").mkdir(exist_ok=True)
    Path("gold/guanfacine_er_gold_v2.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    core = sum(m["tier"] == "core" for m in meta.values())
    print(f"wrote gold/guanfacine_er_gold_v2.json: {len(rules)} rules ({core} core, {len(rules)-core} proposed), "
          f"covering v1 rules {sorted({m['v1_rule'] for m in meta.values() if m['v1_rule']})}")
