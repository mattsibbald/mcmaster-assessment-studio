"""Export to the Cirrus question import workbook.

Follows D01 "Convert Word Assessment Questions into Cirrus Excel Import Format": the Cirrus template
(assets/cirrus_template.xlsx) is authoritative; all 35 columns are kept in order, one row per question from
row 2, the template's example rows are removed, and review notes stay out of the worksheet.
"""
from __future__ import annotations

import io
from collections import Counter
from copy import copy
from pathlib import Path

import openpyxl

from .knowledge import ASSESSMENT_TYPES, cdb_id_for

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "cirrus_template.xlsx"
N_COLS = 35
FILE_NAME = "Cirrus_Question_Import.xlsx"

# Column letters (1-based index) from the template header
COL = {"type": 1, "text": 2, "id": 3, "media": 4, "ans1": 5, "random": 15, "lo": 16, "tax": 17, "purpose": 18,
       "marking": 19, "score": 20, "labels": 21, "seed": 22, "status": 23, "scoring": 24, "fb_ok": 25,
       "fb_part": 26, "fb_bad": 27, "limit": 28, "plabels": 29, "fb_type": 30, "fb_general": 31}


def _stem(it: dict) -> str:
    return f"{it['vignette'].strip()}\n\n{it['lead_in'].strip()}"


def build_rows(entries: list[dict], type_key: str, purpose: str = "Formative",
               rationale_feedback: bool = False) -> tuple[list[list], dict]:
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
        num = cdb_id_for(it.get("objective_id", ""))
        if num:  # institutional objective identifier (Curriculum Database number) when known
            put("lo", str(num))
        put("purpose", purpose)
        put("seed", "FALSE")
        put("status", "Draft")
        put("fb_type", "general")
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
            if rationale_feedback and it.get("correct_rationale"):
                put("fb_general", it["correct_rationale"].strip())
        else:
            put("type", "ESS")
            put("marking", "Manual")
            put("score", "3")  # items are scored on the 3-point rubric (Below / Meets / Above expectations)
        if e.get("status") != "PASS":
            issues.append(f"{qid}: AI quality status is {e.get('status') or 'unknown'}; confirm faculty approval "
                          "before import")
        rows.append(r)
    summary = dict(found=len(entries), converted=len(rows),
                   by_type=dict(Counter(r[0] for r in rows)), review=issues)
    return rows, summary


def to_cirrus(entries: list[dict], type_key: str, purpose: str = "Formative",
              rationale_feedback: bool = False) -> tuple[bytes, dict]:
    rows, summary = build_rows(entries, type_key, purpose, rationale_feedback)
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb.worksheets[0]
    # keep a copy of a data-row style from the template before removing its example rows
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
