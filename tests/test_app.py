"""Drives the Streamlit UI end to end with a stub model (no API key needed)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.fake_llm import FakeLLM  # noqa: E402

SECRETS = os.path.join(os.path.dirname(__file__), "..", ".streamlit", "secrets.toml")


def btn(at, prefix):
    return next(b for b in at.button if b.label.startswith(prefix))


def ok(at):
    assert not at.exception, at.exception


open(SECRETS, "w").write('AUTH_DISABLED = true\nOPENAI_API_KEY = "test"\n')
try:
    # --- MCQ set: generate, navigate, keep, edit, regenerate, add, remove, export
    at = AppTest.from_file("../app.py", default_timeout=120)
    at.session_state["llm"] = FakeLLM()
    at.run(); ok(at)
    at.sidebar.radio[0].set_value("PPI").run()
    at.sidebar.selectbox[0].set_value("Internal").run()
    at.number_input(key="n_items").set_value(4).run()
    btn(at, "Generate").click().run(); ok(at)
    ents = at.session_state["entries"]
    print("generated:", [(e["qid"], e["status"]) for e in ents])
    q0, q2 = ents[0]["qid"], ents[2]["qid"]
    btn(at, "▶").click().run(); ok(at)
    assert at.session_state["nav"] == ents[1]["qid"]
    at.selectbox(key="nav").set_value(q0).run()
    at.toggle(key=f"keep_{q0}").set_value(True).run(); ok(at)
    lead = next(t for t in at.text_area if t.label == "Lead-in")
    lead.input("Which is the most appropriate next step in management?")
    btn(at, "Save edits").click().run(); ok(at)
    e0 = next(e for e in at.session_state["entries"] if e["qid"] == q0)
    print("edited:", e0["version"], e0["item"]["lead_in"][:40], e0["keep"])
    at.selectbox(key="nav").set_value(q2).run()
    e2 = next(e for e in at.session_state["entries"] if e["qid"] == q2)
    at.text_area(key=f"fb_{q2}_{e2['version']}").input("make distractors more plausible")
    at.button(key=f"regen_{q2}_{e2['version']}").click().run(); ok(at)
    print("regenerated:", next(e for e in at.session_state["entries"] if e["qid"] == q2)["version"])
    btn(at, "Regenerate unselected").click().run(); ok(at)
    btn(at, "Add ").click().run(); ok(at)
    print("after add:", len(at.session_state["entries"]))
    cur = at.session_state["nav"]
    curv = next(e for e in at.session_state["entries"] if e["qid"] == cur)["version"]
    at.button(key=f"del_{cur}_{curv}").click().run(); ok(at)
    print("after remove:", len(at.session_state["entries"]))
    print("exports:", [b.label for b in at.get("download_button")])

    # --- CAE: model answer + rubric columns, sample-first, auto-fix
    at = AppTest.from_file("../app.py", default_timeout=120)
    at.session_state["llm"] = FakeLLM(fail_first_review=True)
    at.run()
    at.sidebar.toggle[0].set_value(True).run()
    at.number_input(key="n_items").set_value(3).run()
    btn(at, "Generate").click().run(); ok(at)
    print("sample-first:", len(at.session_state["entries"]), "pending", len(at.session_state["pending"]))
    labels = [t.label for t in at.text_area]
    assert any(l.startswith("Model answer") for l in labels) and any(l.startswith("Score 3") for l in labels), labels
    btn(at, "Approve & generate").click().run(); ok(at)
    st_ = [e["status"] for e in at.session_state["entries"]]
    print("after approve:", st_)
    if "REVISION REQUIRED" in st_:
        btn(at, "Auto-fix").click().run(); ok(at)
        print("after auto-fix:", [e["status"] for e in at.session_state["entries"]])
finally:
    os.remove(SECRETS)
print("UI TESTS PASSED")
