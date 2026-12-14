"""Build app data files from the UGME source documents.

Run once (or whenever the source documents change):
    python tools/build_data.py

Inputs (in tools/):
    A07_UGME_Objectives_CBD_2025.xlsx   - UGME Curriculum Database objectives (Block, Objective)
    A08_MCC_Medical_Expert.xml           - MCC Medical Expert objectives
    ../knowledge/A02_Assessment_Type_Specifications.md
Outputs (in data/):
    ugme_objectives.json, components.json, mcc_objectives.json, knowledge/spec_*.md
"""
from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
DATA = ROOT / "data"
KNOW = ROOT / "knowledge"

# ---------------------------------------------------------------------------
# Curriculum components. Sub-components are defined by the spreadsheet row at
# which each unit's header appears (1-based Excel rows, header row = 1).
# ---------------------------------------------------------------------------
SUBCOMPONENTS = {
    "MF1": [("MF1 Respirology", 4), ("MF1 Introduction to Medicine", 159), ("MF1 Cardiology", 259)],
    "MF2": [("MF2 Renal", 406), ("MF2 Hematology & Neoplasia", 550)],
    "MF3": [("MF3 GI & Nutrition", 710), ("MF3 Endocrinology", 824), ("MF3 Reproduction", 976)],
    "MF4": [("MF4 Musculoskeletal", 1139), ("MF4 Neuroscience", 1333), ("MF4 Brain & Behaviour", 1508)],
    "ProComp": [
        ("ProComp Effective Communication", 3139),
        ("ProComp Professionalism & IPE", 3153),
        ("ProComp Medical Decision-Making", 3173),
        ("ProComp Ethics", 3183),
        ("ProComp Population Health", 3195),
        ("ProComp Social, Cultural & Humanistic", 3208),
        ("ProComp PC Sessions", 3223),
    ],
}

BLOCK_LABELS = {
    "MF1": "MF1 - Oxygen Supply and Demand",
    "MF2": "MF2 - Renal, Hematology, Neoplasia",
    "MF3": "MF3 - GI, Nutrition, Endocrinology, Reproduction",
    "MF4": "MF4 - MSK, Neuroscience, Brain & Behaviour",
    "IF": "IF - Integration Foundation",
    "ProComp": "Professional Competencies",
    "Clinical Skills": "Clinical Skills",
    "Anesthesia": "Anesthesia Clerkship",
    "Emergency": "Emergency Medicine Clerkship",
    "Family": "Family Medicine Clerkship",
    "Internal": "Internal Medicine Clerkship",
    "Obstetrics": "Obstetrics & Gynecology Clerkship",
    "Orthopedics": "Orthopedic Surgery Clerkship",
    "Pediatrics": "Pediatrics Clerkship",
    "Psychiatry": "Psychiatry Clerkship",
    "Surgery": "Surgery Clerkship",
    "Selectives": "Medical Subspecialty Selectives",
}

BLOCK_STAGE = {
    **{b: "Pre-Clerkship" for b in ["MF1", "MF2", "MF3", "MF4", "IF", "ProComp", "Clinical Skills"]},
    **{b: "Clerkship" for b in ["Anesthesia", "Emergency", "Family", "Internal", "Obstetrics",
                                "Orthopedics", "Pediatrics", "Psychiatry", "Surgery", "Selectives"]},
}

# Default SME roster category (File 04) for each component.
DEFAULT_SME = {
    "MF1 Respirology": "(MF1) Respirology",
    "MF1 Introduction to Medicine": "(MF1) Introduction to Medicine",
    "MF1 Cardiology": "(MF1) Cardiology",
    "MF2 Renal": "(MF2) Renal",
    "MF2 Hematology & Neoplasia": "(MF2) Hematology",
    "MF3 GI & Nutrition": "(MF3) GI and Nutrition",
    "MF3 Endocrinology": "(MF3) Endocrinology",
    "MF3 Reproduction": "(MF3) Reproduction",
    "MF4 Musculoskeletal": "(MF4) Musculoskeletal",
    "MF4 Neuroscience": "(MF4) Neuroscience",
    "MF4 Brain & Behaviour": "(MF4) Brain and Behaviour",
    "MF1": "Medical Foundation 1", "MF2": "Medical Foundation 2",
    "MF3": "Medical Foundation 3", "MF4": "Medical Foundation 4",
    "IF": "Integration Foundation",
    "Clinical Skills": "Clinical Skills",
    "ProComp Effective Communication": "Effective Communication",
    "ProComp Professionalism & IPE": "Effective Communication",
    "ProComp Medical Decision-Making": "Medical Decision Making",
    "ProComp Ethics": "Ethics",
    "ProComp Population Health": "Population Health and its Determinants",
    "ProComp Social, Cultural & Humanistic": "Social, Cultural & Humanistic Dimensions of Health",
    "Anesthesia": "Anesthesia Clerkship",
    "Emergency": "Emergency Medicine Clerkship",
    "Family": "Family Medicine Clerkship",
    "Internal": "Internal Medicine Clerkship",
    "Obstetrics": "Obstetrics & Gynecology",
    "Orthopedics": "Orthopedic Surgery Clerkship",
    "Pediatrics": "Pediatrics Clerkship",
    "Psychiatry": "Psychiatry Clerkship",
    "Surgery": "Surgery Clerkship",
    "Selectives": "Internal Medicine Clerkship",
}

STRUCTURAL = {
    "general objectives", "themes", "tutorial cases", "activities", "anatomy",
    "major competencies", "e-learning modules", "pc sessions",
}


def clean(s) -> str:
    s = "" if s is None else str(s)
    s = s.replace(" ", " ")
    return re.sub(r"[ \t]+", " ", s).strip()


def looks_like_heading(t: str) -> bool:
    if not t:
        return True
    if t.lower() in STRUCTURAL:
        return True
    if len(t) < 70 and not t.rstrip().endswith((".", "?", ")")) and not t.lower().startswith(("to ", "the student")):
        return True
    return t.endswith(":")


def build_ugme():
    wb = openpyxl.load_workbook(TOOLS / "A07_UGME_Objectives_CBD_2025.xlsx", read_only=True)
    raw = list(wb.worksheets[0].iter_rows(values_only=True))
    rows = [(i + 1, clean(r[0]), clean(r[1])) for i, r in enumerate(raw) if i > 0]

    def subcomponent(block: str, rownum: int) -> str:
        subs = SUBCOMPONENTS.get(block)
        if not subs:
            return block
        name = subs[0][0]
        for label, start in subs:
            if rownum >= start:
                name = label
        return name

    objectives = []
    section_stack = ""
    prev_block = None
    pending_heading = None  # heading that may itself be a topic objective
    for idx, (n, block, text) in enumerate(rows):
        if not text:
            continue
        if block != prev_block:
            section_stack, prev_block, pending_heading = "", block, None
        nxt = rows[idx + 1][2] if idx + 1 < len(rows) else ""
        nxt_block = rows[idx + 1][1] if idx + 1 < len(rows) else None
        if looks_like_heading(text):
            # Clerkship topic lists (e.g. "Chest pain") are headings followed by
            # another heading: treat them as topic objectives.
            is_topic = (
                BLOCK_STAGE.get(block) == "Clerkship"
                and text.lower() not in STRUCTURAL
                and not text.endswith(":")
                and (nxt_block != block or looks_like_heading(nxt))
                and len(text) > 3
                and "objectives" not in text.lower()
                and "competencies" not in text.lower()
            )
            if is_topic:
                objectives.append(dict(
                    id=f"CBD-{n}", row=n, block=block, component=subcomponent(block, n),
                    section=section_stack, text=text, kind="topic",
                ))
            else:
                if text.lower() not in STRUCTURAL:
                    section_stack = text
            continue
        objectives.append(dict(
            id=f"CBD-{n}", row=n, block=block, component=subcomponent(block, n),
            section=section_stack, text=text, kind="objective",
        ))

    # de-duplicate identical objective text inside the same component
    seen, dedup = set(), []
    for o in objectives:
        key = (o["component"], o["text"].lower())
        if key in seen:
            continue
        seen.add(key)
        dedup.append(o)

    comps = []
    for block in BLOCK_LABELS:
        block_objs = [o for o in dedup if o["block"] == block]
        if not block_objs:
            continue
        comps.append(dict(key=block, label=BLOCK_LABELS[block], block=block, stage=BLOCK_STAGE[block],
                          sme=DEFAULT_SME.get(block, ""), count=len(block_objs), level="block"))
        for label, _ in SUBCOMPONENTS.get(block, []):
            n_sub = sum(1 for o in block_objs if o["component"] == label)
            if n_sub:
                comps.append(dict(key=label, label=f"   {label}", block=block, stage=BLOCK_STAGE[block],
                                  sme=DEFAULT_SME.get(label, DEFAULT_SME.get(block, "")),
                                  count=n_sub, level="sub"))
    return dedup, comps


def html_to_text(h: str) -> str:
    h = html.unescape(h or "")
    h = re.sub(r"<li[^>]*>", "\n- ", h)
    h = re.sub(r"<h2[^>]*>", "\n## ", h)
    h = re.sub(r"</(p|h2|ol|ul)>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = h.replace(" ", " ")
    h = re.sub(r"\n\s*\n+", "\n", h)
    return h.strip()


def build_mcc():
    tree = ET.parse(TOOLS / "A08_MCC_Medical_Expert.xml")
    out = []
    for o in tree.getroot().findall("objective"):
        oid = o.findtext("id")
        title = clean(o.findtext("title"))
        text = html_to_text(o.findtext("content"))
        sections = {}
        current = "Preamble"
        for line in text.splitlines():
            if line.startswith("## "):
                current = line[3:].strip()
                sections[current] = []
            else:
                sections.setdefault(current, []).append(line)
        sec = {k: "\n".join(v).strip() for k, v in sections.items()}
        key_obj = sec.get("Key Objectives", "") or sec.get("Key Objective", "")
        out.append(dict(
            id=f"MCC-{oid}", title=title, version=clean(o.findtext("version")),
            key_objectives=key_obj,
            enabling_objectives=sec.get("Enabling Objectives", ""),
            causal_conditions=sec.get("Causal Conditions", ""),
            rationale=sec.get("Rationale", ""),
        ))
    return out


def split_specs():
    md = (KNOW / "A02_Assessment_Type_Specifications.md").read_text()
    markers = {
        "CAE": "# CAE | mandatory construction rules",
        "PIE": "# PIE | mandatory construction rules",
        "PPI": "# PPI | mandatory construction rules",
        "Clerkship Final": "# Clerkship | mandatory construction rules",
        "_editorial": "# Editorial decisions and unresolved source issues",
    }
    pos = sorted((md.index(m), k) for k, m in markers.items())
    for i, (p, k) in enumerate(pos):
        end = pos[i + 1][0] if i + 1 < len(pos) else len(md)
        chunk = md[p:end].replace("\\*", "*").replace("\\_", "_")
        fname = "spec_" + k.replace(" ", "_").lstrip("_") + ".md"
        (KNOW / fname).write_text(chunk.strip() + "\n")


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    objs, comps = build_ugme()
    (DATA / "ugme_objectives.json").write_text(json.dumps(objs, indent=1, ensure_ascii=False))
    (DATA / "components.json").write_text(json.dumps(comps, indent=1, ensure_ascii=False))
    mcc = build_mcc()
    (DATA / "mcc_objectives.json").write_text(json.dumps(mcc, indent=1, ensure_ascii=False))
    split_specs()
    print(f"UGME objectives: {len(objs)}  components: {len(comps)}  MCC objectives: {len(mcc)}")
    for c in comps:
        print(f"  {c['label']:<55} {c['count']:>4}  SME={c['sme']}")
