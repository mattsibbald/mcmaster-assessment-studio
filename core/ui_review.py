"""One-item-at-a-time review screen with inline editing."""
from __future__ import annotations

import html
import re

import pandas as pd
import streamlit as st

from . import pipeline
from .checks import check_item
from .export import demographics_text
from .knowledge import ASSESSMENT_TYPES, TYPE_NAMES, cdb_link, sme_options, vocab

STATUS_ICON = {"PASS": "✅", "REVIEW REQUIRED": "🟡", "REVISION REQUIRED": "🔴"}
STATUS_SHORT = {"PASS": "Pass", "REVIEW REQUIRED": "Review", "REVISION REQUIRED": "Revise"}


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"• {x}" for x in lines)


def _unbullet(text: str) -> list[str]:
    return [re.sub(r"^\s*[•\-\*·]\s*", "", ln).strip() for ln in text.splitlines() if ln.strip()]


def _badge(status, error=None) -> str:
    if error:
        return '<span class="badge b-ERR">Error</span>'
    cls = {"PASS": "b-PASS", "REVIEW REQUIRED": "b-REVIEW", "REVISION REQUIRED": "b-REVISION"}.get(status, "b-ERR")
    return f'<span class="badge {cls}">{html.escape(status or "Pending")}</span>'


def _fld(label: str, hint: str = "") -> None:
    h = f' <span class="fld-hint">{html.escape(hint)}</span>' if hint else ""
    st.markdown(f'<div class="fld">{html.escape(label)}{h}</div>', unsafe_allow_html=True)


def render(ss, generate, get_llm, run_settings) -> None:
    meta = ss.gen_meta
    tkey = meta["type_key"]
    fmt = ASSESSMENT_TYPES[tkey]["format"]
    v = vocab()
    entries = ss.entries
    live = [e for e in entries if e.get("item")]
    cnt = {s: sum(1 for e in live if e.get("status") == s) for s in pipeline.STATUS_RANK}
    kept = sum(1 for e in entries if e.get("keep"))

    # set-level flags (shown inside the "More" menu)
    flags = []
    if ss.batch:
        flags = [f for f in ss.batch.get("rule_flags", [])] + [
            dict(check="Redundancy (AI)", message=f"{', '.join(r['question_ids'])}: {r['issue']}", qids=r["question_ids"],
                 severity="major") for r in ss.batch.get("redundancies", [])]

    def overlaps(q):
        return [f["message"] for f in flags if q in f.get("qids", [])]

    # ---------------- toolbar ----------------
    t0, t1, t2, t3 = st.columns([5.2, 1.25, 1.35, 1.25], vertical_alignment="center")
    t0.markdown(
        f'<div class="chips"><span class="chip">{len(entries)} items</span>'
        f'<span class="chip c-pass">✅ {cnt["PASS"]} pass</span>'
        f'<span class="chip c-rev">🟡 {cnt["REVIEW REQUIRED"]} review</span>'
        f'<span class="chip c-bad">🔴 {cnt["REVISION REQUIRED"]} revise</span>'
        f'<span class="chip c-keep">★ {kept} kept</span>'
        f'<span class="chip-meta">{html.escape(TYPE_NAMES.get(tkey, tkey))} · {html.escape(meta["component_label"])}'
        + (f' · {html.escape(ss.last_run)}' if ss.get("last_run") else "") + "</span></div>",
        unsafe_allow_html=True)
    if t1.button("Keep all PASS", width="stretch"):
        for e in entries:
            e["keep"] = e.get("status") == "PASS"
            ss[f"keep_{e['qid']}"] = e["keep"]
        st.rerun()
    flagged = [e for e in entries if e.get("status") == "REVISION REQUIRED" and e.get("review")]
    if t2.button(f"Auto-fix {len(flagged)} flagged", width="stretch", disabled=not flagged, key="autofix",
                 help="Rewrites items marked REVISION REQUIRED using the reviewer's findings."):
        fbk = {e["qid"]: pipeline.revision_feedback(e["review"], e.get("checks", []), e.get("blind") or {})
               for e in flagged}
        with st.status("Revising flagged items…", expanded=True) as stt:
            generate(flagged, stt, feedback=fbk)
        st.rerun()
    with t3.popover(f"More · ⚑ {len(flags)}" if flags else "More", width="stretch"):
        unsel = [e for e in entries if not e.get("keep")]
        if st.button(f"Regenerate unselected ({len(unsel)})", width="stretch", disabled=not unsel):
            with st.status("Regenerating unselected items…", expanded=True) as stt:
                generate(unsel, stt)
            st.rerun()
        if st.button("Clear all Keep ticks", width="stretch"):
            for e in entries:
                e["keep"] = False
                ss[f"keep_{e['qid']}"] = False
            st.rerun()
        st.divider()
        more = st.number_input("Add more items", 1, 10, 2)
        if st.button(f"Add {more} distinct item(s)", width="stretch"):
            ss.add_more_request = int(more)
            st.rerun()
        if flags or (ss.batch or {}).get("coverage_comment"):
            st.divider()
            st.markdown(f"**Set-level checks** · {len(flags)} flag(s)")
            dup = []
            box = st.container(height=min(60 + 34 * len(flags), 320), border=False)
            for f in flags:
                box.markdown(f"{'🔴' if f.get('severity') == 'major' else '🟡'} **{f['check']}** · {f['message']}")
                if f.get("severity") == "major" and len(f.get("qids", [])) >= 2:
                    dup += f["qids"][1:]
            for kk in ("coverage_comment", "edi_balance_comment"):
                if (ss.batch or {}).get(kk):
                    box.caption(ss.batch[kk])
            dup = [q for q in dict.fromkeys(dup) if any(e["qid"] == q and not e.get("keep") for e in entries)]
            if dup and st.button(f"Replace {len(dup)} overlapping item(s)", width="stretch",
                                 help="Regenerates the later item of each overlapping pair (kept items are left alone)."):
                with st.status("Replacing overlapping items…", expanded=True) as stt:
                    generate([e for e in entries if e["qid"] in dup], stt)
                st.rerun()

    with st.expander("Item overview · click a row to open that item"):
        rows = []
        for i, x in enumerate(entries):
            r_ = x.get("review") or {}
            iss = [ii for kk in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws", "edi_issues",
                                 "format_issues", "mapping_issues") for ii in r_.get(kk, [])]
            iss += [dict(severity=c["severity"], issue=f"{c['check']}: {c['message']}") for c in x.get("checks", [])]
            maj = [ii for ii in iss if ii["severity"] == "major"]
            ov = overlaps(x["qid"])
            it_ = x.get("item") or {}
            flag_txt = " ".join(p for p in (f"🔴 {len(maj)}" if maj else "", f"🟡 {len(iss) - len(maj)}" if len(iss) > len(maj) else "",
                                             "⧉ overlap" if ov else "") if p) or "—"
            detail = (maj[0]["issue"] if maj else (ov[0] if ov else (iss[0]["issue"] if iss else r_.get("summary", ""))))
            rows.append({
                "#": i + 1, "ID": x["qid"],
                "Status": "⚠ Error" if x.get("error") else
                f"{STATUS_ICON.get(x.get('status'), '…')} {STATUS_SHORT.get(x.get('status'), 'Pending')}",
                "Keep": "★" if x.get("keep") else "",
                "Concept": it_.get("key_concept") or x["slot"].get("key_concept", ""),
                "Blueprint": f"{it_.get('dimension_of_care', '')} / {it_.get('physician_activity', '')}" if it_ else "",
                "Flags": flag_txt, "Top issue": (detail or "")[:160]})
        ev = st.dataframe(
            pd.DataFrame(rows), hide_index=True, width="stretch", on_select="rerun", selection_mode="single-cell",
            key=f"overview_{ss.get('ov_n', 0)}", height=min(38 + 35 * len(rows), 400),
            column_config={"#": st.column_config.NumberColumn(width=40),
                           "ID": st.column_config.TextColumn(width=110),
                           "Status": st.column_config.TextColumn(width=105),
                           "Keep": st.column_config.TextColumn(width=48),
                           "Concept": st.column_config.TextColumn(width=230),
                           "Blueprint": st.column_config.TextColumn(width=230),
                           "Flags": st.column_config.TextColumn(width=120),
                           "Top issue": st.column_config.TextColumn(width=600)})
        sel = (list(getattr(ev.selection, "cells", []) or []) + list(getattr(ev.selection, "rows", []) or [])) if ev else []
        if sel:
            row = sel[0][0] if isinstance(sel[0], (list, tuple)) else sel[0]
            ss.nav_to = entries[int(row)]["qid"]
            ss.ov_n = ss.get("ov_n", 0) + 1  # fresh table so the selection does not stick
            st.rerun()

    if ss.pending:
        c = st.columns([4, 1.6], vertical_alignment="center")
        c[0].info(f"Sample item ready. {len(ss.pending)} more are planned once you approve its style.")
        if c[1].button(f"Approve & generate {len(ss.pending)}", type="primary", width="stretch"):
            run_now, ss.pending = ss.pending, []
            ss.entries.extend(run_now)
            with st.status("Generating remaining items…", expanded=True) as stt:
                generate(run_now, stt)
            st.rerun()

    # ---------------- navigator ----------------
    qids = [e["qid"] for e in entries]
    if ss.get("nav_to"):
        ss.nav = ss.nav_to
        del ss["nav_to"]
    if ss.get("nav") not in qids:
        ss.nav = qids[0]

    def go(d):
        i = qids.index(ss.nav)
        ss.nav = qids[(i + d) % len(qids)]

    for x in entries:  # freeze a label concept once so the dropdown label never changes
        if not x.get("label_concept"):
            x["label_concept"] = (x["slot"].get("key_concept") or (x.get("item") or {}).get("key_concept") or "")[:70]
    concepts = {x["qid"]: x["label_concept"] for x in entries}

    def label(q):  # must stay stable across reruns (keep/status changes) or Streamlit resets the selection
        return f"{qids.index(q) + 1}/{len(qids)}  ·  {q}  ·  {concepts[q]}"

    e = next(x for x in entries if x["qid"] == ss.nav)
    n0, n1, n2, n3 = st.columns([0.55, 6, 0.55, 1.3], vertical_alignment="center", gap="small")
    n0.button("◀", on_click=go, args=(-1,), width="stretch", help="Previous item")
    n1.selectbox("Item", qids, key="nav", format_func=label, label_visibility="collapsed")
    n2.button("▶", on_click=go, args=(1,), width="stretch", help="Next item")
    kkey = f"keep_{e['qid']}"
    if kkey not in ss:
        ss[kkey] = e.get("keep", False)
    e["keep"] = n3.toggle("★ Keep", key=kkey)

    # ---------------- item card ----------------
    if not e.get("item"):
        st.error(f"Generation failed: {e.get('error') or 'no item'}")
        if st.button("Retry this item", type="primary"):
            with st.status("Retrying…") as stt:
                generate([e], stt)
            st.rerun()
        return

    it, rev = e["item"], e.get("review") or {}
    ver = e.get("version", 0)

    def k(n):
        return f"{n}_{e['qid']}_{ver}"

    t = ASSESSMENT_TYPES[tkey]
    st.markdown(
        f'<div class="idrow"><span class="qid">{e["qid"]}</span>{_badge(e.get("status"), e.get("error"))}'
        f'<span class="idf"><b>Expert</b> {html.escape(it.get("sme", ""))}</span>'
        f'<span class="idf"><b>Bloom</b> {html.escape(it.get("bloom_level", ""))}</span>'
        f'<span class="idf"><b>Concept</b> {html.escape(it.get("key_concept", ""))}</span>'
        f'<span class="idf muted">v{ver}</span>'
        f'<div class="objrow" title="{html.escape(it["objective_text"])}"><b>Objective</b> '
        + (f'<a class="cdb" href="{html.escape(link)}" target="_blank">Database ↗</a> '
           if (link := cdb_link(it["objective_text"], it["objective_id"])) else "")
        + f'{html.escape(it["objective_text"])}</div></div>',
        unsafe_allow_html=True)

    with st.expander(f"Blueprint · {it['dimension_of_care']} / {it['physician_activity']} · "
                     f"{'; '.join(it['sciences']) or 'no sciences'}", expanded=False):
        b = st.columns([1, 1, 1.6, 1.4])
        dim = b[0].selectbox("Dimension of Care", v["dimensions"], index=v["dimensions"].index(it["dimension_of_care"]),
                             key=k("dim"))
        act = b[1].selectbox("Physician Activity", v["activities"],
                             index=v["activities"].index(it["physician_activity"]), key=k("act"))
        sci = b[2].multiselect("Clinical & Basic Sciences (max 3)", v["sciences"],
                               default=[s for s in it["sciences"] if s in v["sciences"]], max_selections=3, key=k("sci"))
        roster = sme_options(tkey)
        if it.get("sme") and it["sme"] not in roster:
            roster = roster + [it["sme"]]
        sme = b[3].selectbox("Content expert", roster, index=roster.index(it["sme"]) if it.get("sme") in roster else 0,
                             key=k("sme"))
        st.caption(f"Demographics: {demographics_text(it['demographics'])}")

    # ---- stem + answer side by side
    left, right = st.columns([1.12, 1], gap="medium")
    with left:
        vig = st.text_area("Stem · vignette", it["vignette"], height=200, key=k("vig"))
        lead = st.text_area("Lead-in", it["lead_in"], height=62, key=k("lead"))
    with right:
        if fmt == "mcq":
            opt_a = st.text_input("*A · keyed answer", it["correct_option"], key=k("oa"))
            opts = [st.text_input(f"{L} · distractor", d["text"], key=k(f"o{L}")) for L, d in zip("BCD", it["distractors"])]
            with st.expander("Answer rationales", expanded=True):
                st.markdown(f"<div class='rat'><b>A ✓</b> {html.escape(it.get('correct_rationale', ''))}</div>" +
                            "".join(f"<div class='rat'><b>{L}</b> {html.escape(d.get('why_wrong', ''))}</div>"
                                    for L, d in zip("BCD", it["distractors"])), unsafe_allow_html=True)
        else:
            model = st.text_area("Model answer · reviewer reference (Score 3 exemplar)", it.get("model_answer", ""),
                                 height=288, key=k("model"),
                                 placeholder="No model answer yet. Regenerate the item to create one.")

    if fmt != "mcq":
        r = it["rubric"]
        s1, s2, s3 = st.columns(3, gap="small")
        r1 = s1.text_area("Score 1 · Below expectations", _bullets(r["below"]), height=150, key=k("r1"),
                          help="One bullet per line")
        r2 = s2.text_area("Score 2 · Meets expectations", _bullets(r["meets"]), height=150, key=k("r2"),
                          help="One bullet per line")
        r3 = s3.text_area("Score 3 · Above expectations", _bullets(r["above"]), height=150, key=k("r3"),
                          help="One bullet per line")

    # ---- detect edits
    new = dict(vignette=vig, lead_in=lead, dimension_of_care=dim, physician_activity=act, sciences=sci, sme=sme)
    if fmt == "mcq":
        new.update(correct_option=opt_a, _opts=opts)
        dirty = any(new[x] != it[x] for x in ("vignette", "lead_in", "dimension_of_care", "physician_activity", "sme",
                                             "correct_option")) or sci != it["sciences"] or \
            opts != [d["text"] for d in it["distractors"]]
    else:
        rub = {"below": _unbullet(r1), "meets": _unbullet(r2), "above": _unbullet(r3)}
        new.update(model_answer=model, rubric=rub)
        dirty = any(new[x] != it.get(x) for x in ("vignette", "lead_in", "dimension_of_care", "physician_activity",
                                                 "sme", "model_answer")) or sci != it["sciences"] or rub != it["rubric"]

    def save(rerun_ai: bool):
        opts_new = new.pop("_opts", None)
        it.update(new)
        if opts_new is not None:
            for d, txt in zip(it["distractors"], opts_new):
                d["text"] = txt
        e["checks"] = check_item(it, tkey)
        if rerun_ai:
            with st.spinner("Re-checking with the AI reviewer…"):
                e["checks"], e["blind"], e["review"] = pipeline.assess(get_llm(), run_settings(), it)
        e["status"] = pipeline.final_status(e.get("review"), e["checks"])
        e["version"] = ver + 1
        e.setdefault("edits", 0)
        e["edits"] += 1

    a = st.columns([1.1, 1.5, 1.2, 0.9, 3], vertical_alignment="center", gap="small")
    if a[0].button("Save edits", type="primary", width="stretch", key=f"save_{e['qid']}"):
        if dirty:
            save(False)
        st.rerun()
    if a[1].button("Save & re-check", width="stretch", key=f"saveai_{e['qid']}",
                   help="Saves your edits, then re-runs the blind solve and the independent review."):
        save(True)
        st.rerun()
    with a[2].popover("Regenerate", width="stretch"):
        fb = st.text_area("What should change?", key=k("fb"), height=90,
                          placeholder="Leave blank for a completely new item on the same objective")
        if st.button("Regenerate this item", type="primary", width="stretch", key=k("regen")):
            with st.status(f"Regenerating {e['qid']}…") as stt:
                generate([e], stt, feedback={e["qid"]: fb} if fb.strip() else None)
            st.rerun()
    with a[3].popover("🗑", width="stretch", help="Remove from set"):
        st.write("Remove this item from the set?")
        if st.button("Remove", type="primary", key=k("del")):
            i = qids.index(e["qid"])
            ss.entries = [x for x in entries if x["qid"] != e["qid"]]
            if ss.entries:
                ss.nav_to = ss.entries[min(i, len(ss.entries) - 1)]["qid"]
            st.rerun()
    if dirty:
        a[4].markdown('<span class="unsaved">● Unsaved edits</span>', unsafe_allow_html=True)

    # ---- QA review (collapsed)
    n_major = sum(1 for kk in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws", "edi_issues",
                               "format_issues", "mapping_issues") for i in rev.get(kk, []) if i["severity"] == "major")
    n_issue = sum(len(rev.get(kk, [])) for kk in ("clinical_accuracy", "answer_key_issues", "item_writing_flaws",
                                                   "edi_issues", "format_issues", "mapping_issues")) + len(e.get("checks", []))
    mine = overlaps(e["qid"])
    with st.expander(f"Quality review · {n_issue} note(s){f', {n_major} major' if n_major else ''}"
                     f"{' · ⧉ overlaps another item' if mine else ''} · {rev.get('summary', '')[:100]}", expanded=False):
        for m in mine:
            st.markdown(f"⧉ **Overlap with another item:** {m}")
        q1, q2 = st.columns([1, 1], gap="medium")
        with q1:
            b = e.get("blind") or {}
            if fmt == "mcq":
                if b.get("matched_key") and not b.get("other_defensible_text"):
                    st.success(f"Blind solve matched the key ({b.get('confidence')} confidence).")
                else:
                    st.error(f"Blind solve chose: {b.get('chosen_text')} ({b.get('confidence')} confidence)."
                             + (f" Also defensible: {'; '.join(b['other_defensible_text'])}" if b.get("other_defensible_text") else ""))
            elif b:
                st.markdown("**Blind examiner outline:** " + "; ".join(b.get("expected_key_points", [])))
            ak = rev.get("answer_key", {})
            st.markdown(f"**Answer key:** {'✓ correct' if ak.get('key_correct') else '✗ not confirmed'} · "
                        f"{'✓ sound' if ak.get('single_best_or_rubric_sound') else '✗ needs work'}. {ak.get('comment', '')}")
            st.markdown(f"**Objective alignment:** {rev.get('objective_alignment', '')}")
            st.markdown(f"**Cognitive demand:** {rev.get('cognitive_demand', '')}")
        with q2:
            for kk, lab in (("clinical_accuracy", "Clinical"), ("answer_key_issues", "Answer key"),
                            ("item_writing_flaws", "Item writing"), ("edi_issues", "Equity"),
                            ("format_issues", "Format"), ("mapping_issues", "Mapping")):
                for i in rev.get(kk, []):
                    st.markdown(f"{'🔴' if i['severity'] == 'major' else '🟡'} **{lab}:** {i['issue']}  \n"
                                f"<span class='muted'>Fix: {html.escape(i['fix'])}</span>", unsafe_allow_html=True)
            for c in e.get("checks", []):
                st.markdown(f"{'🔴' if c['severity'] == 'major' else '🟡'} **Rule · {c['check']}:** {c['message']}")
            if not n_issue:
                st.markdown("No issues raised.")
        if rev.get("evidence_records"):
            st.markdown("**Evidence record** (requires clinical verification)")
            st.dataframe(pd.DataFrame(rev["evidence_records"]), hide_index=True, width="stretch")
        if it.get("writer_notes"):
            st.caption(f"Writer notes: {it['writer_notes']}")
