#!/usr/bin/env python3
"""Merge data/<source>/cases.jsonl into cases.js for quiz.html.

Steps:
  1. read every source's records, normalise reporting-system categories and multiple-choice keys;
  2. apply the audit (audit/overlay.json, audit/dx_keys.json and, if present, data/_audit/text.json):
     which images may be shown before the answer, crops of cytology panels cut from mixed figures,
     corrected fields, withheld history or question text, excluded records, accepted typed answers;
  3. give every image an opaque name under img/ (hard links, so the source cannot be read off a file name),
     and pack everything that must stay hidden until the answer into one sealed string per case;
  4. write the categories one step apart (audit/category_steps.json, edited by hand) into cases.js beside the option
     lists, for the partial credit of a category one step away.

Every build, with or without the audit, reads audit/category_steps.json first and stops before writing anything if it
is missing or has a faulty entry (an unknown system or category, a system written twice, a pair that is not two
category names or names one twice, a pair given twice in either order), naming the entry.

The seal is obfuscation, not security: it stops answers being read by opening cases.js or the page source,
but anyone who reads quiz.html can undo it.

Usage (run from cytology-quiz/):
  python3 -I tools/build_quiz_data.py              build cases.js and img/
  python3 -I tools/build_quiz_data.py --plain      the same without sealing (for debugging)
  python3 -I tools/build_quiz_data.py --no-audit   the same without the audit (the table of category steps is still read)
  python3 -I tools/build_quiz_data.py --selftest   check the category and answer-key rules and the table of category steps
  python3 -I tools/build_quiz_data.py --help       print this text and stop (also -h)
An argument not listed here stops the tool with a message before anything is read or written.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter

OPTIONS = ("--plain", "--no-audit", "--selftest")


def check_args(args):
    """--help or -h prints the usage above and stops; an argument the tool does not know stops it with a message (exit 2).
    Both happen before anything is read or written."""
    if "--help" in args or "-h" in args:
        print(__doc__.strip())
        sys.exit(0)
    unknown = [a for a in args if a not in OPTIONS]
    if unknown:
        print(f"build_quiz_data.py: unknown argument {' '.join(unknown)} (the options are {', '.join(OPTIONS)}, --help); nothing was read or written",
              file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    check_args(sys.argv[1:])

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dxmatch as M  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")
AUDIT = os.path.join(HERE, "audit")
SOURCES = sorted(d for d in os.listdir(DATA) if os.path.exists(os.path.join(DATA, d, "cases.jsonl"))) if os.path.isdir(DATA) else []
NULLISH = {"", "none", "null", "n/a", "unknown"}
WARN = []
MARK = {"vocab": [], "rows": {}, "sys": {}, "labels": {}}     # what the marking of a typed diagnosis needs besides a record's own key; filled by build()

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


OPT_MARK = re.compile(r"^\s*(\(?)([A-Za-z]|\d{1,2})([).:])\s+")


def strip_markers(opts):
    """Options without the source's own letters ("A) ...", "B. ...", "(c) ...", "1) ..."), which the page adds itself.
    Only when every option carries one, in one style, running A, B, C ... (or a, b, c ... or 1, 2, 3 ...) from the first,
    so that "A. fumigatus" or "B cell lymphoma" in a list without markers stays whole. Returns (options, stripped)."""
    ms = [OPT_MARK.match(o) if isinstance(o, str) else None for o in opts]
    if len(opts) < 2 or not all(ms) or len({(m.group(1), m.group(3)) for m in ms}) != 1 or (ms[0].group(1) and ms[0].group(3) != ")"):
        return opts, False
    n, got = len(opts), [m.group(2) for m in ms]
    if got not in (list(LET[:n]), list(LET[:n].lower()), [str(i) for i in range(1, n + 1)]) or any(not o[m.end():].strip() for o, m in zip(opts, ms)):
        return opts, False
    return [o[m.end():].strip() for o, m in zip(opts, ms)], True


def strip_answer_text(text):
    """An answer text such as "C) Small cell carcinoma" (or several joined by ' / '), for a question whose markers were stripped."""
    return " / ".join(OPT_MARK.sub("", t, count=1) for t in str(text).split(" / ")) if text else text


# words that change what an answer means: a containment that leaves one of them over does not count when another option carries it
# ("high grade urothelial carcinoma" inside "suspicious for high grade urothelial carcinoma" when "Suspicious for HGUC" is an option)
QUALIFIER = {"suspicious", "suspect", "suspected", "suspicion", "negative", "positive", "atypical", "atypia", "favor", "favour", "favoring", "favouring",
             "cannot", "exclude", "excluded", "no", "not", "non", "without", "possible", "possibly", "probable", "probably", "indeterminate",
             "undetermined", "uncertain", "low", "high", "rule", "versus", "vs"}


def match_options_how(options, groups, system=None):
    """(indices, group number, kind) of the options that a record's answer fields point at, or ([], None, None).

    Kinds, strictest first: 1 exact text, 2 abbreviation in brackets or the text without its bracket, 3 same canonical category,
    4 unique containment. A stricter kind on any group wins over a looser kind on an earlier group; within a kind the earlier group wins."""
    P = [_plain(o) for o in options]
    words = [set(p.split()) for p in P]
    for n, g in enumerate(groups):                     # 1: exact text
        idx = sorted({i for c in g for i, p in enumerate(P) if _plain(c) and p == _plain(c)})
        if idx:
            return idx, n, 1
    for n, g in enumerate(groups):                     # 2: abbreviation in brackets, or the text without its bracket
        for c in g:
            pc = _plain(c)
            idx = [i for i, o in enumerate(options) if pc and (pc in {_plain(m) for m in re.findall(r"\(([^)]+)\)", o)} or _plain(re.sub(r"\([^)]*\)", "", o)) == pc)]
            if len(idx) == 1:
                return idx, n, 2
    if system in CANON:
        for n, g in enumerate(groups):                 # 3: same canonical category
            for c in g:
                cc = canon_category(system, c)
                idx = [i for i, o in enumerate(options) if _plain(c) and cc in ORDER[system] and canon_category(system, o) == cc]
                if len(idx) == 1:
                    return idx, n, 3
    for n, g in enumerate(groups):                     # 4: one option contained in the answer or the answer in one option, with no qualifier left over
        for c in g:
            pc = _plain(c)
            if not pc:
                continue
            wc = set(pc.split())
            idx = [i for i, p in enumerate(P) if p and (re.search(r"\b" + re.escape(pc) + r"\b", p) or re.search(r"\b" + re.escape(p) + r"\b", pc))
                   and not any(words[j] & (wc ^ words[i]) & QUALIFIER for j in range(len(P)) if j != i)]
            if len(idx) == 1:
                return idx, n, 4
    return [], None, None


def match_options(options, groups, system=None):
    """Indices of the options that a record's answer fields point at (see match_options_how)."""
    return match_options_how(options, groups, system)[0]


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
        ch = strip_markers(_dedupe_options(list(ch)))[0]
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
        opts, cut = strip_markers(_dedupe_options(list(q["options"])))
        if cut and q.get("answer_text"):
            q = {**q, "answer_text": strip_answer_text(q["answer_text"])}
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


# ---------- link-only rows ----------
TITLE_STOP = set("a an the of and or in with for to on by from at as is are was this that case cases quiz nos type not otherwise specified "
                 "consistent suggestive favor favour see discussion".split())
TITLE_GENERIC = set("cell cells cytology cytologic cytological cytopathology smear smears fna fine needle aspiration aspirate aspirates biopsy "
                    "specimen specimens sample stain stained pap test liquid based thinprep surepath diff quik papanicolaou giemsa h e he mag high "
                    "very low intermed intermediate extremely power view image figure file jpg alt r1 r2 r3 original annotated arr microscopy "
                    "cytoweb cytoquiz picture atlas page vol month unknown slide fluid wash washing brush brushing touch prep rose gms methylene "
                    "blue wet mount rbc oral "
                    "thyroid lung lungs pulmonary breast lymph node nodes salivary parotid submandibular gland glands urine urinary bladder pleural "
                    "peritoneal ascitic ascites effusion effusions serous mesothelial cervical cervix cervicovaginal vaginal gynecologic gynaecologic "
                    "pancreas pancreatic biliary bile duct liver hepatic kidney renal adrenal skin subcutaneous bone soft tissue head neck mediastinum "
                    "mediastinal cns csf cerebrospinal eye orbit anal spleen splenic ovary ovarian uterus uterine bronchial bal sputum".split())


def _title_words(text):
    """Lower-case words of a title or diagnosis without "File:", a file extension, bracketed numbers or punctuation, lightly stemmed."""
    t = re.sub(r"^\s*file:\s*", "", str(text or ""), flags=re.I)
    t = re.sub(r"\.(jpe?g|png|gif|tiff?|svg|webp)\s*$", "", t, flags=re.I)
    t = re.sub(r"[(\[]\s*\d+\s*[)\]]", " ", t)
    words = re.findall(r"[a-z0-9]+", t.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "is", "us")) else w for w in words]


def _has_run(hay, needle):
    """Whether the word list `needle` occurs in `hay` as consecutive words."""
    n = len(needle)
    return n > 0 and any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


def title_reveals(title, dx, category=None, system=None):
    """Whether a link-only row's title gives its answer away: it contains the diagnosis or the category (or the category's abbreviation),
    the diagnosis holds every distinctive word of the title (a title that names only the organ, specimen or case number has none), or the title holds
    two thirds or more of the diagnosis's distinctive words."""
    tw = _title_words(title)
    if not tw:
        return False
    if _has_run(tw, ["bethesda", "category"]) or re.search(r"\bcategory\s+(?:[ivx]+[ab]?)\b", str(title), flags=re.I):
        return True                                                  # names a reporting category ("Bethesda category V")
    dw = _title_words(dx)
    if dw and _has_run(tw, dw):
        return True
    names = []
    if category:
        cc = canon_category(system, category) if system in CANON else category
        for lab in {category, cc or ""}:
            m = re.match(r"^\s*(?:category\s+)?([ivx]+[ab]?)\.?\s+(.*)$", lab, flags=re.I)
            if m:                                                    # "VI. Malignant": "category vi", or the words after the numeral
                names += [["category", m.group(1).lower()], _title_words(m.group(2))]
            else:
                names.append(_title_words(lab))
            names += [_title_words(a) for a in re.findall(r"\(([^)]+)\)", lab)]
            names.append(_title_words(re.sub(r"\([^)]*\)", "", lab)))
    if any(n and _has_run(tw, n) for n in names):
        return True
    distinct = lambda ws: [w for w in dict.fromkeys(ws) if w not in TITLE_STOP and w not in TITLE_GENERIC and not w.isdigit()]
    within = lambda w, ws: any(_near(w, x) for x in ws)
    if distinct(tw) and all(within(w, dw) for w in distinct(tw)):  # every distinctive word of the title is a word of the diagnosis
        return True
    for d in (dw, _title_words(re.sub(r"\([^)]*\)", " ", str(dx or "")))):   # also the diagnosis without its bracketed synonym
        dd = distinct(d)
        if dd and sum(within(w, tw) for w in dd) >= 2 / 3 * len(dd):
            return True
    return False


def _near(a, b):
    """Same word, or for words of six letters or more one letter apart (a source's typo: "Pneumoycystis")."""
    if a == b:
        return True
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


# titles that point at the answer in other words: shown only with the answer
TITLE_HINTS = {
    "bac-2026-03",                                          # a joint aspirate "following total hip replacement": metallosis
    "bac-2026-02", "bac-2023-08",                           # "showing a common malignancy", "an unusual variant of a common malignancy"
    "cj-17-23", "lpath-0043", "lpath-0045", "lpath-0107",   # "Rare infection ...", "Fungi", "Microorganisms": the kind of answer (the lpath rows are
                                                            # listed only while no case shares their page, but the rule holds for them too)
    "sgcq-cotm-2020-05", "sgcq-cotm-2021-03",               # "A tricky pleural fluid" (macrophages, not signet-ring cells), "Odd cells in the urine" (a contaminant)
    "sgcq-cotm-2021-05", "bac-2024-06",                     # "Strange finding in a BAL" (corpora amylacea), "Unusual finding in a suspected haematoma":
                                                            # each says the answer is a mimic or curiosity, not the expected lesion
    "sgcq-cotm-2020-06", "sgcq-cotm-2020-07",               # "A ghastly neck lump" (ghost cells: pilomatrixoma), "A groovy ... lesion" (grooved nuclei: LCH)
    "sgcq-cotm-2020-10", "sgcq-cotm-2021-02",               # "A spindly neck lump" (nodular fasciitis), "A spine-tingling mass" (ependymoma)
    "sgcq-cotm-2021-07",                                    # "Marbles in the abdomen": many small round nodules (desmoplastic small round cell tumour)
}


def link_row(r):
    """A link-only row. A title that gives the answer away is not shown with the row; it goes to "title_after", shown with the answer."""
    row = {k: r.get(k) for k in ("id", "source", "source_url", "source_document", "case_date", "organ_system", "reporting_system", "answer_category",
                                 "answer_diagnosis", "credit", "license")}
    title, answered = str(r.get("title") or ""), bool(r.get("answer_diagnosis") or r.get("answer_category"))
    described = answered and (title.lower().startswith("file:") or r.get("id") in TITLE_HINTS)     # a file name describes the picture; words cannot always tell
    if described or title_reveals(r.get("title"), r.get("answer_diagnosis"), r.get("answer_category"), r.get("reporting_system")):
        return {**row, "title_after": r.get("title")}
    return {"link_title": r.get("title"), **row}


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
            r["flat_q"] = bool(r.get("choices")) and all(isinstance(x, str) for x in r["choices"])   # one question built from a list of option strings
            r["choices"] = norm_choices(r)
            imgs = []
            for im in r.get("images") or []:
                f = im.get("file")
                if f and os.path.exists(os.path.join(DATA, src, f)):
                    imgs.append({**im, "file": os.path.join("data", src, f)})
            if not imgs:
                dropped[src] += 1
                if r.get("source_url"):
                    links.append(link_row(r))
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


def _q_sig(q):
    return _plain(q.get("question") or ""), tuple(_plain(x) for x in q["options"])


def _key_follows(c, q):
    """Does the key of a question built from a flat option list still name the record's answer? Not when it was keyed by a diagnosis
    the audit replaced: that question asks something else (iac-cq19 keyed the mimic chondrosarcoma; the diagnosis is chordoma). A key that
    is only a word of the new diagnosis does not count (jhu-63 asks the primary site, "Lung", of a metastatic lung adenocarcinoma)."""
    if not c.get("source_wording"):
        return True
    groups = [g for g in ([c.get("answer_diagnosis")], [a.strip() for a in str(c.get("answer_category") or "").split(" / ")]) if any(g)]
    idx, _, kind = match_options_how(q["options"], groups, c.get("reporting_system"))
    return kind in (1, 2, 3) and sorted(LET[i] for i in idx) == sorted(q["answer"])


def fix_choices(c, o, t):
    """Apply the audit's repairs to the source's questions. Positions count the scraped questions, then the restored ones, before any are dropped.

    The diagnosis question is the overlay's dx_q (-1: the audit ruled there is none). A record without that ruling (a review that did not work
    on its questions writes none) whose one question was built from a flat list of options keyed by its answer fields, as the audit left them
    (_key_follows), has that question as its diagnosis question (a mere repeat of the category question is removed later, by category_repeats())."""
    qs = list(c.get("choices") or [])
    n_scraped = len(qs)
    for q in t.get("add_choices", []):
        ok = len(q.get("options") or []) >= 2 and q.get("answer") and all(a in LET[:len(q["options"])] for a in q["answer"])
        qs.append({"question": q.get("question") or "", "options": strip_markers(q["options"])[0], "answer": q["answer"]} if ok else None)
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
        if texts.get(i, {}).get("options"):
            q["options"], cut = strip_markers(q["options"])
            if cut and q.get("answer_text"):
                q["answer_text"] = strip_answer_text(q["answer_text"])
        if "answer" in fx:
            q["answer"] = fx["answer"]
        if not all(a in LET[:len(q["options"])] for a in q["answer"]):
            WARN.append(f"{c['id']}: question {i + 1} key {q['answer']} does not fit its {len(q['options'])} options; left out")
            q = None
        qs[i] = q
    c["dx_q_ruled"] = "dx_q" in o            # a note alone is no ruling: it may be about the answer's wording only (basel-urine-49)
    dx_q = o["dx_q"] if "dx_q" in o else 0 if c.get("flat_q") and n_scraped == 1 and qs[0] and _key_follows(c, qs[0]) else -1
    dxq = qs[dx_q] if 0 <= dx_q < len(qs) else None
    keep, first = [], {}                       # the same question twice (a restored copy of a scraped one, or a source that repeats it) is kept once
    for q in qs:
        if q is None:
            continue
        sig = _q_sig(q)
        if sig in first:
            if sorted(first[sig]["answer"]) != sorted(q["answer"]):
                WARN.append(f"{c['id']}: the same question appears twice with keys {first[sig]['answer']} and {q['answer']}; the first is kept")
            if q is dxq:
                dxq = first[sig]
            continue
        first[sig] = q
        keep.append(q)
    c["choices"] = keep or None
    c["dx_q"] = next(i for i, q in enumerate(keep) if q is dxq) if dxq is not None else -1


# words with which reporting systems name their categories; an option with any other word names a diagnosis, not a category
CAT_WORDS = set(re.findall(r"[a-z0-9]+", " ".join(x for v in ORDER.values() for x in v).lower())) | set(
    "a an the of or for by in with and cells cell lesion intraepithelial undetermined undertermined uncertain significance potential "
    "squamous glandular endocervical endometrial urothelial salivary gland grade low high carcinoma neoplasm neoplastic negative positive "
    "malignancy malignancies malignant primary metastatic other cannot exclude situ shed woman aged 45 older ascus asc us h aec aemc adc scc "
    "lgun nhguc shguc hguc auc sump aus nd nfm sfm mal nilm lsil hsil ais agc agus i ii iii iv iva ivb v vi "
    "favor favour not otherwise specified nos".split())     # "Atypical glandular cells, favor neoplastic" / "..., not otherwise specified" (pscotm-2025-06)


CAT_WORDING = {"Bethesda (anal)": "Bethesda (cervical)"}    # a system whose options are worded as in another (anal cytology uses the cervical terms)


def category_option(system, opt):
    """The category of `system` that an option names in the system's own kind of wording, else None ("Sarcoma" maps to a category but is a diagnosis)."""
    cc = canon_category(system, opt)
    return cc if cc in ORDER[system] and set(_plain(opt).split()) <= CAT_WORDS else None


def category_repeats(c):
    """Leave out a source question that only repeats the page's category question: (nearly) every option names a category of the record's
    reporting system, at least three different ones, and the keyed options name the record's category (or one it also accepts). A question whose
    key is one of several options of the same category asks something finer (endocervical or endometrial AGC: bwisc-st09) and stays. A question of
    that kind in a record that gets no category question is the diagnosis-stage question instead, unless the audit ruled on it.
    Returns the questions left out."""
    system, cat = c.get("reporting_system"), c.get("answer_category")
    rules = system if system in CANON else CAT_WORDING.get(system)
    qs, gone = c.get("choices") or [], []
    if not qs or not rules:
        return gone
    dxq = qs[c["dx_q"]] if c["dx_q"] >= 0 else None
    keep = []
    for q in qs:
        canon = [category_option(rules, x) for x in q["options"]]
        is_cat = sum(x is not None for x in canon) >= max(3, 0.8 * len(canon)) and len(set(canon) - {None}) >= 3
        keyed = {canon[LET.index(a)] for a in q["answer"]} if is_cat else set()
        finer = any(x in keyed and LET[j] not in q["answer"] for j, x in enumerate(canon))
        if is_cat and not finer and cat and cat in keyed and keyed <= {cat, *(c.get("accept") or [])}:
            gone.append(q)
            continue
        if is_cat and not cat and dxq is None and not c.get("dx_q_ruled"):
            dxq = q
        keep.append(q)
    c["choices"] = keep or None
    c["dx_q"] = next((i for i, q in enumerate(keep) if q is dxq), -1)
    if any(q.get("question") == c.get("question") for q in gone):
        c["question"] = None                  # the text of the question left out ("Select your interpretation:") is not shown after the answer either
    return gone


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
        category_repeats(c)
        c["key_sig"], c["key_dx"] = key_sig(c), c.get("answer_diagnosis")      # the key belongs to the diagnosis as it stood before any display clean-up
        k = keys.get(c["key_sig"])
        if k and (k.get("f") or k.get("p")):
            c["dx_keys"] = {"f": k.get("f", []), "p": k.get("p", [])}
        c["cat_is_dx"] = bool(k and k.get("cat_is_dx") and c.get("answer_category"))
        if k and k.get("d"):                       # the same diagnosis without a trailing site or method note
            c["answer_diagnosis"] = k["d"]
        out.append(c)
    return out, held


# The categories of each reporting system as answer keys (the syntax of audit/dx_keys.json). The marking uses them to tell a category typed in front
# of a diagnosis from a diagnosis: the record's own category there is skipped, another one is a different answer named first (tools/dxmatch.py: grade()).
# A label is loose on purpose where a system words a category in several ways, and strict where a loose word would name two categories.
_ND = [["nondiagnostic|unsatisfactory|inadequate|insufficient"]]
_BEN = [["benign|negative for malignancy|negative"]]
_ATY = [["atypical|atypia"]]
_AUS = [["aus|undetermined significance"]]
_SUS = [["suspicious malignancy|suspicion malignancy|sfm"]]       # "suspicious for a follicular neoplasm" is another category
_MAL = [["malignant|positive for malignancy", "!suspicious|suspicion|suspect"]]
_NEG = [["nfm|negative for malignancy|negative|benign"]]
_NEGP = [["negative for malignancy|negative"]]     # where "benign" belongs to another category ("Neoplastic: benign")
LABELS = {
    "Bethesda (cervical)": {
        "Unsatisfactory for evaluation": _ND,
        "NILM": [["nilm|negative for intraepithelial lesion", "!endometrial cells"]],
        "NILM: endometrial cells (age threshold)": [["endometrial cells", "!atypical|adenocarcinoma|carcinoma|agc"]],
        "ASC-US": [["ascus|asc us|atypical squamous undetermined significance"]],
        "ASC-H": [["asch|asc h"]],
        "LSIL": [["lsil|lgsil|low grade squamous intraepithelial lesion|low grade sil"]],
        "HSIL": [["hsil|hgsil|high grade squamous intraepithelial lesion|high grade sil"]],
        "Squamous cell carcinoma": [["squamous cell carcinoma|squamous carcinoma|scc", "!in situ"]],
        "Atypical glandular cells (AGC)": [["agc|atypical glandular|atypical endocervical|atypical endometrial"]],
        "Adenocarcinoma in situ (AIS)": [["ais|adenocarcinoma in situ"]],
        "Adenocarcinoma": [["adenocarcinoma", "!in situ|ais"]],
        "Other malignant neoplasm": [["other malignant neoplasm|other malignancy|other malignancies"]],
    },
    "Bethesda (thyroid)": {
        "I. Nondiagnostic": _ND, "II. Benign": _BEN, "III. Atypia of undetermined significance (AUS)": [["aus|undetermined significance|flus"]],
        "IV. Follicular neoplasm": [["follicular neoplasm|fn|sfn"]], "V. Suspicious for malignancy": _SUS, "VI. Malignant": _MAL,
    },
    "Milan": {
        "I. Non-diagnostic": _ND, "II. Non-neoplastic": [["nonneoplastic"]], "III. AUS": _AUS, "IVA. Benign neoplasm": [["benign neoplasm|benign tumor"]],
        "IVB. SUMP": [["sump|uncertain malignant potential"]], "V. Suspicious for malignancy": _SUS, "VI. Malignant": _MAL,
    },
    "Paris": {
        "Non-diagnostic": _ND, "Negative for HGUC (NHGUC)": [["nhguc|negative for hguc|negative for high grade urothelial carcinoma|negative for malignancy|negative"]],
        "Atypical urothelial cells (AUC)": [["auc|atypical urothelial"]], "Suspicious for HGUC (SHGUC)": [["shguc|suspicious for hguc|suspicious for high grade urothelial carcinoma"]],
        "HGUC": [["hguc|high grade urothelial carcinoma", "!suspicious|suspicion|negative|atypical|nhguc|shguc"]], "Other malignancies": [["other malignancies|other malignancy|other malignant"]],
    },
    "International System (serous fluid)": {
        "Nondiagnostic (ND)": _ND, "Negative for malignancy (NFM)": _NEG, "Atypia of undetermined significance (AUS)": _AUS, "Suspicious for malignancy (SFM)": _SUS,
        "Malignant (MAL)": [["mal|malignant|positive for malignancy", "!suspicious|suspicion|suspect|sfm"]],
    },
    "WHO pancreaticobiliary cytology": {
        "Insufficient/inadequate/non-diagnostic": _ND, "Benign/negative for malignancy": [["benign|negative for malignancy|negative"]], "Atypical": _ATY,
        "Pancreaticobiliary neoplasm, low risk/grade (PaN-low)": [["pan low|panlow|low risk|neoplasm low grade"]],
        "Pancreaticobiliary neoplasm, high risk/grade (PaN-high)": [["pan high|panhigh|high risk|neoplasm high grade"]], "Suspicious for malignancy": _SUS, "Malignant": _MAL,
    },
    "WHO lung cytology": {"Insufficient/inadequate/non-diagnostic": _ND, "Benign": _BEN, "Atypical": _ATY, "Suspicious for malignancy": _SUS, "Malignant": _MAL},
    "IAC Yokohama": {"Insufficient/inadequate": _ND, "Benign": _BEN, "Atypical": _ATY, "Suspicious of malignancy": _SUS, "Malignant": _MAL},
    "IAC Sydney": {"Inadequate/non-diagnostic": _ND, "Benign": _BEN, "Atypical": _ATY, "Suspicious": [["suspicious|suspicion|suspect"]], "Malignant": _MAL},
    "Papanicolaou Society (pancreaticobiliary)": {
        "Nondiagnostic": _ND, "Negative (for malignancy)": _NEGP, "Atypical": _ATY, "Neoplastic: benign": [["neoplastic benign|benign neoplasm"]], "Neoplastic: other": [["neoplastic other"]],
        "Suspicious (for malignancy)": _SUS, "Positive/malignant": [["malignant|positive for malignancy|positive", "!suspicious|suspicion|suspect"]],
    },
    "Papanicolaou Society (respiratory)": {
        "Nondiagnostic": _ND, "Negative (for malignancy)": _NEGP, "Atypical": _ATY, "Neoplastic (benign neoplasm or low-grade carcinoma)": [["neoplastic|benign neoplasm|low grade carcinoma", "!nonneoplastic"]],
        "Suspicious for malignancy": _SUS, "Positive for malignancy": _MAL,
    },
}
LABELS["Bethesda (anal)"] = {k: LABELS["Bethesda (cervical)"][k] for k in ("Unsatisfactory for evaluation", "NILM", "ASC-US", "ASC-H", "LSIL", "HSIL", "Squamous cell carcinoma")}


ADEQUACY = {"satisfactory", "adequate", "for", "evaluation", "interpretation", "specimen", "sample", "adequacy"}


def label_rows():
    """{system: [{"f": alternatives, "cat": option}, ...]} for every option of every reporting system."""
    return {system: [{"f": LABELS[system][o], "cat": o} for o in opts] for system, opts in ORDER.items()}


def marking_tables(cases):
    """What the page needs to mark a typed diagnosis besides a record's own key (tools/dxmatch.py: slip(), rivals()): the vocabulary of all answer keys,
    for each organ site one row per distinct diagnosis, the sites that share a reporting system (an anal Pap is marked against the cervical diagnoses
    too), and the category labels of each system."""
    rows, seen, sites = {}, set(), {}
    for c in cases:
        if not c.get("dx_keys"):
            continue
        site = c.get("organ_system") or ""
        if c.get("reporting_system") and site not in sites.setdefault(c["reporting_system"], []):
            sites[c["reporting_system"]].append(site)
        if c["dx_keys"]["f"] and c["key_sig"] not in seen:
            seen.add(c["key_sig"])
            # a statement of adequacy is no diagnosis: as a rival it would hold "Satisfactory for evaluation. HSIL" against every case of the site
            f = [alt for alt in c["dx_keys"]["f"] if not all(set(M.syn_of(syn)[0]) <= ADEQUACY for term in alt if not term.startswith("!") for syn in term.split("|"))]
            row = {"f": f, "d": c["key_dx"], "cat": c.get("answer_category"), "x": c["cat_is_dx"]}
            if f:
                rows.setdefault(site, []).append({k: v for k, v in row.items() if v})
    for a, b in CAT_WORDING.items():                           # two systems worded alike share their sites: an anal Pap is marked against the cervical diagnoses too
        if a in sites and b in sites:
            sites[a] = sites[b] = sites[a] + [s for s in sites[b] if s not in sites[a]]
    return {"vocab": M.vocab_of([c["dx_keys"] for c in cases if c.get("dx_keys")]), "rows": rows, "sys": {k: sorted(v) for k, v in sites.items()},
            "labels": {k: v for k, v in label_rows().items() if k in sites}}


def marking_ctx(c):
    """The ctx argument of dxmatch.grade() for a record of an audited build, as the page builds it from the case (quiz.html: markCtx()).
    A record without a category question has no reporting system for the page, and none here."""
    site, system = c.get("organ_system") or "", c.get("reporting_system") if c.get("answer_category") else None
    rows = list(MARK["rows"].get(site, []))
    for s in MARK["sys"].get(system, []):
        if s != site:
            rows += MARK["rows"].get(s, [])
    return {"d": c.get("key_dx"), "cat": c.get("answer_category"), "accept": c.get("accept") or [], "x": c.get("cat_is_dx"), "rows": rows, "labels": MARK["labels"].get(system, []),
            "also": [t for t in (c.get("answer_diagnosis"), c.get("source_wording")) if t and t != c.get("key_dx")]}


def tidy_category(c):
    """A category question needs a category that is an option of the record's reporting system."""
    if c.get("answer_category") and not c.get("reporting_system"):
        c["answer_category"] = None           # a source's own scheme (its options are the source question, if any)
    if c.get("answer_category") and c["answer_category"] not in ORDER.get(c.get("reporting_system"), []):
        WARN.append(f"{c['id']}: category {c['answer_category']!r} is not an option of {c.get('reporting_system')}; category question dropped")
        c["answer_category"] = None
    c["accept"] = [a for a in c.get("accept") or [] if a in ORDER.get(c.get("reporting_system"), []) and a != c.get("answer_category")]


# ---------- output ----------
MARK_ID = "quiz-mark"      # seals the marking tables as a case id seals a case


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
            "key_dx": c.get("key_dx") if c.get("dx_keys") and c.get("key_dx") != c.get("answer_diagnosis") else None,     # the diagnosis the key was written for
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


STEPS_FILE = os.path.join(AUDIT, "category_steps.json")


def load_steps(path=None, order=None):
    """The categories one step apart, per reporting system, from audit/category_steps.json (edited by hand):
    {"systems": {system: {"pairs": [[label, label], ...], "note": "..."}}}. Returns {system: [[i, j], ...]}, the positions of the two
    labels in ORDER[system], in the order of the file. Refuses (ValueError naming the entry) an unknown system or label, a system written
    twice, a pair that is not two labels or names one label twice, a pair given twice in either order, and a file it cannot read."""
    path, order = path or STEPS_FILE, order or ORDER
    where = os.path.basename(path)

    def no_twice(items):                      # json.load would keep only the last of two blocks of one system, silently
        seen = set()
        for k, _ in items:
            if k in seen:
                raise ValueError(f'{where}: "{k}" is written twice; give each reporting system one block')
            seen.add(k)
        return dict(items)
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh, object_pairs_hook=no_twice)
    except FileNotFoundError:
        raise ValueError(f"{where}: not found ({path}); it lists the categories one step apart and is needed by every build")
    except json.JSONDecodeError as e:
        raise ValueError(f"{where}: not valid JSON ({e})")
    except UnicodeDecodeError as e:
        raise ValueError(f"{where}: not readable as UTF-8 text ({path}: {e.reason} at byte {e.start})")
    except OSError as e:
        raise ValueError(f"{where}: cannot be read ({path}: {e.strerror or e})")
    systems = raw.get("systems") if isinstance(raw, dict) else None
    if not isinstance(systems, dict):
        raise ValueError(f'{where}: expected {{"systems": {{reporting system: {{"pairs": [[category, category], ...]}}}}}}')
    out = {}
    for system, entry in systems.items():
        if system not in order:
            raise ValueError(f'{where}: unknown reporting system "{system}" (known: {", ".join(order)})')
        pairs = entry.get("pairs") if isinstance(entry, dict) else None
        if not isinstance(pairs, list):
            raise ValueError(f'{where}: "{system}" has no list of "pairs"')
        seen, got = {}, []
        for n, p in enumerate(pairs, 1):
            name = f'{where}: "{system}", pair {n} {json.dumps(p, ensure_ascii=False)}'
            if not (isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p)):
                raise ValueError(f"{name}: a pair is a list of two category names")
            for x in p:
                if x not in order[system]:
                    raise ValueError(f'{name}: unknown category "{x}" (the categories of {system}: {"; ".join(order[system])})')
            if p[0] == p[1]:
                raise ValueError(f'{name}: names "{p[0]}" twice')
            key = frozenset(p)
            if key in seen:
                raise ValueError(f"{name}: the same pair as pair {seen[key]}")
            seen[key] = n
            got.append([order[system].index(p[0]), order[system].index(p[1])])
        out[system] = got
    return out


def write_js(path, pub, links, cases, n_img, plain=False):
    opts = {}
    for c in cases:
        if c.get("answer_category"):
            opts.setdefault(c["reporting_system"], ORDER[c["reporting_system"]])
    try:
        steps = load_steps()
    except ValueError as e:
        sys.exit(f"category steps: {e}")
    # the categories one step apart (positions in the option list of their system): partial credit for a near miss; nothing about any case
    # the systems of "steps" in the order of the table file ("How categories are marked" lists them so)
    meta = {"options": opts, "steps": {s: v for s, v in steps.items() if s in opts and v}, "sealed": not plain, "cases": len(pub), "images": n_img}
    keyed = [c for c in cases if c.get("dx_keys")]
    systems = sorted({c["reporting_system"] for c in keyed if c.get("reporting_system")} & set(MARK["sys"]))
    sites = sorted(({c.get("organ_system") or "" for c in keyed} | {s for k in systems for s in MARK["sys"][k]}) & set(MARK["rows"]))
    # the rows of a site and of a system are those of the whole collection, also in a subset
    mark = {"vocab": MARK["vocab"], "rows": {s: MARK["rows"][s] for s in sites}, "sys": {k: MARK["sys"][k] for k in systems}, "labels": {k: MARK["labels"][k] for k in systems}} if sites else None
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("window.QUIZ_META = " + json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + ";\n")
        if mark:
            fh.write("window.QUIZ_MARK = " + json.dumps(mark if plain else seal(mark, MARK_ID), ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.CASES = " + json.dumps(pub, ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.LINK_CASES = " + json.dumps(links, ensure_ascii=False, separators=(",", ":")) + ";\n")


def scraped():
    """The records as scraped and normalised, with no ruling applied and nothing tidied for the page. The audit's rulings refer to these:
    its question positions count these questions, and its corrections are differences from these fields."""
    cases = base_records()[0]
    for c in cases:
        c["pre"], c["post"], c["history_pre"], c["dx_q"], c["cat_is_dx"] = c["images"], [], c.get("clinical_history"), -1, False
        c["question_pre"] = None if c.get("choices") else c.get("question")
    return cases


def build(audit=True):
    try:
        load_steps()                          # a faulty table of category steps stops the build before anything is written
    except ValueError as e:
        sys.exit(f"category steps: {e}")
    cases, links, dropped = base_records()
    held = Counter()
    MARK.update(vocab=[], rows={}, sys={}, labels={})
    if audit:
        cases, held = apply_overlay(cases)
        MARK.update(marking_tables(cases))
    else:
        for c in cases:
            c["pre"], c["post"], c["history_pre"], c["dx_q"], c["cat_is_dx"] = c["images"], [], c.get("clinical_history"), -1, False
            c["question_pre"] = None if c.get("choices") else c.get("question")
            tidy_category(c)
            category_repeats(c)
    return cases, links, dropped, held


def main():
    check_args(sys.argv[1:])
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
    steps = load_steps()
    print("category steps:", ", ".join(f"{k} {len(v)}" for k, v in steps.items() if any(c.get("reporting_system") == k for c in pub)))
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
    # answer keys of flat option lists: a stricter kind of match on a later field beats a looser one on an earlier field
    paris = ["Negative for High Grade Urothelial Carcinoma (NHGUC)", "Low Grade Urothelial Neoplasm (LGUN)", "Atypical Urothelial Cells (AUC)",
             "Suspicious for High Grade Urothelial Carcinoma (SHGUC)", "High Grade Urothelial Carcinoma (HGUC)", "Other Primary or Metastatic Malignancy"]
    assert match_options(paris, [["Suspicous for High Grade Urothelial Carcinoma"], ["SHGUC"]], "Paris") == [3]
    assert match_options(["High grade urothelial carcinoma", "Suspicious for HGUC", "Negative"], [["Suspicious for high grade urothelial carcinoma"]]) == []
    assert match_options(["Lipoma", "Myxoid liposarcoma", "Schwannoma"], [["Low-grade myxoid liposarcoma (vulval cyst)"]]) == [1]
    assert match_options(["Seminoma", "Lymphoma"], [["Lymphoma"], ["Seminoma"]]) == [1]
    # the source's own option letters are removed only from a whole list that carries them in order
    assert strip_markers(["A) Endometrial cells", "B) Small cell carcinoma"]) == (["Endometrial cells", "Small cell carcinoma"], True)
    assert strip_markers(["(a) yes", "(b) no", "(c) maybe"])[0] == ["yes", "no", "maybe"]
    assert strip_markers(["1. One", "2. Two"])[0] == ["One", "Two"]
    for keep in (["A. fumigatus", "Candida albicans"], ["B cell lymphoma", "T cell lymphoma"], ["A) x", "C) y"], ["A) x", "B. y"], ["B) x", "C) y"], ["(A. x", "(B. y"]):
        assert strip_markers(keep) == (keep, False), keep
    q = norm_choices({"id": "t5", "choices": ["A. Lymphoma", "B. Seminoma", "C. Plasmacytoma"], "correct_choice": "B. Seminoma", "answer_diagnosis": "Seminoma"})
    assert q[0]["options"] == ["Lymphoma", "Seminoma", "Plasmacytoma"] and q[0]["answer"] == ["B"] and q[0]["answer_text"] == "Seminoma", q
    q = norm_choices({"id": "t6", "choices": [{"question": "q", "options": ["A) x", "B) y"], "answer": "B", "answer_text": "B) y"}]})
    assert q[0]["options"] == ["x", "y"] and q[0]["answer"] == ["B"] and q[0]["answer_text"] == "y", q
    # the diagnosis question of a flat option list, an audit ruling, a restored copy of a scraped question
    flat = lambda: {"id": "t7", "flat_q": True, "choices": [{"question": "Interpretation?", "options": ["Lymphoma", "Seminoma"], "answer": ["B"]}]}
    c = flat(); fix_choices(c, {}, {}); assert c["dx_q"] == 0, c
    c = flat(); fix_choices(c, {"note": "reviewed"}, {}); assert c["dx_q"] == 0, c          # a note on the answer's wording rules nothing on the question
    c = flat(); fix_choices(c, {"dx_q": -1, "note": "reviewed"}, {}); assert c["dx_q"] == -1, c
    c = {**flat(), "answer_diagnosis": "Seminoma"}; fix_choices(c, {}, {}); assert c["dx_q"] == 0, c
    c = {**flat(), "answer_diagnosis": "Biopsy: seminoma"}; set_fields(c, {"answer_diagnosis": "Seminoma"}); fix_choices(c, {}, {}); assert c["dx_q"] == 0, c
    c = {**flat(), "answer_diagnosis": "Seminoma"}; set_fields(c, {"answer_diagnosis": "Embryonal carcinoma"}); fix_choices(c, {}, {})
    assert c["dx_q"] == -1, c                  # keyed by a diagnosis the audit replaced: the question asks something else (iac-cq19)
    c = {**flat(), "answer_diagnosis": "Seminoma"}; set_fields(c, {"answer_diagnosis": "Metastatic seminoma of the testis"}); fix_choices(c, {}, {})
    assert c["dx_q"] == -1, c                  # the key is a mere word of the new diagnosis (jhu-63)
    import audit_apply                         # which review results rule on the diagnosis question
    rev = {"diagnosis_question": -1, "choices": [], "add_choices": [], "hide_question": False}
    assert not audit_apply.rules_on_dx_q(rev, flat()), "a review of the wording alone (basel-urine-49)"
    assert audit_apply.rules_on_dx_q({**rev, "choices": [{"q": 0, "drop": True}]}, flat()) and audit_apply.rules_on_dx_q({**rev, "hide_question": True}, flat())
    assert audit_apply.rules_on_dx_q({**rev, "diagnosis_question": 0}, flat()) and not audit_apply.rules_on_dx_q({**rev, "hide_question": True}, {"id": "t"})
    c = flat(); fix_choices(c, {"dx_q": 0, "note": "reviewed"}, {}); assert c["dx_q"] == 0, c
    c = {"id": "t8", "choices": [{"question": "Which marker?", "options": ["TG", "TTF-1"], "answer": ["A"]}]}
    fix_choices(c, {"dx_q": 1, "note": "x"}, {"add_choices": [{"question": "Which  marker?", "options": ["A) TG", "B) TTF-1"], "answer": ["A"]}]})
    assert len(c["choices"]) == 1 and c["dx_q"] == 0, c
    # a source question that only repeats the page's category question is left out; without a category question it is the diagnosis question
    c = {"id": "t9", "reporting_system": "Paris", "answer_category": "Suspicious for HGUC (SHGUC)", "dx_q": 0,
         "choices": [{"question": "Select your interpretation:", "options": paris, "answer": ["D"]}], "question": "Select your interpretation:"}
    assert len(category_repeats(c)) == 1 and c["choices"] is None and c["dx_q"] == -1 and c["question"] is None, c
    c = {"id": "t10", "reporting_system": "Paris", "answer_category": None, "dx_q": -1, "choices": [{"question": "q", "options": paris, "answer": ["D"]}]}
    assert not category_repeats(c) and c["dx_q"] == 0, c
    c = {"id": "t11", "reporting_system": "Bethesda (cervical)", "answer_category": "Other malignant neoplasm", "dx_q": 0,
         "choices": [{"question": "q", "options": ["Metastatic Adenocarcinoma", "Radiation/Treatment effect", "Sarcoma", "Squamous cell carcinoma"], "answer": ["C"]}]}
    assert not category_repeats(c) and c["dx_q"] == 0, c
    c = {"id": "t12", "reporting_system": "Bethesda (cervical)", "answer_category": "NILM", "dx_q": -1, "choices": [{"question": "Interpretation as per Bethesda?", "options": [
        "Atypical glandular cells, favor neoplastic", "Atypical glandular cells, not otherwise specified", "Atypical squamous cells-cannot exclude high-grade squamous intraepithelial lesion (ASC-H)",
        "High-grade squamous intraepithelial lesion (HSIL)", "Negative for intraepithelial lesion or malignancy (NILM)"], "answer": ["E"]}]}
    assert len(category_repeats(c)) == 1 and c["choices"] is None, c          # pscotm-2025-06
    bw = ["Negative for intraepithelial lesion or malignancy (NILM)", "Endometrial cells shed by a woman aged 45 or older", "Atypical squamous cells of undetermined significance (ASC-US)",
          "Atypical squamous cells, cannot exclude a high-grade squamous intraepithelial lesion (ASC-H)", "Low-grade squamous intraepithelial lesion (LSIL)",
          "High-grade squamous intraepithelial lesion (HSIL)", "Squamous cell carcinoma (SCC)", "Atypical endocervical cells (AEC)", "Atypical endometrial cells (AEmC)",
          "Endocervical adenocarcinoma in situ (AIS)", "Adenocarcinoma (ADC)", "Other malignant neoplasm"]
    c = {"id": "t13", "reporting_system": "Bethesda (cervical)", "answer_category": "Atypical glandular cells (AGC)", "dx_q": 0, "choices": [{"question": "q", "options": bw, "answer": ["H"]}]}
    assert not category_repeats(c) and c["dx_q"] == 0, c                      # endocervical or endometrial: finer than the category (bwisc-st09)
    c = {"id": "t14", "reporting_system": "Bethesda (cervical)", "answer_category": "HSIL", "dx_q": 0, "choices": [{"question": "q", "options": bw, "answer": ["F"]}]}
    assert len(category_repeats(c)) == 1, c                                    # the same list keyed HSIL only repeats the category question
    ov = read_json(os.path.join(AUDIT, "overlay.json"), {}).get("cases", {})
    if ov:                                     # rulings of the audit data (a copy without the audit has none)
        for i, n in (("pscotm-2026-10", 0), ("pscotm-2026-02", 1)):        # questions that only ask the WHO category, in systems without keyword rules
            assert {"q": n, "drop": True} in ov.get(i, {}).get("choices", []), i
        assert all("dx_q" not in ov.get(f"basel-urine-{n}", {}) for n in (45, 46, 48, 49, 50, 52)), "Basel urine: a review of the wording rules nothing on the question"
        assert ov.get("cj-20-22", {}).get("dx_q") == 1, "cj-20-22: the restored histology question is the diagnosis question, not a follow-up after the reference"
    # the audit's work lists show the category the page asks, not a source's own scheme
    import audit_stage2
    rec = audit_stage2.work_record({"id": "t15", "reporting_system": None, "answer_category": "1 benign", "answer_category_raw": "1 benign", "accept": ["2 reactive"], "images": []})
    assert rec["answer_category"] is None and rec["accept"] == [] and rec["answer_category_raw"] == "1 benign", rec
    # link-only rows: titles that give the answer away
    for i, t in (("bac-2026-02", "An FNA of thyroid showing a common malignancy"), ("sgcq-cotm-2020-06", "Cytoweb Case of the Month, June 2020: A ghastly neck lump"),
                 ("sgcq-cotm-2020-07", "Cytoweb Case of the Month, July 2020: A groovy scapular lesion"),
                 ("sgcq-cotm-2020-05", "Cytoweb Case of the Month, May 2020: A tricky pleural fluid"),
                 ("sgcq-cotm-2021-03", "Cytoweb Case of the Month, March 2021: Odd cells in the urine"),
                 ("sgcq-cotm-2021-05", "Cytoweb Case of the Month, May 2021: Strange finding in a bronchoalveolar lavage fluid"),
                 ("bac-2024-06", "Unusual Finding in a Suspected Haematoma of Breast")):
        assert "title_after" in link_row({"id": i, "title": t, "answer_diagnosis": "x"}), i
    assert title_reveals("File:Adenocarcinoma in Hilar Lymph Node, FNA (4706650000).jpg", "Adenocarcinoma in Hilar Lymph Node")
    assert title_reveals("File:Mesothelioma cytology 1.jpg", "Malignant mesothelioma")
    assert title_reveals("File:Pap, Interpreted as ASC-US (8097128692).jpg", "Atypical squamous cells of undetermined significance (ASC-US)", "ASC-US", "Bethesda (cervical)")
    assert title_reveals("Acinic cell carcinoma with high grade transformation", "Acinic cell carcinoma with high-grade transformation")
    assert not title_reveals("Pulmonary cytopathology", "Squamous cell carcinoma")
    assert not title_reveals("Cytopathology Case 07: Fine Needle Aspiration of a Parotid Mass on 61-Year-Old Man", "Acinic Cell Carcinoma")
    assert not title_reveals("Quiz:Pap test 3", "LSIL", "LSIL", "Bethesda (cervical)")
    for b in bad:
        print("category rule:", b)
    # every category of every reporting system has a marking label, and its text as the page shows it reads as that category and no other
    assert {k: set(v) for k, v in LABELS.items()} == {k: set(v) for k, v in ORDER.items()}, "LABELS and ORDER name different options"
    M.set_vocab([])
    for system, rows in label_rows().items():
        for r in rows:
            hit = [q["cat"] for q in rows if M.level(M.read_answer(r["cat"]), {"f": q["f"]}) == "full"]
            assert hit == [r["cat"]], (system, r["cat"], hit)
    thy = {"d": "Papillary thyroid carcinoma", "cat": "V. Suspicious for malignancy", "accept": ["VI. Malignant"], "x": False, "rows": [], "labels": label_rows()["Bethesda (thyroid)"]}
    ptc = {"f": [["papillary thyroid carcinoma|papillary carcinoma|ptc"]]}
    for a, want in (("V. Suspicious for malignancy: papillary thyroid carcinoma", "full"), ("VI. Malignant: papillary carcinoma", "full"), ("II. Benign: papillary carcinoma", "none"),
                    ("IV. Follicular neoplasm, papillary carcinoma", "none"), ("suspicious for papillary thyroid carcinoma", "full")):
        assert M.grade(a, ptc, thy) == want, (a, M.grade(a, ptc, thy))
    # the context of a record: the sites of its system, nothing of a system the page does not know for it
    MARK.update(vocab=[], rows={"Anal": [{"f": [["a"]]}], "Gynecologic": [{"f": [["g"]]}], "Lung": [{"f": [["l"]]}]}, sys={"Bethesda (anal)": ["Anal", "Gynecologic"]}, labels=label_rows())
    rec = {"organ_system": "Anal", "reporting_system": "Bethesda (anal)", "answer_category": "HSIL", "key_dx": "HSIL", "answer_diagnosis": "HSIL (AIN 3)", "source_wording": "Anal HSIL"}
    cx = marking_ctx(rec)
    assert [r["f"] for r in cx["rows"]] == [[["a"]], [["g"]]] and len(cx["labels"]) == 7 and cx["also"] == ["HSIL (AIN 3)", "Anal HSIL"], cx
    cx = marking_ctx({**rec, "answer_category": None})
    assert [r["f"] for r in cx["rows"]] == [[["a"]]] and cx["labels"] == [], cx
    recs = [{"dx_keys": {"f": [["asch"], ["satisfactory for evaluation"]]}, "key_sig": "1", "key_dx": "Satisfactory for evaluation; ASC-H", "answer_category": "ASC-H", "cat_is_dx": True,
             "organ_system": "Gynecologic", "reporting_system": "Bethesda (cervical)"},
            {"dx_keys": {"f": [["hsil"]]}, "key_sig": "2", "key_dx": "HSIL", "answer_category": "HSIL", "cat_is_dx": True, "organ_system": "Anal", "reporting_system": "Bethesda (anal)"}]
    t = marking_tables(recs)
    assert t["sys"] == {"Bethesda (cervical)": ["Anal", "Gynecologic"], "Bethesda (anal)": ["Anal", "Gynecologic"]}, t["sys"]
    assert t["rows"]["Gynecologic"][0]["f"] == [["asch"]], t["rows"]
    MARK.update(vocab=[], rows={}, sys={}, labels={})
    # the table of categories one step apart: the project's file reads, and each kind of faulty entry is refused with its name
    steps = load_steps()
    assert steps and all(s in ORDER for s in steps), steps
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        def refused(table, *words):
            f = os.path.join(tmp, "steps.json")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(table if isinstance(table, str) else json.dumps(table))
            try:
                load_steps(f)
            except ValueError as e:
                assert all(w in str(e) for w in words), (str(e), words)
                return True
            return False
        ok = {"systems": {"Bethesda (thyroid)": {"pairs": [["II. Benign", "III. Atypia of undetermined significance (AUS)"]]}}}
        assert not refused(ok)
        f = os.path.join(tmp, "steps.json")
        assert load_steps(f) == {"Bethesda (thyroid)": [[1, 2]]}, load_steps(f)
        assert refused({"systems": {"Bethesda (thyroidal)": {"pairs": []}}}, "unknown reporting system", "Bethesda (thyroidal)")
        assert refused({"systems": {"Milan": {"pairs": [["II. Non-neoplastic", "III. Atypia"]]}}}, "unknown category", "III. Atypia", "Milan", "pair 1")
        assert refused({"systems": {"Milan": {"pairs": [["III. AUS", "III. AUS"]]}}}, "twice", "III. AUS")
        assert refused({"systems": {"Paris": {"pairs": [["HGUC", "Other malignancies"], ["Other malignancies", "HGUC"]]}}}, "same pair as pair 1", "pair 2", "Paris")
        assert refused({"systems": {"Paris": {"pairs": [["HGUC", "Other malignancies"], ["HGUC", "Other malignancies"]]}}}, "same pair as pair 1", "pair 2")
        assert refused({"systems": {"Paris": {"pairs": [["HGUC"]]}}}, "two category names", "Paris")
        assert refused({"systems": {"Paris": {"pairs": [["Suspicious for HGUC (SHGUC)", "HGUC", "Other malignancies"]]}}}, "two category names", "Paris", "pair 1")
        # a system written twice: json alone would keep the last block only
        assert refused('{"systems": {"Paris": {"pairs": [["HGUC", "Other malignancies"], ["Other malignancies", "HGUC"]]}, "Paris": {"pairs": [["HGUC", "Other malignancies"]]}}}',
                       '"Paris" is written twice')
        assert refused('{"systems": {"Paris": {"pairs": []}, "Milan": {"pairs": []}, "Paris": {"pairs": []}}}', '"Paris" is written twice')
        # a file that cannot be read is refused naming the file
        f = os.path.join(tmp, "steps.json")
        with open(f, "wb") as fh:
            fh.write(b"\xff\xfe{}")
        try:
            load_steps(f)
            assert False, "a file that is not UTF-8 is refused"
        except ValueError as e:
            assert "steps.json" in str(e) and "UTF-8" in str(e), e
        d = os.path.join(tmp, "folder.json")
        os.mkdir(d)
        try:
            load_steps(d)
            assert False, "a folder is refused"
        except ValueError as e:
            assert "folder.json" in str(e) and "cannot be read" in str(e), e
        # the systems come out in the order of the file (cases.js and "How categories are marked" follow it)
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"systems": {"Paris": {"pairs": [["HGUC", "Other malignancies"]]}, "Bethesda (thyroid)": {"pairs": []}, "Milan": {"pairs": [["III. AUS", "IVB. SUMP"]]}}}, fh)
        assert list(load_steps(f)) == ["Paris", "Bethesda (thyroid)", "Milan"], load_steps(f)
        assert refused({"systems": {"Paris": {"pairs": "HGUC"}}}, '"pairs"', "Paris")
        assert refused({"Paris": []}, '"systems"')
        for not_a_block in ([], ["Paris"], "Paris", [["Paris", {"pairs": []}]], 7):      # "systems" that is no block of systems
            assert refused({"systems": not_a_block}, '"systems"'), not_a_block
        assert refused("{not json", "not valid JSON")
        try:
            load_steps(os.path.join(tmp, "none.json"))
            assert False, "a missing table is refused"
        except ValueError as e:
            assert "not found" in str(e), e
        # both builds stop on a faulty table before they read or write anything else
        global STEPS_FILE
        keep, STEPS_FILE = STEPS_FILE, f
        try:
            for audit in (True, False):
                refused({"systems": {"Milan": {"pairs": [["III. AUS", "IVB. SUMP"], ["IVB. SUMP", "III. AUS"]]}}})
                try:
                    build(audit=audit)
                    assert False, "the build ran on a faulty table"
                except SystemExit as e:
                    assert "category steps" in str(e) and "same pair as pair 1" in str(e), e
            # what write_js puts into cases.js: the pairs of the systems the cases ask, as positions, in the order of the table file
            # (not sorted, not in the order of the cases); a system without a category question or without pairs is left out
            with open(f, "w", encoding="utf-8") as fh:
                json.dump({"systems": {"Paris": {"pairs": [["HGUC", "Other malignancies"], ["Suspicious for HGUC (SHGUC)", "HGUC"]]},
                                       "Bethesda (cervical)": {"pairs": [["NILM", "ASC-US"]]}, "Bethesda (anal)": {"pairs": []},
                                       "Milan": {"pairs": [["III. AUS", "IVB. SUMP"]]},
                                       "Bethesda (thyroid)": {"pairs": [["II. Benign", "III. Atypia of undetermined significance (AUS)"]]}}}, fh)
            asked = [{"reporting_system": "Milan", "answer_category": "III. AUS"}, {"reporting_system": "Bethesda (anal)", "answer_category": "LSIL"},
                     {"reporting_system": "Bethesda (thyroid)", "answer_category": "II. Benign"}, {"reporting_system": "Bethesda (cervical)", "answer_category": None},
                     {"reporting_system": "Paris", "answer_category": "HGUC"}]
            js = os.path.join(tmp, "cases.js")
            write_js(js, [], [], asked, 0, plain=True)
            with open(js, encoding="utf-8") as fh:
                first = fh.readline()
            assert first.startswith("window.QUIZ_META = ") and first.rstrip().endswith(";"), first[:80]
            meta = json.loads(first.rstrip()[len("window.QUIZ_META = "):-1])
            want = [("Paris", [[4, 5], [3, 4]]), ("Milan", [[2, 4]]), ("Bethesda (thyroid)", [[1, 2]])]
            assert list(meta.get("steps", {}).items()) == want, meta.get("steps")
            assert list(meta["options"]) == ["Milan", "Bethesda (anal)", "Bethesda (thyroid)", "Paris"] and all(meta["options"][k] == ORDER[k] for k in meta["options"]), meta["options"]
        finally:
            STEPS_FILE = keep
    print("selftest", "FAILED" if bad else "ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
