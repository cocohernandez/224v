"""Run: python -m pytest -q tests   (or: python tests/test_schema.py)"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from pydantic import ValidationError
from rules_schema import Rule, RuleSet, gemini_schema

GOLD = json.loads((Path(__file__).resolve().parents[1] / "gold/guanfacine_er_gold_v2.json").read_text())
BASE = GOLD["ruleset"]["rules"][0]  # GUAN-2.2-start


def mk(**over):
    r = json.loads(json.dumps(BASE)); r.update(over); return r


def test_gold_validates():
    RuleSet(**GOLD["ruleset"])


def test_other_casing_normalised():
    assert Rule(**mk(rule_type="Other", checker="llm", dose=None)).rule_type.value == "other"


def test_code_rule_without_numbers_rejected():
    with pytest.raises(ValidationError, match="requires dose.dose_range"):
        Rule(**mk(dose=None))


def test_same_rule_ok_if_routed_to_llm():
    Rule(**mk(dose=None, checker="llm"))


def test_ranges_and_steps():
    r = Rule(**mk(rule_type="taper_required", dose={"step": {"direction": "decrease", "max_step": {"value": 1, "unit": "mg"},
                                                             "min_interval_days": 3, "max_interval_days": 7}}))
    assert r.dose.step.max_interval_days == 7


def test_unit_alias_and_bad_unit():
    assert Rule(**mk(dose={"dose_range": {"low": {"value": 1, "unit": "mg/day"}}})).dose.dose_range.low.unit == "mg/d"
    with pytest.raises(ValidationError, match="UCUM"):
        Rule(**mk(dose={"dose_range": {"low": {"value": 1, "unit": "milligrams"}}}))


def test_highlights_quote_rejected():
    p = dict(BASE["provenance"], source_kind="highlights")
    with pytest.raises(ValidationError, match="Highlights"):
        Rule(**mk(provenance=p))


def test_gemini_schema_clean():
    s = json.dumps(gemini_schema())
    assert "additionalProperties" not in s and "$ref" not in s and "anyOf" not in s


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
