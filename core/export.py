"""Word and Excel exports following the File 02 review templates."""
from __future__ import annotations

import io
from datetime import date

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .knowledge import ASSESSMENT_TYPES, REVIEWER_INSTRUCTIONS, cdb_link

MAROON = RGBColor(0x7A, 0x00, 0x3C)


def demographics_text(demo: dict) -> str:
    parts = []
    if demo.get("age"):
        parts.append("age " + ", ".join(demo["age"]))
    if demo.get("gender"):
        parts.append("gender " + ", ".join(demo["gender"]))
    if demo.get("special_populations"):
        parts.append("population " + ", ".join(demo["special_populations"]))
    if demo.get("settings"):
        parts.append("setting " + ", ".join(demo["settings"]))
    return "; ".join(parts) or "None applicable"


def item_lines(entry: dict, type_key: str) -> list[tuple[str, str]]:
    """Return (style, text) lines in the exact template order for the assessment type.
    style: 'label' (bold field label), 'text' (plain), 'blank'."""
    t = ASSESSMENT_TYPES[type_key]
    it = entry["item"]
    mapping = [
        ("text", f"Blueprint – MCC Dimensions of Care: {it['dimension_of_care']}"),
        ("text", f"Blueprint – MCC Physician Activities: {it['physician_activity']}"),
        ("text", f"Clinical and Basic Sciences: {'; '.join(it['sciences']) or 'None'}"),
        ("text", f"MCC Demographics: {demographics_text(it['demographics'])}"),
    ]
    stem = [("label", "Stem:")] + [("text", p.strip()) for p in it["vignette"].split("\n\n") if p.strip()] + \
           [("text", it["lead_in"].strip())]
    head = [
        ("text", f"Assigned SME: {it.get('sme', '')}"),
        ("blank", ""),
        ("text", f"Question Type: {t['question_type']}"),
        ("text", f"Question ID: {entry['qid']}"),
        ("blank", ""),
        ("label", t["objective_label"]),
        ("text", it["objective_text"]),
        ("blank", ""),
    ]
    if t["format"] == "mcq":
        options = [("label", "Answer Options:"), ("text", f"*A. {it['correct_option']}")] + \
                  [("text", f"{L}. {d['text']}") for L, d in zip("BCD", it["distractors"])]
        if type_key == "Clerkship Final":
            body = stem + [("blank", "")] + options + [("blank", ""), ("label", t["mapping_header"])] + mapping
        else:
            body = [("label", t["mapping_header"])] + mapping + [("blank", "")] + stem + [("blank", "")] + options
    else:
        r = it["rubric"]
        model = [("label", "Model Answer (reviewer reference, not part of the answer key):"),
                 ("text", it["model_answer"].strip()), ("blank", "")] if it.get("model_answer") else []
        key = model + [("label", "Answer Key:"),
               ("label", "Score: 1 – Below Expectations")] + [("text", x) for x in r["below"]] + \
              [("label", "Score: 2 – Meets Expectations")] + [("text", x) for x in r["meets"]] + \
              [("label", "Score: 3 – Above Expectations")] + [("text", x) for x in r["above"]]
        body = [("label", t["mapping_header"])] + mapping + [("blank", "")] + stem + [("blank", "")] + key
    tail = [("blank", ""), ("label", "Instructions to Reviewer:"),
            ("text", REVIEWER_INSTRUCTIONS.split("\n", 1)[1])]
    return head + body + tail


def qa_lines(entry: dict, type_key: str) -> list[str]:
    it, rev = entry["item"], entry.get("review") or {}
    out = [f"AI QA status: {entry.get('status', 'n/a')} (draft for faculty review; not SME approval)",
           f"Reviewer summary: {rev.get('summary', '')}"]
    if ASSESSMENT_TYPES[type_key]["format"] == "mcq":
        b = entry.get("blind") or {}
        out.append(f"Blind solve: {'matched key' if b.get('matched_key') else 'chose: ' + str(b.get('chosen_text'))}"
                   f" ({b.get('confidence', '')} confidence)")
        out.append(f"Why A is best: {it.get('correct_rationale', '')}")
        for L, d in zip("BCD", it["distractors"]):
            out.append(f"Why {L} is not best: {d.get('why_wrong', '')}")
    for k, label in (("clinical_accuracy", "Clinical"), ("answer_key_issues", "Answer key"),
                     ("item_writing_flaws", "Item writing"), ("edi_issues", "EDI"),
                     ("format_issues", "Format"), ("mapping_issues", "Mapping")):
        for i in rev.get(k, []):
            out.append(f"{label} ({i['severity']}): {i['issue']} Suggested fix: {i['fix']}")
    for c in entry.get("checks", []):
        out.append(f"Rule check ({c['severity']}) {c['check']}: {c['message']}")
    for e in rev.get("evidence_records", []):
        out.append(f"Evidence: {e['claim']} | Source to check: {e['source']} | {e['verification_status']}"
                   + (f" | {e['uncertainty']}" if e.get("uncertainty") else ""))
    if it.get("writer_notes"):
        out.append(f"Writer notes: {it['writer_notes']}")
    return out


def _set_base_font(doc: Document) -> None:
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    st.paragraph_format.space_after = Pt(4)


def _page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def to_docx(entries: list[dict], type_key: str, component_label: str, author: str = "",
            include_qa: bool = True) -> bytes:
    doc = Document()
    _set_base_font(doc)
    sec = doc.sections[0]
    hdr = sec.header.paragraphs[0]
    hdr.text = f"McMaster UGME | {ASSESSMENT_TYPES[type_key]['label']} | DRAFT FOR FACULTY REVIEW"
    hdr.runs[0].font.size = Pt(8)
    hdr.runs[0].font.color.rgb = MAROON

    title = doc.add_paragraph()
    r = title.add_run(f"{ASSESSMENT_TYPES[type_key]['label']} items: {component_label.strip()}")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(16), MAROON
    doc.add_paragraph(f"Generated {date.today().isoformat()}" + (f" by {author}" if author else "")
                      + f". {len(entries)} item(s). AI-generated, review-ready drafts; not approved examination items.")
    _page_break(doc)

    for n, e in enumerate(entries):
        for style, text in item_lines(e, type_key):
            p = doc.add_paragraph()
            if style == "label":
                p.add_run(text).bold = True
            elif style == "text":
                p.add_run(text)
        if include_qa:
            p = doc.add_paragraph()
            rr = p.add_run("Reviewer-facing QA notes (not part of the item)")
            rr.bold, rr.font.size, rr.font.color.rgb = True, Pt(9), MAROON
            for line in qa_lines(e, type_key):
                q = doc.add_paragraph()
                run = q.add_run(line)
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        if n < len(entries) - 1:
            _page_break(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_xlsx(entries: list[dict], type_key: str, component_label: str, batch: dict | None = None) -> bytes:
    fmt = ASSESSMENT_TYPES[type_key]["format"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Items"
    cols = ["Question ID", "Question Type", "Assessment", "Component", "Assigned SME", "Objective ID", "Objective",
            "Dimension of Care", "Physician Activity", "Clinical and Basic Sciences", "MCC Demographics",
            "Bloom level", "Key concept", "Stem (vignette)", "Lead-in"]
    if fmt == "mcq":
        cols += ["*A (keyed answer)", "B", "C", "D", "Rationale A", "Why not B", "Why not C", "Why not D"]
    else:
        cols += ["Model answer (reviewer reference)", "Score 1 – Below Expectations", "Score 2 – Meets Expectations", "Score 3 – Above Expectations"]
    cols += ["AI QA status", "Reviewer summary", "Curriculum Database"]
    ws.append(cols)
    for e in entries:
        it = e["item"]
        row = [e["qid"], ASSESSMENT_TYPES[type_key]["question_type"], type_key, component_label.strip(), it.get("sme"),
               it["objective_id"], it["objective_text"], it["dimension_of_care"], it["physician_activity"],
               "; ".join(it["sciences"]), demographics_text(it["demographics"]), it.get("bloom_level"),
               it.get("key_concept"), it["vignette"], it["lead_in"]]
        if fmt == "mcq":
            d = it["distractors"] + [{"text": "", "why_wrong": ""}] * 3
            row += [it["correct_option"], d[0]["text"], d[1]["text"], d[2]["text"], it.get("correct_rationale", ""),
                    d[0]["why_wrong"], d[1]["why_wrong"], d[2]["why_wrong"]]
        else:
            r = it["rubric"]
            row += [it.get("model_answer", ""), "\n".join(r["below"]), "\n".join(r["meets"]), "\n".join(r["above"])]
        row += [e.get("status"), (e.get("review") or {}).get("summary", ""),
                cdb_link(it["objective_text"], it["objective_id"]) or ""]
        ws.append(row)
        if row[-1]:
            c = ws.cell(row=ws.max_row, column=len(row))
            c.hyperlink, c.value, c.style = row[-1], "Open in database", "Hyperlink"

    qa = wb.create_sheet("QA issues")
    qa.append(["Question ID", "Source", "Category", "Severity", "Issue", "Suggested fix"])
    for e in entries:
        rev = e.get("review") or {}
        for k in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws", "edi_issues", "format_issues",
                  "mapping_issues"):
            for i in rev.get(k, []):
                qa.append([e["qid"], "AI reviewer", k.replace("_", " "), i["severity"], i["issue"], i["fix"]])
        for c in e.get("checks", []):
            qa.append([e["qid"], "Rule check", c["check"], c["severity"], c["message"], ""])
    if batch:
        for f in batch.get("rule_flags", []):
            qa.append([", ".join(f.get("qids", [])) or "Set", "Batch rule check", f["check"], f["severity"],
                       f["message"], ""])
        for rdn in batch.get("redundancies", []):
            qa.append([", ".join(rdn["question_ids"]), "Batch AI review", "redundancy", "", rdn["issue"],
                       rdn["suggestion"]])

    ev = wb.create_sheet("Evidence record")
    ev.append(["Item ID", "Clinical claim requiring support", "Source", "Access/verification status",
               "Uncertainty / competing guidance", "SME adjudication"])
    for e in entries:
        for r in (e.get("review") or {}).get("evidence_records", []):
            ev.append([e["qid"], r["claim"], r["source"], r["verification_status"], r["uncertainty"], "Pending"])

    fr = wb.create_sheet("Faculty evaluation")
    fr.append(["Item ID / version", "Evaluator and date", "Objective alignment (Accept/revise/reject)",
               "Clinical correctness (Accept/verify/revise)", "Item-writing quality (Accept/revise/reject)",
               "Blueprint / metadata (Accept/revise)", "Disposition / key revisions"])
    for e in entries:
        fr.append([f"{e['qid']} v{e.get('version', 1)}", "", "", "", "", "", ""])

    head_fill = PatternFill("solid", fgColor="7A003C")
    for sheet in wb.worksheets:
        for c in sheet[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head_fill
            c.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"
        for i, col in enumerate(sheet.columns, 1):
            longest = max((len(str(c.value or "")) for c in col), default=10)
            sheet.column_dimensions[get_column_letter(i)].width = max(12, min(60, longest * 0.9))
            for c in col[1:]:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
