#!/usr/bin/env python3
"""Marking of a typed diagnosis against a record's answer key. quiz.html carries the same algorithm in JavaScript;
tools/audit_dxkeys.py --parity checks that the two agree.

A key is {"f": [alternative, ...], "p": [alternative, ...]}: "f" earns full credit, "p" partial credit.
An alternative is a list of terms that must all be found in the answer. A term lists synonyms separated by "|";
a synonym of several words needs every word, in any order. A term that starts with "!" must be absent.

How an answer is read:
  - case, accents, punctuation, a plural s and British or American spelling do not matter; "non-small", "non small" and
    "nonsmall" are one word;
  - one diagnosis is expected. Of several joined by "vs", "or", ";" or "?" only the first counts, and of two words
    joined by "/" the first ("LSIL/HSIL" is read as LSIL, "reactive/atypical urothelial cells" as reactive urothelial cells);
  - a spelling slip is forgiven in words of 7 letters or more (one slip; two from 14 letters), and so is a clear
    truncation. A slip is never assumed when the typed word is itself a word of the collection's answer keys
    ("adenoma" is not a misspelt "adenoca"), when the first letters differ ("typical" / "atypical") or when the words
    differ in hyper/hypo, macro/micro or inter/intra;
  - words that follow "no", "not", "without", "negative for", "rule out", "exclude" ... are read as denied up to the next
    comma, colon, bracket or "but / with / however / favor / showing". They cannot satisfy a term, unless the synonym
    itself contains such a word ("negative for malignancy"). "and" does not end a denial;
  - with the other diagnoses of the same site at hand (ctx), an answer that names a different diagnosis first and the
    right one after it is marked on the first. A risk tier in front of a specific diagnosis ("Malignant: adenocarcinoma")
    is no diagnosis of its own; where the tier is what the record asks for, another tier in front is.
"""
import re
import unicodedata

CUES = {"no", "not", "without", "negative", "absent", "absence", "exclude", "excluded", "excludes", "excluding", "unlikely", "never", "nor"}
ENDS = {"but", "with", "however", "favor", "favoring", "showing"}      # these end a denial
JOINS = {"and", "plus"}                                                # these start a new part of the answer; a denial carries over
PAIRS = (("hyper", "hypo"), ("macro", "micro"), ("inter", "intra"))    # never a spelling slip of each other
# A risk tier in front of a diagnosis is its category, not a second diagnosis ("Malignant: adenocarcinoma", "benign phyllodes tumour", "Neoplasm, benign: lipoma").
TIER = {"benign", "malignant", "malignancy", "atypical", "atypia", "suspicious", "suspect", "neoplasm", "neoplastic", "nonneoplastic", "positive", "negative", "nondiagnostic",
        "unsatisfactory", "inadequate", "insufficient", "indeterminate", "abnormal", "normal"}
FILL = {"for", "of", "the", "a", "in", "is", "are", "favor", "favoring", "with", "showing", "consistent", "cell", "cells", "tumor", "lesion", "category", "nos", "present", "seen"}
_TOKEN = re.compile(r"[a-z0-9]+|[,;:()\[\]/?&+]")
_SPELL = (("not otherwise specified", " nos "), ("c/w", " consistent with "), ("w/o", " without "), ("w/", " with "), ("tumour", "tumor"), ("favour", "favor"), ("aem", "em"), ("paed", "ped"),
          ("foet", "fet"), ("gynaec", "gynec"), ("caec", "cec"), ("leuco", "leuko"), ("isation", "ization"), ("ising", "izing"), ("ised", "ized"))
VOCAB = set()   # stems of the words used in the collection's answer keys; see set_vocab()


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "is", "us")) else w


def set_vocab(ws):
    """Words that a typed word must match exactly: it is then a term of its own, not a misspelling of a neighbour."""
    VOCAB.clear()
    VOCAB.update(stem(w) for w in ws)


def fold(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = re.sub("[̀-ͯ]", "", s)
    s = re.sub(r"(^|[^a-z0-9])(?:r/o|rule[sd]? out)(?![a-z0-9])", r"\1 exclude ", s)
    for a, b in _SPELL:
        s = s.replace(a, b)
    return re.sub(r"(^|[^a-z0-9])oe(?=[sd])", r"\1e", s)


def words(s):
    """Word tokens of an already folded text; "non x" becomes "nonx"."""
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


def vocab_of(keys):
    """The vocabulary of a set of keys: every word of every synonym, 5 letters or longer."""
    out = set()
    for k in keys:
        for part in ("f", "p"):
            for alt in k.get(part) or []:
                for term in alt:
                    for syn in term.lstrip("!").split("|"):
                        out.update(stem(w) for w in words(fold(syn)) if len(w) >= 5)
    return sorted(out)


def read_answer(answer):
    """The first diagnosis of a typed answer as a list of (word, asserted) pairs."""
    toks = _TOKEN.findall(fold(answer))
    while toks and toks[0] in ("?", ";"):
        toks.pop(0)
    cue = any(t in CUES for t in toks)
    cut = len(toks)
    for i, t in enumerate(toks):
        if t in (";", "?", "vs", "versus") or (t == "or" and not cue):
            cut = i
            break
    out, denied, i = [], False, 0
    while i < cut:
        t = toks[i]
        if t in (",", ":", "(", ")", "[", "]"):
            denied = False
        elif t == "/" and i > 0 and toks[i - 1].isalnum() and i + 1 < cut and toks[i + 1].isalnum() and len(toks[i + 1]) > 2:
            i += 1                                             # the word after the slash is the alternative: not counted ("CK5/6", "N/C", "T/NK" stay whole)
        elif t.isalnum() and t not in JOINS:
            if t == "non" and i + 1 < cut and toks[i + 1].isalnum():
                t += toks[i + 1]
                i += 1
            if t in ENDS:
                denied = False
            out.append((t, not denied))
            if t in CUES:
                denied = True
        i += 1
    return out


def osa(a, b, cap):
    """Edit distance in which swapping two neighbouring letters is one edit."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    two, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        row = [i]
        for j in range(1, len(b) + 1):
            d = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d = min(d, two[j - 2] + 1)
            row.append(d)
        two, prev = prev, row
    return prev[len(b)]


def slip(t, x):
    """Is the typed word t a misspelling of the key word x?"""
    slack = 2 if len(x) >= 14 else 1 if len(x) >= 7 else 0
    if not slack or t[0] != x[0] or t in VOCAB:
        return False
    if any((t.startswith(a) and x.startswith(b)) or (t.startswith(b) and x.startswith(a)) for a, b in PAIRS):
        return False
    return osa(t, x, slack) <= slack


def word_hit(x, toks):
    x = stem(x)
    for t in toks:
        t = stem(t)
        if t == x or slip(t, x) or (len(t) >= 6 and x.startswith(t) and len(t) >= 0.6 * len(x)):
            return True
    return False


_SYN = {}   # synonym -> (its words, does it contain a denial word)


def syn_of(syn):
    if syn not in _SYN:
        w = [x for x in words(fold(syn)) if x not in JOINS]
        _SYN[syn] = (w, any(y in CUES for y in w))
    return _SYN[syn]


def term_hit(term, pos, every):
    for syn in term.split("|"):
        w, cue = syn_of(syn)
        if w and all(word_hit(x, every if cue else pos) for x in w):
            return True
    return False


def alt_hit(alt, pos, every):
    need = [t for t in alt if not t.startswith("!")]
    return bool(need) and all(term_hit(t, pos, every) for t in need) and not any(term_hit(t[1:], pos, every) for t in alt if t.startswith("!"))


def level(toks, key):
    """Credit of a list of (word, asserted) pairs."""
    every = [w for w, _ in toks]
    if not every:
        return "none"
    pos = [w for w, ok in toks if ok]
    if any(alt_hit(a, pos, every) for a in key.get("f") or []):
        return "full"
    if any(alt_hit(a, pos, every) for a in key.get("p") or []):
        return "partial"
    return "none"


def meets(toks, alts):
    """Does the answer satisfy an alternative when its exclusions are left aside?"""
    every, pos = [w for w, _ in toks], [w for w, ok in toks if ok]
    return any(any(not t.startswith("!") for t in a) and all(term_hit(t, pos, every) for t in a if not t.startswith("!")) for a in alts)


def rivals(key, ctx):
    """Two lists from ctx's rows: those that stand for a different diagnosis than this record's (not a kind of its diagnosis,
    not the genus of it, not something within the category the record asks for), and the labels of the record's own category."""
    own = {ctx.get("cat")} | set(ctx.get("accept") or [])
    own.discard(None)
    d = read_answer(ctx.get("d") or "")
    other, label = [], []
    for r in ctx.get("rows") or []:
        if r.get("x") and r.get("cat") in own:
            label.append(r)
        elif not (r["f"] == key.get("f") or (ctx.get("x") and r.get("cat") and r.get("cat") == ctx.get("cat"))
                  or meets(read_answer(r.get("d") or ""), key.get("f") or []) or meets(d, r["f"])):
            other.append(r)
    return other, label


def grade(answer, key, ctx=None):
    """ctx = {"d": reference diagnosis, "cat": its category, "accept": other accepted categories, "x": the category is the diagnosis,
              "rows": [{"f": alternatives, "d": diagnosis, "cat": category, "x": bool}, ...] for the other diagnoses of the same site}"""
    toks = read_answer(answer)
    g = level(toks, key)
    if g != "full" or not ctx or len(toks) < 2:
        return g
    R = None
    full = lambda t, rows: any(level(t, {"f": r["f"]}) == "full" for r in rows)
    for k in range(1, len(toks)):                              # does the answer open with a different diagnosis, and is it right without that opening?
        head = toks[:k]
        h = level(head, key)
        if h == "full":
            return "full"                                      # the diagnosis named first is the right one
        if not ctx.get("x") and all(w in TIER or w in FILL for w, _ in head):
            continue                                           # so far only a risk tier: the category in front of the diagnosis
        if R is None:
            R = rivals(key, ctx)
        if full(head, R[0]) and not full(head, R[1]) and level(toks[k:], key) == "full":
            return h                                           # the first diagnosis counts; a category label in front of the diagnosis is no diagnosis
    return g


SELFTEST = [
    ({"f": [["small cell", "carcinoma|ca|cancer"], ["sclc"]], "p": [["neuroendocrine"], ["carcinoma"]]},
     [("Small cell carcinoma", "full"), ("small-cell carcinomas", "full"), ("SCLC", "full"), ("non-small cell carcinoma", "partial"), ("small cell carcnoma", "full"), ("smal cell carcinoma", "partial"),
      ("small cell carcinmoa", "full"), ("no small cell carcinoma", "none"), ("adenocarcinoma vs small cell carcinoma", "none"), ("neuroendocrine tumour", "partial"), ("", "none"),
      ("carcinoid", "none"), ("small cell carcinoma, no necrosis", "full"), ("small cell carcinoma or lymphoma", "full"), ("NSCLC", "none"), ("?small cell carcinoma", "full"),
      ("small cell carcinoma?", "full"), ("lymphoma/small cell carcinoma", "partial"), ("small/oat cell carcinoma", "full"), ("no lymphoma and small cell carcinoma", "none"), ("not lymphoma but small cell carcinoma", "full")]),
    ({"f": [["nilm|negative for intraepithelial lesion|negative for malignancy"]], "p": [["benign|normal|negative"]]},
     [("NILM", "full"), ("Negative for intraepithelial lesion or malignancy", "full"), ("negative", "partial"), ("no malignancy", "none"), ("benign reactive", "partial")]),
    ({"f": [["adenocarcinoma", "!in situ|ais"]], "p": [["adenocarcinoma in situ|ais"]]},
     [("adenocarcinoma", "full"), ("adenocarcinoma in situ", "partial"), ("AIS", "partial"), ("endocervical adenocarcinoma, NOS", "full"),
      ("adenocarcinoma, not otherwise specified", "full"), ("adenoma", "none"), ("adenocarcnoma", "full")]),
    ({"f": [["hsil|hgsil|high grade squamous intraepithelial lesion"]], "p": [["sil|lsil|dysplasia"]]},
     [("HSIL", "full"), ("LGSIL", "none"), ("LSIL/HSIL", "partial"), ("HSIL/LSIL", "full"), ("HSIL/CIN3", "full"), ("ASC-US/HSIL", "none"), ("w/ HSIL", "full"), ("high-grade squamous intraepithelial lesion (CIN 2/3)", "full"),
      ("negative for malignancy and HSIL", "none")]),
    ({"f": [["unsatisfactory|nondiagnostic|inadequate"]]}, [("satisfactory", "none"), ("unsatisfactory", "full"), ("unsatisfactry", "full"), ("non-diagnostic", "full")]),
    ({"f": [["atypical"]]}, [("typical", "none"), ("atypical", "full"), ("atypcal", "full")]),
    ({"f": [["neuroblastoma"]]}, [("nephroblastoma", "none"), ("neuroblastma", "full")]),
    ({"f": [["haemangioma"]]}, [("hemangioma", "full"), ("Haemangioma", "full")]),
    ({"f": [["hyperplasia"]]}, [("hypoplasia", "none"), ("hyperplasia", "full")]),
    ({"f": [["macrofollicular"]]}, [("microfollicular", "none"), ("macrofolicular", "full")]),
    ({"f": [["t cell|tcell", "lymphoma"]]}, [("T-cell lymphoma", "full"), ("B-cell lymphoma", "none"), ("T/NK-cell lymphoma", "full")]),
]
CTX = {"d": "High-grade squamous intraepithelial lesion (HSIL)", "cat": "HSIL", "accept": [], "x": True, "rows": [
    {"f": [["lsil|low grade squamous intraepithelial lesion"]], "d": "LSIL", "cat": "LSIL", "x": True},
    {"f": [["nilm|negative for intraepithelial lesion"]], "d": "NILM", "cat": "NILM", "x": True},
    {"f": [["hsil"], ["cin 3|cin3"]], "d": "HSIL (CIN 3)", "cat": "HSIL", "x": False},
    {"f": [["squamous intraepithelial lesion|sil"]], "d": "Squamous intraepithelial lesion", "cat": None, "x": False}]}
SELFTEST_CTX = [("LSIL, HSIL", "partial"), ("HSIL, LSIL", "full"), ("LSIL HSIL", "partial"), ("LSIL and HSIL", "partial"), ("LSIL (HSIL)", "partial"), ("HSIL (CIN 3)", "full"),
                ("CIN 3, HSIL", "full"), ("squamous intraepithelial lesion, HSIL", "full"), ("NILM, HSIL", "none"), ("HSIL", "full"), ("high grade lesion HSIL", "full")]
# a record with a specific diagnosis in a tiered system, and one whose diagnosis is the tier itself
LIPOMA = {"f": [["lipoma"]], "p": [["benign neoplasm|benign tumor"]]}
TIERS = [{"f": [["benign", "!suspicious|atypical|malignant"]], "d": "Benign", "cat": "Benign", "x": True}, {"f": [["malignant|malignancy"]], "d": "Malignant", "cat": "Malignant", "x": True},
         {"f": [["pleomorphic adenoma"], ["benign neoplasm|benign tumor", "!lipoma"]], "d": "Neoplasm: benign (favour pleomorphic adenoma)", "cat": "Benign neoplasm"},
         {"f": [["lipoma"]], "d": "Lipoma", "cat": "Benign neoplasm"}, {"f": [["warthin"]], "d": "Warthin tumour", "cat": "Benign neoplasm"}]
CTX_LIPOMA = {"d": "Lipoma", "cat": "Benign neoplasm", "accept": [], "x": False, "rows": TIERS}
CTX_BENIGN = {"d": "Benign", "cat": "Benign", "accept": [], "x": True, "rows": TIERS}
SELFTEST_TIER = [(LIPOMA, CTX_LIPOMA, [("Neoplasm: Benign: Lipoma", "full"), ("benign lipoma", "full"), ("Malignant, lipoma", "full"), ("Suspicious for malignancy, favor lipoma", "full"),
                                       ("Warthin tumour, lipoma", "none"), ("pleomorphic adenoma or lipoma", "none"), ("benign Warthin lipoma", "none"), ("lipoma, Warthin tumour", "full")]),
                 (TIERS[0], CTX_BENIGN, [("Benign", "full"), ("malignant, benign", "none"), ("benign, malignant", "none"), ("benign cells", "full")])]

if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 2:            # python3 -I tools/dxmatch.py '{"f": [["small cell", "carcinoma"]]}' "answer one" "answer two"
        for a in sys.argv[2:]:
            print(f"{grade(a, json.loads(sys.argv[1])):8}{a}")
        sys.exit(0)
    set_vocab(vocab_of([k for k, _ in SELFTEST] + [{"f": [["adenoma"], ["satisfactory"], ["lgsil"], ["nsclc"], ["typical"]]}]))
    bad = [(a, grade(a, k), w) for k, t in SELFTEST for a, w in t if grade(a, k) != w]
    hsil = SELFTEST[3][0]
    bad += [(a, grade(a, hsil, CTX), w) for a, w in SELFTEST_CTX if grade(a, hsil, CTX) != w]
    bad += [(a, grade(a, k, cx), w) for k, cx, t in SELFTEST_TIER for a, w in t if grade(a, k, cx) != w]
    print("dxmatch selftest", "FAILED " + str(bad) if bad else "ok")
    sys.exit(1 if bad else 0)
