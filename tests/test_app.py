import sys, os
sys.path.insert(0, ".")
from streamlit.testing.v1 import AppTest
from tests.fake_llm import FakeLLM

os.makedirs(".streamlit", exist_ok=True)
open(".streamlit/secrets.toml", "w").write('AUTH_DISABLED = true\nOPENAI_API_KEY = "test"\n')
try:
    at = AppTest.from_file("../app.py", default_timeout=120)
    at.session_state["llm"] = FakeLLM()
    at.run()
    assert not at.exception, at.exception
    # pick PPI and Internal Medicine, 4 items
    at.sidebar.radio[0].set_value("PPI").run()
    at.sidebar.selectbox[0].set_value("Internal").run()
    at.sidebar.number_input[0].set_value(4).run()
    gen = [b for b in at.button if b.label.startswith("Generate")][0]
    gen.click().run()
    assert not at.exception, at.exception
    ents = at.session_state["entries"]
    print("entries", [(e["qid"], e["status"], e.get("error")) for e in ents])
    # keep two, regenerate one with feedback
    at.checkbox(key=f"keep_{ents[0]['qid']}").check().run()
    at.checkbox(key=f"keep_{ents[1]['qid']}").check().run()
    at.text_area(key=f"fb_{ents[2]['qid']}").input("make the distractors more plausible").run()
    at.button(key=f"regen_{ents[2]['qid']}").click().run()
    assert not at.exception, at.exception
    ents = at.session_state["entries"]
    print("after regen", [(e["qid"], e["version"], e["keep"]) for e in ents])
    # regenerate unselected
    [b for b in at.button if b.label.startswith("Regenerate unselected")][0].click().run()
    assert not at.exception, at.exception
    print("after regen-unselected", [(e["qid"], e["version"], e["keep"]) for e in at.session_state["entries"]])
    # export tab present
    labels = [b.label for b in at.get("download_button")] if hasattr(at, "get") else []
    print("download buttons:", labels)
    print("markdown errors?", [e.value for e in at.error])
    # sample-first flow with CAE
    at.sidebar.radio[0].set_value("CAE").run()
    at.sidebar.toggle[0].set_value(True).run()
    at.sidebar.number_input[0].set_value(3).run()
    [b for b in at.button if b.label.startswith("Generate")][0].click().run()
    print("sample-first:", len(at.session_state["entries"]), "pending", len(at.session_state["pending"]))
    [b for b in at.button if b.label.startswith("Approve sample")][0].click().run()
    assert not at.exception, at.exception
    print("after approve:", [(e["qid"], e["status"]) for e in at.session_state["entries"]])
finally:
    os.remove(".streamlit/secrets.toml")
