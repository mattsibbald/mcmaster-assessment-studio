"""Schema-driven stand-in for the OpenAI client, for offline tests."""
import itertools
import random

from core.llm import Usage

_counter = itertools.count(1)
CONCEPTS = ["heart failure with reduced EF", "aortic stenosis", "atrial fibrillation anticoagulation",
            "pericardial tamponade", "infective endocarditis", "stable angina", "hypertensive urgency",
            "hypertrophic cardiomyopathy", "STEMI reperfusion", "syncope risk", "statin counselling", "DVT"]


def fill(schema, name="", rng=random):
    t = schema.get("type")
    if "enum" in schema:
        return rng.choice(schema["enum"])
    if t == "object":
        return {k: fill(v, k, rng) for k, v in schema["properties"].items()}
    if t == "array":
        n = 1 if name in ("age", "gender", "settings", "special_populations") else 3
        if name in ("sciences",):
            n = 2
        if name in ("other_defensible",):
            n = 0
        out = []
        for _ in range(n):
            val = fill(schema["items"], name, rng)
            if val not in out:
                out.append(val)
        return out
    if t == "integer":
        return 1
    if t == "boolean":
        return True
    i = next(_counter)
    if name == "vignette":
        c = rng.choice(CONCEPTS)
        return (f"A {rng.randint(19, 88)}-year-old person presents to an ambulatory clinic with {i} weeks of "
                f"progressive exertional dyspnea related to {c} and case {i}. Blood pressure is 128/76 mm Hg, "
                f"heart rate {60 + i} beats per minute.\n\nExamination findings and laboratory results number {i} "
                "include a creatinine of 92 micromol/L and a normal hemoglobin. " + "Detail " * 70)
    if name == "lead_in":
        return f"Which next step is most appropriate for case {i}?"
    if name == "key_concept":
        return f"concept {i}"
    return f"{name} text {i}"


class FakeLLM:
    def __init__(self, fail_first_review=False, delay=0.0):
        self.delay = delay
        self.usage = Usage()
        self.reasoning_effort = None
        self.calls = []
        self.fail_first_review = fail_first_review

    def __call__(self, model, system, user, schema, name, purpose="", effort=None):
        import time; time.sleep(self.delay)
        self.calls.append(purpose)
        self.usage.calls += 1
        rng = random.Random(len(self.calls))
        if name == "objective_selection":
            import re
            ids = re.findall(r"\[(CBD-\d+|MCC-\d+)\]", user)
            n = int(re.search(r"Select (\d+)", user).group(1))
            return {"selected": [{"objective_id": x, "why": "ok"} for x in ids[:n]]}
        if name == "blueprint_plan":
            import re
            n = len(re.findall(r"^Slot \d+:", user, re.M))
            m = re.search(r"Design (\d+) slots", user)
            ids = re.findall(r"^\[(CBD-\d+|MCC-\d+)\]", user, re.M)
            if m:
                n = int(m.group(1))
            slots = []
            for i in range(n):
                s = fill(schema["properties"]["slots"]["items"], "", rng)
                s["slot"] = i + 1
                s["key_concept"] = CONCEPTS[i % len(CONCEPTS)]
                if m and ids:
                    s["objective_id"] = ids[i % len(ids)]
                slots.append(s)
            return {"slots": slots, "diversity_summary": "varied"}
        out = fill(schema, "", rng)
        if name == "blind_attempt":
            # pretend the solver picks the option that contains 'correct_option'
            import re
            for line in user.splitlines():
                m = re.match(r"(\d)\. correct_option", line)
                if m:
                    out["chosen"] = m.group(1)
            out["other_defensible"] = []
        if name == "item_review":
            out["answer_key"] = {"key_correct": True, "single_best_or_rubric_sound": True, "comment": "fine"}
            out["status"] = "PASS"
            for k in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws", "edi_issues",
                      "format_issues", "mapping_issues"):
                out[k] = [{"severity": "minor", "issue": f"{k} note", "fix": "tweak"}] if k == "edi_issues" else []
            if self.fail_first_review:
                self.fail_first_review = False
                out["status"] = "REVISION REQUIRED"
                out["answer_key"]["key_correct"] = False
        if name == "assessment_item" and "model_answer" in out:
            out["model_answer"] = "An excellent answer would integrate the findings. " * 8
        if name == "assessment_item":
            out["sme"] = "(MF1) Cardiology"
            if "distractors" in out:
                out["distractors"] = [{"text": f"distractor option {k} {next(_counter)}", "why_wrong": "because it is inferior"}
                                      for k in range(3)]
        return out
