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
SOURCES = sorted(d for d in os.listdir(DATA) if os.path.exists(os.path.join(DATA, d, "cases.jsonl"))) if os.path.isdir(DATA) else []
NULLISH = {"", "none", "null", "n/a", "unknown"}

# Canonical category labels per reporting system; (regex, label) tried in order.
CANON = {
    "Bethesda (cervical)": [
        (r"unsatisf|inadequa", "Unsatisfactory for evaluation"),
        (r"^satisfactory", "Satisfactory for evaluation"),
        (r"asc-?h|cannot exclude", "ASC-H"),
        (r"asc-?us|undetermined significance", "ASC-US"),
        (r"\blsil\b|low[- ]grade", "LSIL"),
        (r"\bhsil\b|high[- ]grade", "HSIL"),
        (r"squamous cell carcinoma|\bscc\b", "Squamous cell carcinoma"),
        (r"\bais\b|adenocarcinoma in situ", "Adenocarcinoma in situ (AIS)"),
        (r"\bagc\b|atypical (endo)?(cervical|metrial)? ?glandular|atypical glandular", "Atypical glandular cells (AGC)"),
        (r"adenocarcinoma", "Adenocarcinoma"),
        (r"endometrial cells", "NILM: endometrial cells (age threshold)"),
        (r"other malignan|sarcoma|lymphoma|melanoma|metasta", "Other malignant neoplasm"),
        (r"nilm|negative|benign|reactive|organism|candida|trichomon|herpes|actinomyc|atroph|bacterial|repair|radiation|iud|hyperkeratosis|parakeratosis|metaplasia|normal", "NILM"),
    ],
    "Bethesda (thyroid)": [
        (r"\bi\b|nondiagnostic|non-diagnostic|unsatisf", "I. Nondiagnostic"),
        (r"\biii\b|\baus\b|flus|atypia of undetermined", "III. Atypia of undetermined significance (AUS)"),
        (r"\biv\b|follicular neoplasm|suspicious for a follicular|oncocytic|hurthle|hürthle", "IV. Follicular neoplasm"),
        (r"\bv\b|suspicious", "V. Suspicious for malignancy"),
        (r"\bvi\b|malignan", "VI. Malignant"),
        (r"\bii\b|benign", "II. Benign"),
    ],
    "Milan": [
        (r"\bi\b|non-?diagnostic", "I. Non-diagnostic"),
        (r"\bii\b|non-?neoplastic", "II. Non-neoplastic"),
        (r"\biii\b|\baus\b|atypia", "III. AUS"),
        (r"ivb|sump|uncertain malignant", "IVB. SUMP"),
        (r"iva|benign neoplasm|neoplasm:? ?benign", "IVA. Benign neoplasm"),
        (r"\bv\b|suspicious", "V. Suspicious for malignancy"),
        (r"\bvi\b|malignant", "VI. Malignant"),
    ],
    "International System (serous fluid)": [
        (r"non-?diagnostic|\bnd\b", "Nondiagnostic (ND)"),
        (r"negative|\bnfm\b", "Negative for malignancy (NFM)"),
        (r"\baus\b|atypia", "Atypia of undetermined significance (AUS)"),
        (r"suspicious|\bsfm\b", "Suspicious for malignancy (SFM)"),
        (r"secondary|mal-s", "Malignant (MAL), secondary"),
        (r"primary|mal-p", "Malignant (MAL), primary"),
        (r"malignant|\bmal\b", "Malignant (MAL)"),
    ],
    "Papanicolaou Society (pancreaticobiliary)": [
        (r"non-?diagnostic", "Nondiagnostic"),
        (r"negative", "Negative (for malignancy)"),
        (r"atypical", "Atypical"),
        (r"neoplastic:? ?benign", "Neoplastic: benign"),
        (r"neoplastic:? ?other", "Neoplastic: other"),
        (r"suspicious", "Suspicious (for malignancy)"),
        (r"positive|malignant", "Positive/malignant"),
    ],
    "Paris": [
        (r"non-?diagnostic|unsatisf", "Non-diagnostic"),
        (r"nhguc|negative", "Negative for HGUC (NHGUC)"),
        (r"\bauc\b|atypical urothelial", "Atypical urothelial cells (AUC)"),
        (r"shguc|suspicious", "Suspicious for HGUC (SHGUC)"),
        (r"lgun|low[- ]grade urothelial", "Low-grade urothelial neoplasm (LGUN)"),
        (r"other malig|adenocarcinoma|squamous|metasta", "Other malignancies"),
        (r"hguc|high[- ]grade urothelial carcinoma", "HGUC"),
    ],
}


ORGAN_ALIAS = {"Cerebrospinal fluid": "CSF", "CNS": "CNS / CSF", "CSF": "CNS / CSF", "Skin/subcutis": "Skin", "Skin/adnexa": "Skin",
               "Soft tissue/bone": "Soft tissue / bone", "Soft tissue": "Soft tissue / bone", "Bone": "Soft tissue / bone",
               "Kidney/adrenal": "Kidney / adrenal", "Kidney": "Kidney / adrenal", "Adrenal": "Kidney / adrenal",
               "Pancreas/biliary": "Pancreas / biliary", "Pancreas": "Pancreas / biliary", "Conjunctiva": "Eye / orbit", "Eye/orbit": "Eye / orbit",
               "Testis": "Genitourinary", "Various (ROSE)": "Various (ROSE)"}
ORGAN_ALIAS["Cerebrospinal fluid"] = "CNS / CSF"
SYSTEM_ALIAS = {"IAC Yokohama (breast)": "IAC Yokohama", "IAC Sydney (lymph node)": "IAC Sydney",
                "WHO lung": "WHO lung cytology", "Bethesda (thyroid cytopathology)": "Bethesda (thyroid)"}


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


LET = "ABCDEFGHIJKLMNOP"


def norm_choices(r):
    """Return [{question, options, answer:[letters], answer_text}] or None.

    Accepts the object form, or a flat list of option strings whose correct
    option(s) are given in answer_category (several joined by ' / ')."""
    ch = r.get("choices")
    if not ch:
        return None
    if all(isinstance(x, str) for x in ch):
        src = r.get("correct_choice") or r.get("answer_category") or ""
        correct = [a.strip() for a in (src if isinstance(src, list) else src.split(" / ")) if a.strip()]
        strip = lambda x: re.sub(r"^\s*(?:[A-Ha-h]|\d+)[).:]\s+", "", x).strip().lower()
        if not correct and r.get("answer_diagnosis"):
            correct = [r["answer_diagnosis"]]
        idx = [i for i, o in enumerate(ch) if o in correct or strip(o) in {c.lower() for c in correct}]
        if not idx:
            return None
        return [{"question": r.get("question") or "Interpretation?", "options": ch,
                 "answer": [LET[i] for i in idx], "answer_text": " / ".join(correct)}]
    out = []
    for q in ch:
        if not isinstance(q, dict) or not q.get("options") or not q.get("answer"):
            continue
        a = q["answer"]
        a = [x.strip().upper()[:1] for x in (a if isinstance(a, list) else str(a).replace(",", "/").split("/")) if x.strip()]
        out.append({**q, "answer": a})
    return out or None


def load(source):
    """cases.jsonl, plus cases_pending.jsonl (images not yet downloaded -> listed as link-only)."""
    out = []
    for name in ("cases.jsonl", "cases_pending.jsonl"):
        path = os.path.join(DATA, source, name)
        if os.path.exists(path):
            out += _load_file(source, path)
    return out


def _load_file(source, path):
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
    cases, dropped, links = [], Counter(), []
    for src in SOURCES:
        for r in load(src):
            for k, v in list(r.items()):
                if isinstance(v, str) and v.strip().lower() in NULLISH:
                    r[k] = None
            meta = r.get("source_meta") or {}
            if meta.get("is_histology"):
                dropped[src + " (histology only)"] += 1
                continue
            # Bethesda self-test options -> source multiple-choice question
            ex = r.get("extra") or {}
            if not r.get("choices") and ex.get("answer_options") and r.get("answer_diagnosis") in ex["answer_options"]:
                opts = ex["answer_options"]
                r["choices"] = [{"question": r.get("question") or "Interpretation?", "options": opts,
                                 "answer": "ABCDEFGHIJKLMNOP"[opts.index(r["answer_diagnosis"])], "answer_text": r["answer_diagnosis"]}]
            r.pop("source_meta", None)
            r["choices"] = norm_choices(r)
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
                if r.get("source_url"):
                    links.append({k: r.get(k) for k in ("id", "source", "source_url", "source_document", "title", "case_date",
                                                          "organ_system", "reporting_system", "answer_category", "answer_diagnosis", "credit", "license")})
                continue
            r["images"] = imgs
            r["source"] = r.get("source") or src
            r["organ_system"] = ORGAN_ALIAS.get(r.get("organ_system"), r.get("organ_system"))
            r["reporting_system"] = SYSTEM_ALIAS.get(r.get("reporting_system"), r.get("reporting_system"))
            r["answer_category_raw"] = r.get("answer_category")
            r["answer_category"] = canon_category(r.get("reporting_system"), r.get("answer_category"))
            cases.append(r)

    js = "window.CASES = " + json.dumps(cases, ensure_ascii=False, separators=(",", ":")) + ";\n"
    js += "window.LINK_CASES = " + json.dumps(links, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with open(os.path.join(HERE, "cases.js"), "w", encoding="utf-8") as fh:
        fh.write(js)

    print(f"cases.js: {len(cases)} cases, {sum(len(c['images']) for c in cases)} images")
    for k, v in Counter(c["source"] for c in cases).items():
        print(f"  {k}: {v}")
    print(f"link-only cases (no image may be copied/served): {len(links)}")
    if dropped:
        print(f"  dropped (no image on disk): {dict(dropped)}")
    print("by reporting system / category:")
    sys_cat = Counter((c.get("reporting_system") or "none", c.get("answer_category") or "—") for c in cases)
    for (s, cat), n in sorted(sys_cat.items()):
        print(f"  {s:32} {cat:50} {n}")


if __name__ == "__main__":
    main()
