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
    site_rows, sites, labels = collections.defaultdict(list), collections.defaultdict(set), B.label_rows()
    for s in out:
        site_rows[R[s]["site"]].append({"f": out[s]["f"], "d": R[s]["diagnosis"], "cat": R[s]["category"], "x": bool(out[s].get("cat_is_dx"))})
        sites[R[s]["reporting_system"]].add(R[s]["site"])

    def ctx(s):          # as build_quiz_data.marking_ctx() gives it to the page: the rows of the site and of the sites that share its reporting system, and the system's categories
        r = R[s]
        rows = site_rows[r["site"]] + [x for t in sorted(sites[r["reporting_system"]] - {r["site"]}, key=str) if r["reporting_system"] for x in site_rows[t]]
        return {"d": r["diagnosis"], "cat": r["category"], "x": bool(out[s].get("cat_is_dx")), "rows": rows, "labels": labels.get(r["reporting_system"], [])}
    low = [R[s]["diagnosis"] for s in out if M.grade(R[s]["diagnosis"], out[s], ctx(s)) != "full"]
    print(f"reference diagnoses lowered by the first-diagnosis rule: {len(low)}" + "".join(f"\n   {d}" for d in low[:20]))


def parity():
    """Grade a spread of answers with both implementations: on the key alone, with the record's site, system and categories at hand, and read whole."""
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
        "reactive/atypical urothelial cells", "papillary thyroid carcinoma or follicular neoplasm", "c/w metastatic adenocarcinoma; primary unknown", "ASC-US/HSIL", "CK5/6 positive squamous cell carcinoma",
        # a denial after what it denies; "negative" without "for"; ranges and shared nouns; categories in front; letters of an input method
        "HSIL unlikely", "small cell carcinoma ruled out", "lymphoma (NHL) not identified", "malignancy: cannot be excluded", "adenocarcinoma, lymphoma is less likely", "carcinoma (primary not identified)",
        "HPV-negative squamous cell carcinoma", "Negative (for malignancy)", "Benign/negative for malignancy", "ER negative, PR negative carcinoma", "CIN 1-3", "CIN I\u2013III", "CIN 2/3", "grade 2 - 3",
        "low- and high-grade squamous intraepithelial lesion", "mild to severe dysplasia", "small and non-small cell carcinoma", "LSIL & HSIL", "LSIL + HSIL", "benign plus malignant",
        "V. Suspicious for malignancy: papillary thyroid carcinoma", "VI. Malignant: adenocarcinoma", "II. Benign, adenocarcinoma", "Benign: schwannoma", "Malignant (MAL): T-cell lymphoma",
        "Suspicious for malignancy (SFM)", "Nondiagnostic (ND), Negative for malignancy (NFM), Atypia of undetermined significance (AUS), Suspicious for malignancy (SFM), Malignant (MAL)",
        "Squamous cell carcinoma: well differentiated squamous carcinoma", "HSIL: squamous cell carcinoma", "AGC, HSIL", "Bethesda V, papillary carcinoma", "IVA. Benign neoplasm: pleomorphic adenoma",
        # remarks set off by a dash or a sentence stop; "negative" as a first word; hedges; lists with slashes and bars; characters that cannot be seen
        "HSIL - invasion not identified", "Schwannoma. Malignancy not identified.", "carcinoma \u2014 lymphoma not excluded", "T-cell lymphoma (CD3+). Primary site not identified", "adenocarcinoma - not identified",
        "negative or HSIL", "Negative - HSIL", "Negative HSIL", "Negative, carcinoma", "no T. vaginalis, HSIL", "No malignancy. Reactive mesothelial cells.", "lymphoma less likely than carcinoma",
        "carcinoma less likely than lymphoma", "suspicious for adenocarcinoma", "suspected malignancy", "metastatic adenocarcinoma, suspicious for lung primary", "malignancy suspected",
        "II. Benign / VI. Malignant / IV. Follicular neoplasm", "II. Benign - VI. Malignant", "II. Benign | IV. Follicular neoplasm", "Benign. Malignant.", "low/high grade urothelial carcinoma", "w/ HSIL", "w/o atypia, HSIL",
        "acute and chronic sialadenitis", "suppurative and granulomatous inflammation", "necrosis and suspicious for malignancy", "acinic and mucoepidermoid carcinoma", "CIN 1\u22123", "CIN 1~3", "CIN 1 thru 3",
        "L\u200bSIL, HSIL", "adeno\u00adcarcinoma", "HSIL un\u200blikely", "NILM, reactive cellular changes associated with radiation", "Benign/negative for malignancy - pseudocyst",
        "ASC-H. Invasion not identified.", "CIN 3. Invasion not identified.", "ASC-US. Lymphoma is unlikely.", "Candida sp. Invasion not identified.", "G3. Necrosis not seen.", "Satisfactory for evaluation. HSIL",
        "Satisfactory for evaluation; ASC-H", "V. Suspicious for malignancy and acinic cell carcinoma", "Suspicious of malignancy to high-grade carcinoma", "mucus and endometrial cells", "blood and papillary thyroid carcinoma",
        "Suspicious: adenocarcinoma", "Suspicious cells, metastatic adenocarcinoma", "Favor suspicious for malignancy", "Suspicious for malignancy, favor adenocarcinoma", "...", "\u2014",
        # words cut short, Latin names, compounds typed in two parts, words of their own beside a key word
        "thyroid", "thyroidit", "lipoblasts present", "reactive osteoblasts", "papillary cystadenoma lymphoma", "carcinoma and sarcoma", "follicular lymphoma", "intestinal metaplasia",
        "normal duodenal mucosa", "adenoid cystic carcinoma", "G. duodenalis", "solid pseudo-papillary neoplasm", "pseudo cyst", "benign lympho-epithelial cyst", "lympho-plasmacytic infiltrate",
        "hepato-blastoma", "hepato-cellular carcinoma", "hepatom", "carcino-sarcoma", "melano-cytic nevus", "muco-epidermoid carcinoma", "muco epidermiod carcinoma", "adeno carcinoma",
        "adeno-carcinoma in situ", "High-grade squamous intra-epithelial lesion", "lacto bacilli", "neuro-endocrine tumour", "fibro-adenoma", "myo-epithelial carcinoma", "signet ring cell carcinoma",
        "small-cell carcinoma", "a typical carcinoid", "injection site reaction", "osteoblastic giant cell tumor", "Torulopsis glabrata", "paranasal cells", "Schwann cell tumour",
        "sarcoma-like carcinoma", "leishmaniosis", "lymphocytic inflammation of the thyroid", "papillary thyroid carcinoma with lymphocytic inflammation", "asbestos bodies", "no lympho-epithelial lesion",
        "adenocarc", "Adenocarc.", "adenocarcin", "adenocarcino", "liposarc", "neuroendo tumour", "adeno-squamous carcinoma", "adeno squamous carcinoma", "pre-malignant", "un-differentiated carcinoma",
        "de-differentiated lipo-sarcoma", "micro- and macrofollicular", "micro and macro follicular", "pseudo, cyst", "pseudo - cyst", "pseudo and cyst", "ASC, can not exclude HSIL", "ganglioneuro-blastoma",
        "peritoneal carcinosis", "papillary microcarcinoma", "papillary micro-carcinoma", "follicular cystitis", "glandular cystitis", "myo-epithelial carcinoma", "epithelial-myo-epithelial carcinoma",
        "adeno-myo-epithelioma", "hepatos", "endo and ectocervical cells", "extra-uterine adenocarcinoma", "intra ductal papilloma", "Actinomyces-like organisms", "hyper cellular smear", "pseudo\u2010cyst",
        "endo adenocarcinoma", "endo adenocarcinoma, HSIL", "histios", "foamy histios", "histio", "Tricho. vaginalis", "micro-follicular neoplasm", "endo-cervicitis", "adeno-carc.", "neuro endo tumour",
        "pseudo-lymphoma", "cystadeno-lymphoma", "hepato carcinoma", "micro carcinoma", "meso malignant", "extra cells", "micro invasive carcinoma", "pre-malignant cells", "sub acute inflammation",
        "inter follicular hyperplasia", "para-aortic lymph node, metastatic adeno-carcinoma", "peri and intra ductal papilloma", "lympho", "lymphos", "micro- and macro-follicular",
        "adeno\u2011carcinoma", "malignant Schwann cell tumour", "granular cell tumor (Schwann cell origin)", "giant cell granulomatous thyroiditis", "chronic lymphocytic inflammation", "Graves disease",
        "\uff28\uff33\uff29\uff2c", "\uff2c\uff33\uff29\uff2c\uff0c HSIL", "\ufb01broadenoma", "HSIL\u00a0(CIN\u00a03)", "\u0130nvasive carcinoma", "stra\u00dfe \u03c3\u03c2 carcinoma", "ad\u00e9nocarcinome", "A\u0308denocarcinoma"]
    rnd, work = random.Random(5), []
    for c in cases[::4]:
        ctx = B.marking_ctx(c)
        own, oth = c["key_dx"], [r["d"] for r in rnd.sample(ctx["rows"], min(3, len(ctx["rows"])))]
        cat = [o for o in B.ORDER.get(c.get("reporting_system"), []) if o != c.get("answer_category")]
        extra = [f"{d}, {own}" for d in oth] + ([f"{own}, {oth[0]}", f"{oth[0]} {own}", f"{oth[0]} and {own}", f"{oth[0]} ({own})", f"{oth[0]}/{own}", f"{own} vs {oth[0]}", f"not {oth[0]} but {own}",
                                                 f"{own} & {oth[0]}", f"{oth[0]} to {own}"] if oth else [])
        extra += [f"{own} unlikely", f"{own} not identified", f"{own}, cannot be excluded", f"{own} - invasion not identified", f"{own}. Malignancy not identified.", f"negative or {own}", f"Negative - {own}",
                  f"suspicious for {own}", f"necrosis and {own}", f"Suspicious: {own}", f"Satisfactory for evaluation. {own}", f"mucus and {own}"]
        extra += [t for t in ctx["also"]] + [t + ", see comment" for t in ctx["also"]] + ([f"{oth[0]}, {ctx['also'][0]}"] if oth and ctx["also"] else [])
        if c.get("answer_category"):
            extra += [f"{c['answer_category']}: {own}", f"{c['answer_category']} {own}"] + [f"{o}: {own}" for o in cat[:3]] + [f"{o}, {own}" for o in cat[3:5]] + cat[:2] + [", ".join(B.ORDER[c["reporting_system"]])]
        # rows and labels are named as the page finds them: by the site, and by the system of a record that has a category question
        work.append({"key": c["dx_keys"], "ctx": {**ctx, "rows": c.get("organ_system") or "", "labels": (c.get("reporting_system") if c.get("answer_category") else None) or ""}, "extra": extra})
    html = open(os.path.join(B.HERE, "quiz.html"), encoding="utf-8").read()
    m = re.search(r"/\* dxmatch:start \*/(.*?)/\* dxmatch:end \*/", html, re.S)
    if not m:
        print("quiz.html has no dxmatch block")
        return 1
    js = m.group(1) + """
const inp = JSON.parse(require('fs').readFileSync(0, 'utf8'));
setVocab(inp.vocab);
const same = JSON.stringify(vocabOf(inp.keys)) === JSON.stringify(inp.vocab);
console.log(JSON.stringify([same, inp.work.map(w => { const site = w.ctx.rows, sys = w.ctx.labels;
  const rows = [site].concat((inp.sys[sys] || []).filter(s => s !== site)).flatMap(s => inp.rows[s] || []), ctx = Object.assign({}, w.ctx, { rows, labels: inp.labels[sys] || [] });
  return [inp.answers.map(a => gradeTyped(a, w.key)), inp.answers.concat(w.extra).map(a => gradeTyped(a, w.key, ctx)), inp.answers.concat(w.extra).map(a => gradeTyped(a, w.key, null, true))]; })]));
"""
    mark = B.MARK
    same, got = json.loads(subprocess.run(["node", "-e", js], input=json.dumps({"vocab": mark["vocab"], "rows": mark["rows"], "sys": mark["sys"], "labels": mark["labels"], "answers": answers, "work": work,
                                                                              "keys": [c["dx_keys"] for c in B.build(audit=True)[0] if c.get("dx_keys")]}), capture_output=True, text=True, check=True).stdout)
    bad, n, lowered = ([] if same else [("the page builds another vocabulary from the keys than tools/dxmatch.py",)]), 0, 0
    by = {id(w): c for w, c in zip(work, cases[::4])}
    for w, (plain, with_ctx, whole) in zip(work, got):
        ctx = B.marking_ctx(by[id(w)])
        for a, g in zip(answers, plain):
            n += 1
            if g != M.grade(a, w["key"]):
                bad.append((a, w["ctx"]["d"], "page " + g, "python " + M.grade(a, w["key"])))
        for a, g, gw in zip(answers + w["extra"], with_ctx, whole):
            n += 2
            py, pw = M.grade(a, w["key"], ctx), M.grade(a, w["key"], None, True)
            lowered += py != M.grade(a, w["key"])
            if g != py:
                bad.append((a, w["ctx"]["d"], "page " + g, "python " + py, "with the site's other diagnoses"))
            if gw != pw:
                bad.append((a, w["ctx"]["d"], "page " + gw, "python " + pw, "read whole"))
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
