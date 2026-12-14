import sys, os
sys.path.insert(0, ".")
from streamlit.testing.v1 import AppTest
from tests.fake_llm import FakeLLM
open(".streamlit/secrets.toml", "w").write('AUTH_DISABLED = true\nOPENAI_API_KEY = "test"\n')
try:
    at = AppTest.from_file("../app.py", default_timeout=120)
    at.session_state["llm"] = FakeLLM(); at.run()
    at.sidebar.number_input[0].set_value(2).run()
    [b for b in at.button if b.label.startswith("Generate")][0].click().run()
    e = at.session_state["entries"][0]
    # edit form: change lead-in and submit
    ta = [t for t in at.text_area if t.label == "Lead-in"][0]
    ta.input("Explain the mechanism linking these findings to the symptoms.")
    [b for b in at.button if b.label == "Save edits"][0].click().run()
    assert not at.exception, at.exception
    e = at.session_state["entries"][0]
    print("edited:", e["version"], e["item"]["lead_in"][:40], e["status"])
    [b for b in at.button if b.label.startswith("Add ") and "more" in b.label][0].click().run()
    assert not at.exception, at.exception
    print("after add more:", len(at.session_state["entries"]))
    [b for b in at.button if b.label == "Remove from set"][0].click().run()
    print("after remove:", len(at.session_state["entries"]))
finally:
    os.remove(".streamlit/secrets.toml")
