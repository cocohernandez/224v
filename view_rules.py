"""
view_rules.py — turn a rules JSON (any run, or the gold file) into a readable web page.

    python view_rules.py runs/v1_persec.json                 # -> runs/v1_persec.html, opens in browser
    python view_rules.py runs/v1_persec.json --gold gold/guanfacine_er_gold_v2.json
                                                             # also shows which gold rule each one matches
Works with old-format (v1) and new-schema (v2) rules. Search box + filters by section/type/checker.
"""
import argparse
import html
import json
import webbrowser
from pathlib import Path

from score_rules import load_rules, propose


def rows_from(path):
    data = json.loads(Path(path).read_text())
    raw = data.get("rules") or data.get("ruleset", {}).get("rules", [])
    out = []
    for r in raw:
        prov = r.get("provenance") or {}
        quote = prov.get("source_quote") or r.get("source_quote", "")
        out.append({
            "id": r.get("rule_id") or r.get("id", ""),
            "type": str(r.get("rule_type", "")).lower(),
            "section": prov.get("label_subsection") or r.get("label_subsection") or r.get("source_section", ""),
            "what": r.get("statement") or r.get("description", ""),
            "quote": quote,
            "checker": r.get("checker", ""),
            "strength": r.get("strength", ""),
            "verified": prov.get("quote_verified", r.get("quote_verified")),
            "values": {k: r[k] for k in ("parameters", "dose", "population", "interaction", "monitoring", "conditions") if r.get(k)},
        })
    return data, out


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:14px/1.45 -apple-system,system-ui,sans-serif;margin:24px;color:#1d1d1f;background:#fafafa}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:#666;margin-bottom:16px}}
.bar{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}} input,select{{padding:6px 8px;border:1px solid #ccc;border-radius:6px;font:inherit}}
.stats{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px}} .stat{{background:#fff;border:1px solid #e5e5e5;border-radius:8px;padding:6px 10px}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e5e5e5}}
th,td{{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid #eee}} th{{background:#f3f3f3;position:sticky;top:0}}
.q{{font-style:italic;color:#333}} .tag{{display:inline-block;padding:1px 7px;border-radius:10px;font-size:12px;background:#eef}}
.code{{background:#e7f6ec}} .llm{{background:#fff4dc}} .clinician{{background:#fde8e8}}
.ok{{color:#1a7f37}} .bad{{color:#c62828;font-weight:600}} .gold{{font-size:12px;color:#555}}
details summary{{cursor:pointer;color:#555;font-size:12px}} pre{{white-space:pre-wrap;font-size:12px;margin:4px 0 0}}
</style></head><body>
<h1>{title}</h1><div class="sub">{subtitle}</div>
<div class="stats">{stats}</div>
<div class="bar"><input id="q" placeholder="Search text…" size="30">
<select id="fs"><option value="">All sections</option>{sec_opts}</select>
<select id="ft"><option value="">All types</option>{type_opts}</select>
<select id="fc"><option value="">All checkers</option><option>code</option><option>llm</option><option>clinician</option></select>
<span id="n" class="stat"></span></div>
<table><thead><tr><th>#</th><th>§</th><th>Type</th><th>What the rule says</th><th>Exact label quote</th><th>Checker</th>{gold_th}</tr></thead>
<tbody id="tb">{rows}</tbody></table>
<script>
const f=()=>{{const q=document.getElementById('q').value.toLowerCase(),s=fs.value,t=ft.value,c=fc.value;let n=0;
for(const tr of document.querySelectorAll('#tb tr')){{const ok=(!q||tr.innerText.toLowerCase().includes(q))&&(!s||tr.dataset.s===s)&&(!t||tr.dataset.t===t)&&(!c||tr.dataset.c===c);
tr.style.display=ok?'':'none';n+=ok}};document.getElementById('n').textContent=n+' shown'}};
['q','fs','ft','fc'].forEach(i=>document.getElementById(i).addEventListener('input',f));f();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules_json")
    ap.add_argument("--gold", help="gold file: adds a column with the best-matching gold rule (a suggestion, not a verdict)")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    data, rows = rows_from(a.rules_json)
    match = {}
    if a.gold:
        gold, ext = load_rules(Path(a.gold)), load_rules(Path(a.rules_json))
        for gid, (xid, s) in propose(gold, ext).items():
            match[xid] = (gid, s)

    esc = html.escape
    body = []
    for i, r in enumerate(rows, 1):
        v = r["verified"]
        mark = '<span class="ok">✓ quote found</span>' if v else ('<span class="bad">✗ quote NOT found</span>' if v is False else "")
        vals = f'<details><summary>values</summary><pre>{esc(json.dumps(r["values"], indent=1))}</pre></details>' if r["values"] else ""
        g = ""
        if a.gold:
            m = match.get(r["id"])
            g = f'<td class="gold">{esc(m[0])}<br>sim {m[1]}</td>' if m else '<td class="gold">— not in gold</td>'
        body.append(
            f'<tr data-s="{esc(str(r["section"]))}" data-t="{esc(r["type"])}" data-c="{esc(r["checker"])}">'
            f'<td>{i}</td><td>{esc(str(r["section"]))}</td><td><span class="tag">{esc(r["type"])}</span>'
            f'{"<br><small>" + esc(r["strength"]) + "</small>" if r["strength"] else ""}</td>'
            f'<td>{esc(r["what"])}<br><small>{esc(r["id"])}</small>{vals}</td>'
            f'<td class="q">“{esc(r["quote"])}”<br>{mark}</td>'
            f'<td><span class="tag {esc(r["checker"])}">{esc(r["checker"])}</span></td>{g}</tr>')

    from collections import Counter
    by_type = Counter(r["type"] for r in rows)
    by_chk = Counter(r["checker"] for r in rows)
    run = data.get("run", {})
    stats = [f'<span class="stat"><b>{len(rows)}</b> rules</span>',
             f'<span class="stat"><b>{sum(r["verified"] is True for r in rows)}</b> quotes verified</span>']
    stats += [f'<span class="stat">{esc(k)}: {v}</span>' for k, v in by_chk.most_common()]
    if run.get("cost_usd") is not None:
        stats.append(f'<span class="stat">cost ${run["cost_usd"]:.4f} · {run.get("calls")} calls</span>')
    if a.gold:
        stats.append(f'<span class="stat">{sum(r["id"] in match for r in rows)} look like a gold rule</span>')
    secs = sorted({str(r["section"]) for r in rows}, key=lambda s: [int(x) if x.isdigit() else x for x in s.replace(".", " ").split()])
    label = data.get("label", {})
    subtitle = " · ".join(x for x in [data.get("drug") or data.get("ruleset", {}).get("drug_name", ""),
                                      f'label v{label.get("version") or data.get("label_version", "")}' if (label or data.get("label_version")) else "",
                                      f'mode: {run.get("mode")}' if run else "", "types: " + ", ".join(f"{k} {v}" for k, v in by_type.most_common())] if x)
    page = PAGE.format(title=esc(Path(a.rules_json).name), subtitle=esc(subtitle), stats="".join(stats),
                       sec_opts="".join(f"<option>{esc(s)}</option>" for s in secs),
                       type_opts="".join(f"<option>{esc(t)}</option>" for t in sorted(by_type)),
                       gold_th="<th>Closest gold rule</th>" if a.gold else "", rows="".join(body))
    out = Path(a.rules_json).with_suffix(".html")
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out}")
    if not a.no_open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()