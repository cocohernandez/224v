"""
rules_schema.py — grounded, machine-checkable label rules (CS 224V, rule-translation track).

One Rule = one atomic check. Every rule is grounded in:
  * RxNorm   (which drug / which products the rule applies to)
  * FHIR Dosage-style dose fields with UCUM units
  * LOINC    (what to measure, for monitoring rules)
  * SNOMED CT or RxNorm (diagnoses / allergies a rule depends on)
  * Provenance (DailyMed set ID, version, subsection, exact quote)

Design constraints
  * Pydantic v2.
  * Usable as a Gemini structured-output schema: no dict-typed fields, no
    extra="forbid" (both emit `additionalProperties`), no recursion.
    `gemini_schema()` returns an inlined, Gemini-safe JSON schema.
  * Validators run in Python after the model responds; their error
    messages are written to be fed back to the model on retry.
"""
from __future__ import annotations

import copy
import json
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

SCHEMA_VERSION = "2.0.0"

# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------


class RuleType(str, Enum):
    start_dose = "start_dose"                # first dose when starting the drug
    titration_step = "titration_step"        # max size / min spacing of increases
    dose_target_range = "dose_target_range"  # recommended range (mg/kg/d, weight bands)
    dose_max = "dose_max"                    # ceiling, or dose above which evidence is absent
    dose_conversion = "dose_conversion"      # switching from another formulation
    taper_required = "taper_required"        # how to reduce when stopping
    missed_dose = "missed_dose"              # what to do after missed doses
    drug_interaction = "drug_interaction"
    required_monitoring = "required_monitoring"
    contraindication = "contraindication"
    min_age = "min_age"                      # age below which safety/efficacy not established
    counseling = "counseling"                # instruct patient/caregiver
    administration = "administration"        # how to take it: food, swallow whole, time of day
    caution_population = "caution_population"  # extra care in at-risk patients (e.g. titrate slowly)
    organ_impairment_adjustment = "organ_impairment_adjustment"  # dose change for kidney/liver impairment
    indication = "indication"                # what the drug is approved for (diagnosis, ages)
    other = "other"


class Strength(str, Enum):
    """How binding the label language is. Drives the checker's verdict."""
    required = "required"              # "Do not...", "Measure...", "Taper..." -> violation = deviation
    recommended = "recommended"        # "should", "is recommended"           -> violation = deviation
    consider = "consider"              # "consider ..."                        -> violation = needs_clinician
    not_established = "not_established"  # "not evaluated / not studied / not established" -> needs_clinician


class Checker(str, Enum):
    code = "code"            # deterministic check on structured (OMOP) data
    llm = "llm"              # needs documentation found in clinical notes
    clinician = "clinician"  # needs clinical judgment


class DataSource(str, Enum):
    structured = "structured"
    notes = "notes"
    structured_and_notes = "structured_and_notes"


class InteractionScenario(str, Enum):
    """Columns of Intuniv label Table 2 (section 2.7); reusable for other labels."""
    starting_while_on_modulator = "starting_while_on_modulator"
    adding_modulator = "adding_modulator"
    stopping_modulator = "stopping_modulator"
    any = "any"


class MonitoringTiming(str, Enum):
    before_start = "before_start"
    after_each_increase = "after_each_increase"
    periodic = "periodic"
    during_dose_reduction = "during_dose_reduction"
    at_discontinuation = "at_discontinuation"
    after_discontinuation = "after_discontinuation"


class StepDirection(str, Enum):
    increase = "increase"
    decrease = "decrease"


class CodeSystem(str, Enum):
    snomed_ct = "SNOMED CT"
    rxnorm = "RxNorm"   # used for drug allergies: allergen = ingredient RxCUI


class ConditionRole(str, Enum):
    excludes = "excludes"        # rule fires if patient HAS it (contraindication)
    requires = "requires"        # rule applies only if patient has it
    allergy_to = "allergy_to"    # hypersensitivity to the coded substance


class SourceKind(str, Enum):
    paragraph = "paragraph"
    table_cell = "table_cell"
    highlights = "highlights"    # should not be used as a source; flagged by validator


# --------------------------------------------------------------------------
# FHIR-style building blocks (UCUM units)
# --------------------------------------------------------------------------

UCUM_UNITS = {"mg", "mg/d", "mg/kg/d", "kg", "a", "d", "wk", "mm[Hg]", "/min", "cm"}


class Quantity(BaseModel):
    """FHIR SimpleQuantity. unit = UCUM code ('mg', 'mg/d', 'mg/kg/d')."""
    value: float
    unit: str = Field(description="UCUM code, e.g. 'mg', 'mg/d', 'mg/kg/d'")

    @field_validator("unit")
    @classmethod
    def _ucum(cls, v: str) -> str:
        v = v.strip()
        aliases = {"mg/day": "mg/d", "mg/kg/day": "mg/kg/d", "mg per day": "mg/d",
                   "mmHg": "mm[Hg]", "bpm": "/min", "years": "a", "days": "d"}
        v = aliases.get(v, v)
        if v not in UCUM_UNITS:
            raise ValueError(f"unit '{v}' is not an allowed UCUM code; use one of {sorted(UCUM_UNITS)}")
        return v


class Range(BaseModel):
    """FHIR Range. Either bound may be null (open-ended)."""
    low: Optional[Quantity] = None
    high: Optional[Quantity] = None

    @model_validator(mode="after")
    def _order(self):
        if self.low is None and self.high is None:
            raise ValueError("Range needs low and/or high")
        if self.low and self.high:
            if self.low.unit != self.high.unit:
                raise ValueError("Range low/high must share a unit")
            if self.low.value > self.high.value:
                raise ValueError("Range low must be <= high")
        return self


class MaxDosePerPeriod(BaseModel):
    """FHIR Dosage.maxDosePerPeriod (Ratio) flattened: `dose` per `period_days`."""
    dose: Quantity
    period_days: float = 1


class DoseStep(BaseModel):
    """Titration or taper step: change by at most `max_step` no more often than
    every `min_interval_days` (and, for tapers, at least every `max_interval_days`)."""
    direction: StepDirection
    max_step: Quantity
    min_interval_days: Optional[float] = None
    max_interval_days: Optional[float] = None


class WeightBand(BaseModel):
    """One row of a weight-banded dosing table (e.g. Intuniv Table 1)."""
    weight_min_kg: Optional[float] = None
    weight_max_kg: Optional[float] = None
    dose_range: Range


class DoseSpec(BaseModel):
    dose_range: Optional[Range] = Field(None, description="doseRange: dose per administration or per day (see unit)")
    max_dose_per_period: Optional[MaxDosePerPeriod] = None
    frequency_per_day: Optional[int] = None
    step: Optional[DoseStep] = None
    weight_bands: List[WeightBand] = Field(default_factory=list)
    relative_to_recommended: Optional[float] = Field(
        None, description="Multiplier of the recommended dose: 0.5 = halve, 2.0 = up to double, 1.0 = return to recommended")
    adjustment_window_days: Optional[Range] = Field(
        None, description="Time over which an adjustment is made, unit 'd' (e.g. 'over 1 to 2 weeks' = 7-14 d)")

    def has_numbers(self) -> bool:
        return any([self.dose_range, self.max_dose_per_period, self.step,
                    self.weight_bands, self.relative_to_recommended is not None])


# --------------------------------------------------------------------------
# Grounding blocks
# --------------------------------------------------------------------------


class RxNormScope(BaseModel):
    ingredient_rxcui: str = Field(description="RxNorm IN code, e.g. guanfacine = 40114")
    ingredient_name: str
    product_rxcuis: List[str] = Field(default_factory=list,
        description="SCD/SBD RxCUIs this label covers. Empty = all products of the ingredient covered by this label.")


class ConcurrentTherapy(BaseModel):
    description: str = Field(description="e.g. 'with psychostimulant'")
    present: bool = Field(True, description="True = rule applies WITH this therapy; False = WITHOUT it")
    drug_class: Optional[str] = None
    ingredient_rxcuis: List[str] = Field(default_factory=list)


class Population(BaseModel):
    age_min_years: Optional[float] = None
    age_max_years: Optional[float] = None
    weight_min_kg: Optional[float] = None
    weight_max_kg: Optional[float] = None
    concurrent_therapy: List[ConcurrentTherapy] = Field(default_factory=list)


class InteractingAgent(BaseModel):
    name: str
    ingredient_rxcui: Optional[str] = Field(None, description="Leave null unless looked up")


class Interaction(BaseModel):
    mechanism_class: str = Field(description="e.g. 'strong or moderate CYP3A4 inhibitor'")
    examples: List[InteractingAgent] = Field(default_factory=list,
        description="Only agents named in the label text; list membership is NOT exhaustive")
    scenario: InteractionScenario = InteractionScenario.any


class Measurement(BaseModel):
    name: str
    loinc_code: str
    unit: Optional[str] = None


class Monitoring(BaseModel):
    measurements: List[Measurement]
    timing: List[MonitoringTiming]


class ConditionCode(BaseModel):
    system: CodeSystem
    code: str
    display: str
    role: ConditionRole


class Provenance(BaseModel):
    set_id: str
    label_version: str
    label_effective_date: Optional[str] = Field(None, description="YYYY-MM-DD from SPL effectiveTime")
    label_subsection: str = Field(description="e.g. '2.7', '8.4', '4'")
    source_kind: SourceKind = SourceKind.paragraph
    source_quote: str = Field(description="Exact contiguous text from the label (table cells: the cell text)")
    quote_verified: Optional[bool] = Field(None, description="Set by the pipeline, not the model")

    @field_validator("source_quote")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        if len(v.strip()) < 8:
            raise ValueError("source_quote must be an exact, non-trivial quote from the label")
        return v.strip()


# --------------------------------------------------------------------------
# Rule
# --------------------------------------------------------------------------

# which rule types must carry numbers when checker == code
_NUMERIC = {
    RuleType.start_dose: "dose.dose_range",
    RuleType.titration_step: "dose.step (direction=increase)",
    RuleType.taper_required: "dose.step (direction=decrease)",
    RuleType.dose_target_range: "dose.dose_range or dose.weight_bands",
    RuleType.dose_max: "dose.dose_range.high or dose.max_dose_per_period",
    RuleType.drug_interaction: "dose.relative_to_recommended",
    RuleType.min_age: "population.age_min_years",
    RuleType.required_monitoring: "monitoring.measurements with LOINC codes",
}


class Rule(BaseModel):
    rule_id: str = Field(description="Stable ID, e.g. 'GUAN-ER-2.2-start'")
    drug_name: str
    rule_type: RuleType
    statement: str = Field(description="One-sentence plain-English paraphrase of the check")
    strength: Strength
    checker: Checker
    data_source: DataSource
    data_needed: List[str] = Field(default_factory=list,
        description="Patient facts needed, e.g. 'Rx dose history with dates', 'weight', 'age'")
    rxnorm: RxNormScope
    dose: Optional[DoseSpec] = None
    population: Optional[Population] = None
    interaction: Optional[Interaction] = None
    monitoring: Optional[Monitoring] = None
    conditions: List[ConditionCode] = Field(default_factory=list)
    provenance: Provenance
    verify_notes: List[str] = Field(default_factory=list,
        description="Anything a human must double-check (codes, interpretation)")

    @field_validator("rule_type", mode="before")
    @classmethod
    def _lower_type(cls, v):
        # gold tables used "Other"; the model may emit any casing
        return v.strip().lower() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _code_rules_need_numbers(self):
        if self.checker != Checker.code:
            return self
        need = _NUMERIC.get(self.rule_type)
        if need is None:
            return self
        rt, d, p, m = self.rule_type, self.dose, self.population, self.monitoring
        ok = True
        if rt == RuleType.start_dose:
            ok = bool(d and d.dose_range)
        elif rt == RuleType.titration_step:
            ok = bool(d and d.step and d.step.direction == StepDirection.increase)
        elif rt == RuleType.taper_required:
            ok = bool(d and d.step and d.step.direction == StepDirection.decrease)
        elif rt == RuleType.dose_target_range:
            ok = bool(d and (d.dose_range or d.weight_bands))
        elif rt == RuleType.dose_max:
            ok = bool(d and ((d.dose_range and d.dose_range.high) or d.max_dose_per_period))
        elif rt == RuleType.drug_interaction:
            ok = bool(d and d.relative_to_recommended is not None and self.interaction)
        elif rt == RuleType.min_age:
            ok = bool(p and p.age_min_years is not None)
        elif rt == RuleType.required_monitoring:
            ok = bool(m and m.measurements and all(x.loinc_code for x in m.measurements) and m.timing)
        if not ok:
            raise ValueError(f"rule {self.rule_id}: checker='code' and rule_type='{rt.value}' "
                             f"requires {need}. Add the numbers from the quote, or set checker to 'llm'/'clinician'.")
        return self

    @model_validator(mode="after")
    def _contraindication_needs_condition(self):
        if self.rule_type == RuleType.contraindication and self.checker == Checker.code and not self.conditions:
            raise ValueError(f"rule {self.rule_id}: code-checked contraindication needs at least one coded condition")
        return self

    @model_validator(mode="after")
    def _no_highlights_source(self):
        if self.provenance.source_kind == SourceKind.highlights:
            raise ValueError(f"rule {self.rule_id}: quote comes from Highlights; quote the full-prescribing-information subsection instead")
        return self


class RuleSet(BaseModel):
    schema_version: str = SCHEMA_VERSION
    drug_name: str
    set_id: str
    label_version: str
    label_effective_date: Optional[str] = None
    rules: List[Rule]

    @model_validator(mode="after")
    def _unique_ids(self):
        ids = [r.rule_id for r in self.rules]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise ValueError(f"duplicate rule_id(s): {sorted(dup)}")
        return self


class ExtractedRules(BaseModel):
    """What the model returns for one call (one section or the whole label)."""
    rules: List[Rule]


# --------------------------------------------------------------------------
# Gemini-safe JSON schema
# --------------------------------------------------------------------------

_DROP_KEYS = {"title", "default", "additionalProperties", "examples"}


def gemini_schema(model: type[BaseModel] = ExtractedRules) -> dict:
    """Inline $refs, turn Optional (anyOf[X, null]) into nullable, drop keys
    Gemini's response_schema rejects. Pass the result as response_json_schema /
    response_schema, or pass the Pydantic class directly to google-genai."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node):
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = copy.deepcopy(defs[node["$ref"].split("/")[-1]])
            extra = {k: v for k, v in node.items() if k != "$ref"}
            target.update(extra)
            return walk(target)
        if "anyOf" in node:
            opts = [o for o in node["anyOf"] if o.get("type") != "null"]
            nullable = len(opts) < len(node["anyOf"])
            if len(opts) == 1:
                merged = walk(opts[0])
                merged.update({k: walk(v) for k, v in node.items() if k not in {"anyOf"} | _DROP_KEYS})
                if nullable:
                    merged["nullable"] = True
                return merged
        return {k: walk(v) for k, v in node.items() if k not in _DROP_KEYS}

    return walk(raw)


if __name__ == "__main__":
    s = gemini_schema()
    assert "additionalProperties" not in json.dumps(s)
    print(json.dumps(s, indent=1)[:1500], "...")
    print(f"\nOK: schema v{SCHEMA_VERSION}, {len(json.dumps(s))} chars, no additionalProperties")
