import sys, json
sys.path.insert(0, ".")
from core import pipeline
from core.knowledge import objectives_for, ASSESSMENT_TYPES
from core.export import to_docx, to_xlsx
from core.checks import check_item
from tests.fake_llm import FakeLLM

for t in ASSESSMENT_TYPES:
    llm = FakeLLM(fail_first_review=True)
    st = pipeline.Settings(type_key=t, component_key="MF1 Cardiology", component_label="MF1 Cardiology",
                           sme_default="(MF1) Cardiology", writer_model="w", reviewer_model="r", workers=3)
    pool = objectives_for("MF1 Cardiology")
    objs = pipeline.select_objectives(llm, st, pool, 5)
    slots = pipeline.plan(llm, st, objs, [])
    taken = set()
    entries = [dict(qid=pipeline.new_qid(t, taken), slot=s, item=None, keep=True) for s in slots]
    pipeline.run_many(llm, st, entries, {o["id"]: o for o in objs}, [])
    batch = pipeline.batch_review(llm, st, entries)
    errs = [e["error"] for e in entries if e.get("error")]
    assert not errs, errs
    statuses = [e["status"] for e in entries]
    hist = [len(e["history"]) for e in entries]
    assert all(e["item"]["objective_text"] == next(o for o in objs if o["id"] == e["item"]["objective_id"])["text"] for e in entries)
    d = to_docx(entries, t, "MF1 Cardiology", "x@medportal.ca"); x = to_xlsx(entries, t, "MF1 Cardiology", batch)
    open(f"/tmp/test_{t.replace(' ','_')}.docx","wb").write(d); open(f"/tmp/test_{t.replace(' ','_')}.xlsx","wb").write(x)
    print(t, [e['qid'] for e in entries], statuses, "revisions:", hist, "calls:", llm.usage.calls,
          "rule flags:", sorted({c['check'] for e in entries for c in e['checks']}), "batch:", len(batch['rule_flags']))
