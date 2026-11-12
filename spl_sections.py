"""
spl_sections.py — split a DailyMed SPL XML into subsection chunks for per-section extraction.

* every subsection emitted exactly once (8.4 Pediatric Use is NOT repeated inside 8)
* tables -> markdown rows (header row + cells), not flattened into one string
* Highlights <excerpt> blocks skipped; no character cut-off
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

NS = {"v3": "urn:hl7-org:v3"}
V3 = "{urn:hl7-org:v3}"
KEEP = {
    "34066-1": "Boxed Warning", "34067-9": "Indications and Usage", "34068-7": "Dosage and Administration",
    "43678-2": "Dosage Forms and Strengths", "34070-3": "Contraindications", "43685-7": "Warnings and Precautions",
    "34073-7": "Drug Interactions", "43684-0": "Use in Specific Populations", "34081-0": "Pediatric Use",
}


def _t(s): return re.sub(r"\s+", " ", s or "").strip()


def table_md(tbl: ET.Element) -> str:
    rows = []
    for tr in tbl.iter(V3 + "tr"):
        cells = [_t("".join(td.itertext())) for td in tr if td.tag in (V3 + "td", V3 + "th")]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    out = []
    for i, r in enumerate(rows):
        r = r + [""] * (width - len(r))
        out.append("| " + " | ".join(c.replace("|", "/") for c in r) + " |")
        if i == 0:
            out.append("|" + "---|" * width)
    cap = tbl.find("v3:caption", NS)
    return ((_t("".join(cap.itertext())) + "\n") if cap is not None else "") + "\n".join(out)


def block_text(el: ET.Element) -> str:
    """Text of `el` excluding nested <section>s and Highlights <excerpt>s; tables -> markdown."""
    parts = []

    def walk(n: ET.Element, depth=0):
        tag = n.tag.replace(V3, "")
        if tag in ("excerpt", "section", "title"):
            return
        if tag == "table":
            parts.append("\n" + table_md(n) + "\n")
            return
        if tag == "item":
            parts.append("\n- ")
        if n.text and tag not in ("table",):
            parts.append(n.text)
        for c in n:
            if c.tag == V3 + "component":       # child subsections live in component/section
                continue
            walk(c, depth + 1)
            if c.tail:
                parts.append(c.tail)
        if tag in ("paragraph", "list"):
            parts.append("\n")

    for child in el:
        if child.tag in (V3 + "text",):
            walk(child)
    txt = "".join(parts)
    txt = re.sub(r"[ \t]+", " ", txt)
    return re.sub(r"\n\s*\n+", "\n", txt).strip()


@dataclass
class Chunk:
    number: str          # "2.7", "8.4", "4"
    title: str
    loinc: str
    text: str
    parent: str = ""
    section_name: str = ""   # top-level SPL section name (or Pediatric Use)


def subsection_number(title: str) -> str:
    m = re.match(r"\s*(\d+(?:\.\d+)*)", title)
    return m.group(1) if m else ""


def collect(sec: ET.Element, parent: str, out: list[Chunk], top_code: str):
    """Numbered sections ("8.4 Pediatric Use") become chunks. Unnumbered child sections
    ("Animal Data", "Risk Summary") are folded into the nearest numbered chunk, so each
    subsection is sent exactly once."""
    title = _t("".join(sec.find("v3:title", NS).itertext())) if sec.find("v3:title", NS) is not None else ""
    code_el = sec.find("v3:code", NS)
    code = code_el.get("code") if code_el is not None else ""
    number = subsection_number(title)
    own = block_text(sec)
    if number or not out or parent == "":
        name = KEEP.get(code) or KEEP.get(top_code, "")
        chunk = Chunk(number or parent, title, code or top_code, own, parent, name)
        out.append(chunk)
    else:                                   # unnumbered heading: fold into the current chunk
        chunk = out[-1]
        if own:
            chunk.text += f"\n#### {title}\n{own}" if title else f"\n{own}"
    for comp in sec.findall("v3:component", NS):
        child = comp.find("v3:section", NS)
        if child is not None:
            collect(child, number or parent, out, top_code)
    # drop numbered chunks that ended up empty (pure containers like "8 USE IN SPECIFIC POPULATIONS")
    out[:] = [c for c in out if c.text.strip() or c is chunk]


def parse_spl(xml_bytes: bytes) -> tuple[dict, list[Chunk]]:
    root = ET.fromstring(xml_bytes)
    meta = {
        "set_id": root.find("v3:setId", NS).get("root"),
        "label_version": root.find("v3:versionNumber", NS).get("value"),
        "label_effective_date": (lambda d: f"{d[:4]}-{d[4:6]}-{d[6:8]}")(root.find("v3:effectiveTime", NS).get("value")),
        "title": _t("".join(root.find("v3:title", NS).itertext())) if root.find("v3:title", NS) is not None else "",
    }
    chunks: list[Chunk] = []
    body = root.find("v3:component/v3:structuredBody", NS)
    seen_codes = set()
    for comp in body.findall("v3:component", NS):           # top-level sections only
        sec = comp.find("v3:section", NS)
        code = sec.find("v3:code", NS).get("code") if sec.find("v3:code", NS) is not None else ""
        if code in KEEP:
            seen_codes.add(code)
            collect(sec, "", chunks, code)
    chunks = [c for c in chunks if c.text.strip()]
    # Pediatric Use is nested in Use in Specific Populations; it is collected there, once.
    meta["sections_found"] = sorted(KEEP[c] for c in seen_codes)
    return meta, chunks