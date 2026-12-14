"""McMaster UGME Assessment Item Studio (Streamlit)."""
from __future__ import annotations

import html
import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from core import pipeline
from core.auth import require_login
from core.checks import check_item
from core.export import demographics_text, to_docx, to_xlsx
from core.knowledge import (ASSESSMENT_TYPES, components, mcc_as_objective, mcc_objectives, objectives_for,
                            sme_options, vocab)

APP_DIR = Path(__file__).parent
st.set_page_config(page_title="Assessment Item Studio | McMaster UGME", page_icon="🩺", layout="wide")

# ---------------------------------------------------------------------------
# Styling (McMaster maroon / gold / grey)
# ---------------------------------------------------------------------------
st.markdown("""
<style>
:root { --mac-maroon:#7A003C; --mac-gold:#FDBF57; --mac-grey:#495965; --mac-light:#F4F1EE; }
.block-container { padding-top: 1.2rem; }
.mac-bar { background: var(--mac-maroon); color:#fff; padding: 14px 22px; border-radius: 6px;
           border-bottom: 5px solid var(--mac-gold); margin-bottom: 1rem; display:flex; align-items:center; gap:16px;}
.mac-bar h1 { color:#fff; font-size: 1.45rem; margin:0; font-weight:700; letter-spacing:.2px;}
.mac-bar .sub { color:#f3dbe6; font-size:.85rem; margin:0;}
.mac-bar img { height: 44px; }
.login-card { max-width: 640px; margin: 8vh auto 1.5rem; background:#fff; border-top: 6px solid var(--mac-maroon);
              border-radius: 8px; padding: 32px 36px; box-shadow: 0 4px 22px rgba(0,0,0,.08); }
.login-card h1 { color: var(--mac-maroon); margin: .2rem 0 .6rem; }
.login-kicker { color: var(--mac-grey); text-transform: uppercase; font-size: .75rem; letter-spacing: .12em; }
.login-small { color: var(--mac-grey); font-size: .85rem; }
.item-doc { font-family: Calibri, "Segoe UI", sans-serif; font-size: .95rem; line-height:1.45; background:#fff;
            border-left: 4px solid var(--mac-gold); padding: 12px 18px; border-radius: 4px; }
.item-doc p { margin: 0 0 .35rem; }
.item-doc .lbl { font-weight: 700; color: var(--mac-maroon); margin-top: .5rem; }
.badge { display:inline-block; padding: 2px 10px; border-radius: 12px; font-size: .78rem; font-weight: 700; }
.b-PASS { background:#e3f4e8; color:#1e6b34; }
.b-REVIEW { background:#fff3d6; color:#8a5a00; }
.b-REVISION { background:#fde2e2; color:#9b1c1c; }
.b-ERR { background:#eee; color:#444; }
.qid { font-weight:700; color: var(--mac-maroon); font-size: 1.05rem; }
.muted { color:#6b7280; font-size:.85rem; }
div[data-testid="stSidebar"] { border-right: 3px solid var(--mac-gold); }
</style>
""", unsafe_allow_html=True)


def header():
    logo = APP_DIR / "assets" / "logo.png"
    img = ""
    if logo.exists():
        import base64
        img = f'<img src="data:image/png;base64,{base64.b64encode(logo.read_bytes()).decode()}"/>'
    st.markdown(f"""<div class="mac-bar">{img}<div><h1>Assessment Item Studio</h1>
    <p class="sub">McMaster University · Michael G. DeGroote School of Medicine · Undergraduate MD Program</p></div></div>""",
                unsafe_allow_html=True)


def secret(name, default=None):
    try:
        return st.secrets.get(name, os.environ.get(name, default))
    except Exception:  # noqa: BLE001
        return os.environ.get(name, default)


user = require_login()
header()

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
    st.markdown(f"**{html.escape(user['name'])}**  \n<span class='muted'>{html.escape(user['email'])}</span>",
                unsafe_allow_html=True)
    if not secret("AUTH_DISABLED", False) and st.button("Sign out", width="stretch"):
        st.logout()
    st.divider()
    st.subheader("Assessment setup")
    type_key = st.radio("Question type", list(ASSESSMENT_TYPES), format_func=lambda k: ASSESSMENT_TYPES[k]["label"])
    default_comp = "MF1 Cardiology" if type_key in ("CAE",) else (
        "ProComp Ethics" if type_key == "PIE" else ("Internal" if type_key == "Clerkship Final" else "Family"))
    source = st.radio("Objective source", ["UGME Curriculum Database (2025)", "MCC Medical Expert objectives"],
                      index=0, help="UGME objectives are grouped by curricular component. MCC objectives are the "
                                    "Medical Expert presentations (useful for PPI and Clerkship Final).")
    if source.startswith("UGME"):
        comp_key = st.selectbox("Curricular component", comp_keys, index=comp_keys.index(default_comp),
                                format_func=lambda k: f"{comp_by_key[k]['label']}  ({comp_by_key[k]['count']})")
        comp = comp_by_key[comp_key]
        comp_label = comp["label"].strip()
    else:
        comp_key, comp_label = "MCC", "MCC Medical Expert objectives"
        comp = {"sme": "", "stage": "Clerkship"}
    n_items = st.number_input("Number of items", 1, 30, 10,
                              help="File 01 recommends no more than 10 per session; larger sets are generated in parallel.")
    roster = sme_options(type_key)
    sme_choices = ["Let the AI choose"] + roster
    sme_idx = sme_choices.index(comp["sme"]) if comp.get("sme") in roster else 0
    sme_pick = st.selectbox("Assigned SME", sme_choices, index=sme_idx)
    instructions = st.text_area("Additional instructions (optional)",
                                placeholder="e.g. focus on heart failure and valvular disease; include one rural case; "
                                            "avoid ECG interpretation")
    sample_first = st.toggle("Approve one sample item first", value=False,
                             help="File 01 workflow: generate one representative item, approve it, then generate the rest.")
    speed = st.radio("Speed", ["Fast", "Thorough"], horizontal=True,
                     help="Fast: one write and one parallel check per item, all on the cheapest model (aim < 30 s for "
                          "10 items). Thorough: more reasoning, one automatic revision round and an AI redundancy "
                          "check across the set (roughly 2-3x slower).")
    fast = speed == "Fast"
    with st.expander("Advanced"):
        model = secret("MODEL", "gpt-6-luna")
        writer_model = st.text_input("Writer model", model)
        reviewer_model = st.text_input("Reviewer model", secret("REVIEWER_MODEL_OVERRIDE", model),
                                       help="The reviewer works in a separate call that never sees the writer's "
                                            "reasoning; MCQ options are shuffled with the key hidden.")
        efforts = ["none", "low", "medium", "high"]
        w_eff = st.selectbox("Writer reasoning effort", efforts, index=1 if fast else 2)
        r_eff = st.selectbox("Reviewer reasoning effort", efforts, index=1 if fast else 2)
        max_rev = st.slider("Automatic revision rounds", 0, 2, 0 if fast else 1)
        llm_batch = st.toggle("AI redundancy check across the set", value=not fast)

settings = pipeline.Settings(
    type_key=type_key, component_key=comp_key, component_label=comp_label,
    sme_default="" if sme_pick.startswith("Let") else sme_pick,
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

tab_obj, tab_items, tab_export = st.tabs(["1 · Objectives", "2 · Items & review", "3 · Export"])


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
    mode = st.radio("How should objectives be chosen?",
                    ["Let the AI select a diverse, assessable set", "I'll tick the objectives to use"],
                    horizontal=True)
    q = st.text_input("Filter objectives", placeholder="search text or section…")
    df = pd.DataFrame([{"Use": False, "ID": o["id"], "Section": o.get("section", ""), "Objective": o["text"]}
                       for o in pool])
    if q:
        m = df["Objective"].str.contains(q, case=False, regex=False) | df["Section"].str.contains(q, case=False,
                                                                                                    regex=False)
        df = df[m]
    edited = st.data_editor(
        df, hide_index=True, width="stretch", height=380, disabled=["ID", "Section", "Objective"],
        column_config={"Use": st.column_config.CheckboxColumn(width="small"),
                       "ID": st.column_config.TextColumn(width="small"),
                       "Section": st.column_config.TextColumn(width="medium"),
                       "Objective": st.column_config.TextColumn(width="large")},
        key=f"obj_editor_{comp_key}")
    ticked = [pool_by_id[i] for i in edited.loc[edited["Use"], "ID"]]
    if mode.startswith("I'll"):
        st.caption(f"{len(ticked)} ticked. Items are assigned to ticked objectives in turn"
                   + (" (objectives will be reused with different angles)." if 0 < len(ticked) < n_items else "."))

    c1, c2 = st.columns([1, 3])
    go = c1.button(f"Generate {n_items} item{'s' if n_items > 1 else ''}", type="primary", width="stretch",
                   disabled=mode.startswith("I'll") and not ticked)
    c2.caption("Each item is written, solved blind by a separate reviewer model, reviewed for answer-key accuracy, "
               "clinical currency, item-writing flaws, EDI, format and blueprint mapping, then auto-revised if needed.")
    if go:
        if mode.startswith("Let"):
            start_generation(None, src_pool=pool, n=int(n_items))
        else:
            start_generation([ticked[i % len(ticked)] for i in range(int(n_items))])
        st.success(f"{ss.get('last_run', 'Done')}. Open the **Items & review** tab.")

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
        st.info("No items yet. Choose a type and component, then generate from the Objectives tab.")
    else:
        meta = ss.gen_meta
        live = [e for e in ss.entries if e.get("item")]
        cnt = {s: sum(1 for e in live if e.get("status") == s) for s in pipeline.STATUS_RANK}
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Items", len(ss.entries))
        k2.metric("PASS", cnt["PASS"])
        k3.metric("Review required", cnt["REVIEW REQUIRED"])
        k4.metric("Revision required", cnt["REVISION REQUIRED"])
        k5.metric("Selected to keep", sum(1 for e in ss.entries if e.get("keep")))
        st.caption(f"{meta['type_key']} · {meta['component_label']} · started {meta['started']}"
                   + (f" · last run: {ss.last_run}" if ss.get("last_run") else "")
                   + ". AI status is a screening aid, not SME approval.")
        flagged = [e for e in ss.entries if e.get("status") == "REVISION REQUIRED" and e.get("review")]
        if flagged and st.button(f"Auto-fix {len(flagged)} item(s) marked REVISION REQUIRED", type="primary"):
            fbk = {e["qid"]: pipeline.revision_feedback(e["review"], e.get("checks", []), e.get("blind") or {})
                   for e in flagged}
            with st.status("Revising flagged items using the reviewer's findings…", expanded=True) as stt:
                generate(flagged, stt, feedback=fbk)
            st.rerun()

        if ss.pending:
            st.warning(f"Sample item ready for approval. {len(ss.pending)} more item(s) are planned.")
            if st.button(f"Approve sample and generate remaining {len(ss.pending)}", type="primary"):
                run_now, ss.pending = ss.pending, []
                ss.entries.extend(run_now)
                with st.status("Generating remaining items…", expanded=True) as stt:
                    generate(run_now, stt)
                st.rerun()

        b1, b2, b3, b4 = st.columns(4)
        if b1.button("Select all PASS", width="stretch"):
            for e in ss.entries:
                e["keep"] = e.get("status") == "PASS"
                st.session_state[f"keep_{e['qid']}"] = e["keep"]
            st.rerun()
        if b2.button("Clear selection", width="stretch"):
            for e in ss.entries:
                e["keep"] = False
                st.session_state[f"keep_{e['qid']}"] = False
            st.rerun()
        unsel = [e for e in ss.entries if not e.get("keep")]
        if b3.button(f"Regenerate unselected ({len(unsel)})", width="stretch", disabled=not unsel):
            with st.status("Regenerating unselected items with fresh content…", expanded=True) as stt:
                generate(unsel, stt)
            st.rerun()
        more = b4.number_input("Add more", 1, 10, 2, label_visibility="collapsed")
        if b4.button(f"Add {more} more distinct item(s)", width="stretch"):
            used = {e["slot"]["objective_id"] for e in ss.entries}
            src = [o for o in pool if o["id"] not in used] or pool
            start_generation(None, append=True, src_pool=src, n=int(more))
            st.rerun()

        if ss.batch:
            flags = ss.batch.get("rule_flags", []) + [
                dict(check="Redundancy (AI)", message=f"{', '.join(r['question_ids'])}: {r['issue']} {r['suggestion']}",
                     severity="") for r in ss.batch.get("redundancies", [])]
            dup_targets = []
            for f in ss.batch.get("rule_flags", []):
                if f["severity"] == "major" and len(f.get("qids", [])) == 2:
                    dup_targets.append(f["qids"][1])
            for r in ss.batch.get("redundancies", []):
                if len(r["question_ids"]) >= 2:
                    dup_targets += r["question_ids"][1:]
            dup_targets = [q for q in dict.fromkeys(dup_targets)
                           if any(e["qid"] == q and not e.get("keep") for e in ss.entries)]
            if dup_targets and st.button(f"Regenerate {len(dup_targets)} redundant item(s) (keeps the first of each "
                                         "overlapping pair and any you have selected)"):
                with st.status("Replacing redundant items…", expanded=True) as stt:
                    generate([entry_by_qid(q) for q in dup_targets], stt)
                st.rerun()
            with st.expander(f"Set-level review: {len(flags)} flag(s)", expanded=0 < len(flags) <= 6):
                for f in flags:
                    st.markdown(f"- **{f['check']}** {f['message']}")
                if ss.batch.get("coverage_comment"):
                    st.markdown(f"**Coverage:** {ss.batch['coverage_comment']}")
                if ss.batch.get("edi_balance_comment"):
                    st.markdown(f"**EDI balance:** {ss.batch['edi_balance_comment']}")
                if not flags:
                    st.write("No redundancy or balance problems detected.")

        fmt = ASSESSMENT_TYPES[meta["type_key"]]["format"]
        v = vocab()
        for e in ss.entries:
            with st.container(border=True):
                h1, h2 = st.columns([5, 1])
                h1.markdown(f"<span class='qid'>{e['qid']}</span> &nbsp; {status_badge(e.get('status'), e.get('error'))}"
                            f" &nbsp; <span class='muted'>v{e.get('version', 0)} · "
                            f"{html.escape((e['slot'].get('key_concept') or '')[:90])}</span>", unsafe_allow_html=True)
                kkey = f"keep_{e['qid']}"
                if kkey not in st.session_state:
                    st.session_state[kkey] = e.get("keep", False)
                e["keep"] = h2.checkbox("Keep", key=kkey)
                if e.get("error"):
                    st.error(f"Generation failed: {e['error']}")
                if ss.batch:
                    mine = [f["message"] for f in ss.batch.get("rule_flags", []) if e["qid"] in f.get("qids", [])]
                    mine += [r["issue"] for r in ss.batch.get("redundancies", []) if e["qid"] in r["question_ids"]]
                    if mine:
                        st.warning("Set-level overlap: " + " | ".join(mine[:3]) + (" …" if len(mine) > 3 else ""))
                if not e.get("item"):
                    if st.button("Retry", key=f"retry_{e['qid']}"):
                        with st.status("Retrying…") as stt:
                            generate([e], stt)
                        st.rerun()
                    continue
                it = e["item"]
                st.markdown(render_item_html(e), unsafe_allow_html=True)

                rev = e.get("review") or {}
                with st.expander("QA review" + (f" · {rev.get('summary', '')[:120]}" if rev else "")):
                    if fmt == "mcq":
                        b = e.get("blind") or {}
                        if b.get("matched_key"):
                            st.success(f"Blind solve matched the key ({b.get('confidence')} confidence).")
                        else:
                            st.error(f"Blind solve chose: {b.get('chosen_text')} ({b.get('confidence')} confidence).")
                        if b.get("other_defensible_text"):
                            st.warning("Other options judged defensible: " + "; ".join(b["other_defensible_text"]))
                        st.markdown(f"**Why A:** {it.get('correct_rationale', '')}")
                        for L, d in zip("BCD", it["distractors"]):
                            st.markdown(f"**Why not {L}:** {d.get('why_wrong', '')}")
                    else:
                        b = e.get("blind") or {}
                        if b:
                            st.markdown("**Blind examiner outline (before seeing the key):** "
                                        + "; ".join(b.get("expected_key_points", [])))
                    ak = rev.get("answer_key", {})
                    st.markdown(f"**Answer key:** {'correct' if ak.get('key_correct') else 'NOT confirmed'}; "
                                f"{'sound' if ak.get('single_best_or_rubric_sound') else 'needs work'}. {ak.get('comment', '')}")
                    for k, label in (("clinical_accuracy", "Clinical accuracy"), ("answer_key_issues", "Answer key"),
                                     ("item_writing_flaws", "Item writing"), ("edi_issues", "EDI"),
                                     ("format_issues", "Format"), ("mapping_issues", "Mapping")):
                        for i in rev.get(k, []):
                            icon = "🔴" if i["severity"] == "major" else "🟡"
                            st.markdown(f"{icon} **{label}:** {i['issue']}  \n*Fix:* {i['fix']}")
                    for c in e.get("checks", []):
                        icon = "🔴" if c["severity"] == "major" else "🟡"
                        st.markdown(f"{icon} **Rule check · {c['check']}:** {c['message']}")
                    st.markdown(f"**Objective alignment:** {rev.get('objective_alignment', '')}")
                    st.markdown(f"**Cognitive demand:** {rev.get('cognitive_demand', '')}")
                    if rev.get("evidence_records"):
                        st.markdown("**Evidence record (requires clinical verification):**")
                        st.dataframe(pd.DataFrame(rev["evidence_records"]), hide_index=True, width="stretch")
                    if it.get("writer_notes"):
                        st.caption(f"Writer notes: {it['writer_notes']}")
                    if len(e.get("history", [])) > 1:
                        st.caption("Auto-revision history: " + " → ".join(h["status"] for h in e["history"]))

                with st.expander("Regenerate or revise"):
                    fb = st.text_area("What should change? (leave blank for a completely new item on the same "
                                      "objective)", key=f"fb_{e['qid']}")
                    if st.button("Regenerate this item", key=f"regen_{e['qid']}"):
                        with st.status(f"Regenerating {e['qid']}…") as stt:
                            generate([e], stt, feedback={e["qid"]: fb} if fb.strip() else None)
                        st.rerun()

                with st.expander("Edit directly"):
                    with st.form(f"edit_{e['qid']}"):
                        nv = st.text_area("Vignette", it["vignette"], height=200)
                        nl = st.text_area("Lead-in", it["lead_in"])
                        if fmt == "mcq":
                            na = st.text_input("*A (keyed answer)", it["correct_option"])
                            nd = [st.text_input(f"{L}", d["text"]) for L, d in zip("BCD", it["distractors"])]
                        else:
                            r = it["rubric"]
                            n1 = st.text_area("Score 1 descriptors (one per line)", "\n".join(r["below"]))
                            n2 = st.text_area("Score 2 descriptors (one per line)", "\n".join(r["meets"]))
                            n3 = st.text_area("Score 3 descriptors (one per line)", "\n".join(r["above"]))
                        c_a, c_b = st.columns(2)
                        ndim = c_a.selectbox("Dimension of Care", v["dimensions"],
                                             index=v["dimensions"].index(it["dimension_of_care"]))
                        nact = c_b.selectbox("Physician Activity", v["activities"],
                                             index=v["activities"].index(it["physician_activity"]))
                        nsci = st.multiselect("Clinical and Basic Sciences (max 3)", v["sciences"],
                                              default=[s for s in it["sciences"] if s in v["sciences"]], max_selections=3)
                        roster_e = sme_options(meta["type_key"])
                        if it.get("sme") and it["sme"] not in roster_e:
                            roster_e = roster_e + [it["sme"]]
                        nsme = st.selectbox("Assigned SME", roster_e,
                                            index=roster_e.index(it["sme"]) if it.get("sme") in roster_e else 0)
                        rerev = st.checkbox("Re-run the independent AI review after saving", value=True)
                        if st.form_submit_button("Save edits"):
                            it.update(vignette=nv, lead_in=nl, dimension_of_care=ndim, physician_activity=nact,
                                      sciences=nsci, sme=nsme)
                            if fmt == "mcq":
                                it["correct_option"] = na
                                for d, t in zip(it["distractors"], nd):
                                    d["text"] = t
                            else:
                                it["rubric"] = {"below": [x for x in n1.splitlines() if x.strip()],
                                                "meets": [x for x in n2.splitlines() if x.strip()],
                                                "above": [x for x in n3.splitlines() if x.strip()]}
                            e["checks"] = check_item(it, meta["type_key"])
                            e["version"] = e.get("version", 0) + 1
                            if rerev:
                                with st.spinner("Re-reviewing…"):
                                    llm = get_llm()
                                    e["checks"], e["blind"], e["review"] = pipeline.assess(llm, run_settings(), it)
                            e["status"] = pipeline.final_status(e.get("review"), e["checks"])
                            st.rerun()

                if st.button("Remove from set", key=f"del_{e['qid']}"):
                    ss.entries = [x for x in ss.entries if x["qid"] != e["qid"]]
                    st.rerun()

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
        include_qa = st.checkbox("Include reviewer-facing QA notes under each item (Word)", value=True)
        if not chosen:
            st.warning("No items selected. Tick 'Keep' on the items you want, or export all.")
        else:
            needs = [e["qid"] for e in chosen if e.get("status") != "PASS"]
            if needs:
                st.warning(f"{len(needs)} item(s) are not AI-PASS ({', '.join(needs)}). They will be exported with "
                           "their QA notes for faculty adjudication.")
            stamp = datetime.now().strftime("%Y%m%d_%H%M")
            base = f"{meta['type_key'].replace(' ', '')}_{meta['component_label'].split(' ')[0]}_{stamp}"
            c1, c2, c3 = st.columns(3)
            c1.download_button("Download Word (.docx)",
                               to_docx(chosen, meta["type_key"], meta["component_label"], user["email"], include_qa),
                               file_name=f"{base}.docx", type="primary", width="stretch",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            c2.download_button("Download Excel (.xlsx)",
                               to_xlsx(chosen, meta["type_key"], meta["component_label"], ss.batch),
                               file_name=f"{base}.xlsx", width="stretch",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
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
