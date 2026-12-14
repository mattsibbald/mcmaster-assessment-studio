"""Deterministic (non-LLM) checks run on every item and on the batch.

These complement the independent LLM review: they catch format, vocabulary,
item-writing and language problems reliably and cheaply.
"""
from __future__ import annotations

import re
from collections import Counter
from itertools import combinations

from .knowledge import ASSESSMENT_TYPES, vocab

MAJOR, MINOR = "major", "minor"

# Non-person-first or stigmatizing phrasing -> preferred alternative
STIGMA_TERMS = {
    r"\bnon-?complian(t|ce)\b": "describe barriers to adherence (e.g., 'has not been taking')",
    r"\bdrug (addict|abuser)s?\b": "person who uses drugs / person with a substance use disorder",
    r"\baddicts?\b": "person with a substance use disorder",
    r"\balcoholics?\b": "person with alcohol use disorder",
    r"\bjunkies?\b": "person who uses drugs",
    r"\bsubstance abuse\b": "substance use / substance use disorder",
    r"\b(a|an|the) (diabetic|epileptic|asthmatic|schizophrenic|psychotic|anorexic)\b": "person-first language (e.g., 'a person with diabetes')",
    r"\bthe elderly\b": "older adults",
    r"\bsenile\b": "describe cognition specifically (e.g., 'has dementia')",
    r"\bsuffer(s|ing)? from\b": "has / is living with",
    r"\bwheelchair[- ]bound\b": "uses a wheelchair",
    r"\bconfined to a wheelchair\b": "uses a wheelchair",
    r"\bcommitted suicide\b": "died by suicide",
    r"\billegal (immigrant|alien)s?\b": "person without immigration status",
    r"\bhomeless (man|woman|person|people|patient)\b": "person experiencing homelessness",
    r"\btransgendered\b": "transgender (keep 'Trans-gendered' only as the controlled mapping label)",
    r"\bhermaphrodite\b": "intersex / difference of sex development",
    r"\bobese (man|woman|patient|person|child)\b": "person with obesity / describe BMI",
    r"\bmentally retarded|retarded\b": "person with an intellectual disability",
    r"\bhandicapped\b": "person with a disability",
    r"\bcrippled?\b": "person with a mobility impairment",
    r"\bnormal (sex|gender)\b": "avoid 'normal' for sex/gender",
    r"\bnative (man|woman|patient|person)s?\b": "name the specific First Nations, Inuit or Métis context only if relevant",
    r"\beskimo\b": "Inuit",
    r"\bindian (man|woman|patient)\b": "use the specific identity only if clinically relevant",
    r"\bfrequent flyer\b": "describe the pattern of care use neutrally",
    r"\bdrug[- ]seeking\b": "describe the behaviour objectively; avoid labels",
    r"\bclaims (that )?(he|she|they)\b": "reports",
    r"\bdenies\b": "reports no",
}

GEOGRAPHY = r"\b(Canada|Canadian|Ontario|Quebec|Québec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland|Labrador|Prince Edward Island|Yukon|Nunavut|Northwest Territories|Toronto|Hamilton|Montreal|Vancouver|Ottawa|OHIP)\b"

ABSOLUTES = r"\b(always|never|all|none|only|must|completely|entirely)\b"
AOTA = r"\b(all|none|both) of the (above|following)\b"
MARKDOWN = r"(\*\*|__|^#+\s|^\s*[-*]\s|\*[^*\n]+\*|`)"


def words(s: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ÿ0-9'’-]+", s or "")


def item_text(item: dict) -> str:
    parts = [item.get("vignette", ""), item.get("lead_in", "")]
    if item.get("correct_option"):
        parts.append(item["correct_option"])
        parts += [d["text"] for d in item.get("distractors", [])]
    for k in ("below", "meets", "above"):
        parts += item.get("rubric", {}).get(k, [])
    return "\n".join(parts)


def check_item(item: dict, type_key: str) -> list[dict]:
    v = vocab()
    spec = ASSESSMENT_TYPES[type_key]
    out: list[dict] = []

    def flag(sev, check, msg):
        out.append(dict(severity=sev, check=check, message=msg))

    # --- Mapping vocabulary ------------------------------------------------
    if item.get("dimension_of_care") not in v["dimensions"]:
        flag(MAJOR, "Mapping", f"Dimension of Care '{item.get('dimension_of_care')}' is not a permitted label.")
    if item.get("physician_activity") not in v["activities"]:
        flag(MAJOR, "Mapping", f"Physician Activity '{item.get('physician_activity')}' is not a permitted label.")
    sci = item.get("sciences", [])
    bad = [s for s in sci if s not in v["sciences"]]
    if bad:
        flag(MAJOR, "Mapping", f"Unlisted Clinical/Basic Sciences label(s): {', '.join(bad)}.")
    if len(sci) > 3:
        flag(MAJOR, "Mapping", f"{len(sci)} Clinical/Basic Sciences labels; maximum is three.")
    if len(set(sci)) != len(sci):
        flag(MINOR, "Mapping", "Duplicate Clinical/Basic Sciences labels.")
    demo = item.get("demographics", {})
    for field, key in (("age", "ages"), ("gender", "genders"),
                       ("special_populations", "special_populations"), ("settings", "settings")):
        badd = [d for d in demo.get(field, []) if d not in v[key]]
        if badd:
            flag(MAJOR, "Mapping", f"Unlisted demographic label(s) in {field}: {', '.join(badd)}.")

    # --- Stem format ---------------------------------------------------------
    vign, lead = item.get("vignette", ""), item.get("lead_in", "")
    stem_words = len(words(vign)) + len(words(lead))
    if spec["format"] == "constructed":
        if stem_words < 90:
            flag(MINOR, "Stem length", f"Stem is {stem_words} words; CAE/PIE vignettes are usually detailed (~120-350).")
        if stem_words > 420:
            flag(MINOR, "Stem length", f"Stem is {stem_words} words; may be too long for a ~10 minute response.")
    else:
        if stem_words < 35:
            flag(MINOR, "Stem length", f"Stem is {stem_words} words; MCQ vignettes usually need enough data to reason.")
        if stem_words > 220:
            flag(MINOR, "Stem length", f"Stem is {stem_words} words; consider trimming non-essential detail.")
    if lead.count("?") > 1 or re.search(r"\(\s*[a-d1-4]\s*\)|\b(part|parts) [a-d1-4]\b", lead, re.I):
        flag(MAJOR, "Single task", "Lead-in appears multipart; items must pose one focused task.")
    if spec["format"] == "mcq" and not lead.strip().endswith("?"):
        flag(MINOR, "Lead-in", "MCQ lead-in should be a closed question ending with '?'.")
    if re.search(r"\b(not|except|least)\b", lead) and re.search(r"\b(NOT|EXCEPT|LEAST)\b|which .* not", lead, re.I):
        flag(MINOR, "Lead-in", "Negatively phrased lead-in; prefer positive phrasing.")
    if re.search(MARKDOWN, item_text(item), re.M):
        flag(MAJOR, "Formatting", "Decorative/markdown formatting found (asterisks, bullets, headings or code). Plain text only.")
    if re.search(r"^(vignette|question|stem|lead-?in)\s*:", vign + "\n" + lead, re.I | re.M):
        flag(MAJOR, "Formatting", "Stem contains a 'Vignette:'/'Question:' label; vignette and lead-in must not be labelled.")
    geo = set(m.group(0) for m in re.finditer(GEOGRAPHY, vign + " " + lead))
    if geo:
        flag(MINOR, "Context", f"Explicit Canadian geography/context ({', '.join(sorted(geo))}); specs ask for Canadian relevance without naming it.")

    # --- Language / EDI ------------------------------------------------------
    txt = item_text(item)
    for pat, alt in STIGMA_TERMS.items():
        m = re.search(pat, txt, re.I)
        if m:
            flag(MINOR, "EDI language", f"'{m.group(0)}' -> prefer: {alt}.")
    if re.search(r"\b(caucasian|african[- ]american)\b", txt, re.I):
        flag(MINOR, "EDI language", "US-centric racial label; include race/ethnicity only if clinically essential and describe it precisely.")
    if re.search(r"\b(race|racial)\b.*\b(risk|predispos)", txt, re.I):
        flag(MINOR, "EDI", "Race linked to risk; confirm this reflects evidence rather than a biological proxy, or reframe structurally.")

    # --- MCQ construction ----------------------------------------------------
    if spec["format"] == "mcq":
        opts = [item.get("correct_option", "")] + [d.get("text", "") for d in item.get("distractors", [])]
        if len(opts) != 4 or any(not o.strip() for o in opts):
            flag(MAJOR, "Options", "MCQ must have exactly one keyed answer and three distractors.")
        norm = [re.sub(r"\W+", " ", o.lower()).strip() for o in opts]
        if len(set(norm)) < len(norm):
            flag(MAJOR, "Options", "Duplicate answer options.")
        if any(re.search(AOTA, o, re.I) for o in opts):
            flag(MAJOR, "Options", "'All/None of the above' style option is not permitted.")
        lens = [len(words(o)) for o in opts]
        if lens and lens[0] == max(lens) and lens[0] >= 1.5 * (sum(lens[1:]) / 3 or 1) and lens[0] - min(lens) >= 4:
            flag(MINOR, "Cueing", "Keyed answer is noticeably longer than the distractors (length cue).")
        abs_d = [o for o in opts[1:] if re.search(ABSOLUTES, o, re.I)]
        if abs_d:
            flag(MINOR, "Cueing", "Absolute terms in distractor(s) can cue test-wise students: " + "; ".join(abs_d)[:200])
        lead_words = {w.lower() for w in words(vign + " " + lead) if len(w) > 5}
        key_overlap = {w.lower() for w in words(opts[0]) if len(w) > 5} & lead_words
        dis_overlap = [len({w.lower() for w in words(o) if len(w) > 5} & lead_words) for o in opts[1:]]
        if len(key_overlap) >= 2 and all(x == 0 for x in dis_overlap):
            flag(MINOR, "Cueing", f"Keyed answer repeats stem wording ({', '.join(sorted(key_overlap))}) that no distractor shares (clang cue).")
        if any(len(d.get("why_wrong", "").strip()) < 10 for d in item.get("distractors", [])):
            flag(MINOR, "Answer key", "Each distractor should have a reviewer-facing reason it is not the best answer.")
    else:
        rub = item.get("rubric", {})
        for k, label in (("below", "Score 1"), ("meets", "Score 2"), ("above", "Score 3")):
            if len(rub.get(k, [])) < 3:
                flag(MAJOR, "Answer key", f"{label} anchor has fewer than three item-specific descriptors.")
        joined = " ".join(rub.get("meets", []) + rub.get("above", []))
        if re.search(r"\b(sample answer|model answer|the student would write|for example, the student writes)\b", joined, re.I):
            flag(MAJOR, "Answer key", "Answer key contains a sample/model answer; list expected content only.")
        if rub.get("above") and rub.get("meets") and len(set(map(str.lower, rub["above"])) & set(map(str.lower, rub["meets"]))) >= 2:
            flag(MINOR, "Answer key", "Score 2 and 3 anchors repeat the same descriptors; Score 3 should reflect deeper reasoning, not repetition.")
    return out


# ---------------------------------------------------------------------------
# Batch-level checks
# ---------------------------------------------------------------------------

def _shingles(s: str, n: int = 3) -> set:
    w = [x.lower() for x in words(s)]
    return {tuple(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def check_batch(entries: list[dict], type_key: str) -> list[dict]:
    """entries: list of {qid, item}. Returns batch-level flags."""
    out = []
    items = [(e["qid"], e["item"]) for e in entries if e.get("item")]
    if len(items) < 2:
        return out
    for (qa, a), (qb, b) in combinations(items, 2):
        sv = jaccard(_shingles(a["vignette"]), _shingles(b["vignette"]))
        if sv > 0.25:
            out.append(dict(severity=MAJOR, check="Near-duplicate vignette",
                            message=f"{qa} and {qb} share {sv:.0%} of vignette phrasing.", qids=[qa, qb]))
        la, lb = [w.lower() for w in words(a["lead_in"])[:7]], [w.lower() for w in words(b["lead_in"])[:7]]
        if la and la == lb:
            out.append(dict(severity=MINOR, check="Repeated lead-in",
                            message=f"{qa} and {qb} open their lead-ins identically.", qids=[qa, qb]))
        ka, kb = a.get("key_concept", "").lower().strip(), b.get("key_concept", "").lower().strip()
        if ka and ka == kb:
            out.append(dict(severity=MAJOR, check="Repeated concept",
                            message=f"{qa} and {qb} test the same key concept ('{ka}').", qids=[qa, qb]))
        if a.get("correct_option") and b.get("correct_option") and \
                a["correct_option"].strip().lower() == b["correct_option"].strip().lower():
            out.append(dict(severity=MAJOR, check="Repeated key",
                            message=f"{qa} and {qb} have the same keyed answer.", qids=[qa, qb]))

    n = len(items)
    for field, label in (("bloom_level", "Bloom level"),):
        c = Counter(it.get(field) for _, it in items)
        top, cnt = c.most_common(1)[0]
        if n >= 4 and cnt / n > 0.6:
            out.append(dict(severity=MINOR, check="Cognitive variety",
                            message=f"{cnt}/{n} items target '{top}'. Vary higher-order Bloom levels.", qids=[]))
    combos = Counter((tuple(it["demographics"].get("age", [])), tuple(it["demographics"].get("gender", [])))
                     for _, it in items)
    top, cnt = combos.most_common(1)[0]
    if n >= 4 and cnt / n > 0.4:
        out.append(dict(severity=MINOR, check="Demographic variety",
                        message=f"{cnt}/{n} items share the same age/gender profile {top}.", qids=[]))
    g = Counter(x for _, it in items for x in it["demographics"].get("gender", []))
    if n >= 4 and len(g) == 1:
        out.append(dict(severity=MINOR, check="Demographic variety",
                        message=f"All patients are {next(iter(g))}.", qids=[]))
    dims = Counter((it["dimension_of_care"], it["physician_activity"]) for _, it in items)
    top, cnt = dims.most_common(1)[0]
    if n >= 4 and cnt / n > 0.5:
        out.append(dict(severity=MINOR, check="Blueprint spread",
                        message=f"{cnt}/{n} items map to {top[0]} / {top[1]}.", qids=[]))
    if type_key == "PPI":
        aad = sum(1 for _, it in items if it["dimension_of_care"] == "Acute" and it["physician_activity"] == "Assessment/Diagnosis")
        if n >= 3 and aad / n > 0.2:
            out.append(dict(severity=MINOR, check="PPI blueprint",
                            message=f"{aad}/{n} items are Acute / Assessment-Diagnosis, which PPI asks to under-represent.", qids=[]))
    return out
