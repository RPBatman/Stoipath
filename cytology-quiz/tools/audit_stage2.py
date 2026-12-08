#!/usr/bin/env python3
"""Second stage of the audit: work lists that turn reviewed findings into decisions the build can apply.

  res_NN   one decision per record: every accuracy finding the second reviewer upheld, the unverified
           minor findings, and the image reviewers' notes on leaks, for the case-based sources and the
           atlas spot checks
  row_NN   one decision per atlas row flagged by the category-mapping review (a row is every record of a
           source that shares reporting system, category and diagnosis)

Usage: python3 -I tools/audit_stage2.py     (run from cytology-quiz/)
"""
import collections
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_quiz_data as B  # noqa: E402

HERE = B.HERE
A = os.path.join(HERE, ".cache", "audit")
RES, SH = os.path.join(A, "results"), os.path.join(A, "shards")
PER_RES, PER_ROW = 12, 40
REKEY = {"Papanicolaou Society (pancreaticobiliary)": "WHO pancreaticobiliary cytology", "Papanicolaou Society (respiratory)": "WHO lung cytology"}


def trunc(s, n):
    return s if not s or len(s) <= n else s[:n] + " […]"


def asked(c):
    """The category and further accepted categories as the page asks them. scraped() leaves them as the source gives them (the rulings
    refer to those), but a reviewer must see what residents are asked: no category question for a source's own scheme (basel-urine-01)."""
    t = {k: c.get(k) for k in ("id", "reporting_system", "answer_category", "accept")}
    B.tidy_category(t)
    return t["answer_category"], t["accept"]


def work_record(c):
    """A record as the reviewers' work list shows it."""
    rec = {k: c.get(k) for k in ("id", "source", "source_url", "title", "organ_system", "reporting_system", "answer_category", "answer_category_raw", "accept",
                                 "answer_diagnosis", "specimen", "preparation", "stain", "clinical_history", "question", "choices")}
    rec["answer_category"], rec["accept"] = asked(c)
    rec["discussion"] = trunc(c.get("discussion"), 2500)
    rec["image_captions"] = [trunc(im.get("caption"), 240) for im in c["images"]]
    return rec


def main():
    cases = B.scraped()
    by_id = {c["id"]: c for c in cases}
    ver = {}
    for f in glob.glob(os.path.join(RES, "*.verify.json")):
        for v in json.load(open(f, encoding="utf-8"))["verdicts"]:
            ver[(v["id"], v["n"])] = v
    vis = {}
    for f in glob.glob(os.path.join(RES, "vis_case_[0-9]*.json")):
        for c in json.load(open(f, encoding="utf-8"))["cases"]:
            vis[c["id"]] = c
    src_files = {}
    for f in glob.glob(os.path.join(SH, "acc_*.json")) + glob.glob(os.path.join(SH, "spot_*.json")):
        d = json.load(open(f, encoding="utf-8"))
        for c in d["cases"]:
            rec = c.get("record", c)
            src_files[rec["id"]] = {"saved_source_files": c.get("saved_source_files", []), "saved_source_folder": d.get("saved_source_folder")}

    todo = collections.OrderedDict()
    missing_verdict = 0
    for f in sorted(glob.glob(os.path.join(RES, "acc_*.json"))) + sorted(glob.glob(os.path.join(RES, "spot_*.json"))):
        if f.endswith(".verify.json"):
            continue
        for c in json.load(open(f, encoding="utf-8"))["cases"]:
            if c["id"] not in by_id:
                continue
            conf, minor = [], []
            for n, x in enumerate(c["findings"]):
                if x["severity"] in ("high", "medium"):
                    v = ver.get((c["id"], n))
                    if v is None:
                        missing_verdict += 1
                    elif v["verdict"] != "rejected":
                        conf.append({"field": x["field"], "type": x["type"], "severity": x["severity"], "problem": x["problem"], "evidence": trunc(x["evidence"], 500),
                                     "first_reviewer_value": x["suggested_value"], "second_reviewer": v["verdict"], "second_reviewer_value": v["final_value"], "second_reviewer_note": v["note"]})
                else:
                    minor.append({"field": x["field"], "type": x["type"], "problem": x["problem"], "suggested_value": x["suggested_value"]})
            todo[c["id"]] = {"confirmed_findings": conf, "unverified_minor_findings": minor}
    for i, v in vis.items():
        if i in by_id and i not in todo:
            todo[i] = {"confirmed_findings": [], "unverified_minor_findings": []}

    items = []
    for i, t in todo.items():
        c, v = by_id[i], vis.get(i)
        rekey = REKEY.get(c.get("reporting_system"))
        img = None
        if v:
            img = {"history_leak": v["history_leak"], "history_leak_quote": v["history_leak_quote"], "question_leak": v["question_leak"],
                   "question_leak_quote": v["question_leak_quote"], "diagnosis_question_index": v["dx_choice"], "notes": v["notes"]}
        if not (t["confirmed_findings"] or t["unverified_minor_findings"] or rekey or (img and (img["notes"] or "gives_answer" in (img["history_leak"], img["question_leak"])))):
            continue
        items.append({"record": work_record(c), **src_files.get(i, {}), **t, "image_review": img, "rekey_to": rekey})
    for old in glob.glob(os.path.join(SH, "res_*.json")) + glob.glob(os.path.join(SH, "row_*.json")):
        os.remove(old)
    items.sort(key=lambda it: (it["record"]["source"], it["record"]["id"]))
    names = []
    for n in range(0, len(items), PER_RES):
        name = f"res_{n // PER_RES + 1:02d}"
        json.dump({"cases": items[n:n + PER_RES]}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        names.append(name)
    print(f"{len(items)} records in {len(names)} work lists ({names[0]} .. {names[-1]}); findings still without a second review: {missing_verdict}")

    # atlas rows
    members = collections.defaultdict(list)
    for c in cases:
        members[(c["source"], c.get("reporting_system"), c.get("answer_category_raw"), c.get("answer_diagnosis"))].append(c)
    rows = []
    for f in sorted(glob.glob(os.path.join(RES, "map_*.json"))):
        for p in json.load(open(f, encoding="utf-8"))["problems"]:
            key = (p.get("source"), B.SYSTEM_ALIAS.get(p.get("reporting_system"), p.get("reporting_system")), p.get("category_as_in_source"), p.get("diagnosis"))
            ms = members.get(key)
            if not ms:
                continue
            ex, now = ms[:2], asked(ms[0])
            rows.append({"source": key[0], "reporting_system": key[1], "category_as_in_source": key[2], "category_now": now[0], "also_accepted_now": now[1],
                         "diagnosis": key[3], "n_records": len(ms), "organ_system": ms[0].get("organ_system"), "specimen": ms[0].get("specimen"),
                         "first_review": {k: p.get(k) for k in ("severity", "problem", "suggested_category", "suggested_diagnosis")},
                         "examples": [{"id": c["id"], "image_files": [os.path.join(HERE, im["file"]) for im in c["images"][:4]],
                                       "captions": [trunc(im.get("caption"), 400) for im in c["images"][:4]], "discussion": trunc(c.get("discussion"), 700),
                                       "clinical_history": trunc(c.get("clinical_history"), 300), "source_url": c.get("source_url")} for c in ex]})
    seen, uniq = set(), []
    for r in rows:
        k = (r["source"], r["reporting_system"], r["category_as_in_source"], r["diagnosis"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    rnames = []
    for n in range(0, len(uniq), PER_ROW):
        name = f"row_{n // PER_ROW + 1:02d}"
        chunk = [{"row": n + j, **r} for j, r in enumerate(uniq[n:n + PER_ROW])]
        json.dump({"rows": chunk}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        rnames.append(name)
    print(f"{len(uniq)} atlas rows covering {sum(r['n_records'] for r in uniq)} records in {len(rnames)} work lists ({rnames[0]} .. {rnames[-1]})")


if __name__ == "__main__":
    main()
