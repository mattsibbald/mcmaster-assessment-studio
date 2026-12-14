"""Generation pipeline: select objectives -> plan for diversity -> write -> blind-solve ->
independent review -> auto-revise -> deterministic checks -> batch redundancy review."""
from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable

from . import prompts, schemas
from .checks import MAJOR, check_batch, check_item
from .knowledge import ASSESSMENT_TYPES, related_mcc

STATUS_RANK = {"PASS": 0, "REVIEW REQUIRED": 1, "REVISION REQUIRED": 2}


@dataclass
class Settings:
    type_key: str
    component_key: str
    component_label: str
    sme_default: str
    writer_model: str
    reviewer_model: str
    instructions: str = ""
    max_revisions: int = 0
    workers: int = 10
    writer_effort: str | None = "low"
    reviewer_effort: str | None = "low"
    llm_batch: bool = False


def new_qid(type_key: str, taken: set[str]) -> str:
    t = ASSESSMENT_TYPES[type_key]
    while True:
        lo, hi = 10 ** (t["id_digits"] - 1), 10 ** t["id_digits"] - 1
        q = f"{t['id_prefix']}{random.randint(lo, hi)}"
        if q not in taken:
            taken.add(q)
            return q


def summarize(entry: dict) -> str:
    it = entry.get("item") or {}
    s = entry.get("slot") or {}
    demo = it.get("demographics", {})
    prof = ", ".join(demo.get("age", []) + demo.get("gender", []) + demo.get("special_populations", []))
    key = it.get("correct_option", "")
    return (f"{entry['qid']}: concept='{it.get('key_concept') or s.get('key_concept', '')}'; "
            f"lead-in='{(it.get('lead_in') or s.get('task_type', ''))[:110]}'; patient={prof or s.get('patient_age', '')}"
            + (f"; key='{key[:60]}'" if key else ""))


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def select_objectives(llm, st: Settings, objectives: list[dict], n: int) -> list[dict]:
    by_id = {o["id"]: o for o in objectives}
    res = llm(st.writer_model, prompts.planner_system(st.type_key),
              prompts.selection_user(st.component_label, objectives, n, st.type_key, st.instructions),
              schemas.selection_schema(), "objective_selection", purpose="select objectives", effort=st.writer_effort)
    chosen = [by_id[s["objective_id"]] for s in res.get("selected", []) if s["objective_id"] in by_id]
    # top up / trim deterministically
    pool = [o for o in objectives if o not in chosen]
    random.shuffle(pool)
    while len(chosen) < n and pool:
        chosen.append(pool.pop())
    i = 0
    while len(chosen) < n and objectives:
        chosen.append(chosen[i % len(chosen)] if chosen else objectives[0])
        i += 1
    return chosen[:n]


def plan_from_pool(llm, st: Settings, pool: list[dict], n: int, avoid: list[str]) -> tuple[list[dict], list[dict]]:
    """Choose objectives AND plan the set in a single call (saves a round trip)."""
    by_id = {o["id"]: o for o in pool}
    res = llm(st.writer_model, prompts.planner_system(st.type_key),
              prompts.plan_from_pool_user(st.type_key, st.component_label, pool, n, avoid, st.instructions),
              schemas.plan_schema(), "blueprint_plan", purpose="select + plan", effort=st.writer_effort)
    slots, objs = [], []
    spare = [o for o in pool if o["id"] not in {s.get("objective_id") for s in res.get("slots", [])}]
    random.shuffle(spare)
    for s in res.get("slots", [])[:n]:
        o = by_id.get(s.get("objective_id")) or (spare.pop() if spare else random.choice(pool))
        s = dict(s, objective_id=o["id"])
        objs.append(o)
        slots.append(s)
    while len(slots) < n:  # model returned too few slots
        o = spare.pop() if spare else random.choice(pool)
        objs.append(o)
        slots.append({"objective_id": o["id"], "key_concept": "", "task_type": "", "patient_age": "",
                      "patient_gender": ""})
    for i, s in enumerate(slots):
        s["slot"] = i + 1
    return objs, slots


def plan(llm, st: Settings, objectives: list[dict], avoid: list[str]) -> list[dict]:
    res = llm(st.writer_model, prompts.planner_system(st.type_key),
              prompts.plan_user(st.type_key, st.component_label, objectives, len(objectives), avoid, st.instructions),
              schemas.plan_schema(), "blueprint_plan", purpose="plan set", effort=st.writer_effort)
    slots = res.get("slots", [])
    out = []
    for i, o in enumerate(objectives):
        s = dict(slots[i]) if i < len(slots) else {}
        s["slot"] = i + 1
        s["objective_id"] = o["id"]  # never trust the model to change the objective
        out.append(s)
    return out


def write_item(llm, st: Settings, slot: dict, objective: dict, avoid: list[str],
               feedback: str = "", previous: dict | None = None) -> dict:
    fmt = ASSESSMENT_TYPES[st.type_key]["format"]
    related = related_mcc(objective["text"]) if objective.get("kind") != "mcc" else []
    item = llm(st.writer_model, prompts.writer_system(st.type_key),
               prompts.writer_user(st.type_key, slot, objective, st.sme_default, related, avoid,
                                   st.instructions, feedback, previous),
               schemas.item_schema(fmt), "assessment_item", purpose="write item", effort=st.writer_effort)
    item["objective_text"] = objective["text"]  # verbatim, from source, never model-generated
    item["objective_id"] = objective["id"]
    item["distractors"] = item.get("distractors", [])[:3]
    item["sciences"] = list(dict.fromkeys(item.get("sciences", [])))
    return item


def blind_attempt(llm, st: Settings, item: dict) -> dict:
    """Independent attempt by the reviewer model before it sees the key."""
    fmt = ASSESSMENT_TYPES[st.type_key]["format"]
    stem = f"{item['vignette']}\n\n{item['lead_in']}"
    if fmt == "mcq":
        opts = [("key", item["correct_option"])] + [(f"d{i}", d["text"]) for i, d in enumerate(item["distractors"])]
        random.shuffle(opts)
        user = stem + "\n\n" + "\n".join(f"{i + 1}. {t}" for i, (_, t) in enumerate(opts))
        res = llm(st.reviewer_model, prompts.blind_mcq_system(), user, schemas.blind_mcq_schema(),
                  "blind_attempt", purpose="blind solve", effort=st.reviewer_effort)
        key_pos = str(next(i + 1 for i, (k, _) in enumerate(opts) if k == "key"))
        res["matched_key"] = res.get("chosen") == key_pos
        res["chosen_text"] = opts[int(res["chosen"]) - 1][1] if res.get("chosen") in {"1", "2", "3", "4"} else ""
        res["other_defensible_text"] = [opts[int(x) - 1][1] for x in res.get("other_defensible", [])
                                        if x in {"1", "2", "3", "4"} and x != key_pos and x != res.get("chosen")]
        return res
    return llm(st.reviewer_model, prompts.blind_cr_system(st.type_key), stem, schemas.blind_cr_schema(),
               "blind_outline", purpose="blind outline", effort=st.reviewer_effort)


def review_core(llm, st: Settings, item: dict, det: list[dict]) -> dict:
    """Independent review of the full item (runs in parallel with the blind attempt)."""
    fmt = ASSESSMENT_TYPES[st.type_key]["format"]
    payload = {k: item.get(k) for k in ("sme", "objective_text", "vignette", "lead_in", "dimension_of_care",
                                         "physician_activity", "sciences", "demographics", "clinical_claims",
                                         "writer_notes", "bloom_level")}
    if fmt == "mcq":
        payload.update(correct_option_keyed=item["correct_option"], correct_rationale=item.get("correct_rationale"),
                       distractors=item["distractors"])
    else:
        payload.update(rubric=item["rubric"], model_answer_for_reviewers=item.get("model_answer", ""))
    det_txt = "\n".join(f"- [{d['severity']}] {d['check']}: {d['message']}" for d in det) or "none"
    user = (f"Item under review:\n{json.dumps(payload, ensure_ascii=False)}\n\n"
            "Solve or outline the item yourself before judging the key.\n\n"
            f"Automated rule checks already flagged:\n{det_txt}\n\nReturn your structured review.")
    return llm(st.reviewer_model, prompts.reviewer_system(st.type_key), user, schemas.review_schema(),
               "item_review", purpose="review item", effort=st.reviewer_effort)


def apply_guardrails(rev: dict, blind: dict, type_key: str) -> dict:
    """A blind miss or a failed answer-key verdict can never be PASS."""
    if ASSESSMENT_TYPES[type_key]["format"] == "mcq" and (not blind.get("matched_key") or blind.get("other_defensible_text")):
        if rev["status"] == "PASS":
            rev["status"] = "REVIEW REQUIRED"
        rev["summary"] = (f"Blind solver chose '{blind.get('chosen_text', '')[:80]}'"
                          + (" and found another defensible option" if blind.get("other_defensible_text") else "")
                          + "; adjudicate the key. " + rev.get("summary", ""))
    if not rev["answer_key"]["key_correct"] or not rev["answer_key"]["single_best_or_rubric_sound"]:
        rev["status"] = "REVISION REQUIRED"
    return rev


def assess(llm, st: Settings, item: dict) -> tuple[list[dict], dict, dict]:
    """Rule checks, then blind attempt and review concurrently."""
    det = check_item(item, st.type_key)
    with ThreadPoolExecutor(max_workers=2) as ex:
        fb = ex.submit(blind_attempt, llm, st, item)
        fr = ex.submit(review_core, llm, st, item, det)
        blind, rev = fb.result(), fr.result()
    return det, blind, apply_guardrails(rev, blind, st.type_key)


def final_status(rev: dict | None, det: list[dict]) -> str:
    s = rev["status"] if rev else "REVIEW REQUIRED"
    if any(d["severity"] == MAJOR for d in det):
        s = max(s, "REVISION REQUIRED", key=STATUS_RANK.get)
    return s


def revision_feedback(rev: dict, det: list[dict], blind: dict) -> str:
    parts = []
    if rev.get("revision_instructions"):
        parts.append(rev["revision_instructions"])
    for k in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws", "edi_issues", "format_issues",
              "mapping_issues"):
        for i in rev.get(k, []):
            if i["severity"] == "major":
                parts.append(f"{i['issue']} -> {i['fix']}")
    parts += [f"{d['check']}: {d['message']}" for d in det if d["severity"] == MAJOR]
    if blind.get("matched_key") is False:
        parts.append(f"An independent solver chose '{blind.get('chosen_text')}' instead of the key; make the single "
                     "best answer unambiguous or correct the key.")
    return "\n".join(f"- {p}" for p in parts)


def run_one(llm, st: Settings, entry: dict, objective: dict, avoid: list[str],
            feedback: str = "", previous: dict | None = None) -> dict:
    """Write, check, blind-solve, review and (if needed) revise one item. Returns the updated entry."""
    history = []
    item = write_item(llm, st, entry["slot"], objective, avoid, feedback, previous)
    for attempt in range(st.max_revisions + 1):
        det, blind, rev = assess(llm, st, item)
        status = final_status(rev, det)
        history.append(dict(status=status, summary=rev.get("summary", "")))
        if status != "REVISION REQUIRED" or attempt == st.max_revisions:
            break
        fb = revision_feedback(rev, det, blind)
        item = write_item(llm, st, entry["slot"], objective, avoid, fb, previous=item)
    entry.update(item=item, checks=det, blind=blind, review=rev, status=status, history=history,
                 version=entry.get("version", 0) + 1, error=None)
    return entry


def run_many(llm, st: Settings, entries: list[dict], objectives_by_id: dict, others: list[dict],
             on_done: Callable[[dict], None] | None = None, feedback: dict | None = None) -> list[dict]:
    """Generate entries in parallel. `others` are existing entries to keep distinct from."""
    feedback = feedback or {}
    planned = [f"{e['qid']}: concept='{e['slot'].get('key_concept')}'; task='{e['slot'].get('task_type')}'; "
               f"patient={e['slot'].get('patient_age')}, {e['slot'].get('patient_gender')}" for e in entries]
    fixed = [summarize(o) for o in others if o.get("item")]

    def job(e):
        avoid = fixed + [p for p in planned if not p.startswith(e["qid"] + ":")]
        try:
            return run_one(llm, st, e, objectives_by_id[e["slot"]["objective_id"]], avoid,
                           feedback.get(e["qid"], ""), e.get("item") if feedback.get(e["qid"]) else None)
        except Exception as ex:  # noqa: BLE001
            e["error"] = str(ex)
            return e

    with ThreadPoolExecutor(max_workers=max(1, st.workers)) as pool:
        futs = [pool.submit(job, e) for e in entries]
        for f in as_completed(futs):
            if on_done:
                on_done(f.result())
    return entries


def batch_review(llm, st: Settings, entries: list[dict]) -> dict:
    live = [e for e in entries if e.get("item")]
    det = check_batch(live, st.type_key)
    llm_res = {"redundancies": [], "coverage_comment": "", "edi_balance_comment": ""}
    if len(live) >= 2 and st.llm_batch:
        user = "\n".join(
            f"{e['qid']} | {e['item']['dimension_of_care']} / {e['item']['physician_activity']} | "
            f"Bloom {e['item']['bloom_level']} | demographics {json.dumps(e['item']['demographics'])}\n"
            f"Stem: {e['item']['vignette'][:700]} || Lead-in: {e['item']['lead_in']}"
            + (f" || Key: {e['item'].get('correct_option')}" if e['item'].get('correct_option') else "")
            for e in live)
        try:
            llm_res = llm(st.reviewer_model, prompts.batch_system(st.type_key), user, schemas.batch_schema(),
                          "batch_review", purpose="batch review", effort=st.reviewer_effort)
        except Exception as ex:  # noqa: BLE001
            llm_res["coverage_comment"] = f"Batch review unavailable: {ex}"
    return dict(rule_flags=det, **llm_res)
