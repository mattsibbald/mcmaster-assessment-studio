"""McMaster UGME Assessment Item Studio (Streamlit)."""
from __future__ import annotations

import html
import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from core import pipeline, ui_review
from core.auth import require_login
from core.checks import check_item
from core.cirrus import FILE_NAME as CIRRUS_FILE, to_cirrus
from core.export import demographics_text, to_docx, to_xlsx
from core.knowledge import (AREA_NAMES, ASSESSMENT_TYPES, TYPE_NAMES, cdb_link, component_name, components, mcc_as_objective,
                            mcc_objectives, objectives_for, sme_options, vocab)

APP_DIR = Path(__file__).parent
st.set_page_config(page_title="Assessment Item Studio | McMaster UGME", page_icon="🩺", layout="wide")

# ---------------------------------------------------------------------------
# Styling (McMaster maroon / gold / grey)
# ---------------------------------------------------------------------------
st.markdown("""
<style>
:root { --mac-maroon:#7A003C; --mac-maroon-2:#5E002E; --mac-gold:#FDBF57; --mac-grey:#495965;
        --mac-light:#F6F3F0; --line:#E7E1DC; }
/* page frame: less white space */
[data-testid="stMainBlockContainer"], .block-container { padding: 0.9rem 2.6rem 1.8rem 2.6rem !important; max-width: 100% !important; }
[data-testid="stHeader"] { height: 0 !important; background: transparent; }
[data-testid="stHeader"] { overflow: visible !important; height: 0 !important; min-height: 0 !important; pointer-events: none; }
[data-testid="stToolbar"] > *:not(:has([data-testid="stExpandSidebarButton"])),
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], [data-testid="stToolbarActions"] { display: none !important; }
/* floating "open sidebar" button, bottom-left, shown only while the sidebar is collapsed */
[data-testid="stExpandSidebarButton"] { position: fixed !important; left: 16px; bottom: 16px; top: auto !important;
    z-index: 1000; width: 44px; height: 44px; border-radius: 50%; background: var(--mac-maroon) !important;
    border: 2px solid var(--mac-gold) !important; box-shadow: 0 4px 14px rgba(0,0,0,.25);
    display: flex !important; align-items: center; justify-content: center; pointer-events: auto; }
[data-testid="stExpandSidebarButton"]:hover { background: var(--mac-maroon-2) !important; transform: scale(1.06); }
[data-testid="stExpandSidebarButton"] svg, [data-testid="stExpandSidebarButton"] span { color: #fff !important; fill: #fff !important; }
[data-testid="stMain"] [data-testid="stVerticalBlock"] { gap: 0.7rem; }
/* banner */
.mac-bar { background: linear-gradient(90deg, var(--mac-maroon) 0%, var(--mac-maroon-2) 100%); color:#fff;
           padding: 9px 18px; border-radius: 8px; border-bottom: 4px solid var(--mac-gold);
           display:flex; align-items:center; gap:14px; margin-bottom: .35rem; }
.mac-bar img { height: 34px; }
.mac-bar .ttl { font-size: 1.12rem; font-weight: 700; letter-spacing: .2px; line-height: 1.15; }
.mac-bar .sub { color:#F1D6E2; font-size: .74rem; }
.mac-bar .user { margin-left:auto; text-align:right; font-size:.8rem; line-height:1.25; }
.mac-bar .user .nm { font-weight:600; }
.mac-bar .user a { color: var(--mac-gold); text-decoration:none; font-weight:600; font-size:.76rem; }
.mac-bar .user a:hover { text-decoration: underline; }
/* tabs */
.stTabs [data-baseweb="tab-list"] { gap: 4px; border-bottom: 1px solid var(--line); }
.stTabs [data-baseweb="tab"] { padding: 6px 16px; font-weight: 700; font-size: 1rem; color: var(--mac-grey); }
.stTabs [aria-selected="true"] { color: var(--mac-maroon) !important; }
/* sidebar */
section[data-testid="stSidebar"] { background: var(--mac-light); border-right: 3px solid var(--mac-gold); }
[data-testid="stSidebarHeader"] { height: 0 !important; min-height: 0 !important; padding: 0 !important; }
[data-testid="stSidebarUserContent"] { padding-top: .9rem !important; padding-bottom: 5rem !important; }
/* collapse button: same round button as "expand", fixed bottom-left */
[data-testid="stSidebarCollapseButton"] { position: fixed !important; left: 16px; bottom: 16px; top: auto !important;
    z-index: 1001; display: block !important; visibility: visible !important; opacity: 1 !important; }
[data-testid="stSidebarCollapseButton"] button { width: 44px; height: 44px; border-radius: 50%;
    background: var(--mac-maroon) !important; border: 2px solid var(--mac-gold) !important;
    box-shadow: 0 4px 14px rgba(0,0,0,.25); display:flex; align-items:center; justify-content:center; }
[data-testid="stSidebarCollapseButton"] button:hover { background: var(--mac-maroon-2) !important; transform: scale(1.06); }
[data-testid="stSidebarCollapseButton"] svg, [data-testid="stSidebarCollapseButton"] span { color:#fff !important; fill:#fff !important; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: .45rem; }
.sb-title { color: var(--mac-maroon); font-weight: 800; font-size: 1.05rem; letter-spacing: .08em;
            text-transform: uppercase; margin: 0 0 .2rem; }
.sb-sec { color: var(--mac-maroon); font-weight: 800; font-size: .86rem; letter-spacing: .07em; text-transform: uppercase;
          border-top: 1px solid var(--line); padding-top: .55rem; margin: .2rem 0 .15rem; }
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { font-size: .9rem; font-weight: 700; color: #33414c; }
/* review screen */
.chips { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
.chip { background:#fff; border:1px solid var(--line); border-radius: 14px; padding: 2px 10px; font-size:.8rem; font-weight:600; }
.c-pass { color:#1e6b34; } .c-rev { color:#8a5a00; } .c-bad { color:#9b1c1c; } .c-keep { color: var(--mac-maroon); }
.rail { display:flex; flex-wrap:wrap; gap:4px; padding: 3px 0 5px; line-height: 1.7; }
.rail .dot { font-size:.72rem; background:#fff; border:1px solid var(--line); border-radius:10px; padding:0 6px; color:#33414c; }
.rail .dot.cur { border-color: var(--mac-maroon); box-shadow: 0 0 0 1px var(--mac-maroon) inset; font-weight:700; }
.chip-meta { color:#6b7280; font-size:.78rem; margin-left: 4px; }
.idrow { display:flex; flex-wrap:wrap; align-items:center; gap: 14px; background:#fff; border:1px solid var(--line);
         border-left: 5px solid var(--mac-maroon); border-radius: 6px; padding: 6px 12px; font-size: .84rem; }
.idrow .idf b { color: var(--mac-grey); font-weight:600; margin-right:4px; font-size:.74rem; text-transform: uppercase; letter-spacing:.05em; }
.objrow { font-size: .82rem; color:#33414c; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height:1.45; }
.subrow { font-size: .82rem; color:#33414c; line-height: 1.45; margin-top: 1px; }
.subrow b { color: var(--mac-grey); font-size:.72rem; text-transform: uppercase; letter-spacing:.05em; margin-right:6px; }
.idline { margin-bottom: 3px; }
/* status chips (pills) */
[data-testid="stMain"] [data-testid="stButtonGroup"] button { border-radius: 16px !important; font-weight: 600; font-size: .84rem;
    border: 1px solid var(--line) !important; background: #fff !important; padding: 2px 12px !important; min-height: 32px; }
[data-testid="stMain"] [data-testid="stButtonGroup"] button[aria-checked="true"],
[data-testid="stMain"] [data-testid="stButtonGroup"] button[kind*="Active"] { background: var(--mac-maroon) !important;
    color: #fff !important; border-color: var(--mac-maroon) !important; }
[data-testid="stMain"] [data-testid="stButtonGroup"] button[aria-checked="true"] p,
[data-testid="stMain"] [data-testid="stButtonGroup"] button[kind*="Active"] p { color:#fff !important; }
/* position control: arrows tight around the n / N popover */
.st-key-prev button, .st-key-next button { padding: 0 !important; min-height: 36px; }
.st-key-navpos button p { font-weight: 800; color: var(--mac-maroon); font-size: 1rem; white-space: nowrap; }
[data-testid="stPopoverBody"] [data-testid="stVerticalBlock"] { gap: 0.15rem !important; }
[data-testid="stPopoverBody"] [class*="st-key-jump_"] button { justify-content: flex-start; min-height: 30px; padding: 2px 10px; }
[data-testid="stPopoverBody"] [class*="st-key-jump_"] button p { font-size: .84rem; }
.st-key-navrow { margin: -0.35rem 0 -0.35rem 0; }
.st-key-navpos button { border: none !important; background: transparent !important; }
.st-key-itemhead [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.st-key-itemhead .objrow { padding-bottom: 2px; }
.objrow b { color: var(--mac-grey); font-size:.74rem; text-transform: uppercase; letter-spacing:.05em; margin-right:4px; }
.warnrow { font-size:.8rem; background:#fff7e6; border:1px solid #f3d9a4; color:#7a4d00; border-radius:6px; padding:3px 10px; }
.fld { font-size:.72rem; font-weight:700; color: var(--mac-maroon); text-transform: uppercase; letter-spacing:.07em; line-height:1.3; margin:0 0 -.25rem; padding-top:2px; }
.fld-hint { color:#8b95a0; font-weight:500; text-transform:none; letter-spacing:0; margin-left:6px; }
[data-testid="stMain"] [data-testid="stWidgetLabel"] p { font-size:.78rem; font-weight:700; color: var(--mac-maroon);
    text-transform: uppercase; letter-spacing:.06em; }
[data-testid="stMain"] [data-testid="stWidgetLabel"] { margin-bottom: 0; min-height: 1rem; }
[class*="st-key-r1_"] [data-testid="stWidgetLabel"] { background:#fde8e8; border-radius:6px; padding:2px 8px; }
[class*="st-key-r2_"] [data-testid="stWidgetLabel"] { background:#fff3d6; border-radius:6px; padding:2px 8px; }
[class*="st-key-r3_"] [data-testid="stWidgetLabel"] { background:#e3f4e8; border-radius:6px; padding:2px 8px; }
[class*="st-key-r1_"] [data-testid="stWidgetLabel"] p { color:#9b1c1c; }
[class*="st-key-r2_"] [data-testid="stWidgetLabel"] p { color:#7a4d00; }
[class*="st-key-r3_"] [data-testid="stWidgetLabel"] p { color:#1e6b34; }
[class*="st-key-r1_"] [data-testid="stWidgetLabel"], [class*="st-key-r2_"] [data-testid="stWidgetLabel"],
[class*="st-key-r3_"] [data-testid="stWidgetLabel"] { width: 100%; }
.score { font-size:.76rem; font-weight:700; padding: 3px 10px; border-radius: 6px; line-height:1.4; margin:0 0 -.2rem; }
.s1 { background:#fde8e8; color:#9b1c1c; } .s2 { background:#fff3d6; color:#7a4d00; } .s3 { background:#e3f4e8; color:#1e6b34; }
.rat { font-size:.82rem; margin-bottom:.3rem; } .rat b { color: var(--mac-maroon); margin-right:4px; }
.st-key-itemhead { background:#fff; border-left: 5px solid var(--mac-maroon) !important; border-radius: 8px;
                   padding: 12px 18px !important; }
.st-key-itemhead [data-testid="stVerticalBlock"] { gap: .2rem !important; }
.pos { text-align:center; font-weight:800; color: var(--mac-maroon); font-size: 1.02rem; white-space: nowrap; }
.idline { display:flex; flex-wrap:wrap; align-items:center; gap: 16px; font-size: .86rem; }
.idline .idf b { color: var(--mac-grey); font-weight:600; margin-right:4px; font-size:.72rem; text-transform: uppercase; letter-spacing:.05em; }
.objrow a.cdb { color: inherit; font-weight: 500; text-decoration: none; border-bottom: 1px dotted var(--mac-maroon); }
.objrow a.cdb:hover { color: var(--mac-maroon); border-bottom-style: solid; }
.objrow-old a.cdb { color: var(--mac-maroon); font-weight:700; text-decoration:none; margin-right:6px; }
.objrow a.cdb:hover { text-decoration: underline; }
.unsaved { color:#b45309; font-size:.8rem; font-weight:600; }
[data-testid="stMain"] textarea { font-size: .9rem !important; line-height: 1.45 !important; }
.badge { display:inline-block; padding: 1px 10px; border-radius: 12px; font-size: .74rem; font-weight: 700; }
.b-PASS { background:#e3f4e8; color:#1e6b34; } .b-REVIEW { background:#fff3d6; color:#8a5a00; }
.b-REVISION { background:#fde2e2; color:#9b1c1c; } .b-ERR { background:#eee; color:#444; }
.qid { font-weight:800; color: var(--mac-maroon); font-size: .98rem; }
.muted { color:#6b7280; font-size:.82rem; }
.item-doc { font-size: .93rem; line-height:1.45; background:#fff; border-left: 4px solid var(--mac-gold); padding: 10px 16px; border-radius: 4px; }
.item-doc p { margin: 0 0 .3rem; } .item-doc .lbl { font-weight: 700; color: var(--mac-maroon); margin-top: .4rem; }
/* login */
.login-card { max-width: 620px; margin: 7vh auto 1.4rem; background:#fff; border-top: 6px solid var(--mac-maroon);
              border-radius: 10px; padding: 30px 34px; box-shadow: 0 6px 26px rgba(0,0,0,.08); }
.login-card h1 { color: var(--mac-maroon); margin: .2rem 0 .6rem; }
.login-kicker { color: var(--mac-grey); text-transform: uppercase; font-size: .74rem; letter-spacing: .12em; }
.login-small { color: var(--mac-grey); font-size: .85rem; }
</style>
""", unsafe_allow_html=True)


def header(user: dict | None = None):
    logo = APP_DIR / "assets" / "logo.png"
    img = ""
    if logo.exists():
        import base64
        img = f'<img src="data:image/png;base64,{base64.b64encode(logo.read_bytes()).decode()}"/>'
    u = ""
    if user:
        out = "" if secret("AUTH_DISABLED", False) else '<br><a href="?signout=1" target="_self">Sign out</a>'
        u = (f'<div class="user"><span class="nm">{html.escape(user["name"])}</span><br>'
             f'<span>{html.escape(user["email"])}</span>{out}</div>')
    st.markdown(f"""<div class="mac-bar">{img}<div><div class="ttl">Assessment Item Studio</div>
    <div class="sub">McMaster University · Michael G. DeGroote School of Medicine · Undergraduate MD Program</div></div>{u}</div>""",
                unsafe_allow_html=True)


def secret(name, default=None):
    try:
        return st.secrets.get(name, os.environ.get(name, default))
    except Exception:  # noqa: BLE001
        return os.environ.get(name, default)


user = require_login()
if st.query_params.get("signout"):
    st.query_params.clear()
    st.logout()
header(user)

ss = st.session_state
ss.setdefault("entries", [])
ss.setdefault("batch", None)
ss.setdefault("pending", [])
ss.setdefault("objectives_by_id", {})
ss.setdefault("gen_meta", None)
ss.setdefault("taken_ids", set())


def get_llm():
    if "llm" not in ss:
        key = secret("OPENAI_API_KEY")
        if not key:
            st.error("OPENAI_API_KEY is not set in Streamlit secrets.")
            st.stop()
        from core.llm import LLM
        ss.llm = LLM(key, base_url=secret("OPENAI_BASE_URL"))
    return ss.llm


# ---------------------------------------------------------------------------
# Sidebar: setup
# ---------------------------------------------------------------------------
try:
    comps = components()
except RuntimeError as err:
    st.error(f"Curriculum data could not be loaded: {err}")
    st.stop()
comp_keys = [c["key"] for c in comps]
comp_by_key = {c["key"]: c for c in comps}

with st.sidebar:
    st.markdown('<div class="sb-title">Setup</div>', unsafe_allow_html=True)
    type_key = st.radio("Question type", list(ASSESSMENT_TYPES), format_func=lambda k: TYPE_NAMES[k])
    areas = [c["key"] for c in comps if c["level"] == "block"] + ["MCC"]
    default_area = {"CAE": "MF1", "PIE": "ProComp", "PPI": "MCC", "Clerkship Final": "Internal"}[type_key]
    area = st.selectbox("Curricular area", areas, index=areas.index(default_area), key=f"area_{type_key}",
                        format_func=lambda a: AREA_NAMES.get(a, a))
    if area == "MCC":
        comp_key, comp_label = "MCC", "Medical Council objectives"
        comp = {"sme": "", "stage": "Clerkship"}
    else:
        subs = [c["key"] for c in comps if c["block"] == area and c["level"] == "sub"]
        comp_key = area
        if subs:  # resets to "All components" whenever the area changes
            comp_key = st.selectbox("Component", [area] + subs, key=f"comp_{type_key}_{area}",
                                    format_func=lambda k: "All components" if k == area else
                                    f"{component_name(k, area)}  ({comp_by_key[k]['count']})")
        comp = comp_by_key[comp_key]
        comp_label = AREA_NAMES.get(area, area) + ("" if comp_key == area else f" · {component_name(comp_key, area)}")
    # content expert: the component's default when it has one, otherwise the AI picks from the roster
    sme_pick = comp.get("sme") if comp.get("sme") in sme_options(type_key) else ""
    st.markdown('<div class="sb-sec">Options</div>', unsafe_allow_html=True)
    instructions = st.text_area("Instructions (optional)",
                                placeholder="e.g. focus on heart failure and valvular disease; include one rural case; "
                                            "avoid ECG interpretation")
    sample_first = st.toggle("Approve a sample first", value=False,
                             help="File 01 workflow: generate one representative item, approve it, then generate the rest.")
    st.markdown('<div class="sb-sec">Generation</div>', unsafe_allow_html=True)
    speed = st.radio("Speed", ["Fast", "Thorough"], horizontal=True,
                     help="Fast: one write and one parallel check per item, all on the cheapest model (aim < 30 s for "
                          "10 items). Thorough: more reasoning, one automatic revision round and an overlap "
                          "check across the set (roughly 2-3x slower).")
    fast = speed == "Fast"
    with st.expander("Advanced"):
        model = secret("MODEL", "gpt-6-luna")
        writer_model = st.text_input("Writer model", model)
        reviewer_model = st.text_input("Reviewer model", secret("REVIEWER_MODEL_OVERRIDE", model),
                                       help="The reviewer works in a separate call that never sees the writer's "
                                            "reasoning; answer options are shuffled with the key hidden.")
        efforts = ["none", "low", "medium", "high"]
        w_eff = st.selectbox("Writer reasoning effort", efforts, index=1 if fast else 2)
        r_eff = st.selectbox("Reviewer reasoning effort", efforts, index=1 if fast else 2)
        max_rev = st.slider("Automatic revision rounds", 0, 2, 0 if fast else 1)
        llm_batch = st.toggle("Overlap check across the set", value=not fast)

settings = pipeline.Settings(
    type_key=type_key, component_key=comp_key, component_label=comp_label,
    sme_default=sme_pick,
    writer_model=writer_model.strip(), reviewer_model=reviewer_model.strip(),
    instructions=instructions or "", max_revisions=max_rev, workers=12,
    writer_effort=w_eff, reviewer_effort=r_eff, llm_batch=llm_batch)

# objective pool for the chosen source/component
if comp_key == "MCC":
    pool = [mcc_as_objective(m) for m in mcc_objectives()]
else:
    pool = objectives_for(comp_key)
pool_by_id = {o["id"]: o for o in pool}

# if the user changes type mid-session, existing items no longer match
if ss.gen_meta and ss.entries and ss.gen_meta["type_key"] != type_key:
    st.warning(f"The current item set is {ss.gen_meta['type_key']}. Switching to {type_key} will start a new set "
               "when you generate. Export or clear the current set first if you want to keep it.")

TABS = ["1 · Objectives", "2 · Items & review", "3 · Export"]
if ss.get("tab_to"):  # jump to a tab requested by the previous run (e.g. after generating)
    ss.main_tab = ss.tab_to
    del ss["tab_to"]
tab_obj, tab_items, tab_export = st.tabs(TABS, key="main_tab", on_change="rerun")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def status_badge(status: str | None, error: str | None = None) -> str:
    if error:
        return '<span class="badge b-ERR">ERROR</span>'
    cls = {"PASS": "b-PASS", "REVIEW REQUIRED": "b-REVIEW", "REVISION REQUIRED": "b-REVISION"}.get(status, "b-ERR")
    return f'<span class="badge {cls}">{html.escape(status or "PENDING")}</span>'


def render_item_html(e: dict) -> str:
    from core.export import item_lines
    out = []
    for style, text in item_lines(e, ss.gen_meta["type_key"]):
        if style == "blank":
            continue
        t = html.escape(text)
        out.append(f'<p class="lbl">{t}</p>' if style == "label" else f"<p>{t}</p>")
    return '<div class="item-doc">' + "".join(out) + "</div>"


def make_entries(objs: list[dict], slots: list[dict]) -> list[dict]:
    return [dict(qid=pipeline.new_qid(settings.type_key, ss.taken_ids), slot=s, item=None, keep=False,
                 status=None, version=0, error=None) for s, _ in zip(slots, objs)]


def start_generation(objs: list[dict] | None, append: bool = False, src_pool: list[dict] | None = None,
                     n: int = 0):
    import time
    t0 = time.time()
    llm = get_llm()
    if not append or not ss.gen_meta or ss.gen_meta["type_key"] != settings.type_key:
        ss.entries, ss.batch, ss.pending = [], None, []
        ss.gen_meta = dict(type_key=settings.type_key, component_label=settings.component_label,
                           component_key=settings.component_key, started=datetime.now().isoformat(timespec="minutes"))
    with st.status("Planning a varied, non-redundant blueprint for the set…", expanded=True) as status:
        avoid = [pipeline.summarize(e) for e in ss.entries if e.get("item")]
        if objs is None:
            objs, slots = pipeline.plan_from_pool(llm, settings, src_pool, n, avoid)
        else:
            slots = pipeline.plan(llm, settings, objs, avoid)
        ss.objectives_by_id.update({o["id"]: o for o in objs})
        st.session_state["last_objectives"] = objs
        new = make_entries(objs, slots)
        if sample_first and not append and len(new) > 1:
            run_now, ss.pending = new[:1], new[1:]
        else:
            run_now = new
        ss.entries.extend(run_now)
        generate(run_now, status)
    ss.last_run = f"{len(run_now)} item(s) generated in {time.time() - t0:.0f} s"


def run_settings() -> pipeline.Settings:
    """Settings for work on the existing set (its type is fixed once generated)."""
    if ss.gen_meta and ss.gen_meta["type_key"] != settings.type_key:
        import dataclasses
        return dataclasses.replace(settings, type_key=ss.gen_meta["type_key"])
    return settings


def generate(entries: list[dict], status=None, feedback: dict | None = None):
    llm = get_llm()
    st_run = run_settings()
    total = len(entries)
    bar = st.progress(0.0, text=f"Writing and independently reviewing {total} item(s)…")
    done = {"n": 0}

    def on_done(e):
        done["n"] += 1
        bar.progress(done["n"] / total, text=f"{done['n']}/{total} complete · last: {e['qid']} "
                                             f"{e.get('status') or e.get('error', '')[:60]}")

    others = [e for e in ss.entries if e not in entries]
    pipeline.run_many(llm, st_run, entries, ss.objectives_by_id, others, on_done, feedback)
    if status:
        status.update(label="Checking the whole set for redundancy and balance…")
    ss.batch = pipeline.batch_review(llm, st_run, ss.entries)
    if status:
        status.update(label="Done", state="complete", expanded=False)
    bar.empty()


# ---------------------------------------------------------------------------
# Tab 1: objectives
# ---------------------------------------------------------------------------
with tab_obj:
    st.markdown(f"#### {html.escape(comp_label)}  <span class='muted'>· {len(pool)} objectives</span>",
                unsafe_allow_html=True)
    ss.setdefault("ticked_objs", {})  # objective id -> objective; kept across searches and components
    mode = st.radio("How should objectives be chosen?",
                    ["Auto-select a varied set", "I'll tick the objectives to use"],
                    index=1 if ss.ticked_objs else 0, horizontal=True)
    fc, cc = st.columns([5, 1], vertical_alignment="bottom")
    q = fc.text_input("Filter objectives", placeholder="search text or section…")
    if cc.button(f"Clear {len(ss.ticked_objs)} ticked", width="stretch", disabled=not ss.ticked_objs):
        ss.ticked_objs = {}
        st.rerun()

    def _row(o, use):
        # the objective text itself is the link (its Curriculum Database page, or a search when no number is known)
        return {"Use": use, "ID": o["id"], "Section": o.get("section", ""), "Objective": o["text"],
                "Link": (cdb_link(o["text"], o["id"]) or "about:blank") + "#" + o["text"].replace("#", " ")}

    def _match(o):
        return not q or q.lower() in o["text"].lower() or q.lower() in (o.get("section") or "").lower()

    # ticked objectives always sit at the top (whatever the search), then the matching ones
    rows = [_row(o, True) for o in ss.ticked_objs.values()]
    rows += [_row(o, False) for o in pool if o["id"] not in ss.ticked_objs and _match(o)]
    df = pd.DataFrame(rows, columns=["Use", "ID", "Section", "Objective", "Link"])
    sig = abs(hash((comp_key, q, tuple(ss.ticked_objs)))) % 10**9  # fresh editor whenever the list changes
    edited = st.data_editor(
        df, hide_index=True, width="stretch", height=380, disabled=["ID", "Section", "Objective", "Link"],
        column_order=["Use", "Section", "Link"],
        column_config={"Use": st.column_config.CheckboxColumn(width=58),
                       "Section": st.column_config.TextColumn(width=200),
                       "Link": st.column_config.LinkColumn("Objective · click to open in the Curriculum Database",
                                                           width=2000, display_text=r"#(.*)$")},
        key=f"obj_editor_{sig}")
    now = dict(ss.ticked_objs)
    for oid, use in zip(edited["ID"], edited["Use"]):
        if use and oid not in now:
            now[oid] = pool_by_id.get(oid) or ss.ticked_objs.get(oid)
        elif not use and oid in now:
            del now[oid]
    if list(now) != list(ss.ticked_objs):
        ss.ticked_objs = now
        st.rerun()
    ticked = list(ss.ticked_objs.values())

    c0, c1, c2 = st.columns([0.75, 1.25, 3.6], vertical_alignment="bottom")
    n_items = c0.number_input("Items", 1, 30, 10, key="n_items",
                              help="Up to 10 per session is recommended; larger sets run in parallel.")
    go = c1.button(f"Generate {n_items} item{'s' if n_items > 1 else ''}", type="primary", width="stretch",
                   key="generate", disabled=mode.startswith("I'll") and not ticked)
    c2.caption((f"{len(ticked)} ticked · items are assigned to ticked objectives in turn"
                + (", reused with different angles. " if 0 < len(ticked) < n_items else ". ")
                if mode.startswith("I'll") else "")
               + "Each item is written, solved blind by a separate reviewer, checked for answer accuracy, "
                 "clinical currency, item-writing flaws, equity, format and blueprint, then revised if needed.")
    if go:
        if mode.startswith("Auto"):
            start_generation(None, src_pool=pool, n=int(n_items))
        else:
            start_generation([ticked[i % len(ticked)] for i in range(int(n_items))])
        ss.tab_to = TABS[1]
        st.rerun()

    if ss.get("last_objectives"):
        with st.expander("Objectives used for the current set", expanded=False):
            st.dataframe(pd.DataFrame([{"Slot": i + 1, "ID": o["id"], "Objective": o["text"]}
                                       for i, o in enumerate(ss.last_objectives)]),
                         hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Tab 2: items
# ---------------------------------------------------------------------------
def entry_by_qid(qid):
    return next(e for e in ss.entries if e["qid"] == qid)


with tab_items:
    if not ss.entries:
        st.info("No items yet. Choose a type and component in the sidebar, then generate from the Objectives tab.")
    else:
        if ss.get("add_more_request"):
            n_more = ss.add_more_request
            del ss["add_more_request"]
            used = {e["slot"]["objective_id"] for e in ss.entries}
            src = [o for o in pool if o["id"] not in used] or pool
            start_generation(None, append=True, src_pool=src, n=n_more)
        ui_review.render(ss, generate, get_llm, run_settings)

# ---------------------------------------------------------------------------
# Tab 3: export
# ---------------------------------------------------------------------------
with tab_export:
    live = [e for e in ss.entries if e.get("item")]
    if not live:
        st.info("Generate items first.")
    else:
        meta = ss.gen_meta
        kept = [e for e in live if e.get("keep")]
        scope = st.radio("Items to export", [f"Selected to keep ({len(kept)})", f"All items ({len(live)})"],
                         horizontal=True)
        chosen = kept if scope.startswith("Selected") else live
        include_qa = st.checkbox("Include review notes under each item (Word)", value=True)
        if not chosen:
            st.warning("No items selected. Tick 'Keep' on the items you want, or export all.")
        else:
            needs = [e["qid"] for e in chosen if e.get("status") != "PASS"]
            if needs:
                st.warning(f"{len(needs)} item(s) are not AI-PASS ({', '.join(needs)}). They will be exported with "
                           "their review notes for faculty adjudication.")
            stamp = datetime.now().strftime("%Y%m%d_%H%M")
            base = f"{meta['type_key'].replace(' ', '')}_{meta['component_label'].split(' ')[0]}_{stamp}"
            c1, c2, c4, c3 = st.columns(4)
            c1.download_button("Download Word (.docx)",
                               to_docx(chosen, meta["type_key"], meta["component_label"], user["email"], include_qa),
                               file_name=f"{base}.docx", type="primary", width="stretch",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            c2.download_button("Download Excel (.xlsx)",
                               to_xlsx(chosen, meta["type_key"], meta["component_label"], ss.batch),
                               file_name=f"{base}.xlsx", width="stretch",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            # Cirrus import workbook (template columns and conventions from D01/D02)
            is_mcq = ASSESSMENT_TYPES[meta["type_key"]]["format"] == "mcq"
            with st.expander("Cirrus import options", expanded=False):
                o1, o2 = st.columns(2)
                purpose = o1.radio("Item purpose", ["Formative", "Summative"], horizontal=True, key="cirrus_purpose")
                rat_fb = o2.toggle("Put the answer rationale in Cirrus general feedback", value=False,
                                   disabled=not is_mcq, key="cirrus_fb",
                                   help="Students see this after answering, so leave it off for summative use.")
            cirrus_bytes, cirrus_sum = to_cirrus(chosen, meta["type_key"], purpose, rat_fb and is_mcq)
            c4.download_button("Export to Cirrus (.xlsx)", cirrus_bytes, file_name=CIRRUS_FILE, width="stretch",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               help="Cirrus question import workbook: one row per item, template columns kept in order.")
            bt = ", ".join(f"{v} {k}" for k, v in cirrus_sum["by_type"].items())
            with st.expander(f"Cirrus conversion summary · {cirrus_sum['converted']} of {cirrus_sum['found']} "
                             f"converted ({bt}) · {len(cirrus_sum['review'])} to review"):
                if cirrus_sum["review"]:
                    st.markdown("\n".join(f"{i}. {x}" for i, x in enumerate(cirrus_sum["review"], 1)))
                else:
                    st.markdown("No issues found.")
                st.caption("Status is Draft and Is seed item is FALSE for every item. Learning Objectives holds the "
                           "Curriculum Database objective number where known. Constructed-response items import as "
                           "Essay (ESS), manually marked out of 3. The file has not been test-imported into Cirrus.")
            sess = {k: ss[k] for k in ("entries", "batch", "gen_meta")}
            sess["objectives_by_id"] = ss.objectives_by_id
            c3.download_button("Save session (.json)", json.dumps(sess, ensure_ascii=False, default=list),
                               file_name=f"{base}_session.json", mime="application/json", width="stretch")
        st.divider()
    up = st.file_uploader("Resume a saved session (.json)", type="json")
    if up and st.button("Load session"):
        data = json.loads(up.read())
        ss.entries, ss.batch, ss.gen_meta = data["entries"], data.get("batch"), data["gen_meta"]
        ss.objectives_by_id = data.get("objectives_by_id", {})
        ss.taken_ids = {e["qid"] for e in ss.entries}
        for e in ss.entries:
            st.session_state[f"keep_{e['qid']}"] = e.get("keep", False)
        st.success(f"Loaded {len(ss.entries)} items.")
        st.rerun()

    if "llm" in ss:
        u = ss.llm.usage
        st.caption(f"This session: {u.calls} API calls · {u.input_tokens:,} input / {u.output_tokens:,} output tokens.")
