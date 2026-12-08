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
    itself contains such a word ("negative for malignancy"). "and" does not end a denial. A denial may also follow what
    it denies: "HSIL unlikely", "lymphoma not identified", "malignancy cannot be excluded" assert nothing;
  - with the other diagnoses of the same site and reporting system at hand (ctx), an answer that names a different
    diagnosis first and the right one after it is marked on the first. That holds for two complete diagnoses
    ("LSIL, HSIL") and for two that share their noun ("low- and high-grade squamous intraepithelial lesion",
    "CIN 1-3", "small and non-small cell carcinoma");
  - a category of the record's reporting system in front of the diagnosis is no diagnosis of its own when it is the
    record's category ("V. Suspicious for malignancy: papillary carcinoma"). Another category of the system, set off
    by punctuation, is a different answer named first ("Benign: adenocarcinoma"). A loose risk word directly in front
    of a specific diagnosis ("benign phyllodes tumour") is read as part of it.
"""
import re
import unicodedata

CUES = {"no", "not", "without", "negative", "absent", "absence", "exclude", "excluded", "excludes", "excluding", "unlikely", "never", "nor"}
ENDS = {"but", "with", "however", "favor", "favoring", "showing"}      # these end a denial
JOINS = {"and", "plus", "to", "through"}                               # these join two parts of the answer; a denial carries over
POST = {"not", "unlikely", "absent", "excluded", "exclude", "doubtful"} # a denial that may stand after what it denies ("HSIL not seen", "lymphoma unlikely")
TAIL = {"seen", "identified", "present", "found", "detected", "evident", "likely", "favored", "confirmed", "demonstrated", "noted", "observed", "be", "is", "are", "was", "were", "been",
        "here", "excluded", "exclude", "unlikely", "absent", "doubtful", "not", "cannot", "can"}    # what may still follow such a denial
PAIRS = (("hyper", "hypo"), ("macro", "micro"), ("inter", "intra"))    # never a spelling slip of each other
# A risk tier in front of a diagnosis is its category, not a second diagnosis ("Malignant: adenocarcinoma", "benign phyllodes tumour", "Neoplasm, benign: lipoma").
TIER = {"benign", "malignant", "malignancy", "atypical", "atypia", "suspicious", "suspect", "neoplasm", "neoplastic", "nonneoplastic", "positive", "negative", "nondiagnostic",
        "unsatisfactory", "inadequate", "insufficient", "indeterminate", "abnormal", "normal"}
FILL = {"for", "of", "the", "a", "in", "is", "are", "favor", "favoring", "with", "showing", "consistent", "cell", "cells", "tumor", "lesion", "category", "nos", "present", "seen"}
NUM = {"i", "ii", "iii", "iv", "v", "vi", "iva", "ivb", "1", "2", "3", "4", "5", "6", "4a", "4b", "c1", "c2", "c3", "c4", "c5", "bethesda", "milan", "paris", "tbsrtc", "tier", "class", "group", "diagnostic"}   # the number of a category and the name of its system
_TOKEN = re.compile(r"[a-z0-9]+|[,;:()\[\]/?&+]")
_ROMAN = r"(?:i{1,3}|iv|vi?|iva|ivb)"
_SPELL = (("not otherwise specified", " nos "), ("less likely", " unlikely "), ("c/w", " consistent with "), ("w/o", " without "), ("w/", " with "), ("tumour", "tumor"), ("favour", "favor"), ("aem", "em"), ("paed", "ped"),
          ("foet", "fet"), ("gynaec", "gynec"), ("caec", "cec"), ("leuco", "leuko"), ("isation", "ization"), ("ising", "izing"), ("ised", "ized"))
VOCAB = set()   # stems of the words used in the collection's answer keys; see set_vocab()


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "is", "us")) else w


def set_vocab(ws):
    """Words that a typed word must match exactly: it is then a term of its own, not a misspelling of a neighbour."""
    VOCAB.clear()
    VOCAB.update(stem(w) for w in ws)


def fold(s):
    s = unicodedata.normalize("NFKD", str(s).lower())          # NFKD: full-width letters and ligatures become plain letters
    s = re.sub("[\u0300-\u036f]", "", s)
    s = re.sub(r"(^|[^a-z0-9])(?:r/o|rule[sd]? out)(?![a-z0-9])", r"\1 exclude ", s)
    s = re.sub(r"([0-9])[ \t\r\n]*[-\u2010-\u2015][ \t\r\n]*(?=[0-9])", r"\1 to ", s)                   # "CIN 1-3": a range joins two answers
    s = re.sub(r"(^|[^a-z0-9])(" + _ROMAN + r")[ \t\r\n]*[-\u2010-\u2015][ \t\r\n]*(?=" + _ROMAN + r"(?![a-z0-9]))", r"\1\2 to ", s)
    s = re.sub(r"\([ \t\r\n]*(?=for[^a-z0-9])", " ", s)                                               # "Negative (for malignancy)" is read as "negative for malignancy"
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


def read_marks(answer, whole=False):
    """The first diagnosis of a typed answer as a list of (word, asserted) pairs, with two sets of positions in that list: the words
    that follow a joining word ("and", "to", "&", "+") and the words that follow punctuation. whole=True reads every alternative
    ("or", "vs", ";", "?", "/") instead of the first."""
    toks = _TOKEN.findall(fold(answer))
    while toks and toks[0] in ("?", ";"):
        toks.pop(0)
    cue = any(t in CUES for t in toks)
    cut = len(toks)
    for i, t in enumerate(toks):
        if not whole and (t in (";", "?", "vs", "versus") or (t == "or" and not cue)):
            cut = i
            break
    out, joins, bounds, denied, i = [], set(), set(), False, 0
    parts, opened, post = [0], [], -1                          # where the parts of the answer begin in out; the brackets that are open; the last denial that may refer backwards

    def close():
        """ "HSIL not seen", "lymphoma (NHL) unlikely", "malignancy: cannot be excluded": a denial that stands after what it denies."""
        if post < 0 or not all(out[j][0] in TAIL for j in range(post + 1, len(out))):
            return
        k = len(parts) - 1
        while k > 0 and parts[k] > post:
            k -= 1
        if k > 0 and all(out[j][0] in TAIL for j in range(parts[k], post)):
            k -= 1                                             # nothing but the denial in its own part: it denies the part before
        for j in range(parts[k], post):
            out[j] = (out[j][0], False)

    while i < cut:
        t = toks[i]
        if t in (",", ":", "(", ")", "[", "]", ";", "?"):
            close()
            denied, post = False, -1
            bounds.add(len(out))
            if t in ("(", "["):
                opened.append(len(parts))
                parts.append(len(out))
            elif t in (")", "]"):
                if opened:
                    del parts[opened.pop():]                   # what follows a bracket belongs to the part the bracket stands in
            else:
                parts.append(len(out))
        elif t == "/" and i > 0 and toks[i - 1].isalnum() and i + 1 < cut and toks[i + 1].isalnum():
            if len(toks[i + 1]) > 2 and not whole and toks[i + 1] not in CUES:
                i += 1                                         # the word after the slash is the alternative: not counted ("CK5/6", "N/C", "T/NK" stay whole)
            else:
                joins.add(len(out))
        elif t in JOINS or t in ("&", "+") or (whole and t in ("or", "vs", "versus")):
            joins.add(len(out))
        elif t.isalnum():
            if t == "non" and i + 1 < cut and toks[i + 1].isalnum():
                t += toks[i + 1]
                i += 1
            if t in ENDS:
                close()
                denied, post = False, -1
                parts.append(len(out))
            out.append((t, not denied))
            if t in CUES and (t != "negative" or (i + 1 < cut and toks[i + 1] == "for")):
                denied = True                                  # "negative" denies only as "negative for ...": "HPV-negative squamous cell carcinoma" asserts the carcinoma
            if t in POST:
                post = len(out) - 1
        i += 1
    close()
    n = len(out)
    return out, {j for j in joins if 0 < j < n}, {j for j in bounds if 0 < j < n}


def read_answer(answer, whole=False):
    return read_marks(answer, whole)[0]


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


_READ = {}   # a row's diagnosis -> as read


def row_reading(d):
    if d not in _READ:
        _READ[d] = read_answer(d)
    return _READ[d]


def rivals(key, ctx):
    """Three lists from ctx: the rows that stand for a different diagnosis than this record's (not a kind of its diagnosis, not the genus of
    it, not something within the category the record asks for); the labels of the record's own category; the other categories of its
    reporting system."""
    own = {ctx.get("cat")} | set(ctx.get("accept") or [])
    own.discard(None)
    d = read_answer(ctx.get("d") or "")
    other, label = [], []
    for r in ctx.get("rows") or []:
        if r.get("x") and r.get("cat") in own:
            label.append(r)
        elif not (r["f"] == key.get("f") or (ctx.get("x") and r.get("cat") and r.get("cat") == ctx.get("cat"))
                  or meets(row_reading(r.get("d") or ""), key.get("f") or []) or meets(d, r["f"])):
            other.append(r)
    labels = ctx.get("labels") or []
    kin = [d] + [read_answer(o) for o in sorted(own)]          # a category that the record's diagnosis or its own category is a kind of is not another category
    return other, label + [r for r in labels if r.get("cat") in own], [r for r in labels if r.get("cat") not in own and not any(meets(t, r["f"]) for t in kin)]


def label_words(ctx):
    """The words the category labels of the record's reporting system are made of."""
    out = set()
    for r in ctx.get("labels") or []:
        for alt in r["f"]:
            for term in alt:
                if not term.startswith("!"):
                    for syn in term.split("|"):
                        out.update(stem(w) for w in syn_of(syn)[0])
    return out


def grade(answer, key, ctx=None, whole=False):
    """ctx = {"d": reference diagnosis, "cat": its category, "accept": other accepted categories, "x": the category is the diagnosis,
              "rows": [{"f": alternatives, "d": diagnosis, "cat": category, "x": bool}, ...] for the other diagnoses of the same site or system,
              "labels": [{"f": alternatives, "cat": category}, ...] for the categories of the record's reporting system}
    whole=True reads every alternative of the answer, not only the first: was the right diagnosis named at all?"""
    toks, joins, bounds = read_marks(answer, whole)
    g = level(toks, key)
    n = len(toks)
    if g != "full" or not ctx or whole or n < 2:
        return g
    other, label, cats = rivals(key, ctx)
    lw = label_words(ctx)
    full = lambda t, rows: any(level(t, {"f": r["f"]}) == "full" for r in rows)
    plain = lambda t: all(w in TIER or w in FILL or w in NUM for w, _ in t)                       # risk words and numbers only
    wording = lambda t: all(stem(w) in lw or w in TIER or w in FILL or w in NUM for w, _ in t)    # made of the words of category labels only
    rival = lambda t: (full(t, other) or (wording(t) and full(t, cats))) and not full(t, label)
    start = 0
    for k in range(1, n):                                      # the record's own category in front ("V. Suspicious for malignancy: ...") is not part of the diagnosis
        if not wording(toks[k - 1:k]):
            break
        own, another = full(toks[:k], label), full(toks[:k], cats)
        if another and not own:
            break                                              # another category comes first
        if own and not another:
            start = k
    dw = {w for w, _ in read_answer(ctx.get("d") or "")}
    for k in range(start + 1, n):                              # does the answer open with a different diagnosis, and is it right without that opening?
        seg = toks[start:k]
        h = level(seg, key)
        if h == "full":
            return "full"                                      # the diagnosis named first is the right one
        if plain(seg) and not ctx.get("x"):
            # only risk words so far: they are a different answer when they name another category of the system and are set off from the diagnosis
            hit = k in bounds and full(seg, cats) and not full(seg, label) and not all(w in dw or w in FILL or w in NUM for w, _ in seg)
        else:
            hit = rival(seg)
        if hit and level(toks[k:], key) == "full":
            return h                                           # the first diagnosis counts
    for j in sorted(joins):                                    # "low- and high-grade SIL", "CIN 1-3": two answers that share their noun
        if j - 1 in joins:
            continue                                           # counted with the chain it belongs to
        chain = [j - 1, j]
        while chain[-1] + 1 in joins:
            chain.append(chain[-1] + 1)
        first = [t for i, t in enumerate(toks) if i not in chain[1:]]
        h = level(first, key)
        if h != "full" and rival(first) and any(level([t for i, t in enumerate(toks) if i == m or i not in chain], key) == "full" for m in chain[1:]):
            return h
    if ctx.get("x") and wording(toks) and full(toks, cats) and not full(toks, label):
        return level(toks, {"p": key.get("p")})               # the record asks for its category and the answer is worded as another one
    return g


SELFTEST = [
    ({"f": [["small cell", "carcinoma|ca|cancer"], ["sclc"]], "p": [["neuroendocrine"], ["carcinoma"]]},
     [("Small cell carcinoma", "full"), ("small-cell carcinomas", "full"), ("SCLC", "full"), ("non-small cell carcinoma", "partial"), ("small cell carcnoma", "full"), ("smal cell carcinoma", "partial"),
      ("small cell carcinmoa", "full"), ("no small cell carcinoma", "none"), ("adenocarcinoma vs small cell carcinoma", "none"), ("neuroendocrine tumour", "partial"), ("", "none"),
      ("carcinoid", "none"), ("small cell carcinoma, no necrosis", "full"), ("small cell carcinoma or lymphoma", "full"), ("NSCLC", "none"), ("?small cell carcinoma", "full"),
      ("small cell carcinoma?", "full"), ("lymphoma/small cell carcinoma", "partial"), ("small/oat cell carcinoma", "full"), ("no lymphoma and small cell carcinoma", "none"), ("not lymphoma but small cell carcinoma", "full"),
      # a denial that follows what it denies
      ("small cell carcinoma ruled out", "none"), ("small cell carcinoma unlikely", "none"), ("small cell carcinoma not identified", "none"), ("small cell carcinoma (SCLC) is not seen", "none"),
      ("small cell carcinoma, cannot be excluded", "none"), ("small cell carcinoma is less likely", "none"), ("small cell carcinoma, lymphoma unlikely", "full"), ("small cell carcinoma (primary not identified)", "full"),
      # "negative" denies only as "negative for"
      ("TTF-1 negative small cell carcinoma", "full"), ("small cell carcinoma, TTF-1 negative", "full"), ("negative for small cell carcinoma", "none"),
      # letters as an input method writes them
      ("\uff53\uff4d\uff41\uff4c\uff4c cell carcinoma", "full"), ("\uff33\uff23\uff2c\uff23", "full")]),
    ({"f": [["nilm|negative for intraepithelial lesion|negative for malignancy"]], "p": [["benign|normal|negative"]]},
     [("NILM", "full"), ("Negative for intraepithelial lesion or malignancy", "full"), ("negative", "partial"), ("no malignancy", "none"), ("benign reactive", "partial"), ("Negative (for malignancy)", "full")]),
    ({"f": [["malignant|malignancy"]]},
     [("malignant", "full"), ("positive for malignancy", "full"), ("Negative (for malignancy)", "none"), ("Benign/negative for malignancy", "none"), ("malignancy cannot be excluded", "none"),
      ("malignancy not excluded", "none"), ("HPV-negative malignancy", "full")]),
    ({"f": [["adenocarcinoma", "!in situ|ais"]], "p": [["adenocarcinoma in situ|ais"]]},
     [("adenocarcinoma", "full"), ("adenocarcinoma in situ", "partial"), ("AIS", "partial"), ("endocervical adenocarcinoma, NOS", "full"),
      ("adenocarcinoma, not otherwise specified", "full"), ("adenoma", "none"), ("adenocarcnoma", "full"), ("\ufb01broadenoma", "none")]),
    ({"f": [["hsil|hgsil|high grade squamous intraepithelial lesion"]], "p": [["sil|lsil|dysplasia"]]},
     [("HSIL", "full"), ("LGSIL", "none"), ("LSIL/HSIL", "partial"), ("HSIL/LSIL", "full"), ("HSIL/CIN3", "full"), ("ASC-US/HSIL", "none"), ("w/ HSIL", "full"), ("high-grade squamous intraepithelial lesion (CIN 2/3)", "full"),
      ("negative for malignancy and HSIL", "none"), ("HSIL unlikely", "none"), ("HSIL (not seen)", "none"), ("atypical squamous cells, HSIL cannot be excluded", "none")]),
    ({"f": [["unsatisfactory|nondiagnostic|inadequate"]]}, [("satisfactory", "none"), ("unsatisfactory", "full"), ("unsatisfactry", "full"), ("non-diagnostic", "full")]),
    ({"f": [["atypical"]]}, [("typical", "none"), ("atypical", "full"), ("atypcal", "full")]),
    ({"f": [["neuroblastoma"]]}, [("nephroblastoma", "none"), ("neuroblastma", "full")]),
    ({"f": [["haemangioma"]]}, [("hemangioma", "full"), ("Haemangioma", "full")]),
    ({"f": [["hyperplasia"]]}, [("hypoplasia", "none"), ("hyperplasia", "full")]),
    ({"f": [["macrofollicular"]]}, [("microfollicular", "none"), ("macrofolicular", "full")]),
    ({"f": [["t cell|tcell", "lymphoma"]]}, [("T-cell lymphoma", "full"), ("B-cell lymphoma", "none"), ("T/NK-cell lymphoma", "full"), ("ALK-negative T-cell lymphoma", "full")]),
]
CTX = {"d": "High-grade squamous intraepithelial lesion (HSIL)", "cat": "HSIL", "accept": [], "x": True, "rows": [
    {"f": [["lsil|low grade squamous intraepithelial lesion|cin 1|cin i"]], "d": "LSIL", "cat": "LSIL", "x": True},
    {"f": [["nilm|negative for intraepithelial lesion"]], "d": "NILM", "cat": "NILM", "x": True},
    {"f": [["hsil"], ["cin 3|cin3"]], "d": "HSIL (CIN 3)", "cat": "HSIL", "x": False},
    {"f": [["squamous intraepithelial lesion|sil"]], "d": "Squamous intraepithelial lesion", "cat": None, "x": False}]}
SELFTEST_CTX = [("LSIL, HSIL", "partial"), ("HSIL, LSIL", "full"), ("LSIL HSIL", "partial"), ("LSIL and HSIL", "partial"), ("LSIL (HSIL)", "partial"), ("HSIL (CIN 3)", "full"),
                ("CIN 3, HSIL", "full"), ("squamous intraepithelial lesion, HSIL", "full"), ("NILM, HSIL", "none"), ("HSIL", "full"), ("high grade lesion HSIL", "full"),
                # two answers that share their noun: the first counts
                ("low- and high-grade squamous intraepithelial lesion", "none"), ("high- and low-grade squamous intraepithelial lesion", "full"), ("low to high grade squamous intraepithelial lesion", "none"),
                ("LSIL & HSIL", "partial"), ("LSIL + HSIL", "partial"), ("CIN 3 and HSIL", "full"), ("HSIL and CIN 3", "full")]
SELFTEST_RANGE = [("CIN 1-3", "none"), ("CIN 2-3", "full"), ("CIN 2/3", "full"), ("CIN 1/3", "none"), ("CIN I-III", "none"), ("CIN 3", "full"), ("CIN 1 to 3", "none"), ("CIN 3-1", "full")]      # key: CIN 2 or CIN 3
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
# the categories of the record's reporting system as labels: the record's own in front is no diagnosis, another one is a different answer
LABELS = [{"f": [["nondiagnostic|unsatisfactory"]], "cat": "I. Nondiagnostic"}, {"f": [["benign"]], "cat": "II. Benign"}, {"f": [["follicular neoplasm"]], "cat": "IV. Follicular neoplasm"},
          {"f": [["suspicious malignancy"]], "cat": "V. Suspicious for malignancy"}, {"f": [["malignant|positive for malignancy", "!suspicious"]], "cat": "VI. Malignant"}]
PTC = {"f": [["papillary thyroid carcinoma|papillary carcinoma|ptc"]], "p": [["carcinoma"]]}
CTX_PTC = {"d": "Papillary thyroid carcinoma", "cat": "V. Suspicious for malignancy", "accept": ["VI. Malignant"], "x": False, "labels": LABELS,
           "rows": [{"f": [["suspicious", "malignancy"], ["thymic carcinoma"]], "d": "Suspicious for malignancy, favour thymic carcinoma", "cat": "V. Suspicious for malignancy"},
                    {"f": [["medullary", "carcinoma"]], "d": "Medullary thyroid carcinoma", "cat": "VI. Malignant"}]}
MAL = {"f": [["malignant|malignancy"]]}
CTX_MAL = {"d": "Malignant", "cat": "VI. Malignant", "accept": [], "x": True, "labels": LABELS, "rows": []}
SELFTEST_LABEL = [(PTC, CTX_PTC, [("V. Suspicious for malignancy: Papillary thyroid carcinoma", "full"), ("VI. Malignant: papillary carcinoma", "full"), ("Bethesda V, papillary carcinoma", "full"),
                                  ("Suspicious for malignancy (PTC)", "full"), ("II. Benign: papillary carcinoma", "none"), ("Benign, papillary carcinoma", "none"), ("benign papillary carcinoma", "full"),
                                  ("suspicious for papillary carcinoma", "full"), ("V. Suspicious for malignancy: medullary carcinoma, papillary carcinoma", "partial"),
                                  ("I. Nondiagnostic, II. Benign, IV. Follicular neoplasm, V. Suspicious for malignancy, VI. Malignant: papillary carcinoma", "none"), ("TTF-1 positive, papillary carcinoma", "full")]),
                  (MAL, CTX_MAL, [("Malignant", "full"), ("VI. Malignant", "full"), ("positive for malignancy", "full"), ("Suspicious for malignancy", "none"), ("V. Suspicious for malignancy", "none"),
                                  ("malignant cells present", "full"), ("II. Benign, VI. Malignant", "none"), ("VI. Malignant, II. Benign", "full"), ("metastatic malignancy", "full")])]
SELFTEST_WHOLE = [("LSIL/HSIL", "full"), ("LSIL or HSIL", "full"), ("LSIL vs HSIL", "full"), ("LSIL; HSIL", "full"), ("LSIL? HSIL", "full"), ("LSIL", "partial"), ("no HSIL", "none"), ("HSIL unlikely", "none")]

if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 2:            # python3 -I tools/dxmatch.py '{"f": [["small cell", "carcinoma"]]}' "answer one" "answer two"
        for a in sys.argv[2:]:
            print(f"{grade(a, json.loads(sys.argv[1])):8}{a}")
        sys.exit(0)
    set_vocab(vocab_of([k for k, _ in SELFTEST] + [{"f": [["adenoma"], ["satisfactory"], ["lgsil"], ["nsclc"], ["typical"]]}]))
    bad = [(a, grade(a, k), w) for k, t in SELFTEST for a, w in t if grade(a, k) != w]
    hsil = SELFTEST[4][0]
    bad += [(a, grade(a, hsil, CTX), w) for a, w in SELFTEST_CTX if grade(a, hsil, CTX) != w]
    cin = {"f": [["cin 2|cin 3|cin ii|cin iii"]]}
    bad += [(a, grade(a, cin, CTX), w) for a, w in SELFTEST_RANGE if grade(a, cin, CTX) != w]
    bad += [(a, grade(a, k, cx), w) for k, cx, t in SELFTEST_TIER + SELFTEST_LABEL for a, w in t if grade(a, k, cx) != w]
    bad += [(a, grade(a, hsil, None, True), w) for a, w in SELFTEST_WHOLE if grade(a, hsil, None, True) != w]
    print("dxmatch selftest", "FAILED " + str(bad) if bad else "ok")
    sys.exit(1 if bad else 0)
