"""Loads the UGME source documents and controlled vocabularies used by the app."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .bundle import data_root


def _data() -> Path:
    return data_root() / "data"


def _know() -> Path:
    return data_root() / "knowledge"

ASSESSMENT_TYPES = {
    "CAE": dict(
        label="CAE - Concept Application Exercise",
        format="constructed",
        stage="Second-year (pre-clerkship) student, ~10 minute written answer",
        id_prefix="CAEai-", id_digits=4, question_type="E",
        sme_section="Pre-Clerkship",
        objective_label="UGME Objective:",
        mapping_header="Blueprint Mapping:",
        spec="spec_CAE.md",
    ),
    "PIE": dict(
        label="PIE - Professional Integration Exercise",
        format="constructed",
        stage="Second-year (pre-clerkship) student, ~10 minute written answer; Professional Competencies focus",
        id_prefix="PIEai-", id_digits=4, question_type="E",
        sme_section="Professional Competencies",
        objective_label="UGME Objective (verbatim title):",
        mapping_header="Blueprint Mapping:",
        spec="spec_PIE.md",
    ),
    "PPI": dict(
        label="PPI - Personal Progress Index (MCQ)",
        format="mcq",
        stage="Final-year medical student (graduating level), single-best-answer MCQ",
        id_prefix="PPIai-", id_digits=6, question_type="MC",
        sme_section="Any",
        objective_label="Objective (verbatim title):",
        mapping_header="MCC Objective Mapping:",
        spec="spec_PPI.md",
    ),
    "Clerkship Final": dict(
        label="Clerkship Final (MCQ)",
        format="mcq",
        stage="Final-year medical student completing clerkship, single-best-answer MCQ",
        id_prefix="Clerkshipai-", id_digits=4, question_type="MC",
        sme_section="Clerkship",
        objective_label="Objective (verbatim title):",
        mapping_header="MCC Objective Mapping:",
        spec="spec_Clerkship_Final.md",
    ),
}

# Plain-language names for the interface (no acronyms, kept short).
TYPE_NAMES = {"CAE": "Concept application", "PIE": "Professional integration",
              "PPI": "Progress index", "Clerkship Final": "Clerkship final"}
AREA_NAMES = {
    "MF1": "Foundation 1: Oxygen", "MF2": "Foundation 2: Renal, blood, cancer",
    "MF3": "Foundation 3: Gut, hormones, reproduction", "MF4": "Foundation 4: Movement, brain, behaviour",
    "IF": "Integration Foundation", "ProComp": "Professional Competencies", "Clinical Skills": "Clinical Skills",
    "Anesthesia": "Anesthesia", "Emergency": "Emergency Medicine", "Family": "Family Medicine",
    "Internal": "Internal Medicine", "Obstetrics": "Obstetrics & Gynecology", "Orthopedics": "Orthopedics",
    "Pediatrics": "Pediatrics", "Psychiatry": "Psychiatry", "Surgery": "Surgery", "Selectives": "Subspecialty selectives",
    "MCC": "Medical Council objectives",
}


CDB_SEARCH = "https://cdb.medportal.ca/search?q={q}&qt=objectives&sort=block"


CDB_VIEW = "https://cdb.medportal.ca/objectives/view/{id}"


def cdb_link(text: str, objective_id: str = "") -> str | None:
    """Link to the objective in the McMaster Curriculum Database: its own page when the database number is
    known, otherwise a search on its opening words."""
    from urllib.parse import quote
    if objective_id.startswith("MCC") or not text:
        return None
    num = cdb_id_for(objective_id)
    if num:
        return CDB_VIEW.format(id=num)
    words = text.split()[:16]  # long enough to match a single objective, short enough to survive edits
    return CDB_SEARCH.format(q=quote('"' + " ".join(words).rstrip(".,;:") + '"'))


def component_name(key: str, block: str) -> str:
    """'MF1 Cardiology' -> 'Cardiology'; 'ProComp Ethics' -> 'Ethics'."""
    return key[len(block):].strip() if key.startswith(block + " ") else key


REVIEWER_INSTRUCTIONS = (
    "Instructions to Reviewer:\nPlease make revisions directly to the stem or answer options. "
    "If this item should not be used, indicate this clearly at the top of the page."
)


def read(name: str) -> str:
    return (_know() / name).read_text(encoding="utf-8")


def _bullets_under(md: str, heading: str) -> list[str]:
    m = re.search(rf"^# {re.escape(heading)}\s*$(.*?)(?=^# |\Z)", md, re.S | re.M)
    if not m:
        return []
    return [re.sub(r"\\(.)", r"\1", b.strip()) for b in re.findall(r"^\* (.+)$", m.group(1), re.M)]


@lru_cache
def vocab() -> dict[str, list[str]]:
    md = read("A03_Blueprint_and_Mapping.md")
    v = {
        "dimensions": _bullets_under(md, "Dimensions of Care"),
        "activities": _bullets_under(md, "Physician Activities"),
        "ages": _bullets_under(md, "Age"),
        "genders": _bullets_under(md, "Gender"),
        "special_populations": _bullets_under(md, "Special Populations"),
        "settings": _bullets_under(md, "Special Settings"),
        "sciences": _bullets_under(md, "UGME Clinical and Basic Sciences"),
    }
    for k, val in v.items():
        assert val, f"Vocabulary {k} failed to load from A03"
    return v


@lru_cache
def sme_roster() -> dict[str, list[str]]:
    md = read("A04_Objectives_and_SME_Reference.md")
    return {
        "Professional Competencies": _bullets_under(md, "Professional Competencies"),
        "Longitudinal Domains": _bullets_under(md, "Longitudinal Domains"),
        "Pre-Clerkship": _bullets_under(md, "Pre-Clerkship"),
        "Clerkship": _bullets_under(md, "Clerkship"),
    }


def sme_options(type_key: str) -> list[str]:
    roster = sme_roster()
    sec = ASSESSMENT_TYPES[type_key]["sme_section"]
    if sec == "Any":
        return [x for lst in roster.values() for x in lst]
    if sec == "Pre-Clerkship":
        return roster["Pre-Clerkship"] + roster["Longitudinal Domains"]
    return roster[sec]


@lru_cache
def ugme_objectives() -> list[dict]:
    objs = json.loads((_data() / "ugme_objectives.json").read_text(encoding="utf-8"))
    ids_file = _data() / "cdb_ids.json"  # spreadsheet row -> Curriculum Database objective number
    if ids_file.exists():
        ids = json.loads(ids_file.read_text())
        for o in objs:
            if str(o["row"]) in ids:
                o["cdb_id"] = ids[str(o["row"])]
    return objs


def cdb_id_for(objective_id: str) -> int | None:
    if not objective_id.startswith("CBD-"):
        return None
    row = int(objective_id.split("-")[1])
    return next((o.get("cdb_id") for o in ugme_objectives() if o["row"] == row), None)


@lru_cache
def components() -> list[dict]:
    return json.loads((_data() / "components.json").read_text(encoding="utf-8"))


@lru_cache
def mcc_objectives() -> list[dict]:
    return json.loads((_data() / "mcc_objectives.json").read_text(encoding="utf-8"))


def objectives_for(component_key: str) -> list[dict]:
    comp = next(c for c in components() if c["key"] == component_key)
    if comp["level"] == "block":
        objs = [o for o in ugme_objectives() if o["block"] == comp["block"]]
    else:
        objs = [o for o in ugme_objectives() if o["component"] == component_key]
    # drop descriptive preamble rows that are not assessable objectives
    return [o for o in objs if len(o["text"]) >= 6 and not o["text"].lower().startswith(
        ("the broad learning objective", "in addition to building upon"))]


def mcc_as_objective(m: dict) -> dict:
    return dict(
        id=m["id"], row=None, block="MCC", component="MCC Medical Expert", section=m["title"],
        text=f"{m['title']}: {m['key_objectives']}".strip(), kind="mcc",
        enabling=m["enabling_objectives"], title=m["title"],
    )


_STOP = set("a an and the of to in for with on or by as at from into patient patients approach disease disorders".split())


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in _STOP and len(w) > 2}


def related_mcc(text: str, k: int = 1, min_overlap: float = 0.5) -> list[dict]:
    """Find MCC Medical Expert objectives whose title matches an objective (context only)."""
    t = _tokens(text)
    scored = []
    for m in mcc_objectives():
        mt = _tokens(m["title"])
        if not mt:
            continue
        ov = len(t & mt) / len(mt)
        if ov >= min_overlap:
            scored.append((ov, m))
    scored.sort(key=lambda x: -x[0])
    return [m for _, m in scored[:k]]
