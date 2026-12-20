#!/usr/bin/env python3
"""Validate a review agent's result file against its work list. Prints OK or the problems; exit code 0/1.

Usage: python3 -I tools/audit_check_result.py SHARD [--verify]
  SHARD is a name such as vis_atlas_03, vis_case_12, acc_045, map_02, spot_01, pan_04, res_10, row_03 or code_logic.
  Results live in .cache/audit/results/SHARD.json (second-reviewer verdicts in SHARD.verify.json).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # the tools import each other, also under python3 -I
A = os.path.join(HERE, ".cache", "audit")
KIND = {"cytology", "cell_block", "histology", "ihc_special", "radiology", "gross_clinical", "diagram_text", "composite_mixed", "other"}
STAIN = {"pap", "romanowsky", "he", "ihc", "special", "other", "na"}
OVERLAY = {"none", "marks", "text_label"}
PHASE = {"pre", "post", "drop"}
LEAK = {"none", "narrows", "gives_answer"}
SEV = {"high", "medium", "low"}
VERDICT = {"confirmed", "rejected", "modified"}
NOTES = []


def need(d, fields, where, errs):
    for f, ok in fields.items():
        if f not in d:
            errs.append(f"{where}: missing field '{f}'")
        elif not ok(d[f]):
            errs.append(f"{where}: bad value for '{f}': {str(d[f])[:60]!r}")


IMG = {"key": lambda v: isinstance(v, str), "kind": KIND.__contains__, "stain": STAIN.__contains__, "overlay": OVERLAY.__contains__,
       "overlay_text": lambda v: isinstance(v, str)}
FINDING = {"field": lambda v: isinstance(v, str), "type": lambda v: isinstance(v, str), "severity": SEV.__contains__,
           "problem": lambda v: isinstance(v, str) and v, "evidence": lambda v: isinstance(v, str), "suggested_value": lambda v: isinstance(v, str)}


def check_keys(got, want, what, errs):
    got, want = list(got), list(want)
    miss, extra = [k for k in want if k not in set(got)], [k for k in got if k not in set(want)]
    if miss:
        errs.append(f"{len(miss)} {what} missing, e.g. {miss[:5]}")
    if extra:
        errs.append(f"{len(extra)} unknown {what}, e.g. {extra[:5]}")
    if len(got) != len(set(got)):
        errs.append(f"duplicate {what}")


SET_KEYS = {"answer_diagnosis", "answer_category", "reporting_system", "organ_system", "specimen", "preparation", "stain", "clinical_history", "question"}


def _norm(t):
    import re
    return re.sub(r"\s+", " ", t or "").strip().strip(".").lower()


def check_set(d, rec, where, errs, allowed=SET_KEYS):
    """Validate a 'set' object and the category fields that go with it. Returns the reporting system after the change."""
    import build_quiz_data as B
    st = d.get("set")
    if not isinstance(st, dict):
        errs.append(f"{where}: 'set' must be an object (use {{}} for no change)")
        return rec.get("reporting_system")
    for k, v in st.items():
        if k not in allowed:
            errs.append(f"{where}: 'set' may not contain '{k}' (allowed: {sorted(allowed)})")
        elif not isinstance(v, str):
            errs.append(f"{where}: set.{k} must be a string (\"\" clears the field)")
    system = st.get("reporting_system", rec.get("reporting_system")) or None
    if st.get("reporting_system") and st["reporting_system"] not in B.ORDER:
        errs.append(f"{where}: set.reporting_system {st['reporting_system']!r} is not one of {sorted(B.ORDER)}")
        return system
    cat = st.get("answer_category")
    if cat:
        if not system:
            errs.append(f"{where}: set.answer_category needs a reporting system (set.reporting_system)")
        elif cat not in B.ORDER.get(system, []):
            errs.append(f"{where}: set.answer_category {cat!r} is not an option of {system}: {B.ORDER.get(system)}")
    elif "reporting_system" in st and st["reporting_system"] and st["reporting_system"] != rec.get("reporting_system") and rec.get("answer_category") and "answer_category" not in st:
        errs.append(f"{where}: reporting_system changes, so set.answer_category must give the category under the new system")
    if st.get("organ_system") and st["organ_system"] not in B.ORGANS:
        errs.append(f"{where}: set.organ_system {st['organ_system']!r} is not one of {B.ORGANS}")
    acc = d.get("accept")
    if not isinstance(acc, list) or any(not isinstance(a, str) for a in acc):
        errs.append(f"{where}: 'accept' must be a list of category names (may be empty)")
    else:
        for a in acc:
            if a not in B.ORDER.get(system, []):
                errs.append(f"{where}: accept {a!r} is not an option of {system}")
    if not isinstance(d.get("category_inferred"), bool):
        errs.append(f"{where}: 'category_inferred' must be true or false")
    return system


def check_letters(ans, n, where, errs):
    if not (isinstance(ans, list) and ans and all(isinstance(a, str) and len(a) == 1 and a in "ABCDEFGHIJKLMNOP"[:n] for a in ans)):
        errs.append(f"{where}: answer must be a list of option letters within A-{'ABCDEFGHIJKLMNOP'[n - 1]}, got {ans!r}")


def check_decisions(res, shard, errs):
    recs = {c["record"]["id"]: c["record"] for c in shard["cases"]}
    check_keys([c.get("id") for c in res.get("cases", [])], list(recs), "case ids", errs)
    for d in res.get("cases", []):
        rec = recs.get(d.get("id"))
        if rec is None:
            continue
        w = d["id"]
        need(d, {"exclude": lambda v: isinstance(v, str), "hide_history": lambda v: isinstance(v, bool), "hide_question": lambda v: isinstance(v, bool),
                 "cut_history": lambda v: isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v),
                 "choices": lambda v: isinstance(v, list), "add_choices": lambda v: isinstance(v, list),
                 "diagnosis_question": lambda v: isinstance(v, int), "note": lambda v: isinstance(v, str),
                 "reader_note": lambda v: isinstance(v, str) and len(v) <= 500}, w, errs)
        check_set(d, rec, w, errs)
        hist = _norm((d.get("set") or {}).get("clinical_history") or rec.get("clinical_history"))
        for q in d.get("cut_history") or []:
            if isinstance(q, str) and _norm(q) not in hist:
                errs.append(f"{w}: cut_history phrase not found word for word in the clinical history: {q[:70]!r}")
        nq = len(rec.get("choices") or [])
        kept = nq
        for fx in d.get("choices") if isinstance(d.get("choices"), list) else []:
            if not isinstance(fx, dict) or not isinstance(fx.get("q"), int) or not 0 <= fx["q"] < nq:
                errs.append(f"{w}: choices entry needs 'q' = position of an existing question (0..{nq - 1}): {str(fx)[:80]}")
                continue
            if fx.get("drop") is True:
                kept -= 1
                continue
            opts = fx.get("options", rec["choices"][fx["q"]]["options"])
            if not (isinstance(opts, list) and len(opts) >= 2 and all(isinstance(o, str) for o in opts)):
                errs.append(f"{w}: choices[{fx['q']}].options must be a list of at least 2 strings")
                continue
            if "answer" in fx or "options" in fx:
                check_letters(fx.get("answer", rec["choices"][fx["q"]]["answer"]), len(opts), f"{w} choices[{fx['q']}]", errs)
        for n, q in enumerate(d.get("add_choices") if isinstance(d.get("add_choices"), list) else []):
            if not (isinstance(q, dict) and isinstance(q.get("question"), str) and isinstance(q.get("options"), list) and len(q["options"]) >= 2):
                errs.append(f"{w}: add_choices[{n}] needs question, options (2 or more) and answer")
            else:
                check_letters(q.get("answer"), len(q["options"]), f"{w} add_choices[{n}]", errs)
        total = nq + len(d.get("add_choices") or [])
        if isinstance(d.get("diagnosis_question"), int) and not -1 <= d["diagnosis_question"] < total:
            errs.append(f"{w}: diagnosis_question must be -1 or a position in the question list after add_choices (0..{total - 1})")


def check_rows(res, shard, errs):
    rows = {r["row"]: r for r in shard["rows"]}
    check_keys([r.get("row") for r in res.get("rows", [])], list(rows), "rows", errs)
    for d in res.get("rows", []):
        r = rows.get(d.get("row"))
        if r is None:
            continue
        w = f"row {d['row']}"
        need(d, {"verdict": VERDICT.__contains__, "exclude": lambda v: isinstance(v, str), "note": lambda v: isinstance(v, str)}, w, errs)
        check_set(d, {"reporting_system": r["reporting_system"], "answer_category": r["category_now"]}, w, errs,
                  allowed={"answer_diagnosis", "answer_category", "reporting_system", "organ_system", "specimen", "stain", "preparation"})


def main():
    name, verify = sys.argv[1], "--verify" in sys.argv
    errs = []
    rp = os.path.join(A, "results", name + (".verify" if verify else "") + ".json")
    try:
        res = json.load(open(rp, encoding="utf-8"))
    except Exception as e:
        print(f"cannot read {rp}: {e}")
        return 1
    shard = json.load(open(os.path.join(A, "shards", name + ".json"), encoding="utf-8")) if not name.startswith("code_") else {}
    if verify:
        first = json.load(open(os.path.join(A, "results", name + ".json"), encoding="utf-8"))
        want = [(c["id"], n) for c in first.get("cases", []) for n, f in enumerate(c.get("findings", [])) if f["severity"] in ("high", "medium")]
        got = []
        for v in res.get("verdicts", []):
            need(v, {"id": lambda x: isinstance(x, str), "n": lambda x: isinstance(x, int), "verdict": VERDICT.__contains__,
                     "final_value": lambda x: isinstance(x, str), "note": lambda x: isinstance(x, str)}, f"verdict {v.get('id')}", errs)
            got.append((v.get("id"), v.get("n")))
        check_keys(got, want, "verdicts (id, n)", errs)
    elif name.startswith(("key_", "keyx_", "kfix_")):
        import re
        import dxmatch as M
        kf = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audit", "dx_keys.json")
        if os.path.exists(kf):                                    # mark as the page does: a word of any answer key is never read as a misspelling
            M.set_vocab(M.vocab_of(list(json.load(open(kf, encoding="utf-8")).values()) + list(res.get("rows", []))))
        rows = {r["sig"]: r for r in shard["rows"]}
        GENERIC = {"carcinoma", "tumor", "tumour", "neoplasm", "malignant", "malignancy", "benign", "lesion", "cell", "cells", "positive", "negative", "atypical", "cancer", "mass", "normal"}
        for k in res.get("rows", []):
            r = rows.get(k.get("sig"))
            w = f"row {k.get('sig')} ({(r or {}).get('diagnosis', '?')[:50]!r})"
            if not r:
                continue
            ok_alts = lambda v: isinstance(v, list) and all(isinstance(a, list) and a and all(isinstance(t, str) and t.strip("!| ") for t in a) for a in v)
            if not ok_alts(k.get("f")) or not k.get("f"):
                errs.append(f"{w}: 'f' must be a non-empty list of alternatives, each a non-empty list of term strings")
                continue
            if not ok_alts(k.get("p", [])):
                errs.append(f"{w}: 'p' must be a list of alternatives (may be empty)")
                continue
            if any(all(t.startswith("!") for t in a) for a in k["f"] + k.get("p", [])):
                errs.append(f"{w}: an alternative cannot consist of excluded (!) terms only")
            if name.startswith("kfix_"):
                if M.grade(r["diagnosis"], k) != "full":
                    errs.append(f"{w}: the key no longer gives full credit to its own diagnosis")
                still = [x["diagnosis"] for x in r.get("also_gets_full_credit", []) if M.grade(x["diagnosis"], k) == "full"]
                if still:
                    NOTES.append(f"{w} still gives full credit to: " + " | ".join(still))
                continue
            if not isinstance(k.get("cat_is_dx"), bool) or not isinstance(k.get("d", ""), str):
                errs.append(f"{w}: 'cat_is_dx' must be true/false and 'd' a string")
                continue
            if k["cat_is_dx"] and not r["category"]:
                errs.append(f"{w}: cat_is_dx can only be true when the row has a category")
            g = M.grade(r["diagnosis"], k)
            if g != "full":
                errs.append(f"{w}: typing the reference diagnosis itself earns '{g}', not full credit. Remember that only the part before 'vs', 'or', ';' counts, and words after a negation up to the next comma are read as denied")
            if any(M.grade(x, k) == "full" for x in ("carcinoma", "malignant", "benign", "tumor", "neoplasm", "positive", "negative", "atypical cells", "lymphoma", "normal")) \
                    and M.fold(r["diagnosis"]).strip() not in GENERIC and len(M.words(M.fold(r["diagnosis"]))) > 2 and not k["cat_is_dx"]:
                errs.append(f"{w}: a one-word generic answer (carcinoma / malignant / benign / lymphoma / negative ...) earns full credit; move that to 'p' or tighten 'f'")
            d = k.get("d", "")
            if d:
                src = {M.stem(x) for x in M.words(M.fold(r["diagnosis"]))}
                new = [x for x in M.words(M.fold(d)) if len(x) > 3 and M.stem(x) not in src]
                if new:
                    errs.append(f"{w}: 'd' may only drop or reorder words of the reference; new words: {new}")
                elif M.grade(d, k) != "full":
                    errs.append(f"{w}: the cleaned name 'd' does not earn full credit with this key")
        check_keys([k.get("sig") for k in res.get("rows", [])], list(rows), "rows (sig)", errs)
    elif name.startswith("fact_"):
        want = [x["item"] for x in shard["items"]]
        kinds = {x["item"]: x["kind"] for x in shard["items"]}
        for x in res.get("items", []):
            w = f"item {x.get('item')}"
            need(x, {"item": lambda v: isinstance(v, str), "verdict": {"keep", "revise", "drop"}.__contains__, "text": lambda v: isinstance(v, str) and len(v) <= 500,
                     "confidence": {"high", "medium", "low"}.__contains__, "basis": lambda v: isinstance(v, str) and v, "ask": lambda v: isinstance(v, str)}, w, errs)
            if x.get("verdict") == "revise" and not x.get("text"):
                errs.append(f"{w}: verdict 'revise' needs the corrected wording in 'text'")
            if kinds.get(x.get("item")) == "key" and x.get("verdict") == "revise":
                import re
                if not re.fullmatch(r"[A-H](,[A-H])*", x.get("text", "")):
                    errs.append(f"{w}: for an answer key, 'revise' must give the correct letters in 'text', e.g. \"B\" or \"A,C\"")
            if x.get("confidence") != "high" and x.get("verdict") != "drop" and not x.get("ask"):
                errs.append(f"{w}: confidence below high needs a question in 'ask'")
        check_keys([x.get("item") for x in res.get("items", [])], want, "items", errs)
    elif name == "dup":
        want = [tuple(sorted(g["keys"])) for g in shard["groups"]]
        got = []
        for g in res.get("groups", []):
            ks = g.get("keys") if isinstance(g.get("keys"), list) else []
            got.append(tuple(sorted(ks)))
            if g.get("keep") != "" and g.get("keep") not in ks:
                errs.append(f"group {ks}: 'keep' must be one of its keys, or \"\" when no record should keep the picture")
            if not isinstance(g.get("note"), str) or not g.get("note"):
                errs.append(f"group {ks}: 'note' must say why")
            if not isinstance(g.get("wrong", []), list) or any(w not in [r["id"] for x in shard["groups"] if tuple(sorted(x["keys"])) == tuple(sorted(ks)) for r in x["records"]] for w in g.get("wrong", [])):
                errs.append(f"group {ks}: 'wrong' must list record ids of this group")
        check_keys(got, want, "groups", errs)
    elif name.startswith("vis_atlas"):
        want = [i["key"] for s in shard["sheets"] for i in s["images"]]
        for im in res.get("images", []):
            need(im, {**IMG, "panels": lambda v: isinstance(v, int), "issue": lambda v: isinstance(v, str)}, im.get("key"), errs)
        check_keys([i.get("key") for i in res.get("images", [])], want, "image keys", errs)
    elif name.startswith("vis_case"):
        check_keys([c.get("id") for c in res.get("cases", [])], [c["id"] for c in shard["cases"]], "case ids", errs)
        wk = {c["id"]: [i["key"] for i in c["images"]] for c in shard["cases"]}
        for c in res.get("cases", []):
            need(c, {"history_leak": LEAK.__contains__, "history_leak_quote": lambda v: isinstance(v, str), "question_leak": LEAK.__contains__,
                     "question_leak_quote": lambda v: isinstance(v, str), "dx_choice": lambda v: isinstance(v, int), "notes": lambda v: isinstance(v, str)}, c.get("id"), errs)
            for im in c.get("images", []):
                need(im, {**IMG, "phase": PHASE.__contains__, "reason": lambda v: isinstance(v, str)}, im.get("key"), errs)
            if c.get("id") in wk:
                check_keys([i.get("key") for i in c.get("images", [])], wk[c["id"]], f"image keys of {c['id']}", errs)
    elif name.startswith(("acc_", "spot_")):
        want = [c["record"]["id"] if "record" in c else c["id"] for c in shard["cases"]]
        check_keys([c.get("id") for c in res.get("cases", [])], want, "case ids", errs)
        for c in res.get("cases", []):
            need(c, {"source_found": lambda v: isinstance(v, bool), "findings": lambda v: isinstance(v, list), "verify_externally": lambda v: isinstance(v, list)}, c.get("id"), errs)
            for f in c.get("findings", []) if isinstance(c.get("findings"), list) else []:
                need(f, FINDING, f"{c.get('id')} finding", errs)
    elif name.startswith("map_"):
        for r in res.get("problems", []):
            need(r, {"example_ids": lambda v: isinstance(v, list) and v, "severity": SEV.__contains__, "problem": lambda v: isinstance(v, str) and v,
                     "suggested_category": lambda v: isinstance(v, str), "suggested_diagnosis": lambda v: isinstance(v, str)}, "row", errs)
        if not isinstance(res.get("problems"), list):
            errs.append("top-level 'problems' list missing")
    elif name.startswith("pan_"):
        check_keys([i.get("key") for i in res.get("images", [])], [i["key"] for i in shard["images"]], "image keys", errs)
        for im in res.get("images", []):
            if not isinstance(im.get("panels"), list):
                errs.append(f"{im.get('key')}: 'panels' list missing")
                continue
            for p in im["panels"]:
                need(p, {"label": lambda v: isinstance(v, str), "kind": KIND.__contains__, "use": lambda v: isinstance(v, bool), "note": lambda v: isinstance(v, str),
                         "box": lambda b: isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and 0 <= x <= 100 for x in b) and b[0] < b[2] and b[1] < b[3]},
                     f"{im.get('key')} panel {p.get('label')}", errs)
    elif name.startswith("res_"):
        check_decisions(res, shard, errs)
    elif name.startswith("row_"):
        check_rows(res, shard, errs)
    elif name.startswith("code_"):
        for f in res.get("findings", []):
            need(f, {"file": lambda v: isinstance(v, str), "line": lambda v: isinstance(v, int), "severity": SEV.__contains__,
                     "summary": lambda v: isinstance(v, str) and v, "failure_scenario": lambda v: isinstance(v, str), "fix": lambda v: isinstance(v, str)}, "finding", errs)
        if not isinstance(res.get("findings"), list):
            errs.append("top-level 'findings' list missing")
    else:
        errs.append("unknown shard type")
    print("OK" if not errs else "\n".join(errs[:40]))
    if NOTES:
        print("For information (not errors):\n" + "\n".join(NOTES[:60]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
