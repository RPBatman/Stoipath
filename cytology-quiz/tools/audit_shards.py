#!/usr/bin/env python3
"""Split the audit into work lists ("shards") that review agents read. Output: .cache/audit/shards/*.json

  vis_atlas_NN   contact sheets of single-image atlas records (blind image classification)
  vis_case_NN    case-based sources: case text + contact sheets (which images may be shown before the answer)
  acc_NN         case-based sources: built record + paths of the saved source pages (fidelity and accuracy)
  map_NN         unique category mappings of the atlas sources
  spot_NN        random atlas records to compare against the saved source pages
Usage: python3 -I tools/audit_shards.py   (after audit_prepass.py)
"""
import collections
import json
import os
import random
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, ".cache", "audit")
SH = os.path.join(OUT, "shards")
CASE_SOURCES = ["papsoc_cotm", "cytojournal", "jhu_unknowns", "basel", "bccancer", "iac", "usc_cotm", "efcs", "peir", "iarc_breast"]
RAW = {"papsoc_cotm": "data/papsoc_cotm/raw", "cytojournal": "data/cytojournal/raw", "jhu_unknowns": "data/jhu_unknowns/_raw", "basel": "data/basel/raw",
       "bccancer": "data/bccancer/_raw", "iac": "data/iac/_raw", "usc_cotm": "data/usc_cotm/_raw", "efcs": "data/efcs/_raw", "peir": ".cache/peir",
       "iarc_breast": "data/iarc_breast/_raw", "iarc_cervix": "data/iarc_cervix/_raw", "bethesda_cervical": "data/bethesda_cervical/_raw",
       "wisc_milan": "data/wisc_milan/_raw", "wisc_paris": "data/wisc_paris/_raw", "eurocytology": ".cache/eurocytology", "papsoc_atlas": ".cache/papsoc_atlas"}
ACC_PER = {"papsoc_cotm": 6, "cytojournal": 5, "jhu_unknowns": 8, "basel": 12, "bccancer": 7, "iac": 6, "usc_cotm": 7, "efcs": 5, "peir": 14, "iarc_breast": 14}


def trunc(s, n):
    return s if not isinstance(s, str) or len(s) <= n else s[:n] + f" …[{len(s) - n} more characters]"


def raw_hints(c, files):
    """Saved source files whose name matches the case (best effort; agents can also grep the folder)."""
    s, url = c["source"], c.get("source_url") or ""
    toks = []
    if c.get("pmcid"):
        toks.append(c["pmcid"] + ".")
    for u in (url, c.get("archive_url") or "", c.get("quiz_url") or ""):
        seg = [x for x in re.split(r"[/?=&]", u) if x]
        if seg:
            toks.append(re.sub(r"\.html?$", "", seg[-1]))
    if s == "jhu_unknowns":
        m = re.search(r"case-(\d+)", url)
        toks = [f"case-{m.group(1)}."] if m else []
    if s == "basel":
        toks = ["urinzyto"] if "urin" in c["id"] else ["lungenzyto"]
    hits = [f for f in files if any(t and len(t) >= 5 and t.lower() in os.path.basename(f).lower() for t in toks)]
    return hits[:6]


def write(name, obj):
    with open(os.path.join(SH, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def main():
    os.makedirs(SH, exist_ok=True)
    for f in os.listdir(SH):
        os.remove(os.path.join(SH, f))
    with open(os.path.join(HERE, "cases.js"), encoding="utf-8") as fh:
        cases = json.loads(fh.read().split("\n")[0][len("window.CASES = "):-1])
    cmap = {c["id"]: c for c in cases}
    work = json.load(open(os.path.join(OUT, "work.json")))
    keyrows = collections.defaultdict(list)
    for line in open(os.path.join(OUT, "images.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        keyrows[r["id"]].append(r)
    index = {"vis_atlas": [], "vis_case": [], "acc": [], "map": [], "spot": []}

    # --- atlas image sweep: 14 sheets (126 images) per shard, blind
    fmap = {r["key"]: os.path.join(HERE, r["file"]) for rs in keyrows.values() for r in rs}
    A = [{"sheet": a["sheet"], "images": [{"key": k, "full_size_file": fmap[k]} for k in a["keys"]]} for a in work["atlas_sheets"]]
    for n, j in enumerate(range(0, len(A), 14), 1):
        name = f"vis_atlas_{n:02d}"
        write(name, {"sheets": A[j:j + 14]})
        index["vis_atlas"].append(name)

    # --- case review: up to ~42 images per shard, cases of one source together
    items = collections.defaultdict(list)
    for it in work["case_items"]:
        items[it["source"]].append(it)
    n = 0
    for s in CASE_SOURCES:
        batch, count = [], 0
        def flush():
            nonlocal batch, count, n
            if batch:
                n += 1
                name = f"vis_case_{n:02d}"
                write(name, {"source": s, "cases": batch})
                index["vis_case"].append(name)
                batch, count = [], 0
        for it in items[s]:
            c = cmap[it["id"]]
            if count and count + it["n_images"] > 42:
                flush()
            ims = [{"key": r["key"], "full_size_file": os.path.join(HERE, r["file"]), "caption": trunc(r.get("caption"), 400),
                    **{k: c["images"][r["n"] - 1].get(k) for k in ("image_type", "section") if c["images"][r["n"] - 1].get(k)}} for r in keyrows[c["id"]]]
            batch.append({"id": c["id"], "shown_before_answer": {k: c.get(k) for k in ("specimen", "organ_system", "preparation", "stain", "clinical_history", "question")},
                          "choices": c.get("choices"), "reporting_system": c.get("reporting_system"), "answer_category": c.get("answer_category"),
                          "answer_diagnosis": c.get("answer_diagnosis"), "title": c.get("title"), "discussion_start": trunc(c.get("discussion"), 1200),
                          "images": ims, "sheets": it["sheets"]})
            count += it["n_images"]
        flush()

    # --- accuracy: built record + saved source pages
    n = 0
    for s in CASE_SOURCES:
        files = []
        root = os.path.join(HERE, RAW[s])
        for dp, _, fn in os.walk(root):
            files += [os.path.join(dp, f) for f in fn if not f.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".tif", ".webp"))]
        cs = [c for c in cases if c["source"] == s]
        for j in range(0, len(cs), ACC_PER[s]):
            n += 1
            name = f"acc_{n:03d}"
            recs = []
            for c in cs[j:j + ACC_PER[s]]:
                rec = {k: v for k, v in c.items() if k not in ("images", "page_text", "license_statement", "references", "retrieved", "credit", "license")}
                rec["discussion"] = trunc(c.get("discussion"), 3500)
                rec["image_captions"] = [trunc(im.get("caption"), 300) for im in c["images"]]
                recs.append({"record": rec, "saved_source_files": raw_hints(c, files)})
            write(name, {"source": s, "saved_source_folder": root, "cases": recs})
            index["acc"].append(name)

    # --- category mapping table of the atlas sources
    rows = collections.defaultdict(lambda: {"n": 0, "example_ids": [], "example_caption": None})
    for c in cases:
        if c["source"] in CASE_SOURCES:
            continue
        k = (c["source"], c.get("reporting_system"), c.get("answer_category_raw"), c.get("answer_category"), c.get("answer_diagnosis"))
        r = rows[k]
        r["n"] += 1
        if len(r["example_ids"]) < 2:
            r["example_ids"].append(c["id"])
            r["example_caption"] = r["example_caption"] or trunc(c["images"][0].get("caption") or c.get("discussion"), 260)
    table = [{"source": k[0], "reporting_system": k[1], "category_as_in_source": k[2], "category_in_quiz": k[3], "diagnosis": k[4], **v} for k, v in sorted(rows.items(), key=lambda kv: tuple(str(x) for x in kv[0]))]
    for n, j in enumerate(range(0, len(table), 170), 1):
        name = f"map_{n:02d}"
        write(name, {"rows": table[j:j + 170]})
        index["map"].append(name)

    # --- spot checks of atlas records against saved pages (25 per source)
    rnd = random.Random(11)
    for n, s in enumerate(["bethesda_cervical", "wisc_milan", "wisc_paris", "iarc_cervix", "eurocytology", "papsoc_atlas"], 1):
        cs = [c for c in cases if c["source"] == s]
        st = [c for c in cs if c.get("choices")]                      # all self-test cases
        pick = st + rnd.sample([c for c in cs if not c.get("choices")], 25)
        name = f"spot_{n:02d}"
        write(name, {"source": s, "saved_source_folder": os.path.join(HERE, RAW[s]),
                     "cases": [{k: (trunc(v, 2500) if k == "discussion" else v) for k, v in c.items() if k not in ("page_text", "retrieved", "license")} for c in pick]})
        index["spot"].append(name)

    write("_index", index)
    print({k: len(v) for k, v in index.items()})
    hint = sum(1 for nme in index["acc"] for c in json.load(open(os.path.join(SH, nme + ".json")))["cases"] if c["saved_source_files"])
    print("accuracy cases with a matched saved page:", hint, "of", sum(len(json.load(open(os.path.join(SH, nme + '.json')))['cases']) for nme in index["acc"]))
    sizes = sorted((os.path.getsize(os.path.join(SH, f)), f) for f in os.listdir(SH))
    print("largest shards:", [(f, s // 1000) for s, f in sizes[-4:]])


if __name__ == "__main__":
    main()
