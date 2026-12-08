#!/usr/bin/env python3
"""Work lists for the fact check of what the audit itself adds to the quiz: notes shown to residents, answer keys changed
against the source, and categories changed against the source.

Usage: python3 -I tools/audit_factcheck.py     (run from cytology-quiz/, after audit_apply.py)
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_quiz_data as B  # noqa: E402

A = os.path.join(B.HERE, ".cache", "audit")
PER = 10


def main():
    base, _, _, _ = B.build(audit=False)
    was = {c["id"]: {k: c.get(k) for k in ("reporting_system", "answer_category", "answer_diagnosis", "choices")} for c in base}
    cases, _, _, _ = B.build(audit=True)
    by_id = {c["id"]: c for c in cases}
    ov = json.load(open(os.path.join(B.AUDIT, "overlay.json"), encoding="utf-8"))
    notes = json.load(open(os.path.join(A, "apply_notes.json"), encoding="utf-8"))
    upheld = {}
    for f in glob.glob(os.path.join(A, "shards", "res_*.json")):
        for it in json.load(open(f, encoding="utf-8"))["cases"]:
            upheld[it["record"]["id"]] = [{"field": x["field"], "problem": x["problem"], "second_reviewer_note": x["second_reviewer_note"]} for x in it["confirmed_findings"]
                                          if x["type"] in ("terminology", "discussion", "other", "category", "answer_key", "diagnosis")]

    def ctx(i):
        c = by_id[i]
        return {"id": i, "source": c["source"], "site": c.get("organ_system"), "specimen": c.get("specimen"), "reference_diagnosis": c.get("answer_diagnosis"),
                "diagnosis_as_worded_by_source": c.get("source_wording"), "reporting_system": c.get("reporting_system"), "category": c.get("answer_category"),
                "discussion_start": (c.get("discussion") or "")[:1800], "upheld_review_findings": upheld.get(i, []), "audit_log": ov["cases"].get(i, {}).get("note", "")}

    items = []
    for i, o in ov["cases"].items():
        if i in by_id and o.get("reader_note"):
            items.append({"item": f"note:{i}", "kind": "note", "claim": o["reader_note"], **ctx(i)})
    for i, q, old, new in notes["key_fixes"]:
        if i in by_id:
            oq = was[i]["choices"][q]
            nq = next((x for x in by_id[i].get("choices") or [] if x["question"] == oq["question"] or x["options"] == oq["options"]), None)
            items.append({"item": f"key:{i}:{q}", "kind": "key", "question": oq["question"], "options": (nq or oq)["options"], "key_in_source": old, "key_now": new, **ctx(i)})
    for i, o in ov["cases"].items():
        st = o.get("set", {})
        if i in by_id and st.get("answer_category") and was[i]["answer_category"] in B.ORDER.get(was[i]["reporting_system"], []) \
                and st.get("reporting_system", was[i]["reporting_system"]) == was[i]["reporting_system"] and st["answer_category"] != was[i]["answer_category"]:
            items.append({"item": f"category:{i}", "kind": "category", "category_in_source": was[i]["answer_category"], "category_now": st["answer_category"], **ctx(i)})
    items.sort(key=lambda x: (x["kind"] != "note", x["site"] or "", x["id"]))
    for old in glob.glob(os.path.join(A, "shards", "fact_*.json")):
        os.remove(old)
    names = []
    for n in range(0, len(items), PER):
        name = f"fact_{n // PER + 1:02d}"
        json.dump({"items": items[n:n + PER]}, open(os.path.join(A, "shards", name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        names.append(name)
    kinds = {k: sum(1 for x in items if x["kind"] == k) for k in ("note", "key", "category")}
    print(f"{len(items)} items {kinds} in {len(names)} work lists ({names[0]} .. {names[-1]})")


if __name__ == "__main__":
    main()
