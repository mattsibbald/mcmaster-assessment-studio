"""Export to the Cirrus question import workbook.

Follows D01 "Convert Word Assessment Questions into Cirrus Excel Import Format" and the "PPI Cirrus Upload
Columns" mapping: the Cirrus template (assets/cirrus_template.xlsx) gives the 35 columns in order, plus a 36th
"Topic" column; one row per question from row 2; status Live; Learning Objectives holds the category tags;
Static Labels holds the Curriculum Database objective number; review notes stay out of the worksheet.
"""
from __future__ import annotations

import io
from collections import Counter
from copy import copy
from pathlib import Path

import openpyxl

from .knowledge import ASSESSMENT_TYPES, cdb_id_for

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "cirrus_template.xlsx"
N_COLS = 36  # the 35 template columns plus "Topic" (PPI Cirrus upload mapping)
FILE_NAME = "Cirrus_Question_Import.xlsx"

# Column letters (1-based index) from the template header
COL = {"type": 1, "text": 2, "id": 3, "media": 4, "ans1": 5, "random": 15, "lo": 16, "tax": 17, "purpose": 18,
       "marking": 19, "score": 20, "labels": 21, "seed": 22, "status": 23, "scoring": 24, "fb_ok": 25,
       "fb_part": 26, "fb_bad": 27, "limit": 28, "plabels": 29, "fb_type": 30, "fb_general": 31, "topic": 36}

# App mapping labels -> Cirrus tag text (from "PPI Cirrus Upload Columns", GPT Mapping Notes tab)
ACTIVITY_TAG = {"Assessment/Diagnosis": "Assessment Diagnosis", "Management": "Management",
                "Communication": "Communication", "Professional Behaviours": "Professional Behaviours"}
AGE_TAG = {"Neonate": "age Neonate", "Infant / child": "age Infant Child", "Adolescent": "age Adolescent",
           "Adult": "age Adult", "Adult woman of childbearing age": "age Adult Woman of Child Bearing Age",
           "Frail elderly": "age Frail Elderly"}
GENDER_TAG = {"Female": "gender Female", "Male": "gender Male", "Trans-gendered": "gender Transgendered"}
POPULATION_TAG = {"Ability to access care": "population Ability to Access Care", "Addicted": "population Addicted",
                  "Disabled": "population Disabled", "End of life": "population End of Life",
                  "English as an additional language": "population English Additional Language",
                  "First Nation, Inuit, and Métis populations": "population First Nations Inuit Metis",
                  "Homeless": "population Homeless", "Immigrant": "population Immigrant",
                  "Inner city poor": "population Inner City Poor", "LGBTQ*": "population LGBTQ*",
                  "Refugee": "population Refugee"}
SETTING_TAG = {"Home visit": "setting Home Visit", "Long term care institution": "setting LongTermCare",
               "Rural or remote": "setting Rural", "Urban": "setting Urban"}
TOPIC_DIM = {"Acute": "Acute", "Chronic": "Chronic", "Health Promotion and Illness Prevention": "Health Promo",
             "Psychosocial Aspects": "Psychosoc"}
TOPIC_ACT = {"Assessment/Diagnosis": "Assess Diagnose", "Communication": "Comm", "Management": "Management",
             "Professional Behaviours": "Prof Behaviour"}


def tags(it: dict) -> str:
    """Learning-objective tags: one Dimension of Care; one Physician Activity; demographics of the primary
    patient; the significant Clinical and Basic Sciences (alphabetical), separated by '; '."""
    d = it.get("demographics", {})
    parts = [it["dimension_of_care"], ACTIVITY_TAG.get(it["physician_activity"], it["physician_activity"])]
    parts += [GENDER_TAG[g] for g in d.get("gender", []) if g in GENDER_TAG]
    parts += [AGE_TAG[a] for a in d.get("age", []) if a in AGE_TAG]
    parts += [POPULATION_TAG[p] for p in d.get("special_populations", []) if p in POPULATION_TAG]
    parts += [SETTING_TAG[x] for x in d.get("settings", []) if x in SETTING_TAG]
    parts += sorted(it.get("sciences", []))
    return "; ".join(dict.fromkeys(p for p in parts if p))


def topic(it: dict) -> str:
    return f"{TOPIC_DIM.get(it['dimension_of_care'], it['dimension_of_care'])} - " \
           f"{TOPIC_ACT.get(it['physician_activity'], it['physician_activity'])}"


def _stem(it: dict) -> str:
    return f"{it['vignette'].strip()}\n\n{it['lead_in'].strip()}"


def build_rows(entries: list[dict], type_key: str, purpose: str = "Formative") -> tuple[list[list], dict]:
    """Returns (rows, summary). Each row is a 35-cell list in template column order."""
    fmt = ASSESSMENT_TYPES[type_key]["format"]
    rows, issues, seen = [], [], set()
    for e in entries:
        it = e["item"]
        r = [None] * N_COLS

        def put(col, val):
            r[COL[col] - 1] = val

        qid = e["qid"]
        if qid in seen:
            issues.append(f"{qid}: duplicate ID")
        seen.add(qid)
        stem = _stem(it)
        if not it["vignette"].strip() or not it["lead_in"].strip():
            issues.append(f"{qid}: blank stem or lead-in")
        put("text", stem)
        put("id", qid)
        tag_text = tags(it)
        put("lo", tag_text)        # category tags, so students/coaches can see performance by category
        put("topic", topic(it))
        num = cdb_id_for(it.get("objective_id", ""))
        if num:  # Curriculum Database objective number, when known
            put("labels", str(num))
        put("purpose", purpose)
        put("seed", "False")
        put("status", "Live")
        put("fb_type", "General")
        if fmt == "mcq":
            put("type", "MC")
            options = ["*" + it["correct_option"].strip()] + [d["text"].strip() for d in it["distractors"]]
            if len(options) > 10:
                issues.append(f"{qid}: more than 10 answer options")
            for i, o in enumerate(options[:10]):
                r[COL["ans1"] - 1 + i] = o
            stars = sum(1 for o in options if o.startswith("*"))
            if stars != 1:
                issues.append(f"{qid}: {stars} answers marked correct (MC needs exactly one)")
            if any(not o.lstrip("*").strip() for o in options):
                issues.append(f"{qid}: blank answer option")
            put("random", "True")
            put("marking", "Auto")
            put("score", "1")
            put("fb_general", tag_text)  # PPI mapping: general feedback repeats the Learning Objectives tags
        else:
            put("type", "ESS")
            put("marking", "Manual")
            put("score", "3")  # items are scored on the 3-point rubric (Below / Meets / Above expectations)
            if it.get("model_answer"):
                put("fb_general", it["model_answer"].strip())
            else:
                issues.append(f"{qid}: no model answer for General feedback (regenerate to create one)")
        if e.get("status") != "PASS":
            issues.append(f"{qid}: AI quality status is {e.get('status') or 'unknown'}; confirm faculty approval "
                          "before import")
        rows.append(r)
    summary = dict(found=len(entries), converted=len(rows),
                   by_type=dict(Counter(r[0] for r in rows)), review=issues)
    return rows, summary


def to_cirrus(entries: list[dict], type_key: str, purpose: str = "Formative") -> tuple[bytes, dict]:
    rows, summary = build_rows(entries, type_key, purpose)
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb.worksheets[0]
    # keep a copy of a data-row style from the template before removing its example rows
    # add the "Topic" header after the template's 35 columns, styled like the others
    ws.cell(1, N_COLS).value = "Topic"
    ws.cell(1, N_COLS)._style = copy(ws.cell(1, N_COLS - 1)._style)
    ws.column_dimensions["AJ"].width = 24
    style = [copy(ws.cell(2, c)._style) for c in range(1, N_COLS + 1)]
    height = ws.row_dimensions[2].height
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)
    for i, r in enumerate(rows, start=2):
        for c, val in enumerate(r, start=1):
            cell = ws.cell(i, c)
            cell._style = copy(style[c - 1])
            if val is not None:
                cell.value = val
        ws.row_dimensions[i].height = height
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), summary
