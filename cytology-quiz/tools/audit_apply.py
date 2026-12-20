#!/usr/bin/env python3
"""Turn the audit's review results into the files the build applies.

Reads   .cache/audit/            image list, hygiene checks, review results, resolver decisions
Writes  audit/overlay.json       which images may be shown before the answer, crops, corrected fields, exclusions
                                 (committed: holds no source text beyond short diagnoses and phrases used as cut marks)
        data/_audit/text.json    corrected histories, questions and option lists (source text, so it stays local)
        audit/findings.jsonl     every finding with its second-review verdict, without the quoted evidence
        audit/REPORT.md          summary of the audit and of what was changed

Usage: python3 -I tools/audit_apply.py     (run from cytology-quiz/)
"""
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_quiz_data as B  # noqa: E402

HERE = B.HERE
A = os.path.join(HERE, ".cache", "audit")
RES, SH = os.path.join(A, "results"), os.path.join(A, "shards")
MIN_PX = 300
SHORT = ("answer_diagnosis", "answer_category", "reporting_system", "organ_system", "specimen", "preparation", "stain")   # may be committed
IDENT = re.compile(r"patient[ /](name|data|identif|demograph|study|and hospital)|/patient|printed patient|identifiable patient", re.I)
BAD = re.compile(r"blank|no (diagnostic )?cells|badly out of focus|^out of focus|mostly out of focus|very low resolution|very small low-resolution|^low resolution"
                 r"|duplicate|identical|little diagnostic", re.I)
C = collections.Counter


def results(pattern):
    for f in sorted(glob.glob(os.path.join(RES, pattern))):
        if not f.endswith(".verify.json"):
            yield json.load(open(f, encoding="utf-8"))


def okey(file):
    return B.img_key(file)


def image_decisions(I, by_id, excluded=frozenset()):
    """key -> {"p": pre|post|drop, "k": kind, "why": reason for a drop}"""
    dec = {}
    for d in results("vis_case_[0-9]*.json"):
        for c in d["cases"]:
            for im in c["images"]:
                p, why = im["phase"], im["reason"] if im["phase"] == "drop" else ""
                if IDENT.search(im["overlay_text"] + " " + im["reason"]):
                    p, why = "drop", "patient or hospital identifiers are printed on the image"
                dec[im["key"]] = {"p": p, "k": im["kind"], "why": why}
    for d in results("vis_atlas_[0-9]*.json"):
        for im in d["images"]:
            words = im["overlay"] == "text_label" and re.search(r"[A-Za-z]{4,}", im["overlay_text"])
            if IDENT.search(im["issue"] + " " + im["overlay_text"]):
                p, why = "drop", "patient or hospital identifiers are printed on the image"
            elif BAD.search(im["issue"]):
                p, why = "drop", im["issue"]
            else:
                p, why = ("pre" if im["kind"] in ("cytology", "cell_block") and not words else "post"), ""
            dec[im["key"]] = {"p": p, "k": im["kind"], "why": why}
    hyg = json.load(open(os.path.join(A, "hygiene.json"), encoding="utf-8"))
    for k in hyg["tiny"]:
        if k in I and max(I[k]["width"], I[k]["height"]) < MIN_PX and dec.get(k, {}).get("p") != "drop":
            dec[k] = {"p": "drop", "k": dec.get(k, {}).get("k", "cytology"), "why": f"smaller than {MIN_PX} px"}
    # the same picture in two records: one record keeps it
    ruled = {}
    for d in results("dup_*.json"):
        for g in d["groups"]:
            ruled[tuple(sorted(g["keys"]))] = g
    rich = lambda k: (bool(by_id[I[k]["id"]].get("choices")), len(by_id[I[k]["id"]].get("discussion") or "") + len(I[k].get("caption") or ""))
    open_groups = []
    for g in hyg["duplicate_groups"]:
        g = [k for k in g if k in I and I[k]["id"] in by_id]
        if len({I[k]["id"] for k in g}) < 2:
            continue
        r = ruled.get(tuple(sorted(g)))
        live = [k for k in g if I[k]["id"] not in excluded and I[k]["id"] not in (r or {}).get("wrong", []) and dec.get(k, {}).get("p") != "drop"]
        if r and not r["keep"]:
            keep = []                          # the picture fits neither record
        elif r and r["keep"] in live:
            keep = [r["keep"]]
        elif live:
            keep = [max(live, key=rich)]       # the record with the source's own question, else the fuller text
            if not r and len({B._plain(by_id[I[k]["id"]].get("answer_diagnosis") or "") for k in g}) > 1:
                open_groups.append(g)
        else:
            keep = []
        for k in g:
            if k not in keep and dec.get(k, {}).get("p") != "drop":
                dec[k] = {"p": "drop", "k": dec.get(k, {}).get("k", "cytology"), "why": "the same picture is used by another record" + (": " + r["note"] if r and r.get("note") else "")}
    return dec, open_groups


def crop_entries(I, dec):
    chk = {}
    for d in results("vis_atlas_c*.json"):
        for im in d["images"]:
            chk[im["key"]] = im
    out, stat = collections.defaultdict(list), C()
    for cr in json.load(open(os.path.join(A, "crops.json"), encoding="utf-8")):
        v = chk.get(cr["key"])
        if not v:
            stat["not checked"] += 1
        elif v["issue"]:
            stat["rejected: " + v["issue"]] += 1
        elif v["kind"] not in ("cytology", "cell_block"):
            stat["rejected: " + v["kind"]] += 1
        elif v["overlay"] == "text_label":
            stat["rejected: printed text"] += 1
        else:
            stat["used"] += 1
            out[okey(cr["parent_file"])].append({"n": int(cr["key"].rsplit("_p", 1)[1]), "box": cr["box"], "k": v["kind"], "f": okey(cr["file"])})
    return dict(out), stat


def rules_on_dx_q(x, c):
    """Is a review's diagnosis_question a ruling? A position always is. -1 is the form's default, so it rules only where the review worked
    on the record's questions (fixed, dropped, restored or withheld them); a review of the answer's wording alone leaves the build's own
    rule in force (basel-urine-49: -1 there made its tier question score unlike the same question in the other Basel urine cases)."""
    return x["diagnosis_question"] >= 0 or bool(x["add_choices"]) or bool(c.get("choices") and (x["choices"] or x["hide_question"]))


def case_decisions(by_id):
    over, text, stat, log, keyfix = {}, {}, C(), [], []
    for d in results("res_*.json"):
        for x in d["cases"]:
            c = by_id.get(x["id"])
            if not c:
                continue
            o, t = {}, {}
            if x["exclude"]:
                o["exclude"] = x["exclude"]
                stat["records excluded"] += 1
            st = {k: v for k, v in x["set"].items() if (v or "") != (c.get("clinical_history" if k == "clinical_history" else k) or "")}
            short = {k: v for k, v in st.items() if k in SHORT}
            long = {k: v for k, v in st.items() if k not in SHORT}
            if short:
                o["set"] = short
            if long:
                t["set"] = long
            for k in st:
                stat["field corrected: " + k] += 1
            if x["accept"] or "answer_category" in st:
                o["accept"] = x["accept"]
            for k in ("category_inferred", "hide_history", "hide_question"):
                if x[k]:
                    o[k] = True
                    stat[k] += 1
            if x["cut_history"]:
                o["cut_history"] = x["cut_history"]
                stat["history sentences withheld"] += 1
            fixes, tfix = [], []
            for fx in x["choices"]:
                if fx.get("drop"):
                    fixes.append({"q": fx["q"], "drop": True})
                    stat["source questions dropped"] += 1
                    continue
                e = {"q": fx["q"]}
                if "answer" in fx:
                    e["answer"] = fx["answer"]
                    was = (c.get("choices") or [])[fx["q"]]["answer"] if fx["q"] < len(c.get("choices") or []) else None
                    if was is not None and sorted(was) != sorted(fx["answer"]):
                        stat["answer keys corrected"] += 1
                        keyfix.append((x["id"], fx["q"], was, fx["answer"]))
                if "options" in fx or "question" in fx:
                    e["needs_text"] = True
                    tfix.append({"q": fx["q"], **{k: fx[k] for k in ("question", "options") if k in fx}})
                    stat["source questions repaired"] += 1
                fixes.append(e)
            if fixes:
                o["choices"] = fixes
            if tfix:
                t["choices"] = tfix
            if x["add_choices"]:
                t["add_choices"] = x["add_choices"]
                stat["source questions restored"] += len(x["add_choices"])
            if rules_on_dx_q(x, c):
                o["dx_q"] = x["diagnosis_question"]
            if x["reader_note"]:
                o["reader_note"] = x["reader_note"]
                stat["audit notes for the reader"] += 1
            if x["note"]:
                o["note"] = x["note"]
            if o:
                over[x["id"]] = o
            if t:
                text[x["id"]] = t
            log.append(x)
    return over, text, stat, log, keyfix


def row_decisions():
    defs = {}
    for f in glob.glob(os.path.join(SH, "row_*.json")):
        for r in json.load(open(f, encoding="utf-8"))["rows"]:
            defs[r["row"]] = r
    rows, stat = [], C()
    for d in results("row_*.json"):
        for x in d["rows"]:
            r = defs.get(x["row"])
            stat["rows " + x["verdict"]] += 1
            if not r or x["verdict"] == "rejected":
                continue
            e = {"source": r["source"], "system": r["reporting_system"], "raw": r["category_as_in_source"], "dx": r["diagnosis"]}
            if x["exclude"]:
                e["exclude"] = x["exclude"]
                stat["records excluded (atlas rows)"] += r["n_records"]
            st = {k: v for k, v in x["set"].items() if k in SHORT}
            if st:
                e["set"] = st
                for k in st:
                    stat["atlas rows corrected: " + k] += 1
            if x["accept"] or "answer_category" in st:
                e["accept"] = x["accept"]
            if x["category_inferred"]:
                e["category_inferred"] = True
            if x["note"]:
                e["note"] = x["note"]
            if len(e) > 4:
                rows.append(e)
    rows.sort(key=lambda e: (e["source"], e["system"] or "", e["raw"] or "", e["dx"] or ""))
    return rows, stat


def findings_export(by_id):
    ver = {}
    for f in glob.glob(os.path.join(RES, "*.verify.json")):
        for v in json.load(open(f, encoding="utf-8"))["verdicts"]:
            ver[(v["id"], v["n"])] = v
    out, ext = [], []
    for pat in ("acc_*.json", "spot_*.json"):
        for d in results(pat):
            for c in d["cases"]:
                src = (by_id.get(c["id"]) or {}).get("source")
                for q in c.get("verify_externally") or []:
                    ext.append({"id": c["id"], "source": src, "question": q})
                for n, x in enumerate(c["findings"]):
                    v = ver.get((c["id"], n))
                    textual = x["field"].split("[")[0] in ("clinical_history", "question", "discussion", "choices", "image_captions")
                    out.append({"id": c["id"], "source": src, "field": x["field"], "type": x["type"], "severity": x["severity"], "problem": x["problem"],
                                "suggested": "" if textual else x["suggested_value"][:200],
                                "second_review": v["verdict"] if v else "not re-checked (low severity)", "second_review_note": v["note"] if v else ""})
    return out, ext


def main():
    cases = B.scraped()
    by_id = {c["id"]: c for c in cases}
    I = {}
    for line in open(os.path.join(A, "images.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        I[r["key"]] = r

    case_ov, text, cstat, log, keyfix = case_decisions(by_id)
    rows, rstat = row_decisions()
    row_ex = {(r["source"], r["system"], r["raw"], r["dx"]) for r in rows if r.get("exclude")}
    excluded = {i for i, o in case_ov.items() if o.get("exclude")} | {
        c["id"] for c in cases if (c["source"], c.get("reporting_system"), c.get("answer_category_raw"), c.get("answer_diagnosis")) in row_ex}
    dec, open_groups = image_decisions(I, by_id, excluded)
    crops, crop_stat = crop_entries(I, dec)
    images = {}
    for k, v in dec.items():
        if k in I and not (v["p"] == "pre" and v["k"] == "cytology"):
            e = {"p": v["p"], "k": v["k"]}
            if v["p"] == "pre":
                del e["p"]
            if v["why"]:
                e["why"] = v["why"]
            images[okey(I[k]["file"])] = e
    # hand-made rulings
    man = B.read_json(os.path.join(B.AUDIT, "manual.json"), {})
    for k, v in man.get("images", {}).items():
        images[k] = v
    for k in man.get("no_crops", []):
        crops.pop(k, None)
    for i, m in man.get("cases", {}).items():
        o = case_ov.setdefault(i, {})
        for k, v in m.items():
            if k == "set":
                o["set"] = {**o.get("set", {}), **v}
            elif k == "note_add":
                o["note"] = (o.get("note", "") + " " + v).strip()
            else:
                o[k] = v

    # the fact check of what the audit itself adds: notes for the reader, changed keys, changed categories
    fact = {}
    for d in results("fact_*.json"):
        for v in d["items"]:
            fact[v["item"]] = v
    fstat, pending = C(), []
    for i, o in case_ov.items():
        if not o.get("reader_note"):
            continue
        v = fact.get("note:" + i)
        txt = o.pop("reader_note")
        if v is None:
            fstat["notes not checked (record not in the quiz)"] += 1
        elif v["verdict"] == "drop":
            fstat["notes dropped"] += 1
        else:
            txt = v["text"] if v["verdict"] == "revise" else txt
            fstat["notes reworded" if v["verdict"] == "revise" else "notes kept as written"] += 1
            if v["confidence"] == "high":
                o["reader_note"] = txt
            else:
                o["reader_note_pending"] = txt          # not shown until someone confirms it
                fstat["notes held back until confirmed"] += 1
                pending.append({"id": i, "kind": "note", "question": v["ask"], "now": "Note written but not shown to residents: " + txt, "basis": v["basis"]})
    for i, q, was, now in keyfix:
        v = fact.get(f"key:{i}:{q}")
        fx = next((x for x in case_ov.get(i, {}).get("choices", []) if x["q"] == q), None)
        if not v or not fx:
            continue
        both = sorted(set(was) | set(now))
        if v["verdict"] == "drop":
            fx["answer"], what = was, "the source's key was restored"
        elif v["verdict"] == "revise":
            fx["answer"], what = sorted(v["text"].split(",")), "the fact checker's key is used"
        elif v["confidence"] == "high":
            what = "the corrected key is used"
        else:
            fx["answer"], what = both, "both the source's and the corrected answer are accepted"
        fstat["answer keys: " + what] += 1
        if v["confidence"] != "high":
            pending.append({"id": i, "kind": "answer key", "question": v["ask"], "now": f"Question {q + 1}: source key {'/'.join(was)}, audit proposed {'/'.join(now)}; {what}.", "basis": v["basis"]})
    for item, v in fact.items():
        if not item.startswith("category:"):
            continue
        i = item.split(":", 1)[1]
        o, was = case_ov.get(i, {}), by_id[i].get("answer_category")
        if v["verdict"] == "drop":
            o.get("set", {}).pop("answer_category", None)
            what = "the source's category was restored"
        elif v["confidence"] == "high":
            what = "the corrected category is used"
        else:
            o["accept"] = sorted(set(o.get("accept", [])) | {was})
            what = "the corrected category is keyed and the source's is also accepted"
        fstat["categories: " + what] += 1
        if v["confidence"] != "high":
            pending.append({"id": i, "kind": "category", "question": v["ask"], "now": f"Source category {was!r}, audit proposed {o.get('set', {}).get('answer_category')!r}; {what}.", "basis": v["basis"]})

    # evidence from outside (audit/evidence.json: a clinical evidence tool, a pathologist) settles what the fact check left open
    ev, settled = B.read_json(os.path.join(B.AUDIT, "evidence.json"), {}), []
    for item, e in ev.get("items", {}).items():
        kind, i, *q = item.split(":")
        o = case_ov.get(i)
        if o is None or kind not in ("note", "key", "category"):
            continue
        if kind == "note":
            was = o.get("reader_note_pending") or o.get("reader_note")
            if e.get("show"):
                o.pop("reader_note_pending", None)
                o["reader_note"] = e.get("text") or was
                what = "note shown" + (", written for this ruling" if not was else ", reworded" if e.get("text") and e["text"] != was else " as written")
            else:
                if o.pop("reader_note", None):
                    o["reader_note_pending"] = was
                what = "note not shown"
        elif kind == "key":
            fx = next((x for x in o.get("choices", []) if x["q"] == int(q[0])), None)
            if not fx:
                continue
            fx["answer"] = sorted(e["answer"])
            what = f"question {int(q[0]) + 1}: key {'/'.join(fx['answer'])}"
        else:
            o["accept"] = sorted(e.get("accept", []))
            what = f"category {o.get('set', {}).get('answer_category') or by_id[i].get('answer_category')}" + (f", {', '.join(o['accept'])} also accepted" if o["accept"] else ", no other accepted")
        name = {"note": "note", "key": "answer key", "category": "category"}[kind]
        pending[:] = [p for p in pending if not (p["id"] == i and p["kind"] == name and (kind != "key" or p["now"].startswith(f"Question {int(q[0]) + 1}:")))]
        fstat["settled with evidence from outside"] += 1
        settled.append({"item": item, "id": i, "kind": name, "decision": what, "why": e.get("why", ""), "sources": e.get("sources", "")})

    # leaks the image reviewers called decisive but the resolver left alone: listed for a manual look
    undecided = []
    for d in results("vis_case_[0-9]*.json"):
        for c in d["cases"]:
            o, rec = case_ov.get(c["id"], {}), by_id.get(c["id"])
            if not rec or o.get("exclude"):
                continue
            if c["history_leak"] == "gives_answer" and not (o.get("hide_history") or o.get("cut_history") or "clinical_history" in text.get(c["id"], {}).get("set", {})):
                undecided.append((c["id"], "history", c["history_leak_quote"]))
            if c["question_leak"] == "gives_answer" and not rec.get("choices") and not (o.get("hide_question") or "question" in text.get(c["id"], {}).get("set", {})):
                undecided.append((c["id"], "question", c["question_leak_quote"]))

    os.makedirs(B.AUDIT, exist_ok=True)
    os.makedirs(os.path.join(B.DATA, "_audit"), exist_ok=True)
    ov = {"images": dict(sorted(images.items())), "crops": dict(sorted(crops.items())), "rows": rows, "cases": dict(sorted(case_ov.items()))}
    with open(os.path.join(B.AUDIT, "overlay.json"), "w", encoding="utf-8") as fh:
        fh.write("{\n")
        for n, (sec, val) in enumerate(ov.items()):
            if isinstance(val, dict):
                body = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in val.items())
                fh.write(f' "{sec}": {{\n{body}\n }}')
            else:
                body = ",\n".join("  " + json.dumps(v, ensure_ascii=False) for v in val)
                fh.write(f' "{sec}": [\n{body}\n ]')
            fh.write(",\n" if n < len(ov) - 1 else "\n")
        fh.write("}\n")
    json.dump(text, open(os.path.join(B.DATA, "_audit", "text.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    finds, ext = findings_export(by_id)
    with open(os.path.join(B.AUDIT, "findings.jsonl"), "w", encoding="utf-8") as fh:
        for x in finds:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    json.dump({"external_questions": ext, "undecided_leaks": undecided, "open_duplicate_groups": open_groups, "key_fixes": keyfix, "pending": pending,
               "settled": settled, "evidence_source": ev.get("source", ""), "evidence_caveat": ev.get("not_confirmed_against_primary_text", "")},
              open(os.path.join(A, "apply_notes.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    stats = {"images": {"phase": C(v["p"] for v in dec.values()), "kind": C(v["k"] for v in dec.values()),
                        "kind_by_phase": C(f'{v["k"]} / {v["p"]}' for v in dec.values()),
                        "dropped": C(re.sub(r": .*|\(.*", "", v["why"]).strip() if v["why"].startswith(("the same", "smaller", "patient")) else "judged unusable by the image reviewer"
                                     for v in dec.values() if v["p"] == "drop")},
             "crops": crop_stat, "cases": cstat, "rows": rstat, "fact_check": fstat,
             "findings": {"severity": C(x["severity"] for x in finds), "type": C(x["type"] for x in finds),
                          "second_review": C(x["second_review"] for x in finds if x["severity"] != "low"),
                          "by_source": {s: dict(C(x["severity"] for x in finds if x["source"] == s)) for s in sorted({x["source"] for x in finds if x["source"]})}},
             "n_reviewed_records": len(log), "n_external_questions": len(ext)}
    json.dump(stats, open(os.path.join(A, "apply_stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"overlay: {len(images)} image rulings, {sum(len(v) for v in crops.values())} crops of {len(crops)} figures, {len(rows)} atlas rows, {len(case_ov)} records")
    print("images:", dict(stats["images"]["phase"]), "| dropped:", dict(stats["images"]["dropped"]))
    print("crops:", dict(crop_stat))
    print("records:", dict(cstat))
    print("rows:", dict(rstat))
    print("fact check:", dict(fstat))
    print(f"text.json: {len(text)} records | findings: {len(finds)} | external questions: {len(ext)}")
    print(f"decisive leaks left alone by the resolver: {len(undecided)} | duplicate groups with conflicting diagnoses and no ruling: {len(open_groups)}")


if __name__ == "__main__":
    main()
