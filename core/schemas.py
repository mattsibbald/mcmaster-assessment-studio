"""JSON Schemas (OpenAI Structured Outputs, strict mode) for each pipeline step."""
from __future__ import annotations

from .knowledge import vocab

BLOOM = ["Apply", "Analyze", "Evaluate", "Create"]


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _arr(items: dict) -> dict:
    return {"type": "array", "items": items}


def _s(desc: str = "") -> dict:
    return {"type": "string", "description": desc} if desc else {"type": "string"}


def _enum(vals: list[str], desc: str = "") -> dict:
    d = {"type": "string", "enum": vals}
    if desc:
        d["description"] = desc
    return d


def selection_schema() -> dict:
    return _obj({
        "selected": _arr(_obj({"objective_id": _s(), "why": _s("one short phrase")})),
    })


def plan_schema() -> dict:
    v = vocab()
    return _obj({
        "slots": _arr(_obj({
            "slot": {"type": "integer"},
            "objective_id": _s(),
            "key_concept": _s("the single diagnosis, mechanism, decision or competency this item hinges on; unique across the set"),
            "clinical_context": _s("brief scenario idea: presentation, care setting, what makes it realistic"),
            "bloom_level": _enum(BLOOM),
            "task_type": _s("the cognitive task of the lead-in, e.g. prioritize next step, justify interpretation, compare options, predict consequence; unique across the set"),
            "dimension_of_care": _enum(v["dimensions"]),
            "physician_activity": _enum(v["activities"]),
            "patient_age": _enum(v["ages"]),
            "patient_gender": _enum(v["genders"] + ["Not specified"]),
            "special_population": _enum(v["special_populations"] + ["None"]),
            "setting": _enum(v["settings"] + ["None"]),
            "notes": _s("anything the writer must avoid to stay distinct from the other slots"),
        })),
        "diversity_summary": _s(),
    })


def _demographics() -> dict:
    v = vocab()
    return _obj({
        "age": _arr(_enum(v["ages"])),
        "gender": _arr(_enum(v["genders"])),
        "special_populations": _arr(_enum(v["special_populations"])),
        "settings": _arr(_enum(v["settings"])),
    })


def _common() -> dict:
    v = vocab()
    return {
        "sme": _s("one category from the permitted SME roster"),
        "key_concept": _s(),
        "bloom_level": _enum(BLOOM),
        "vignette": _s("plain-text patient/scenario narrative; paragraphs separated by a blank line; no labels, no formatting"),
        "lead_in": _s("the single task/question put to the student; no label"),
        "dimension_of_care": _enum(v["dimensions"]),
        "physician_activity": _enum(v["activities"]),
        "sciences": _arr(_enum(v["sciences"])),
        "demographics": _demographics(),
        "clinical_claims": _arr(_obj({
            "claim": _s("a pivotal clinical assertion the key depends on"),
            "suggested_source": _s("the authoritative guideline/reference a reviewer should check; never invent a citation, write 'SME to confirm' if unsure"),
        })),
        "writer_notes": _s("reviewer-facing notes: assumptions, EDI decisions, anything needing SME judgement"),
    }


def item_schema(fmt: str) -> dict:
    props = _common()
    if fmt == "mcq":
        props.update({
            "correct_option": _s("the single best answer (will be shown as *A)"),
            "correct_rationale": _s("reviewer-facing reason this is the single best answer"),
            "distractors": _arr(_obj({"text": _s(), "why_wrong": _s()})),
        })
    else:
        props.update({
            "model_answer": _s("reviewer-reference exemplar of an excellent (Score 3) student answer, written as a strong "
                               "second-year student would within ~10 minutes: 120-220 words, plain prose, no headings"),
            "rubric": _obj({
                "below": _arr(_s()), "meets": _arr(_s()), "above": _arr(_s()),
            }),
        })
    return _obj(props)


def blind_mcq_schema() -> dict:
    return _obj({
        "chosen": _enum(["1", "2", "3", "4"]),
        "confidence": _enum(["high", "moderate", "low"]),
        "other_defensible": _arr(_enum(["1", "2", "3", "4"])),
        "reasoning": _s(),
    })


def blind_cr_schema() -> dict:
    return _obj({
        "expected_key_points": _arr(_s()),
        "higher_level_points": _arr(_s()),
        "common_errors": _arr(_s()),
    })


def review_schema() -> dict:
    issue = _obj({
        "severity": _enum(["major", "minor"]),
        "issue": _s(),
        "fix": _s(),
    })
    return _obj({
        "status": _enum(["PASS", "REVIEW REQUIRED", "REVISION REQUIRED"]),
        "answer_key": _obj({
            "key_correct": {"type": "boolean"},
            "single_best_or_rubric_sound": {"type": "boolean"},
            "comment": _s(),
        }),
        "clinical_accuracy": _arr(issue),
        "answer_key_issues": _arr(issue),
        "item_writing_flaws": _arr(issue),
        "edi_issues": _arr(issue),
        "format_issues": _arr(issue),
        "mapping_issues": _arr(issue),
        "objective_alignment": _s("does the response demanded actually assess the objective?"),
        "cognitive_demand": _s("Bloom level actually required and whether it suits the learner stage"),
        "evidence_records": _arr(_obj({
            "claim": _s(),
            "source": _s("guideline organization/title to check, or 'SME to confirm'; never invent"),
            "verification_status": _enum(["not independently verified", "consistent with supplied objective text"]),
            "uncertainty": _s(),
        })),
        "revision_instructions": _s("specific changes required; empty if PASS"),
        "summary": _s("one or two sentences"),
    })


def batch_schema() -> dict:
    return _obj({
        "redundancies": _arr(_obj({
            "question_ids": _arr(_s()),
            "issue": _s(),
            "suggestion": _s(),
        })),
        "coverage_comment": _s(),
        "edi_balance_comment": _s(),
    })
