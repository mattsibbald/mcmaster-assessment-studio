import sys, runpy, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
import streamlit as st
from tests.fake_llm import FakeLLM
if "llm" not in st.session_state:
    st.session_state["llm"] = FakeLLM()
runpy.run_path(str(root / "app.py"), run_name="__main__")
