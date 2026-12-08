#!/usr/bin/env python3
"""Answer keys for the typed-diagnosis step.

  --prepare   work lists key_NN: one row per unique (site, system, category, diagnosis) of the built quiz
  --collect   merge the results into audit/dx_keys.json, test them, and write work lists kfix_NN of the keys
              that give full credit to another record's diagnosis at the same site
  --parity    check that quiz.html grades exactly as tools/dxmatch.py does (needs node)

Usage: python3 -I tools/audit_dxkeys.py --prepare | --collect | --parity     (run from cytology-quiz/)
"""
import collections
import glob
import json
import os
import random
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_quiz_data as B  # noqa: E402
import dxmatch as M  # noqa: E402

A = os.path.join(B.HERE, ".cache", "audit")
RES, SH = os.path.join(A, "results"), os.path.join(A, "shards")
PER = 40


def rows():
    cases, _, _, _ = B.build(audit=True)
    by = collections.OrderedDict()
    for c in cases:
        if c.get("key_dx"):
            by.setdefault(c["key_sig"], []).append(c)
    out = []
    for sig, cs in by.items():
        c = cs[0]
        spec = collections.Counter(x.get("specimen") or "" for x in cs).most_common(1)[0][0]
        out.append({"sig": sig, "site": c.get("organ_system"), "specimen": spec, "reporting_system": c.get("reporting_system") if c.get("answer_category") else None,
                    "category": c.get("answer_category"), "diagnosis": c["key_dx"], "n_records": len(cs)})
    return out


def prepare(only_missing=False):
    have = B.read_json(os.path.join(B.AUDIT, "dx_keys.json"), {}) if only_missing else {}
    R = [r for r in rows() if r["sig"] not in have]
    R.sort(key=lambda r: (r["site"] or "", r["reporting_system"] or "", r["category"] or "", r["diagnosis"].lower()))
    pat = "keyx_*.json" if only_missing else "key_*.json"
    for old in glob.glob(os.path.join(SH, pat)):
        os.remove(old)
    names = []
    for n in range(0, len(R), PER):
        name = f"{'keyx' if only_missing else 'key'}_{n // PER + 1:02d}"
        json.dump({"rows": R[n:n + PER]}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        names.append(name)
    print(f"{len(R)} diagnoses in {len(names)} work lists" + (f" ({names[0]} .. {names[-1]})" if names else ""))


def collect():
    R = {r["sig"]: r for r in rows()}
    keys = {}
    for f in sorted(glob.glob(os.path.join(RES, "key_*.json"))) + sorted(glob.glob(os.path.join(RES, "keyx_*.json"))):
        for k in json.load(open(f, encoding="utf-8"))["rows"]:
            if k["sig"] in R:
                keys[k["sig"]] = k
    for f in sorted(glob.glob(os.path.join(RES, "kfix_*.json"))):          # reviewed replacements win
        for k in json.load(open(f, encoding="utf-8"))["rows"]:
            if k["sig"] in keys and k.get("f"):
                keys[k["sig"]] = {**keys[k["sig"]], "f": k["f"], "p": k.get("p", [])}
    missing = [s for s in R if s not in keys]
    M.set_vocab(M.vocab_of(keys.values()))
    fail = [s for s, k in keys.items() if M.grade(R[s]["diagnosis"], k) != "full"]
    # a key that gives full credit to a different diagnosis at the same site, when that diagnosis's own key does not return the favour
    by_site = collections.defaultdict(list)
    for s in keys:
        by_site[R[s]["site"]].append(s)
    coll = collections.defaultdict(list)
    for site, sigs in by_site.items():
        for a in sigs:
            for b in sigs:
                if a != b and M.grade(R[b]["diagnosis"], keys[a]) == "full" and M.grade(R[a]["diagnosis"], keys[b]) != "full":
                    coll[a].append(b)
    out = {s: {k: v for k, v in (("f", keys[s]["f"]), ("p", keys[s].get("p") or []), ("cat_is_dx", bool(keys[s].get("cat_is_dx")) and bool(R[s]["category"])),
                                 ("d", keys[s].get("d") or "")) if v not in ("", [], False) or k == "f"} for s in sorted(keys) if s not in fail}
    os.makedirs(B.AUDIT, exist_ok=True)
    with open(os.path.join(B.AUDIT, "dx_keys.json"), "w", encoding="utf-8") as fh:
        fh.write("{\n" + ",\n".join(f' "{s}": {json.dumps(v, ensure_ascii=False)}' for s, v in out.items()) + "\n}\n")
    for old in glob.glob(os.path.join(SH, "kfix_*.json")):
        os.remove(old)
    done = set()
    for f in glob.glob(os.path.join(RES, "kfix_*.json")):
        done |= {k["sig"] for k in json.load(open(f, encoding="utf-8"))["rows"]}
    items = [{"sig": a, "site": R[a]["site"], "reporting_system": R[a]["reporting_system"], "category": R[a]["category"], "diagnosis": R[a]["diagnosis"],
              "key": {"f": keys[a]["f"], "p": keys[a].get("p") or []},
              "also_gets_full_credit": [{"diagnosis": R[b]["diagnosis"], "category": R[b]["category"]} for b in bs[:25]]} for a, bs in sorted(coll.items(), key=lambda kv: (R[kv[0]]["site"] or "", R[kv[0]]["diagnosis"])) if a not in done]
    names = []
    rnd = chr(ord("a") + len({os.path.basename(f).split("_")[1] for f in glob.glob(os.path.join(RES, "kfix_*.json"))}))   # each review round gets its own letter; later rounds win
    for n in range(0, len(items), 30):
        name = f"kfix_{rnd}_{n // 30 + 1:02d}"
        json.dump({"rows": items[n:n + 30]}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        names.append(name)
    print(f"dx_keys.json: {len(out)} keys | without a key: {len(missing)} | failing their own diagnosis: {len(fail)} | cat_is_dx: {sum(1 for v in out.values() if v.get('cat_is_dx'))}"
          f" | cleaned display names: {sum(1 for v in out.values() if v.get('d'))}")
    print(f"keys that also accept another diagnosis at the same site: {len(coll)} ({len(items)} not yet reviewed, in {len(names)} work lists)")
    # the page marks the first diagnosis of an answer: a reference diagnosis must not read as "another diagnosis first"
    site_rows = collections.defaultdict(list)
    for s in out:
        site_rows[R[s]["site"]].append({"f": out[s]["f"], "d": R[s]["diagnosis"], "cat": R[s]["category"], "x": bool(out[s].get("cat_is_dx"))})
    low = [R[s]["diagnosis"] for s in out if M.grade(R[s]["diagnosis"], out[s], {"d": R[s]["diagnosis"], "cat": R[s]["category"], "x": bool(out[s].get("cat_is_dx")),
                                                                                 "rows": site_rows[R[s]["site"]]}) != "full"]
    print(f"reference diagnoses lowered by the first-diagnosis rule: {len(low)}" + "".join(f"\n   {d}" for d in low[:20]))


def parity():
    """Grade a spread of answers with both implementations, with and without the other diagnoses of the site at hand."""
    cases, seen = [], set()
    for c in B.build(audit=True)[0]:
        if c.get("dx_keys") and c["key_sig"] not in seen:
            seen.add(c["key_sig"])
            cases.append(c)
    M.set_vocab(B.MARK["vocab"])
    answers = [c["key_dx"] for c in cases][::9] + [
        "no malignant cells", "negative for malignancy, reactive mesothelial cells", "non-small cell carcinoma", "adenocarcinoma in situ", "carcinoid", "carcinoma", "HSIL vs LSIL", "r/o lymphoma",
        "adenocarcinoma, not otherwise specified", "Café au lait", "", "papilary carcinma", "LGSIL", "adenoma", "satisfactory", "SCLC", "NSCLC", "typical carcinoid", "B-cell lymphoma", "nephroblastoma",
        "LSIL/HSIL", "LSIL, HSIL", "HSIL and LSIL", "LSIL (HSIL)", "?HSIL", "HSIL?", "negative for malignancy and dysplasia", "no lymphoma and carcinoma", "not lymphoma but carcinoma",
        "ør/o lymphoma", "濾胞r/o lymphoma", "ßrule out lymphoma", "tumour of the oesophagus", "haemangioma", "w/o atypia", "hypoplasia", "microfollicular lesion", "T/NK cell lymphoma",
        "reactive/atypical urothelial cells", "papillary thyroid carcinoma or follicular neoplasm", "c/w metastatic adenocarcinoma; primary unknown", "ASC-US/HSIL", "CK5/6 positive squamous cell carcinoma"]
    rnd, work = random.Random(5), []
    for c in cases[::4]:
        ctx = B.marking_ctx(c)
        own, oth = c["key_dx"], [r["d"] for r in rnd.sample(ctx["rows"], min(3, len(ctx["rows"])))]
        extra = [f"{d}, {own}" for d in oth] + ([f"{own}, {oth[0]}", f"{oth[0]} {own}", f"{oth[0]} and {own}", f"{oth[0]} ({own})", f"{oth[0]}/{own}", f"{own} vs {oth[0]}", f"not {oth[0]} but {own}"] if oth else [])
        work.append({"key": c["dx_keys"], "ctx": {**ctx, "rows": c.get("organ_system") or ""}, "extra": extra})
    html = open(os.path.join(B.HERE, "quiz.html"), encoding="utf-8").read()
    m = re.search(r"/\* dxmatch:start \*/(.*?)/\* dxmatch:end \*/", html, re.S)
    if not m:
        print("quiz.html has no dxmatch block")
        return 1
    js = m.group(1) + """
const inp = JSON.parse(require('fs').readFileSync(0, 'utf8'));
setVocab(inp.vocab);
console.log(JSON.stringify(inp.work.map(w => { const ctx = Object.assign({}, w.ctx, { rows: inp.rows[w.ctx.rows] || [] });
  return [inp.answers.map(a => gradeTyped(a, w.key)), inp.answers.concat(w.extra).map(a => gradeTyped(a, w.key, ctx))]; })));
"""
    got = json.loads(subprocess.run(["node", "-e", js], input=json.dumps({"vocab": B.MARK["vocab"], "rows": B.MARK["rows"], "answers": answers, "work": work}), capture_output=True, text=True, check=True).stdout)
    bad, n, lowered = [], 0, 0
    for w, (plain, with_ctx) in zip(work, got):
        ctx = {**w["ctx"], "rows": B.MARK["rows"].get(w["ctx"]["rows"], [])}
        for a, g in zip(answers, plain):
            n += 1
            if g != M.grade(a, w["key"]):
                bad.append((a, w["ctx"]["d"], "page " + g, "python " + M.grade(a, w["key"])))
        for a, g in zip(answers + w["extra"], with_ctx):
            n += 1
            py = M.grade(a, w["key"], ctx)
            lowered += py != M.grade(a, w["key"])
            if g != py:
                bad.append((a, w["ctx"]["d"], "page " + g, "python " + py, "with the site's other diagnoses"))
    print(f"parity: {len(work)} keys, {n} gradings ({lowered} lowered by the first-diagnosis rule), {len(bad)} disagreements")
    for b in bad[:20]:
        print("  ", b)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--prepare" in sys.argv:
        prepare("--missing" in sys.argv)
    elif "--collect" in sys.argv:
        collect()
    elif "--parity" in sys.argv:
        sys.exit(parity())
    else:
        print(__doc__)
