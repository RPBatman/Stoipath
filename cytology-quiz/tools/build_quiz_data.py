#!/usr/bin/env python3
"""Merge data/<source>/cases.jsonl into cases.js for quiz.html.

Steps:
  1. read every source's records, normalise reporting-system categories and multiple-choice keys;
  2. apply the audit (audit/overlay.json, audit/dx_keys.json and, if present, data/_audit/text.json):
     which images may be shown before the answer, crops of cytology panels cut from mixed figures,
     corrected fields, withheld history or question text, excluded records, accepted typed answers;
  3. give every image an opaque name under img/ (hard links, so the source cannot be read off a file name),
     and pack everything that must stay hidden until the answer into one sealed string per case.

The seal is obfuscation, not security: it stops answers being read by opening cases.js or the page source,
but anyone who reads quiz.html can undo it.

Usage (run from cytology-quiz/):
  python3 -I tools/build_quiz_data.py              build cases.js and img/
  python3 -I tools/build_quiz_data.py --plain      the same without sealing (for debugging)
  python3 -I tools/build_quiz_data.py --selftest   check the category and answer-key rules
"""
import base64
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")
AUDIT = os.path.join(HERE, "audit")
SOURCES = sorted(d for d in os.listdir(DATA) if os.path.exists(os.path.join(DATA, d, "cases.jsonl"))) if os.path.isdir(DATA) else []
NULLISH = {"", "none", "null", "n/a", "unknown"}
WARN = []

# Option lists per reporting system, in reporting order. A record's category must be one of these to get a category question.
ORDER = {
    "Bethesda (cervical)": ["Unsatisfactory for evaluation", "NILM", "NILM: endometrial cells (age threshold)", "ASC-US", "ASC-H", "LSIL", "HSIL",
                            "Squamous cell carcinoma", "Atypical glandular cells (AGC)", "Adenocarcinoma in situ (AIS)", "Adenocarcinoma", "Other malignant neoplasm"],
    "Bethesda (anal)": ["Unsatisfactory for evaluation", "NILM", "ASC-US", "ASC-H", "LSIL", "HSIL", "Squamous cell carcinoma"],
    "Bethesda (thyroid)": ["I. Nondiagnostic", "II. Benign", "III. Atypia of undetermined significance (AUS)", "IV. Follicular neoplasm",
                           "V. Suspicious for malignancy", "VI. Malignant"],
    "Milan": ["I. Non-diagnostic", "II. Non-neoplastic", "III. AUS", "IVA. Benign neoplasm", "IVB. SUMP", "V. Suspicious for malignancy", "VI. Malignant"],
    "Paris": ["Non-diagnostic", "Negative for HGUC (NHGUC)", "Atypical urothelial cells (AUC)", "Suspicious for HGUC (SHGUC)", "HGUC", "Other malignancies"],
    "International System (serous fluid)": ["Nondiagnostic (ND)", "Negative for malignancy (NFM)", "Atypia of undetermined significance (AUS)",
                                            "Suspicious for malignancy (SFM)", "Malignant (MAL)"],
    "WHO pancreaticobiliary cytology": ["Insufficient/inadequate/non-diagnostic", "Benign/negative for malignancy", "Atypical",
                                        "Pancreaticobiliary neoplasm, low risk/grade (PaN-low)", "Pancreaticobiliary neoplasm, high risk/grade (PaN-high)",
                                        "Suspicious for malignancy", "Malignant"],
    "WHO lung cytology": ["Insufficient/inadequate/non-diagnostic", "Benign", "Atypical", "Suspicious for malignancy", "Malignant"],
    "IAC Yokohama": ["Insufficient/inadequate", "Benign", "Atypical", "Suspicious of malignancy", "Malignant"],
    "IAC Sydney": ["Inadequate/non-diagnostic", "Benign", "Atypical", "Suspicious", "Malignant"],
    # superseded schemes, kept so that records not yet re-keyed still build
    "Papanicolaou Society (pancreaticobiliary)": ["Nondiagnostic", "Negative (for malignancy)", "Atypical", "Neoplastic: benign", "Neoplastic: other",
                                                  "Suspicious (for malignancy)", "Positive/malignant"],
    "Papanicolaou Society (respiratory)": ["Nondiagnostic", "Negative (for malignancy)", "Atypical", "Neoplastic (benign neoplasm or low-grade carcinoma)",
                                           "Suspicious for malignancy", "Positive for malignancy"],
}

ROMAN = {
    "Bethesda (thyroid)": {"i": 0, "ii": 1, "iii": 2, "iv": 3, "v": 4, "vi": 5},
    "Milan": {"i": 0, "ii": 1, "iii": 2, "iva": 3, "ivb": 4, "v": 5, "vi": 6},
}

# Keyword rules per system, tried in order after a leading roman numeral. A label of None means "no interpretive category".
CANON = {
    "Bethesda (cervical)": [
        (r"unsatisf|inadequa", "Unsatisfactory for evaluation"),
        (r"^satisfactory", None),
        (r"\bais\b|adenocarcinoma in situ", "Adenocarcinoma in situ (AIS)"),
        (r"\bagc\b|\bagus\b|atypical (endo(cervical|metrial)|glandular)", "Atypical glandular cells (AGC)"),
        (r"^(lsil|low[- ]grade)", "LSIL"),
        (r"asc-?h\b|atypical squamous cells?,? cannot exclude", "ASC-H"),
        (r"asc-?us\b|atypical squamous cells of undetermined", "ASC-US"),
        (r"\bhsil\b|high[- ]grade", "HSIL"),
        (r"\blsil\b|low[- ]grade", "LSIL"),
        (r"squamous cell carcinoma|\bscc\b", "Squamous cell carcinoma"),
        (r"adenocarcinoma", "Adenocarcinoma"),
        (r"other malignan|sarcoma|lymphoma|melanoma|metasta", "Other malignant neoplasm"),
        (r"endometrial cells", "NILM: endometrial cells (age threshold)"),
        (r"nilm|negative|benign|reactive|organism|candida|trichomon|herpes|actinomyc|atroph|bacterial|repair|radiation|iud|hyperkeratosis|parakeratosis|metaplasia|normal", "NILM"),
    ],
    "Bethesda (thyroid)": [
        (r"non-?diagnostic|unsatisf", "I. Nondiagnostic"),
        (r"atypia of undetermined|\baus\b|\bflus\b", "III. Atypia of undetermined significance (AUS)"),
        (r"suspicious for (a )?follicular|follicular neoplasm|oncocytic neoplasm|h[uü]rthle cell neoplasm", "IV. Follicular neoplasm"),
        (r"suspicious", "V. Suspicious for malignancy"),
        (r"\bbenign\b", "II. Benign"),
        (r"malignan", "VI. Malignant"),
    ],
    "Milan": [
        (r"non-?diagnostic", "I. Non-diagnostic"),
        (r"non-?neoplastic", "II. Non-neoplastic"),
        (r"\baus\b|atypia of undetermined", "III. AUS"),
        (r"\bsump\b|uncertain malignant potential", "IVB. SUMP"),
        (r"suspicious", "V. Suspicious for malignancy"),
        (r"benign neoplasm|neoplasm:? ?benign|neoplastic:? ?benign", "IVA. Benign neoplasm"),
        (r"malignan", "VI. Malignant"),
    ],
    "International System (serous fluid)": [
        (r"non-?diagnostic|\bnd\b", "Nondiagnostic (ND)"),
        (r"negative|\bnfm\b", "Negative for malignancy (NFM)"),
        (r"\baus\b|atypia", "Atypia of undetermined significance (AUS)"),
        (r"suspicious|\bsfm\b", "Suspicious for malignancy (SFM)"),
        (r"malignant|\bmal\b", "Malignant (MAL)"),
    ],
    "Papanicolaou Society (pancreaticobiliary)": [
        (r"^non-?diagnostic", "Nondiagnostic"),
        (r"^negative", "Negative (for malignancy)"),
        (r"^atypical", "Atypical"),
        (r"neoplastic:? ?benign", "Neoplastic: benign"),
        (r"neoplastic:? ?other", "Neoplastic: other"),
        (r"suspicious", "Suspicious (for malignancy)"),
        (r"positive|malignant", "Positive/malignant"),
        (r"non-?diagnostic", "Nondiagnostic"),
        (r"negative", "Negative (for malignancy)"),
        (r"atypical", "Atypical"),
    ],
    "Paris": [
        (r"non-?diagnostic|unsatisf|inadequate", "Non-diagnostic"),
        (r"suspicious|\bshguc\b", "Suspicious for HGUC (SHGUC)"),
        (r"\bnhguc\b|negative", "Negative for HGUC (NHGUC)"),
        (r"\bauc\b|atypical urothelial", "Atypical urothelial cells (AUC)"),
        (r"\blgun\b|low[- ]grade urothelial", "Low-grade urothelial neoplasm (LGUN)"),
        (r"\bhguc\b|high[- ]grade urothelial carcinoma", "HGUC"),
        (r"other malig|adenocarcinoma|squamous|metasta|lymphoma|sarcoma|small cell", "Other malignancies"),
    ],
}

ORGAN_ALIAS = {"Cerebrospinal fluid": "CNS / CSF", "CNS": "CNS / CSF", "CSF": "CNS / CSF", "Skin/subcutis": "Skin", "Skin/adnexa": "Skin",
               "Soft tissue/bone": "Soft tissue / bone", "Soft tissue": "Soft tissue / bone", "Bone": "Soft tissue / bone", "Bone/Soft tissue": "Soft tissue / bone",
               "Kidney/adrenal": "Kidney / adrenal", "Kidney": "Kidney / adrenal", "Adrenal": "Kidney / adrenal",
               "Pancreas/biliary": "Pancreas / biliary", "Pancreas": "Pancreas / biliary", "Conjunctiva": "Eye / orbit", "Eye/orbit": "Eye / orbit",
               "Testis": "Genitourinary", "Cervix": "Gynecologic", "Gynaecologic": "Gynecologic", "Salivary gland": "Salivary", "Lymph nodes": "Lymph node",
               "Effusion": "Serous effusion", "Serous fluid": "Serous effusion", "Urinary": "Urine", "Urinary tract": "Urine"}
ORGANS = ["Gynecologic", "Thyroid", "Salivary", "Breast", "Lymph node", "Urine", "Lung", "Head and neck", "Serous effusion", "Pancreas / biliary",
          "Paediatric (various sites)", "Soft tissue / bone", "Anal", "Liver", "Spleen", "Skin", "Gastrointestinal", "CNS / CSF", "Kidney / adrenal",
          "Various (ROSE)", "Genitourinary", "Mediastinum", "Eye / orbit"]
SYSTEM_ALIAS = {"IAC Yokohama (breast)": "IAC Yokohama", "IAC Sydney (lymph node)": "IAC Sydney", "WHO lung": "WHO lung cytology",
                "Bethesda (thyroid cytopathology)": "Bethesda (thyroid)", "WHO (pancreaticobiliary)": "WHO pancreaticobiliary cytology",
                "WHO pancreaticobiliary": "WHO pancreaticobiliary cytology"}
LET = "ABCDEFGHIJKLMNOP"
# fields that are never needed by the quiz page
DROP_FIELDS = {"page_text", "references", "retrieved", "extra", "license_statement", "archive_url", "authors", "expert_answers", "keywords", "note",
               "atlas_category_path", "atlas_category_code", "atlas_order", "course", "section", "answer_raw", "pmc_url", "pmcid", "doi", "text_source",
               "category_scheme", "quiz_url", "answer_choice", "tags", "canonical_url", "case_list_label", "article_subject", "correct_choice", "alt_url",
               "curated", "legend_position", "clinical_history_auto", "answer_from_title", "control_case", "commons_categories", "answer_letter",
               "quiz_category", "license_url", "record_kind", "published", "parse_warning", "n_questions", "related_virtual_slide_url", "title_diagnosis",
               "also_on_pages", "source_meta", "final_diagnosis_histology"}


def _canon_one(system, raw):
    low = raw.lower().strip()
    num = ROMAN.get(system)
    if num:
        m = re.match(r"^(?:category\s+)?(vi|v|iv\s?[ab]?|iii|ii|i)\b(?!\.e\b)", low)
        if m and m.group(1).replace(" ", "") in num:
            return ORDER[system][num[m.group(1).replace(" ", "")]]
    for pat, label in CANON[system]:
        if re.search(pat, low):
            return label
    return raw.strip()


def canon_category(system, raw):
    """Canonical option label for a source's category wording (None when it names no interpretive category)."""
    if not raw:
        return None
    if system not in CANON:
        return raw.strip()
    return _canon_one(system, raw.split(" + ")[0])


def canon_also(system, raw):
    """Further categories of a combined interpretation such as 'HSIL + AIS': also accepted as correct."""
    if not raw or system not in CANON or " + " not in raw:
        return []
    first = canon_category(system, raw)
    return [c for c in dict.fromkeys(_canon_one(system, p) for p in raw.split(" + ")[1:]) if c and c != first]


def _plain(x):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"^\s*(?:[A-Ha-h]|\d+)[).:]\s+", "", str(x)).lower()).strip()


def match_options(options, groups, system=None):
    """Indices of the options that a record's answer fields point at. `groups` are tried in order; the first that hits wins."""
    P = [_plain(o) for o in options]
    for g in groups:                                   # exact text
        idx = sorted({i for c in g for i, p in enumerate(P) if _plain(c) and p == _plain(c)})
        if idx:
            return idx
    for g in groups:                                   # abbreviation in brackets, same canonical category, or unique containment
        for c in g:
            pc = _plain(c)
            if not pc:
                continue
            idx = [i for i, o in enumerate(options) if pc in {_plain(m) for m in re.findall(r"\(([^)]+)\)", o)} or _plain(re.sub(r"\([^)]*\)", "", o)) == pc]
            if len(idx) == 1:
                return idx
            if system in CANON:
                cc = canon_category(system, c)
                idx = [i for i, o in enumerate(options) if cc in ORDER[system] and canon_category(system, o) == cc]
                if len(idx) == 1:
                    return idx
            idx = [i for i, p in enumerate(P) if p and (re.search(r"\b" + re.escape(pc) + r"\b", p) or re.search(r"\b" + re.escape(p) + r"\b", pc))]
            if len(idx) == 1:
                return idx
    return []


def _dedupe_options(opts):
    """Some pages repeat their option list two or three times over."""
    n = len(opts)
    for k in (4, 3, 2):
        if n % k == 0 and n // k >= 2 and opts == opts[:n // k] * k:
            return opts[:n // k]
    return opts


def norm_choices(r):
    """Return [{question, options, answer:[letters], answer_text}] or None.

    Accepts the object form, or a flat list of option strings whose correct option is named by
    correct_choice, answer_diagnosis or answer_category (several joined by ' / ')."""
    ch = r.get("choices")
    if not ch:
        return None
    split = lambda v: [a.strip() for a in (v if isinstance(v, list) else str(v).split(" / ")) if str(a).strip()] if v else []
    if all(isinstance(x, str) for x in ch):
        ch = _dedupe_options(list(ch))
        groups = [g for g in (split(r.get("correct_choice")), [r["answer_diagnosis"]] if r.get("answer_diagnosis") else [], split(r.get("answer_category"))) if g]
        idx = match_options(ch, groups, r.get("reporting_system"))
        if not idx:
            WARN.append(f"{r.get('id')}: no option matches the answer; source question dropped")
            return None
        return [{"question": r.get("question") or "Interpretation?", "options": ch, "answer": [LET[i] for i in idx], "answer_text": " / ".join(ch[i] for i in idx)}]
    out = []
    for n, q in enumerate(ch):
        if not isinstance(q, dict) or not q.get("options") or q.get("answer") in (None, "", []):
            continue
        opts = _dedupe_options(list(q["options"]))
        a = q["answer"]
        letters = []
        for x in (a if isinstance(a, list) else str(a).replace(",", "/").split("/")):
            x = str(x).strip()
            if x.isdigit() and 1 <= int(x) <= len(opts):
                letters.append(LET[int(x) - 1])
            elif x and x[0].upper() in LET[:len(opts)]:
                letters.append(x[0].upper())
            elif x:
                letters = []
                break
        if not letters or len(opts) < 2:
            WARN.append(f"{r.get('id')}: question {n + 1} has no usable answer key ({a!r} for {len(opts)} options); dropped")
            continue
        out.append({**q, "options": opts, "answer": letters})
    return out or None


def load(source):
    """cases.jsonl, plus cases_pending.jsonl (images not yet downloaded -> listed as link-only)."""
    out = []
    for name in ("cases.jsonl", "cases_pending.jsonl"):
        path = os.path.join(DATA, source, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    if line.strip():
                        try:
                            out.append(json.loads(line))
                        except json.JSONDecodeError as e:
                            print(f"[bad json] {source}:{n}: {e}", file=sys.stderr)
    return out


def base_records():
    """Records as scraped, with categories and answer keys normalised. No audit applied. Returns (cases, link_only, dropped)."""
    cases, dropped, links = [], Counter(), []
    for src in SOURCES:
        for r in load(src):
            for k, v in list(r.items()):
                if isinstance(v, str) and v.strip().lower() in NULLISH:
                    r[k] = None
            if (r.get("source_meta") or {}).get("is_histology"):
                dropped[src + " (histology only)"] += 1
                continue
            ex = r.get("extra") or {}
            if not r.get("choices") and ex.get("answer_options") and r.get("answer_diagnosis") in ex["answer_options"]:     # Bethesda self-test
                opts = ex["answer_options"]
                r["choices"] = [{"question": r.get("question") or "Interpretation?", "options": opts,
                                 "answer": LET[opts.index(r["answer_diagnosis"])], "answer_text": r["answer_diagnosis"]}]
            r["source"] = r.get("source") or src
            r["reporting_system"] = SYSTEM_ALIAS.get(r.get("reporting_system"), r.get("reporting_system"))
            r["choices"] = norm_choices(r)
            imgs = []
            for im in r.get("images") or []:
                f = im.get("file")
                if f and os.path.exists(os.path.join(DATA, src, f)):
                    imgs.append({**im, "file": os.path.join("data", src, f)})
            if not imgs:
                dropped[src] += 1
                if r.get("source_url"):
                    links.append({"link_title": r.get("title"), **{k: r.get(k) for k in ("id", "source", "source_url", "source_document", "case_date", "organ_system",
                                                                                         "reporting_system", "answer_category", "answer_diagnosis", "credit", "license")}})
                continue
            r["images"] = imgs
            r["organ_system"] = ORGAN_ALIAS.get(r.get("organ_system"), r.get("organ_system"))
            r["answer_category_raw"] = r.get("answer_category")
            r["answer_category"] = canon_category(r.get("reporting_system"), r.get("answer_category"))
            r["accept"] = canon_also(r.get("reporting_system"), r.get("answer_category_raw"))
            cases.append(r)
    return cases, links, dropped


# ---------- audit overlay ----------
def read_json(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def img_key(file):
    """Stable key of an image in the overlay: its path below data/."""
    return file.replace(os.sep, "/").split("data/", 1)[-1]


def key_sig(c):
    """Rows of audit/dx_keys.json are shared by every record with the same site, system, category and diagnosis."""
    s = "|".join(str(c.get(k) or "").strip().lower() for k in ("organ_system", "reporting_system", "answer_category", "answer_diagnosis"))
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


def crop_file(parent, n):
    d, base = os.path.split(parent)
    return os.path.join(os.path.dirname(d), "derived", f"{os.path.splitext(base)[0]}_p{n}.jpg")


def ensure_crop(parent, n, box, named=None):
    out = os.path.join("data", named) if named else crop_file(parent, n)
    full = os.path.join(HERE, out)
    if not os.path.exists(full):
        from PIL import Image, ImageFile, PngImagePlugin
        PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        Image.MAX_IMAGE_PIXELS = None
        os.makedirs(os.path.dirname(full), exist_ok=True)
        Image.open(os.path.join(HERE, parent)).convert("RGB").crop(box).save(full, quality=93)
    return out


def set_fields(c, s):
    for k, v in s.items():
        if k == "organ_system":
            v = ORGAN_ALIAS.get(v, v)
        if k == "reporting_system":
            v = SYSTEM_ALIAS.get(v, v)
        if k == "answer_diagnosis" and v and c.get("answer_diagnosis") and _plain(v) != _plain(c["answer_diagnosis"]) and not c.get("source_wording"):
            c["source_wording"] = c["answer_diagnosis"]
        c[k] = v


def cut_sentences(text, quotes):
    """Remove the sentences of `text` that contain any of the quoted phrases. None if a phrase cannot be found."""
    if not text:
        return text
    parts = re.split(r"(?<=[.!?;])\s+|\n+", text)
    hit = False
    for q in quotes:
        qn = re.sub(r"\s+", " ", q).strip().strip(".").lower()
        if not qn:
            continue
        found = [i for i, p in enumerate(parts) if p is not None and qn in re.sub(r"\s+", " ", p).lower()]
        if not found:
            return None
        for i in found:
            parts[i] = None
        hit = True
    out = " ".join(p for p in parts if p).strip()
    return (out + " […]") if hit and out else (out or None)


def fix_choices(c, o, t):
    """Apply the audit's repairs to the source's questions. Positions count the scraped questions, then the restored ones, before any are dropped."""
    qs = list(c.get("choices") or [])
    n_scraped = len(qs)
    for q in t.get("add_choices", []):
        ok = len(q.get("options") or []) >= 2 and q.get("answer") and all(a in LET[:len(q["options"])] for a in q["answer"])
        qs.append({"question": q.get("question") or "", "options": q["options"], "answer": q["answer"]} if ok else None)
        if not ok:
            WARN.append(f"{c['id']}: a restored question has no usable key; left out")
    texts = {x["q"]: x for x in t.get("choices", [])}
    for fx in o.get("choices", []):
        i = fx["q"]
        if not (0 <= i < n_scraped) or qs[i] is None:
            continue
        if fx.get("drop") or (fx.get("needs_text") and i not in texts):
            qs[i] = None                       # repaired wording lives in data/_audit/text.json; without it the question is left out
            continue
        q = {**qs[i], **{k: texts.get(i, {}).get(k) for k in ("question", "options") if texts.get(i, {}).get(k)}}
        if "answer" in fx:
            q["answer"] = fx["answer"]
        if not all(a in LET[:len(q["options"])] for a in q["answer"]):
            WARN.append(f"{c['id']}: question {i + 1} key {q['answer']} does not fit its {len(q['options'])} options; left out")
            q = None
        qs[i] = q
    dx_q = o.get("dx_q", -1)
    dxq = qs[dx_q] if 0 <= dx_q < len(qs) else None
    c["choices"] = [q for q in qs if q is not None] or None
    c["dx_q"] = next(i for i, q in enumerate(c["choices"]) if q is dxq) if dxq is not None else -1


def apply_overlay(cases):
    ov = read_json(os.path.join(AUDIT, "overlay.json"), {})
    keys = read_json(os.path.join(AUDIT, "dx_keys.json"), {})
    text = read_json(os.path.join(DATA, "_audit", "text.json"), {})
    img_ov, crops, case_ov = ov.get("images", {}), ov.get("crops", {}), ov.get("cases", {})
    rows = {(r["source"], r.get("system"), r.get("raw"), r.get("dx")): r for r in ov.get("rows", [])}
    out, held = [], Counter()
    for c in cases:
        o, t = case_ov.get(c["id"], {}), text.get(c["id"], {})
        row = rows.get((c["source"], c.get("reporting_system"), c.get("answer_category_raw"), c.get("answer_diagnosis")), {})
        if o.get("exclude") or row.get("exclude"):
            held["excluded by the audit (reasons in audit/overlay.json)"] += 1
            continue
        for st in (row.get("set"), o.get("set"), t.get("set")):
            if st:
                set_fields(c, st)
        if "accept" in row or "accept" in o:
            c["accept"] = o.get("accept", row.get("accept"))
        c["category_inferred"] = bool(o.get("category_inferred", row.get("category_inferred")))
        c["audit_note"] = o.get("reader_note")
        fix_choices(c, o, t)
        if o.get("caption_order"):                 # a source that attached its legends to the wrong pictures
            caps = [im.get("caption") for im in c["images"]]
            for im, n in zip(c["images"], o["caption_order"]):
                im["caption"] = caps[n - 1] if 1 <= n <= len(caps) else None
        # images
        pre, post = [], []
        for im in c["images"]:
            k = img_key(im["file"])
            io = img_ov.get(k, {})
            im["kind"] = io.get("k", "cytology")
            for n, cr in enumerate(crops.get(k, []), 1):
                pre.append({"file": ensure_crop(im["file"], cr.get("n", n), cr["box"], cr.get("f")), "kind": cr.get("k", "cytology"), "crop": True})
            if io.get("p") != "drop":
                (post if io.get("p") == "post" or crops.get(k) else pre).append(im)
        if not pre:
            held["no image that can be shown before the answer"] += 1
            continue
        c["pre"], c["post"] = pre, post
        # text withheld until the answer
        if o.get("hide_history"):
            c["history_pre"] = None
        elif o.get("cut_history"):
            c["history_pre"] = cut_sentences(c.get("clinical_history"), o["cut_history"])
            if c["history_pre"] is None and c.get("clinical_history"):
                WARN.append(f"{c['id']}: a phrase marking a sentence to withhold is not in the history; whole history withheld")
        else:
            c["history_pre"] = c.get("clinical_history")
        c["question_pre"] = None if (o.get("hide_question") or c.get("choices")) else c.get("question")
        tidy_category(c)
        c["key_sig"], c["key_dx"] = key_sig(c), c.get("answer_diagnosis")      # the key belongs to the diagnosis as it stood before any display clean-up
        k = keys.get(c["key_sig"])
        if k and (k.get("f") or k.get("p")):
            c["dx_keys"] = {"f": k.get("f", []), "p": k.get("p", [])}
        c["cat_is_dx"] = bool(k and k.get("cat_is_dx") and c.get("answer_category"))
        if k and k.get("d"):                       # the same diagnosis without a trailing site or method note
            c["answer_diagnosis"] = k["d"]
        out.append(c)
    return out, held


def tidy_category(c):
    """A category question needs a category that is an option of the record's reporting system."""
    if c.get("answer_category") and not c.get("reporting_system"):
        c["answer_category"] = None           # a source's own scheme (its options are the source question, if any)
    if c.get("answer_category") and c["answer_category"] not in ORDER.get(c.get("reporting_system"), []):
        WARN.append(f"{c['id']}: category {c['answer_category']!r} is not an option of {c.get('reporting_system')}; category question dropped")
        c["answer_category"] = None
    c["accept"] = [a for a in c.get("accept") or [] if a in ORDER.get(c.get("reporting_system"), []) and a != c.get("answer_category")]


# ---------- output ----------
def keystream(cid, n):
    h = 2166136261
    for ch in cid.encode("utf-8"):
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    h = h or 0x9E3779B9
    out = bytearray()
    while len(out) < n:
        h ^= (h << 13) & 0xFFFFFFFF
        h ^= h >> 17
        h ^= (h << 5) & 0xFFFFFFFF
        out += h.to_bytes(4, "little")
    return bytes(out[:n])


def seal(obj, cid):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ks = keystream(cid, len(raw))
    return base64.b64encode((int.from_bytes(raw, "big") ^ int.from_bytes(ks, "big")).to_bytes(len(raw), "big")).decode("ascii") if raw else ""


def opaque(file, made, root=None):
    """Hard-link (or copy) an image to img/<hash>.<ext> below `root` (default: this folder) and return that path."""
    root = root or HERE
    src = os.path.join(HERE, file)
    if file not in made:
        h = hashlib.sha1()
        with open(src, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        ext = os.path.splitext(file)[1].lower() or ".jpg"
        rel = f"img/{h.hexdigest()[:20]}{ext}"
        dst = os.path.join(root, rel)
        if not os.path.exists(dst):
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
        made[file] = rel
    return made[file]


def finalize(cases, plain=False, put=None, root=None):
    """The public records for cases.js. `put(file, made)` stores a picture and returns its path in the page (default: opaque());
    `root` is the folder that receives img/ (default: this folder, whose img/ is then swept of unused pictures)."""
    sweep = put is None and root is None
    root = root or HERE
    if put is None:
        def put(file, made):
            return opaque(file, made, root)
    os.makedirs(os.path.join(root, "img"), exist_ok=True)
    made, out = {}, []
    for c in cases:
        has_cat = bool(c.get("answer_category"))
        qs = c.get("choices") or []
        dx_mcq = c["dx_q"] >= 0 or (has_cat and c["cat_is_dx"])
        typed = "key" if c.get("dx_keys") else None if (has_cat or dx_mcq or not c.get("answer_diagnosis")) else "self"
        if not (typed or has_cat or qs):
            continue                                        # nothing to answer
        seen = set()                                        # the same picture stored twice by a source is shown once
        for part in ("pre", "post"):
            keep = []
            for im in c[part]:
                f = put(im["file"], made)
                if f not in seen:
                    seen.add(f)
                    keep.append(im)
            c[part] = keep
        hidden = {
            "answer_category": c.get("answer_category"), "accept": c.get("accept") or [], "answer_diagnosis": c.get("answer_diagnosis"),
            "source_wording": c.get("source_wording"), "dx_keys": c.get("dx_keys"), "cat_is_dx": c["cat_is_dx"], "dx_q": c["dx_q"], "choices": qs,
            "category_inferred": c.get("category_inferred"), "audit_note": c.get("audit_note"),
            "pre_captions": [im.get("caption") or "" for im in c["pre"]],
            "post": [{"file": put(im["file"], made), "caption": im.get("caption") or "", "kind": im.get("kind")} for im in c["post"]],
            "history": c.get("clinical_history") if c.get("clinical_history") != c.get("history_pre") else None,
            "question": c.get("question") if (c.get("question") and c.get("question") != c.get("question_pre") and not qs) else None,
            "discussion": c.get("discussion"), "title": c.get("title"), "case_date": c.get("case_date"),
            "credit": c.get("credit"), "license": c.get("license"), "source_url": c.get("source_url"),
        }
        pub = {"id": c["id"], "source": c["source"], "organ_system": c.get("organ_system"), "reporting_system": c.get("reporting_system") if has_cat else None,
               "specimen": c.get("specimen"), "preparation": c.get("preparation"), "stain": c.get("stain"),
               "history": c.get("history_pre"), "history_cut": bool(c.get("clinical_history")) and c.get("clinical_history") != c.get("history_pre"),
               "question": c.get("question_pre"), "pre": [put(im["file"], made) for im in c["pre"]], "n_post": len(c["post"]),
               "cat": has_cat, "typed": typed, "mcq": len(qs)}
        hidden = {k: v for k, v in hidden.items() if k == "dx_q" or v not in (None, "", [], False)}
        if plain:
            pub["o"] = hidden
        else:
            pub["z"] = seal(hidden, c["id"])
        out.append({k: v for k, v in pub.items() if v not in (None, "", False)})
    live = set(made.values())
    if sweep:
        for f in os.listdir(os.path.join(HERE, "img")):      # images no longer referenced
            if "img/" + f not in live:
                os.remove(os.path.join(HERE, "img", f))
    return out, len(live)


def public_links(cases, links):
    """Link-only rows, without any that would reveal a quiz case."""
    urls = {c.get("source_url") for c in cases}
    return [l for l in links if l.get("source_url") not in urls]


def write_js(path, pub, links, cases, n_img, plain=False):
    opts = {}
    for c in cases:
        if c.get("answer_category"):
            opts.setdefault(c["reporting_system"], ORDER[c["reporting_system"]])
    meta = {"options": opts, "sealed": not plain, "cases": len(pub), "images": n_img}
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("window.QUIZ_META = " + json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.CASES = " + json.dumps(pub, ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.LINK_CASES = " + json.dumps(links, ensure_ascii=False, separators=(",", ":")) + ";\n")


def build(audit=True):
    cases, links, dropped = base_records()
    held = Counter()
    if audit:
        cases, held = apply_overlay(cases)
    else:
        for c in cases:
            c["pre"], c["post"], c["history_pre"], c["dx_q"], c["cat_is_dx"] = c["images"], [], c.get("clinical_history"), -1, False
            c["question_pre"] = None if c.get("choices") else c.get("question")
            tidy_category(c)
    return cases, links, dropped, held


def main():
    plain = "--plain" in sys.argv
    cases, links, dropped, held = build(audit="--no-audit" not in sys.argv)
    links = public_links(cases, links)
    pub, n_img = finalize(cases, plain)
    write_js(os.path.join(HERE, "cases.js"), pub, links, cases, n_img, plain)

    print(f"cases.js: {len(pub)} cases, {n_img} images ({sum(len(c['pre']) for c in pub)} shown before the answer, {sum(c.get('n_post', 0) for c in pub)} after)")
    for k, v in Counter(c["source"] for c in pub).items():
        print(f"  {k}: {v}")
    print("typed diagnosis:", dict(Counter(c.get("typed") or "not asked" for c in pub)), "| category question:", sum(1 for c in pub if c.get("cat")),
          "| source questions:", sum(1 for c in pub if c.get("mcq")))
    print(f"link-only cases: {len(links)}")
    if dropped:
        print(f"  no image on disk: {dict(dropped)}")
    for k, v in held.most_common():
        print(f"  held back, {k}: {v}")
    if WARN:
        print(f"{len(WARN)} warnings:")
        for w in WARN[:60]:
            print("  " + w)


def selftest():
    T = [("Milan", "Malignant: salivary duct carcinoma", "VI. Malignant"), ("Milan", "Suspicious for malignancy, favour salivary duct carcinoma", "V. Suspicious for malignancy"),
         ("Milan", "IVb. Salivary gland neoplasm of uncertain malignant potential (SUMP)", "IVB. SUMP"), ("Milan", "Neoplasm: Benign", "IVA. Benign neoplasm"),
         ("Bethesda (thyroid)", "Benign, negative for malignancy", "II. Benign"), ("Bethesda (thyroid)", "Malignant: Hurthle cell carcinoma", "VI. Malignant"),
         ("Bethesda (thyroid)", "Benign (Hashimoto thyroiditis with Hurthle cell change)", "II. Benign"), ("Bethesda (thyroid)", "Benign, i.e. colloid nodule", "II. Benign"),
         ("Bethesda (thyroid)", "IV. Follicular neoplasm or suspicious for a follicular neoplasm", "IV. Follicular neoplasm"),
         ("Bethesda (cervical)", "Atypical endometrial cells", "Atypical glandular cells (AGC)"), ("Bethesda (cervical)", "Atypical glandular cells of undetermined significance (AGUS)", "Atypical glandular cells (AGC)"),
         ("Bethesda (cervical)", "LSIL, cannot exclude HSIL", "LSIL"), ("Bethesda (cervical)", "Atypical glandular cells, cannot exclude AIS", "Adenocarcinoma in situ (AIS)"),
         ("Bethesda (cervical)", "satisfactory for evaluation", None), ("Bethesda (cervical)", "HSIL + AIS", "HSIL"), ("Bethesda (cervical)", "endometrial cells (woman >=45 y)", "NILM: endometrial cells (age threshold)"),
         ("Bethesda (cervical)", "ASC-H", "ASC-H"), ("Bethesda (cervical)", "NILM", "NILM"), ("Bethesda (cervical)", "adenocarcinoma", "Adenocarcinoma"),
         ("Paris", "High-grade urothelial carcinoma with squamous differentiation", "HGUC"), ("Paris", "Negative for high-grade urothelial carcinoma (NHGUC)", "Negative for HGUC (NHGUC)"),
         ("Paris", "Suspicious for high-grade urothelial carcinoma", "Suspicious for HGUC (SHGUC)"),
         ("Papanicolaou Society (pancreaticobiliary)", "Neoplastic: other (mucinous cyst), negative for high-grade atypia", "Neoplastic: other")]
    bad = [(s, r, canon_category(s, r), want) for s, r, want in T if canon_category(s, r) != want]
    assert canon_also("Bethesda (cervical)", "HSIL + AIS") == ["Adenocarcinoma in situ (AIS)"]
    q = norm_choices({"id": "t1", "choices": ["NILM", "NILM endocervical cells", "NILM herpes"], "answer_category": "NILM", "answer_diagnosis": "NILM herpes"})
    assert q[0]["answer"] == ["C"], q
    q = norm_choices({"id": "t2", "reporting_system": "Paris", "choices": ["Negative for High Grade Urothelial Carcinoma (NHGUC)", "Atypical Urothelial Cells (AUC)"], "answer_category": "NHGUC"})
    assert q[0]["answer"] == ["A"], q
    assert norm_choices({"id": "t3", "choices": [{"question": "q", "options": ["a", "b", "c", "d"], "answer": "H"}]}) is None
    assert norm_choices({"id": "t4", "choices": [{"question": "q", "options": ["a", "b"] * 3, "answer": "B"}]})[0]["options"] == ["a", "b"]
    obj = {"a": "é✓", "b": [1, 2, 3]}
    raw = base64.b64decode(seal(obj, "x-1"))
    assert json.loads(bytes(a ^ b for a, b in zip(raw, keystream("x-1", len(raw)))).decode("utf-8")) == obj
    assert cut_sentences("A 60-year-old man. Biopsy showed melanoma. Now a neck mass.", ["biopsy showed melanoma"]) == "A 60-year-old man. Now a neck mass. […]"
    for b in bad:
        print("category rule:", b)
    print("selftest", "FAILED" if bad else "ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
