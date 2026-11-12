"""Offline end-to-end tests of the merged label_to_rules.py with a fake Gemini client."""
import json, sys, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import label_to_rules as L

XML = (ROOT / "tests/fixtures/mini_spl.xml").read_bytes()

V1_RULE = {"id": "inhib_half", "rule_type": "drug_interaction", "description": "Halve dose with CYP3A4 inhibitor.",
           "checker": "code", "source_section": "Boxed Warning",   # wrong on purpose: code overwrites it
           "source_quote": "Decrease INTUNIV dosage to half the recommended level."}
V2_RULE = {"rule_id": "GUAN-2.7-inhib", "drug_name": "x", "rule_type": "drug_interaction", "statement": "Halve dose",
           "strength": "recommended", "checker": "code", "data_source": "structured",
           "rxnorm": {"ingredient_rxcui": "1", "ingredient_name": "x"}, "dose": {"relative_to_recommended": 0.5},
           "interaction": {"mechanism_class": "strong or moderate CYP3A4 inhibitor", "scenario": "starting_while_on_modulator"},
           "provenance": {"set_id": "x", "label_version": "1", "label_subsection": "9", "source_kind": "table_cell",
                          "source_quote": "Decrease INTUNIV dosage to half the recommended level."}}


class FakeModels:
    def __init__(self, replies): self.replies, self.prompts = replies, []
    def generate_content(self, model, contents, config):
        text = contents[0].parts[0].text; self.prompts.append(text)
        body = self.replies(text)
        um = types.SimpleNamespace(prompt_token_count=1000, candidates_token_count=100, thoughts_token_count=50)
        return types.SimpleNamespace(text=json.dumps(body), usage_metadata=um)


def run(monkeypatch, tmp_path, argv, replies):
    fake = FakeModels(replies)
    monkeypatch.setattr(L, "fetch_spl_bytes", lambda setid: XML)
    monkeypatch.setattr(L, "make_client", lambda vertex: types.SimpleNamespace(models=fake))
    monkeypatch.setattr(L.genai, "Client", lambda **k: types.SimpleNamespace(models=fake))
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    out = tmp_path / "o.json"
    monkeypatch.setattr(sys, "argv", ["label_to_rules.py", "b972af81-3a37-40be-9fe1-3ddf59852528", "-o", str(out), *argv])
    L.main()
    return json.loads(out.read_text()), fake


def table_only(rule):
    return lambda prompt: {"rules": [rule]} if "subsection 2.7" in prompt else {"rules": []}


def test_v1_per_section(monkeypatch, tmp_path):
    res, fake = run(monkeypatch, tmp_path, ["--per-section"], table_only(V1_RULE))
    assert len(fake.prompts) == 3                       # 2.2, 2.7, 8.4 — one call each
    assert "| 34 to 41.4 kg | 2 to 4 mg/day |" in fake.prompts[0]
    r = res["rules"][0]
    assert r["source_section"] == "Dosage and Administration" and r["label_subsection"] == "2.7"
    assert r["quote_verified"] is True
    assert res["run"]["calls"] == 3 and abs(res["run"]["cost_usd"] - (3000 * .25 + 450 * 1.5) / 1e6) < 1e-12


def test_v2_per_section(monkeypatch, tmp_path):
    res, _ = run(monkeypatch, tmp_path, ["--per-section", "--schema", "v2", "--ingredient-rxcui", "40114",
                                         "--product-rxcuis", "862006,862013"], table_only(V2_RULE))
    r = res["rules"][0]
    assert r["provenance"]["label_subsection"] == "2.7" and r["provenance"]["label_version"] == "44"
    assert r["provenance"]["quote_verified"] is True and r["rxnorm"]["ingredient_rxcui"] == "40114"


def test_default_mode_unchanged(monkeypatch, tmp_path):
    v1 = dict(V1_RULE, source_section="Dosage and Administration")
    res, fake = run(monkeypatch, tmp_path, [], lambda p: {"drug": "guanfacine ER", "rules": [v1]})
    assert len(fake.prompts) == 1 and res["run"]["mode"] == "whole_label"
    assert res["rules"][0]["quote_verified"] is True


def test_hopscotch_adapter(monkeypatch, tmp_path):
    """Hopscotch path: OpenAI-style messages/usage are translated; fenced JSON is accepted."""
    import llm_client
    sent = {}

    class FakeCompletions:
        def create(self, **kw):
            sent.update(kw)
            body = {"rules": [V1_RULE]} if "subsection 2.7" in kw["messages"][-1]["content"] else {"rules": []}
            u = types.SimpleNamespace(prompt_tokens=1000, completion_tokens=150,
                                      completion_tokens_details=types.SimpleNamespace(reasoning_tokens=50))
            msg = types.SimpleNamespace(content="```json\n" + json.dumps(body) + "\n```")
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)], usage=u)

    fake_oai = types.SimpleNamespace(chat=types.SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setattr(llm_client, "hopscotch_client", lambda: types.SimpleNamespace(models=llm_client._Models(fake_oai)))
    monkeypatch.setattr(L, "fetch_spl_bytes", lambda setid: XML)
    monkeypatch.setenv("HOPSCOTCH_MODEL", "google/gemini-3.1-flash-lite")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "o.json"
    monkeypatch.setattr(sys, "argv", ["label_to_rules.py", "b972af81-3a37-40be-9fe1-3ddf59852528", "--provider",
                                      "hopscotch", "--per-section", "-o", str(out)])
    L.main()
    res = json.loads(out.read_text())
    assert sent["model"] == "google/gemini-3.1-flash-lite" and sent["response_format"] == {"type": "json_object"}
    assert sent["messages"][0]["role"] == "system" and "JSON schema" in sent["messages"][0]["content"]
    assert res["rules"][0]["quote_verified"] is True and res["run"]["thinking_tokens"] == 150
    assert abs(res["run"]["cost_usd"] - (3000 * .25 + 450 * 1.5) / 1e6) < 1e-12
