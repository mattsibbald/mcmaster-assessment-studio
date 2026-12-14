import sys, os
sys.path.insert(0, "/home/claude/mcmaster-assessment-studio"); os.chdir("/home/claude/mcmaster-assessment-studio")
from streamlit.testing.v1 import AppTest
from tests.fake_llm import FakeLLM
open(".streamlit/secrets.toml", "w").write('AUTH_DISABLED = true\nOPENAI_API_KEY = "test"\n')
try:
    at = AppTest.from_file("../app.py", default_timeout=120)
    at.session_state["llm"] = FakeLLM(fail_first_review=True); at.run()
    at.sidebar.number_input[0].set_value(3).run()
    [b for b in at.button if b.label.startswith("Generate")][0].click().run()
    print([e["status"] for e in at.session_state["entries"]], [s.value for s in at.success])
    [b for b in at.button if b.label.startswith("Auto-fix")][0].click().run()
    assert not at.exception, at.exception
    print("after fix:", [(e["status"], e["version"]) for e in at.session_state["entries"]])
finally:
    os.remove(".streamlit/secrets.toml")
