"""Offline tests for spl_sections.py (per-section retrieval)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import spl_sections as S

XML = (ROOT / "tests/fixtures/mini_spl.xml").read_bytes()


def test_parse_strips_highlights_and_keeps_tables():
    meta, chunks = S.parse_spl(XML)
    allt = "\n".join(c.text for c in chunks)
    assert meta["label_version"] == "44" and meta["label_effective_date"] == "2025-06-23"
    assert "SHOULD NOT APPEAR" not in allt
    assert [c.number for c in chunks] == ["2.2", "2.7", "8.4"]
    assert "| 34 to 41.4 kg | 2 to 4 mg/day |" in allt
    assert allt.count("less than 6 years of age") == 1
    assert chunks[2].section_name == "Pediatric Use"
