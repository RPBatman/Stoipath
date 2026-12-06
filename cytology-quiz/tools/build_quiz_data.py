#!/usr/bin/env python3
"""Merge data/<source>/cases.jsonl into cases.js (window.CASES) for quiz.html.

Normalises reporting-system categories so multiple-choice options are consistent,
drops records with no usable image, and prints a summary.

Usage: python3 -I tools/build_quiz_data.py   (run from cytology-quiz/)
"""
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")
SOURCES = ["bethesda_cervical", "papsoc_atlas", "papsoc_cotm"]

# Canonical category labels per reporting system; (regex, label) tried in order.
CANON = {
    "Bethesda (cervical)": [
        (r"unsatisf|inadequa", "Unsatisfactory for evaluation"),
        (r"asc-?h|cannot exclude", "ASC-H"),
        (r"asc-?us|undetermined significance", "ASC-US"),
        (r"\blsil\b|low[- ]grade", "LSIL"),
        (r"\bhsil\b|high[- ]grade", "HSIL"),
        (r"squamous cell carcinoma|\bscc\b", "Squamous cell carcinoma"),
        (r"\bais\b|adenocarcinoma in situ", "Adenocarcinoma in situ (AIS)"),
        (r"\bagc\b|atypical (endo)?(cervical|metrial)? ?glandular|atypical glandular", "Atypical glandular cells (AGC)"),
        (r"adenocarcinoma", "Adenocarcinoma"),
        (r"endometrial cells", "NILM: endometrial cells (≥45 y)"),
        (r"other malignan|sarcoma|lymphoma|melanoma|metasta", "Other malignant neoplasm"),
        (r"nilm|negative|benign|reactive|organism|candida|trichomon|herpes|actinomyc|atroph|bacterial|repair|radiation|iud|hyperkeratosis|parakeratosis|metaplasia|normal", "NILM"),
    ],
    "Bethesda (thyroid)": [
        (r"\bvi\b|malignan", "VI. Malignant"),
        (r"\bv\b|suspicious for malig", "V. Suspicious for malignancy"),
        (r"\biv\b|follicular neoplasm|suspicious for a follicular", "IV. Follicular neoplasm"),
        (r"\biii\b|aus|flus|atypia of undetermined", "III. Atypia of undetermined significance (AUS)"),
        (r"\bii\b|benign", "II. Benign"),
        (r"\bi\b|nondiagnostic|non-diagnostic|unsatisf", "I. Nondiagnostic"),
    ],
    "Milan": [
        (r"\bvi\b|malignant", "VI. Malignant"),
        (r"\bv\b|suspicious", "V. Suspicious for malignancy"),
        (r"ivb|sump|uncertain malignant", "IVB. SUMP"),
        (r"iva|benign neoplasm", "IVA. Benign neoplasm"),
        (r"\biii\b|aus|atypia", "III. AUS"),
        (r"\bii\b|non-?neoplastic", "II. Non-neoplastic"),
        (r"\bi\b|non-?diagnostic", "I. Non-diagnostic"),
    ],
    "Paris": [
        (r"\bhguc\b|^high[- ]grade urothelial carcinoma", "HGUC"),
        (r"shguc|suspicious for high", "Suspicious for HGUC (SHGUC)"),
        (r"\bauc\b|atypical urothelial", "Atypical urothelial cells (AUC)"),
        (r"lgun|low[- ]grade urothelial", "Low-grade urothelial neoplasm (LGUN)"),
        (r"nhguc|negative", "Negative for HGUC (NHGUC)"),
        (r"other malig|adenocarcinoma|squamous|metasta", "Other malignancies"),
        (r"non-?diagnostic|unsatisf", "Non-diagnostic"),
    ],
}


def canon_category(system, raw):
    if not raw:
        return None
    rules = CANON.get(system)
    if not rules:
        return raw.strip()
    low = raw.lower()
    for pat, label in rules:
        if re.search(pat, low):
            return label
    return raw.strip()


def load(source):
    path = os.path.join(DATA, source, "cases.jsonl")
    if not os.path.exists(path):
        print(f"[skip] {source}: no cases.jsonl", file=sys.stderr)
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"[bad json] {source}:{n}: {e}", file=sys.stderr)
    return out


def main():
    cases, dropped = [], Counter()
    for src in SOURCES:
        for r in load(src):
            imgs = []
            for im in r.get("images") or []:
                f = im.get("file")
                if not f:
                    continue
                rel = os.path.join("data", src, f)
                if not os.path.exists(os.path.join(HERE, rel)):
                    continue
                imgs.append({**im, "file": rel})
            if not imgs:
                dropped[src] += 1
                continue
            r["images"] = imgs
            r["source"] = r.get("source") or src
            r["answer_category_raw"] = r.get("answer_category")
            r["answer_category"] = canon_category(r.get("reporting_system"), r.get("answer_category"))
            cases.append(r)

    js = "window.CASES = " + json.dumps(cases, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with open(os.path.join(HERE, "cases.js"), "w", encoding="utf-8") as fh:
        fh.write(js)

    print(f"cases.js: {len(cases)} cases, {sum(len(c['images']) for c in cases)} images")
    for k, v in Counter(c["source"] for c in cases).items():
        print(f"  {k}: {v}")
    if dropped:
        print(f"  dropped (no image on disk): {dict(dropped)}")
    print("by reporting system / category:")
    sys_cat = Counter((c.get("reporting_system") or "none", c.get("answer_category") or "—") for c in cases)
    for (s, cat), n in sorted(sys_cat.items()):
        print(f"  {s:32} {cat:50} {n}")


if __name__ == "__main__":
    main()
