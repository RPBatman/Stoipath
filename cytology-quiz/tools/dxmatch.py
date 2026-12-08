#!/usr/bin/env python3
"""Grading of a typed diagnosis against a record's answer key. quiz.html carries the same algorithm in JavaScript;
tools/audit_dxkeys.py --parity checks that the two agree.

A key is {"f": [alternative, ...], "p": [alternative, ...]}: "f" earns full credit, "p" partial credit.
An alternative is a list of terms that must all be found in the answer. A term lists synonyms separated by "|";
a synonym of several words needs every word, in any order. A term that starts with "!" must be absent.

How an answer is read:
  - case, accents, punctuation and a plural s do not matter; "non-small", "non small" and "nonsmall" are one word;
  - a small spelling slip is forgiven (one letter in words of 5-10 letters, two in longer ones), and so is a clear truncation;
  - of several diagnoses joined by "vs", "or", ";" only the first counts;
  - words that follow "no", "not", "without", "negative for", "rule out", "exclude" ... up to the next comma are read as
    denied: they cannot satisfy a term, unless the synonym itself contains such a word ("negative for malignancy").
"""
import re

CUES = {"no", "not", "without", "negative", "absent", "absence", "exclude", "excluded", "excludes", "excluding", "unlikely", "never", "nor"}
_CLAUSE = re.compile(r"[,:()\[\]/]|\s(?:but|with|however|favou?r|favou?ring|showing|and)\s")
_FIRST = re.compile(r"\s+(?:vs\.?|versus)\s+|[;?]")


def fold(s):
    import unicodedata
    s = unicodedata.normalize("NFD", str(s).lower())
    s = re.sub("[̀-ͯ]", "", s)
    s = re.sub(r"\br/o\b|\brule[sd]? out\b", " exclude ", s)
    s = s.replace("not otherwise specified", " nos ").replace("c/w", " consistent with ")
    return s


def words(s):
    """Tokens of an already folded clause; "non x" becomes "nonx"."""
    t = [w for w in re.sub(r"[^a-z0-9]+", " ", s).split(" ") if w]
    out, i = [], 0
    while i < len(t):
        if t[i] == "non" and i + 1 < len(t):
            out.append("non" + t[i + 1])
            i += 2
        else:
            out.append(t[i])
            i += 1
    return out


def read_answer(answer):
    """(asserted tokens, all tokens) of the first diagnosis in a typed answer."""
    s = _FIRST.split(fold(answer))[0]
    if not any(w in CUES for w in words(s)):
        s = re.split(r"\s+or\s+", s)[0]
    pos, every = [], []
    for clause in _CLAUSE.split(" " + s + " "):
        denied = False
        for w in words(clause):
            every.append(w)
            if not denied:
                pos.append(w)
            if w in CUES:
                denied = True
    return pos, every


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "is", "us")) else w


def lev(a, b, cap):
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        row = [i]
        for j in range(1, len(b) + 1):
            row.append(min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1])))
        prev = row
    return prev[len(b)]


def word_hit(x, toks):
    x = stem(x)
    slack = 2 if len(x) >= 11 else 1 if len(x) >= 5 else 0
    for t in toks:
        t = stem(t)
        if t == x:
            return True
        if slack and lev(t, x, slack) <= slack:
            return True
        if len(t) >= 6 and x.startswith(t) and len(t) >= 0.6 * len(x):
            return True
    return False


def term_hit(term, pos, every):
    for syn in term.split("|"):
        w = words(fold(syn))
        if w and all(word_hit(x, every if any(y in CUES for y in w) else pos) for x in w):
            return True
    return False


def alt_hit(alt, pos, every):
    need = [t for t in alt if not t.startswith("!")]
    return bool(need) and all(term_hit(t, pos, every) for t in need) and not any(term_hit(t[1:], pos, every) for t in alt if t.startswith("!"))


def grade(answer, key):
    pos, every = read_answer(answer)
    if not every:
        return "none"
    if any(alt_hit(a, pos, every) for a in key.get("f") or []):
        return "full"
    if any(alt_hit(a, pos, every) for a in key.get("p") or []):
        return "partial"
    return "none"


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 2:            # python3 -I tools/dxmatch.py '{"f": [["small cell", "carcinoma"]]}' "answer one" "answer two"
        for a in sys.argv[2:]:
            print(f"{grade(a, json.loads(sys.argv[1])):8}{a}")
        sys.exit(0)
    K = {"f": [["small cell", "carcinoma|ca|cancer"], ["sclc"]], "p": [["neuroendocrine"], ["carcinoma"]]}
    T = [("Small cell carcinoma", "full"), ("small-cell carcinomas", "full"), ("SCLC", "full"), ("non-small cell carcinoma", "partial"), ("smal cell carcinma", "full"),
         ("no small cell carcinoma", "none"), ("adenocarcinoma vs small cell carcinoma", "none"), ("neuroendocrine tumour", "partial"), ("", "none"),
         ("carcinoid", "none"), ("small cell carcinoma, no necrosis", "full"), ("small cell carcinoma or lymphoma", "full")]
    K2 = {"f": [["nilm|negative for intraepithelial lesion|negative for malignancy"]], "p": [["benign|normal|negative"]]}
    T2 = [("NILM", "full"), ("Negative for intraepithelial lesion or malignancy", "full"), ("negative", "partial"), ("no malignancy", "none"), ("benign reactive", "partial")]
    K3 = {"f": [["adenocarcinoma", "!in situ|ais"]], "p": [["adenocarcinoma in situ|ais"]]}
    T3 = [("adenocarcinoma", "full"), ("adenocarcinoma in situ", "partial"), ("AIS", "partial"), ("endocervical adenocarcinoma, NOS", "full"),
          ("adenocarcinoma, not otherwise specified", "full")]
    bad = [(a, grade(a, k), w) for k, t in ((K, T), (K2, T2), (K3, T3)) for a, w in t if grade(a, k) != w]
    print("dxmatch selftest", "FAILED " + str(bad) if bad else "ok")
