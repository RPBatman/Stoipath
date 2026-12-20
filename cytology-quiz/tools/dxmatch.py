#!/usr/bin/env python3
"""Marking of a typed diagnosis against a record's answer key. quiz.html carries the same algorithm in JavaScript;
tools/audit_dxkeys.py --parity checks that the two agree.

A key is {"f": [alternative, ...], "p": [alternative, ...]}: "f" earns full credit, "p" partial credit.
An alternative is a list of terms that must all be found in the answer. A term lists synonyms separated by "|";
a synonym of several words needs every word, in any order. A term that starts with "!" must be absent.

How an answer is read:
  - case, accents, punctuation, a plural s and British or American spelling do not matter; "non-small", "non small" and
    "nonsmall" are one word; full-width letters and ligatures are plain letters; soft hyphens and zero-width characters
    are dropped;
  - one diagnosis is expected. Of several joined by "vs", "or", ";" or "?" only the first counts, and of two words
    joined by "/" the first ("LSIL/HSIL" is read as LSIL, "reactive/atypical urothelial cells" as reactive urothelial cells);
  - a spelling slip is forgiven in words of 7 letters or more (one slip; two from 14 letters). A slip is never assumed
    when the typed word is itself a word of the collection's answer keys ("adenoma" is not a misspelt "adenoca") or of
    the short list REAL ("injection" is not "infection"), when the first letters differ ("typical" / "atypical") or
    when the words differ in hyper/hypo, macro/micro or inter/intra;
  - a compound typed in two parts is one word where the collection knows it as one: a combining form (COMB: "adeno",
    "lympho", "micro" ...) is joined to the word that follows it after a hyphen or a space when the two together are a
    word of the answer keys ("muco-epidermoid", "adeno carcinoma", "adeno-squamous"); "pseudo", "intra", "extra",
    "inter", "peri", "para" are joined to whatever follows, and "un-", "bi-", "pre-", "sub-" after a hyphen. So
    "adeno-squamous carcinoma" is marked as "adenosquamous carcinoma" is, not as a squamous carcinoma, and
    "pseudo-lymphoma" is no lymphoma, while "endo adenocarcinoma" stays an adenocarcinoma;
  - a word cut short stands for the key word ("thyroidit" for thyroiditis, "adenocarc" for adenocarcinoma, "granuloma"
    for granulomatous), but not when it stops exactly in front of an ending that names something else ("thyroid" is
    not thyroiditis, "lipoblast" not lipoblastoma; "liposarc" and "adenocarcin" are let through), not when it is
    itself a word with such an ending ("sarcoma" is not sarcomatoid), not when the key word is the Latin name beside
    an English adjective ("intestinal" / "intestinalis") and not when it is a combining form ("lympho", "carcino");
  - words that follow "no", "not", "without", "negative for", "rule out", "exclude" ... are read as denied up to the next
    comma, colon, bracket, sentence stop, spaced dash or "but / with / however / favor / showing / than". They cannot
    satisfy a term, unless the synonym itself contains such a word ("negative for malignancy"). "and" does not end a
    denial. "Negative" denies as "negative for" and as the first word of the answer; "HPV-negative carcinoma" asserts
    the carcinoma. A denial may also follow what it denies, within its part of the answer: "HSIL unlikely",
    "lymphoma not identified", "malignancy cannot be excluded" assert nothing, "HSIL - invasion not identified"
    asserts HSIL;
  - with the other diagnoses of the same site and reporting system at hand (ctx), an answer that names a different
    diagnosis first and the right one after it is marked on the first. That holds for two complete diagnoses
    ("LSIL, HSIL") and for two that share their noun ("low- and high-grade squamous intraepithelial lesion",
    "CIN 1-3", "small and non-small cell carcinoma"), not for one mixed finding ("acute and chronic sialadenitis").
    An answer that is the source's own wording of the case, whole, is marked on the key alone;
  - a category of the record's reporting system in front of the diagnosis is no diagnosis of its own when it is the
    record's category ("V. Suspicious for malignancy: papillary carcinoma"). Another category of the system, set off
    by punctuation, is a different answer named first ("Benign: adenocarcinoma"). A loose risk word directly in front
    of a specific diagnosis ("benign phyllodes tumour") is read as part of it;
  - where the record asks for its category, an answer worded as another category earns no full credit, and neither
    does a diagnosis that comes after a hedge ("suspicious for adenocarcinoma", "Suspicious: adenocarcinoma" on a
    "Malignant" record; "adenocarcinoma, suspicious for lung primary" is not hedged).
"""
import re
import unicodedata

CUES = {"no", "not", "without", "negative", "absent", "absence", "exclude", "excluded", "excludes", "excluding", "unlikely", "never", "nor"}
ENDS = {"but", "with", "however", "favor", "favoring", "showing", "than"}   # these end a denial ("X less likely than Y" asserts Y)
JOINS = {"and", "plus", "to", "through", "thru", "till"}               # these join two parts of the answer; a denial carries over
HEDGES = {"suspicious", "suspicion", "suspect", "suspected"}            # in front of a diagnosis they name the "suspicious" category, not the diagnosis
# modifiers that describe one mixed finding when joined ("acute and chronic sialadenitis"), not two alternative answers
TOGETHER = {"acute", "chronic", "subacute", "active", "suppurative", "granulomatous", "necrotizing", "reactive", "reparative", "degenerative", "inflammatory", "cystic", "solid", "hemorrhagic"}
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
# Combining forms. One of them and the word joined to it by a hyphen or a space are one word when the collection's keys know that word ("adeno-squamous" is no
# squamous carcinoma), and those of ALWAYS with any word ("pseudo-lymphoma" is no lymphoma). A form typed alone is no key word cut short. Forms that name a second
# site beside the first ("tubo-ovarian", "gastro-intestinal") are not listed: there each half counts.
COMB = ("adeno", "adenomyo", "angio", "angiomyo", "carcino", "chondro", "cholangio", "chorio", "cysto", "cystadeno", "dermato", "endo", "esthesio", "fibro", "fibroadeno", "ganglio", "granulo",
        "hemangio", "hemato", "hepato", "histio", "immuno", "lacto", "leiomyo", "lipo", "lympho", "lymphangio", "medullo", "melano", "meso", "muco", "myelo", "myo", "myxo", "nephro", "neuro",
        "neurofibro", "oligo", "onco", "osteo", "papillo", "pilo", "pneumo", "pseudo", "rhabdo", "rhabdomyo", "sarco", "sialo", "terato", "thymo", "thyro", "uro", "xantho", "intra", "inter",
        "extra", "peri", "para", "micro", "macro", "hyper", "hypo", "multi", "poly", "pauci", "supra", "infra")
_COMB = re.compile(r"(^|[^a-z0-9])(" + "|".join(COMB) + r")(?:[-\u2010\u2011]|[ \t]+)(?!(?:and|not|nor|with|the|for|plus|than|but|versus|nos|type|like|cell|cells)(?![a-z0-9]))(?=([a-z]{3,}))")
ALWAYS = frozenset(("pseudo", "intra", "extra", "inter", "peri", "para"))
_PREFIX = re.compile(r"(^|[^a-z0-9])(un|bi|pre|sub)[-\u2010\u2011](?=[a-z]{3})")       # these join only with a hyphen: "un-differentiated", "pre-malignant"
_SPELL = (("not otherwise specified", " nos "), ("less likely", " unlikely "), ("c/w", " consistent with "), ("tumour", "tumor"), ("microcarcinoma", "micro carcinoma"), ("favour", "favor"), ("aem", "em"), ("paed", "ped"),
          ("foet", "fet"), ("gynaec", "gynec"), ("caec", "cec"), ("leuco", "leuko"), ("isation", "ization"), ("ising", "izing"), ("ised", "ized"))


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "is", "us")) else w


# words of their own that would pass as a misspelt word of the answer keys without being in a key themselves (injection / infection)
REAL = ("injection", "osteoblast", "osteoblastic", "torulopsis", "paranasal", "desmoid", "chordoid", "structure", "strumal", "gastrin", "microcytic", "endocervicosis",
        "hematic", "lipidic", "premenopausal", "carcinosis")
VOCAB = {stem(w) for w in REAL}   # with the stems of the words used in the collection's answer keys: see set_vocab()
_NEAR = {}                        # combining form -> the words of VOCAB that begin with it


def set_vocab(ws):
    """Words that a typed word must match exactly: it is then a term of its own, not a misspelling of a neighbour. They also
    decide which compounds typed in two parts are one word."""
    VOCAB.clear()
    VOCAB.update(stem(w) for w in ws)
    VOCAB.update(stem(w) for w in REAL)
    _NEAR.clear()
    _NEAR.update((form, [v for v in VOCAB if v.startswith(form) and len(v) > len(form)]) for form in COMB)
    _SYN.clear()                     # what was read before depended on the words known then
    _READ.clear()


def _joined(s):
    """Each combining form with the word after it as one word: where the form always joins, or where together they are a word of the keys,
    a slip of one or one cut short ("adeno-carc.", "neuro endo tumour")."""
    for _ in range(3):                                         # "adeno-myo-epithelioma": the inner compound first, then the outer one
        pos, changed = 0, False
        while True:
            m = _COMB.search(s, pos)
            if not m:
                break
            form, both = m.group(2), stem(m.group(2) + m.group(3))
            if form in ALWAYS or both in VOCAB or any(slip(both, v) or short_for(both, v) for v in _NEAR.get(form, ())):
                s, changed = s[:m.end(2)] + s[m.end():], True
            pos = m.end(2)                                     # the hyphen after a form that was left alone may stand in front of the next one
        if not changed:
            break
    return s


def fold(s, join=True):
    """join=False leaves the compounds alone that depend on the words of the keys: for reading the keys' own words."""
    s = unicodedata.normalize("NFKD", str(s).lower())          # NFKD: full-width letters and ligatures become plain letters
    s = re.sub("[\u0300-\u036f\u00ad\u200b-\u200d\u2060\ufeff]", "", s)                                   # accents; soft hyphens and zero-width characters, which a pasted text may carry inside a word
    s = re.sub(r"(^|[^a-z0-9])(?:r/o|rule[sd]? out)(?![a-z0-9])", r"\1 exclude ", s)
    s = re.sub(r"(^|[^a-z0-9])w/o(?![a-z0-9])", r"\1 without ", s)
    s = re.sub(r"(^|[^a-z0-9])w/", r"\1 with ", s)                                                        # "w/ HSIL", but not "low/high"
    s = re.sub(r"([0-9])[ \t\r\n]*[-~\u2010-\u2015\u2212][ \t\r\n]*(?=[0-9])", r"\1 to ", s)             # "CIN 1-3": a range joins two answers
    s = re.sub(r"(^|[^a-z0-9])(" + _ROMAN + r")[ \t\r\n]*[-~\u2010-\u2015\u2212][ \t\r\n]*(?=" + _ROMAN + r"(?![a-z0-9]))", r"\1\2 to ", s)
    s = re.sub(r"\([ \t\r\n]*(?=for[^a-z0-9])", " ", s)                                               # "Negative (for malignancy)" is read as "negative for malignancy"
    s = re.sub(r"([a-z0-9]{3}|[0-9]|-[a-z0-9]{1,2}|[)\]%+])\.(?=[ \t\r\n]|$)", r"\1 , ", s)          # the end of a sentence separates like a comma ("CIN 3.", "ASC-H."; "T. vaginalis" stays whole)
    s = re.sub(r"[ \t]+[-\u2010-\u2015\u2212]+[ \t]+|[\u2013-\u2015]|[|\r\n]+", " , ", s)             # and so do a spaced dash, a long dash, a bar and a new line
    for a, b in _SPELL:
        s = s.replace(a, b)
    s = re.sub(r"(^|[^a-z0-9])oe(?=[sd])", r"\1e", s)
    s = re.sub(r"(^|[^a-z0-9])can[ \t]+not(?![a-z0-9])", r"\1cannot", s)
    s = re.sub(r"(^|[^a-z0-9])de[-\u2010\u2011](?=differentiat)", r"\1de", s)
    return _PREFIX.sub(r"\1\2", _joined(s) if join else s)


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
                        out.update(stem(w) for w in words(fold(syn, False)) if len(w) >= 5)
    return sorted(out)


def read_marks(answer, whole=False):
    """The first diagnosis of a typed answer as a list of (word, asserted) pairs, with two sets of positions in that list: the words
    that follow a joining word ("and", "to", "&", "+") and the words that follow punctuation. whole=True reads every alternative
    ("or", "vs", ";", "?", "/") instead of the first."""
    toks = _TOKEN.findall(fold(answer))
    while toks and toks[0] in ("?", ";"):
        toks.pop(0)
    denies = lambda i: toks[i] in CUES and (toks[i] != "negative" or i == 0 or (i + 1 < len(toks) and toks[i + 1] == "for"))   # "negative" denies as "negative for ..." and as the first word
    cue = any(denies(i) for i in range(len(toks)))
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
            if re.fullmatch(_ROMAN, toks[i + 1]) and not re.fullmatch(_ROMAN + "|[0-9]+", toks[i - 1]) and i + 2 < cut and toks[i + 2].isalpha() and len(toks[i + 2]) > 2:
                if not whole:
                    break                                      # "II. Benign / IV. Follicular neoplasm": a numbered category after the slash is the alternative
                joins.add(len(out))
            elif len(toks[i + 1]) > 2 and not whole and toks[i + 1] not in CUES:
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
            if t in CUES and (t != "negative" or len(out) == 1 or (i + 1 < cut and toks[i + 1] == "for")):
                denied = True                                  # "HPV-negative squamous cell carcinoma" asserts the carcinoma; "Negative HSIL" and "negative for HSIL" deny it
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


OTHER_THING = ("itis", "oma", "oid", "osum")   # endings that make another diagnosis of a word: thyroid/thyroiditis, sarcoma/sarcomatoid, lipoblast/lipoblastoma
LATIN = (("al", "is"), ("ar", "is"), ("ic", "a"))   # the English adjective is not the Latin name: intestinal/intestinalis, follicular/follicularis, cystic/cystica
_COMBSET = frozenset(COMB)


def short_for(t, x):
    """Is the typed word t the key word x cut short (granuloma for granulomatous, thyroidit for thyroiditis, adenocarc for adenocarcinoma)?
    Not when t stops exactly in front of an ending that names something else, or is itself a word with such an ending, or ends in the
    "o" that such an ending begins with; and not when x is the Latin form of the adjective t."""
    if not (len(t) >= 6 and x.startswith(t) and len(t) >= 0.6 * len(x)):
        return False
    rest = x[len(t):]
    for e in OTHER_THING:
        if x.endswith(e) and len(rest) >= len(e):
            if len(rest) == len(e) and not (e == "oma" and x.endswith(("sarcoma", "carcinoma"))):   # "liposarc", "adenocarcin": their stems are no words of their own
                return False
            if len(rest) > len(e) and t.endswith(OTHER_THING):                                          # sarcoma/sarcomatoid, lymphoma/lymphomatosum
                return False
    if t.endswith("o") and rest in ("ma", "id"):                # "ganglioneuro", "carcino": the first part of a compound
        return False
    return not any(t.endswith(a) and x == t + b for a, b in LATIN)


def word_hit(x, toks):
    x = stem(x)
    for raw in toks:
        t = stem(raw)
        if t == x:
            return True
        if raw in _COMBSET:                                     # "lympho", "pseudo", "hepato" alone are no key word cut short or misspelt ("histios" are histiocytes)
            continue
        if short_for(t, x) or (slip(t, x) and not (t.endswith("o") and x.startswith(t))):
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


def row_reading(d, whole=False):
    if (d, whole) not in _READ:
        _READ[d, whole] = read_answer(d, whole)
    return _READ[d, whole]


def rivals(key, ctx):
    """Three lists from ctx: the rows that stand for a different diagnosis than this record's (not a kind of its diagnosis, not the genus of
    it, not something within the category the record asks for); the labels of the record's own category; the other categories of its
    reporting system."""
    own = {ctx.get("cat")} | set(ctx.get("accept") or [])
    own.discard(None)
    said = [read_answer(ctx.get("d") or "")]
    other, label = [], []
    for r in ctx.get("rows") or []:
        if r.get("x") and r.get("cat") in own:
            label.append(r)
        elif not (r["f"] == key.get("f") or (ctx.get("x") and r.get("cat") and r.get("cat") == ctx.get("cat"))
                  or meets(row_reading(r.get("d") or ""), key.get("f") or []) or any(meets(t, r["f"]) for t in said)):
            other.append(r)
    labels = ctx.get("labels") or []
    kin = said + [read_answer(o) for o in sorted(own)]          # a category that the record's diagnosis or its own category is a kind of is not another category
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
              "labels": [{"f": alternatives, "cat": category}, ...] for the categories of the record's reporting system,
              "also": other wordings of the reference diagnosis (the source's own)}
    whole=True asks another question: is the right diagnosis named anywhere in the answer, in any alternative or after another diagnosis?"""
    toks, joins, bounds = read_marks(answer, whole)
    g = level(toks, key)
    n = len(toks)
    if whole:
        return "full" if g == "full" or any(level(toks[j:], key) == "full" for j in sorted(joins | bounds)) else g
    if g != "full" or not ctx or n < 2:
        return g
    said = read_answer(answer, True)
    if any(row_reading(t, True) and said[:len(row_reading(t, True))] == row_reading(t, True) for t in ctx.get("also") or [] if t):
        return g                                               # the answer is the source's own wording of this case, whole: it is marked on the key alone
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
        if k in joins and seg[-1][0] in TOGETHER and toks[k][0] in TOGETHER:
            continue                                           # "suppurative and granulomatous inflammation": one mixed finding, not two answers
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
        if all(toks[i][0] in TOGETHER for i in chain):
            continue                                           # "acute and chronic", "suppurative and granulomatous": one mixed finding
        first = [t for i, t in enumerate(toks) if i not in chain[1:]]
        h = level(first, key)
        # the first reading must be another diagnosis because of the word before the join ("necrosis and suspicious for malignancy" is not "necrosis for malignancy")
        before = toks[chain[0]][0]
        if h != "full" and rival(first) and (before in TIER or stem(before) in lw or not rival([t for i, t in enumerate(toks) if i not in chain])) and any(
                level([t for i, t in enumerate(toks) if i == m or i not in chain], key) == "full" for m in chain[1:]):
            return h
    if ctx.get("x"):
        if wording(toks) and full(toks, cats) and not full(toks, label):
            return level(toks, {"p": key.get("p")})           # the record asks for its category and the answer is worded as another one
        i = next((i for i, (w, ok) in enumerate(toks) if ok and w in HEDGES), -1)
        # "suspicious for adenocarcinoma", "Suspicious: adenocarcinoma" on a record that asks for "malignant": the diagnosis comes after the hedge
        if i >= 0 and level(toks[:i], key) != "full" and level([t for t in toks if t[0] not in HEDGES], key) == "full" and not any(
                h in (ctx.get("cat") or "").lower() for h in ("suspic", "suspect")):
            return level(toks, {"p": key.get("p")})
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
      # ... but only within its part of the answer: a dash, a sentence stop or a comma sets the remark off
      ("small cell carcinoma - necrosis not identified", "full"), ("small cell carcinoma. Lymphoma not excluded.", "full"), ("small cell carcinoma \u2014 lymphoma is unlikely", "full"),
      ("small cell carcinoma - not identified", "none"), ("small cell carcinoma. Unlikely.", "none"), ("lymphoma less likely than small cell carcinoma", "full"),
      ("small cell carcinoma less likely than lymphoma", "none"), ("no T. vaginalis, small cell carcinoma", "full"), ("No malignancy. Small cell carcinoma.", "full"),
      ("SCLC. Lymphoma not excluded.", "full"), ("SCLC, pT1. Necrosis not seen.", "full"),
      # "negative" denies only as "negative for" and as the first word
      ("TTF-1 negative small cell carcinoma", "full"), ("small cell carcinoma, TTF-1 negative", "full"), ("negative for small cell carcinoma", "none"), ("negative or small cell carcinoma", "none"),
      ("Negative small cell carcinoma", "none"), ("small cell carcinoma w/ necrosis", "full"), ("small cell carcinoma w/o necrosis", "full"),
      # letters as an input method writes them, and characters that cannot be seen
      ("\uff53\uff4d\uff41\uff4c\uff4c cell carcinoma", "full"), ("\uff33\uff23\uff2c\uff23", "full"), ("s\u200bmall cell carcin\u00adoma", "full")]),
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
      ("negative for malignancy and HSIL", "none"), ("HSIL unlikely", "none"), ("HSIL (not seen)", "none"), ("atypical squamous cells, HSIL cannot be excluded", "none"),
      ("low/high grade squamous intraepithelial lesion", "none"), ("HSIL - invasion not identified", "full"), ("L\u200bSIL", "partial"), ("HSIL. Invasion not identified.", "full"),
      ("Negative, LSIL or HSIL", "full"), ("LSIL or HSIL", "partial"), ("no LSIL or HSIL", "none")]),
    ({"f": [["asch|asc h"]]}, [("ASC-H. Invasion not identified.", "full"), ("ASC-H.", "full"), ("ASC-H not identified", "none")]),
    ({"f": [["cin 3|cin iii"]]}, [("CIN 3. Invasion not identified.", "full"), ("CIN III. Invasion not identified.", "full"), ("CIN 3 not identified", "none")]),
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
                ("LSIL & HSIL", "partial"), ("LSIL + HSIL", "partial"), ("CIN 3 and HSIL", "full"), ("HSIL and CIN 3", "full"), ("LSIL - HSIL", "partial"), ("LSIL. HSIL.", "partial"), ("LS\u200bIL, HSIL", "partial")]
SELFTEST_RANGE = [("CIN 1-3", "none"), ("CIN 2-3", "full"), ("CIN 2/3", "full"), ("CIN 1/3", "none"), ("CIN I-III", "none"), ("CIN 3", "full"), ("CIN 1 to 3", "none"), ("CIN 3-1", "full"),
                  ("CIN 1\u22123", "none"), ("CIN 1~3", "none"), ("CIN 1 thru 3", "none"), ("CIN 2\u22123", "full")]      # key: CIN 2 or CIN 3
# joined words: one mixed finding, a finding in front of the diagnosis, and two diagnoses that share their noun
SIAL = {"f": [["chronic", "sialadenitis"]], "p": [["sialadenitis"]]}
CTX_SIAL = {"d": "Chronic sialadenitis", "cat": None, "accept": [], "x": False, "rows": [{"f": [["acute", "sialadenitis"]], "d": "Acute sialadenitis"}, {"f": [["granulomatous"]], "d": "Granulomatous sialadenitis"}]}
SUSP = {"f": [["suspicious", "malignancy|malignant"]]}
CTX_SUSP = {"d": "Suspicious for malignancy", "cat": "Suspicious", "accept": [], "x": True, "rows": [{"f": [["malignant|malignancy", "!suspicious"]], "d": "Malignant", "cat": "Malignant", "x": True}]}
MEC = {"f": [["mucoepidermoid|mec"]], "p": [["carcinoma"]]}
CTX_MEC = {"d": "Mucoepidermoid carcinoma", "cat": None, "accept": [], "x": False, "rows": [{"f": [["acinic", "carcinoma"]], "d": "Acinic cell carcinoma"}]}
SELFTEST_JOIN = [(SIAL, CTX_SIAL, [("acute and chronic sialadenitis", "full"), ("acute sialadenitis, chronic sialadenitis", "partial"), ("granulomatous and chronic sialadenitis", "full")]),
                 (SUSP, CTX_SUSP, [("necrosis and suspicious for malignancy", "full"), ("suspicious for malignancy", "full")]),
                 (MEC, CTX_MEC, [("mucoepidermoid and acinic cell carcinoma", "full"), ("mucoepidermoid carcinoma", "full"), ("acinic cell carcinoma, mucoepidermoid carcinoma", "partial")])]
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
MAL2 = {"f": [["malignant|malignancy", "!suspicious"], ["carcinoma|adenocarcinoma"]]}
CTX_MAL = {"d": "Malignant", "cat": "VI. Malignant", "accept": [], "x": True, "labels": LABELS, "rows": []}
SELFTEST_LABEL = [(PTC, CTX_PTC, [("V. Suspicious for malignancy: Papillary thyroid carcinoma", "full"), ("VI. Malignant: papillary carcinoma", "full"), ("Bethesda V, papillary carcinoma", "full"),
                                  ("Suspicious for malignancy (PTC)", "full"), ("II. Benign: papillary carcinoma", "none"), ("Benign, papillary carcinoma", "none"), ("benign papillary carcinoma", "full"),
                                  ("suspicious for papillary carcinoma", "full"), ("V. Suspicious for malignancy: medullary carcinoma, papillary carcinoma", "partial"),
                                  ("I. Nondiagnostic, II. Benign, IV. Follicular neoplasm, V. Suspicious for malignancy, VI. Malignant: papillary carcinoma", "none"), ("TTF-1 positive, papillary carcinoma", "full"),
                                  ("II. Benign - papillary carcinoma", "none"), ("II. Benign. Papillary carcinoma.", "none"), ("II. Benign / V. Suspicious for malignancy: papillary carcinoma", "none"),
                                  ("IV. Follicular neoplasm: papillary carcinoma", "none"), ("V. Suspicious for malignancy - papillary carcinoma", "full")]),
                  (MAL, CTX_MAL, [("Malignant", "full"), ("VI. Malignant", "full"), ("positive for malignancy", "full"), ("Suspicious for malignancy", "none"), ("V. Suspicious for malignancy", "none"),
                                  ("malignant cells present", "full"), ("II. Benign, VI. Malignant", "none"), ("VI. Malignant, II. Benign", "full"), ("metastatic malignancy", "full")]),
                  # a hedge in front of the diagnosis names the "suspicious" category on a record that asks for "malignant"; a hedge about something else does not
                  (MAL2, CTX_MAL, [("adenocarcinoma", "full"), ("suspicious for adenocarcinoma", "none"), ("suspected malignancy", "none"), ("atypical cells, suspicious for adenocarcinoma", "none"),
                                   ("Suspicious: adenocarcinoma", "none"), ("Suspicious cells, favor adenocarcinoma", "none"),
                                   ("metastatic adenocarcinoma, suspicious for lung primary", "full"), ("adenocarcinoma suspicious for lung primary", "full"), ("Malignant: adenocarcinoma, suspect breast primary", "full")])]
# a category word joined to the diagnosis is another answer; and the wording a source itself uses for the case is marked on the key alone
CTX_PTC6 = dict(CTX_PTC, cat="VI. Malignant", accept=[])
ALSO = "Thyroid nodule: medullary carcinoma and papillary carcinoma"
SELFTEST_ALSO = [(PTC, CTX_PTC, [("V. Suspicious for malignancy and papillary carcinoma", "full"), ("medullary carcinoma, papillary carcinoma", "partial"), ("Thyroid nodule: medullary carcinoma and papillary carcinoma", "partial")]),
                 (PTC, CTX_PTC6, [("V. Suspicious for malignancy and papillary carcinoma", "partial"), ("VI. Malignant and papillary carcinoma", "full")]),
                 (PTC, dict(CTX_PTC, also=[ALSO]), [("medullary carcinoma, papillary carcinoma", "partial"), (ALSO, "full"), (ALSO + ", see comment", "full"), ("Thyroid nodule: medullary carcinoma", "partial")]),
                 (SUSP, CTX_SUSP, [("favor suspicious for malignancy", "full"), ("probably suspicious for malignancy", "full")])]
SELFTEST_WHOLE = [("LSIL/HSIL", "full"), ("LSIL or HSIL", "full"), ("LSIL vs HSIL", "full"), ("LSIL; HSIL", "full"), ("LSIL? HSIL", "full"), ("LSIL", "partial"), ("no HSIL", "none"), ("HSIL unlikely", "none")]
NOT_NILM = {"f": [["hsil", "!nilm"]]}      # the key refuses an answer that also says NILM: the right diagnosis is named all the same
SELFTEST_WHOLE2 = [("NILM, HSIL", "full"), ("NILM and HSIL", "full"), ("NILM or HSIL", "full"), ("NILM, HSIL unlikely", "none"), ("NILM", "none")]

# a word cut short stands for the key word (granuloma for granulomatous), but not a term of its own for another thing
SELFTEST_SHORT = [
    ({"f": [["lymphocytic|autoimmune", "thyroiditis", "!subacute|granulomatous|riedel"], ["hashimoto"]], "p": [["thyroiditis"]]},
     [("Hashimoto thyroiditis", "full"), ("lymphocytic thyroiditis", "full"), ("thyroiditis", "partial"), ("thyroidit", "partial"), ("granulomatous thyroiditis", "partial"),
      ("anaplastic thyroid carcinoma", "none"), ("thyroid carcinoma", "none"), ("thyroid lymphoma", "none"), ("thyroid", "none")]),
    ({"f": [["granulomatous", "inflammation|lymphadenitis"]], "p": [["granulomatous"]]},
     [("granulomatous inflammation", "full"), ("granulomas, inflammation", "full"), ("granuloma", "partial")]),
    ({"f": [["sarcomatoid", "carcinoma|mesothelioma"]], "p": [["sarcomatoid"]]},
     [("sarcomatoid carcinoma", "full"), ("sarcomatoid mesotheliomas", "full"), ("sarcoma", "none"), ("carcinoma and sarcoma", "none")]),
    ({"f": [["warthin"], ["papillary cystadenoma lymphomatosum"]]},
     [("Warthin tumour", "full"), ("papillary cystadenoma lymphomatosum", "full"), ("papillary cystadenoma lymphomatos", "full"), ("papillary cystadenoma lymphoma", "none"),
      ("papillary cystadeno-lymphoma", "none")]),
    ({"f": [["hepatoma|hepatocellular carcinoma"]]},
     [("hepatoma", "full"), ("hepatom", "full"), ("hepato-blastoma", "none"), ("hepato-cellular adenoma", "none"), ("hepato-cellular carcinoma", "full"), ("hepato cellular carcinoma", "full")]),
    ({"f": [["lipoblastoma"]]}, [("lipoblastoma", "full"), ("lipoblastom", "full"), ("lipo-blastoma", "full"), ("liposarcoma (lipoblasts present)", "none"), ("lipoblast", "none")]),
    ({"f": [["giardia|giardiasis|intestinalis|duodenalis"]]},
     [("Giardia", "full"), ("G. duodenalis", "full"), ("Giardia intestinalis", "full"), ("intestinal metaplasia", "none"), ("normal duodenal mucosa", "none")]),
    ({"f": [["cystitis", "cystica|cystic"], ["cystica"]], "p": [["cystitis"]]},
     [("cystitis cystica", "full"), ("cystic cystitis", "full"), ("cystica", "full"), ("adenoid cystic carcinoma", "none"), ("cystic change", "none")]),
    ({"f": [["lymphoma"]], "p": [["lymphoid"]]}, [("lymphoma", "full"), ("lymphom", "full"), ("benign lympho-epithelial cyst", "none"), ("lympho-plasmacytic infiltrate", "none")]),
    ({"f": [["mucoepidermoid", "carcinoma"]]},
     [("mucoepidermoid carcinoma", "full"), ("muco-epidermoid carcinoma", "full"), ("muco epidermoid carcinoma", "full"), ("muco-epidermiod carcinoma", "full"), ("epidermoid carcinoma", "none")]),
    ({"f": [["atypical", "carcinoid"]], "p": [["carcinoid"]]}, [("atypical carcinoid", "full"), ("a typical carcinoid", "partial"), ("typical carcinoid", "partial")]),
    ({"f": [["infection|abscess"]]}, [("infection", "full"), ("infecton", "full"), ("injection site reaction", "none")]),
    ({"f": [["osteoclast|osteoclastic", "giant cell"]]}, [("osteoclastic giant cell tumor", "full"), ("osteoblastic giant cell tumor", "none"), ("osteoclasstic giant cells", "full")]),
    ({"f": [["cystitis", "follicularis|follicular"], ["follicularis"]]}, [("cystitis follicularis", "full"), ("follicular cystitis", "full"), ("follicular lymphoma", "none")]),
    ({"f": [["papillary", "carcinoma"]]}, [("papillar carcinoma", "full"), ("papillary carcinom", "full")]),
    ({"f": [["ganglioneuroma"]]}, [("ganglioneuroma", "full"), ("ganglioneurom", "full"), ("ganglio-neuroma", "full"), ("ganglioneuro-blastoma", "none"), ("ganglioneuroblastoma", "none")]),
    ({"f": [["sarcomatoid|sarcoma like", "carcinoma"]], "p": [["carcinoma"]]}, [("sarcoma-like carcinoma", "full"), ("carcinoma and sarcoma", "partial"), ("sarcoma", "none")]),
    ({"f": [["actinomyces"]]}, [("Actinomyces-like organisms", "full")]),
    # the limits of reading two parts as one word: three letters on each side
    ({"f": [["fibrosis"]]}, [("fibro-sis", "full"), ("fibro sis", "full")]), ({"f": [["microcyst"]]}, [("micro-cyst", "full")]), ({"f": [["myoepithelioma"]]}, [("myo-epithelioma", "full")]),
    ({"f": [["nocardia"]]}, [("nocardia", "full"), ("no cardia", "none")]), ({"f": [["candida"]]}, [("candi da", "none")]),
    # a compound is marked as its one-word spelling is, not as its second half
    ({"f": [["squamous", "carcinoma"]], "p": [["carcinoma"]]}, [("squamous cell carcinoma", "full"), ("adeno-squamous carcinoma", "partial"), ("adeno squamous carcinoma", "partial"), ("adenosquamous carcinoma", "partial"),
                                                                 ("adeno not squamous carcinoma", "none"), ("squamous cell carcin", "full"), ("micro squamous carcinoma", "full"), ("papillary microcarcinoma, squamous", "full")]),
    ({"f": [["malignant"]]}, [("malignant", "full"), ("pre-malignant", "none"), ("premalignant", "none")]),
    ({"f": [["undifferentiated", "carcinoma"]]}, [("un-differentiated carcinoma", "full")]), ({"f": [["dedifferentiated", "liposarcoma"]]}, [("de-differentiated lipo-sarcoma", "full")]),
    ({"f": [["myoepithelial", "carcinoma", "!epithelial"]], "p": [["carcinoma"]]}, [("myo-epithelial carcinoma", "full"), ("epithelial-myoepithelial carcinoma", "partial"), ("epithelial myo-epithelial carcinoma", "partial")]),
    ({"f": [["ovarian", "carcinoma"]]}, [("serous carcinoma, tubo-ovarian primary", "full"), ("extra-ovarian carcinoma", "none")]),
    ({"f": [["pseudo cyst"]]}, [("pseudocyst", "full"), ("pseudo-cyst", "full"), ("pseudo\u2010cyst", "full"), ("pseudo, cyst", "none"), ("pseudo - cyst", "none"), ("pseudo and cyst", "none"), ("solid pseudo-papillary neoplasm with cyst formation", "none")]),
    ({"f": [["micro follicular|macro follicular"]]}, [("micro- and macrofollicular", "full"), ("micro and macro follicular", "full")]),
    ({"f": [["asc cannot exclude hsil"]]}, [("ASC, cannot exclude HSIL", "full"), ("ASC, can not exclude HSIL", "full")]),
    # short forms people type are let through; a stem that is a word of its own is not
    ({"f": [["adenocarcinoma"]]}, [("adenocarc", "full"), ("Adenocarc.", "full"), ("adenocarcin", "full"), ("adenocarcino", "none"), ("adeno", "none"),
                                   ("endo adenocarcinoma", "full"), ("endo-adenocarcinoma", "full"), ("micro adenocarcinoma", "full")]),   # no word of the keys: not joined
    ({"f": [["histiocyte|macrophage"]]}, [("histios", "full"), ("foamy histios", "full"), ("histio", "none")]),
    ({"f": [["trichomonas|trichomoniasis"]]}, [("Tricho. vaginalis", "full"), ("tricho", "full")]),
    ({"f": [["mesothelioma"]]}, [("mesothel", "full"), ("meso", "none"), ("meso-thel.", "full")]), ({"f": [["neuroendocrine", "tumor"]]}, [("neuro endo tumour", "full"), ("neuro-endocrin tumor", "full")]), ({"f": [["adenomyoepithelioma"]]}, [("adeno-myo-epithelioma", "full")]),
    ({"f": [["intestinal", "metaplasia"]]}, [("gastro-intestinal metaplasia", "full")]), ({"f": [["acute", "inflammation"]]}, [("sub acute inflammation", "full"), ("sub-acute inflammation", "none")]),
    ({"f": [["biphasic", "mesothelioma"]]}, [("bi-phasic mesothelioma", "full")]), ({"f": [["lymphoma"]]}, [("pseudo-lymphoma", "none"), ("pseudo lymphoma", "none")]),
    ({"f": [["adrenal", "tumor"]]}, [("extra-adrenal tumor", "none"), ("adrenal tumor", "full")]),
    ({"f": [["ductal", "carcinoma"]]}, [("ductal carcinoma", "full"), ("intra-ductal carcinoma", "none"), ("intra not ductal carcinoma", "none")]),   # a form is not joined to a denial
    ({"f": [["liposarcoma"]]}, [("liposarc", "full"), ("lipo", "none")]), ({"f": [["neuroendocrine", "tumor"]]}, [("neuroendo tumour", "full")]),
    ({"f": [["calcinosis"]]}, [("calcinosis", "full"), ("peritoneal carcinosis", "none")]),
]
# each listed word beside the key word it would otherwise be read as
SELFTEST_REAL = (("injection", "infection"), ("osteoblast", "osteoclast"), ("osteoblastic", "osteoclastic"), ("torulopsis", "torulosis"), ("paranasal", "parabasal"), ("desmoid", "dermoid"),
                 ("chordoid", "choroid"), ("structure", "stricture"), ("strumal", "stromal"), ("gastrin", "gastric"), ("microcytic", "microcystic"), ("endocervicosis", "endocervicitis"),
                 ("hematic", "hepatic"), ("lipidic", "lepidic"), ("premenopausal", "perimenopausal"), ("carcinosis", "calcinosis"))


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 2:            # python3 -I tools/dxmatch.py '{"f": [["small cell", "carcinoma"]]}' "answer one" "answer two"
        import os
        try:                         # with the vocabulary of the collection's keys, as the page marks; without a context (site, system)
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audit", "dx_keys.json"), encoding="utf-8") as fh:
                set_vocab(vocab_of(json.load(fh).values()))
        except (OSError, ValueError, AttributeError, TypeError):
            set_vocab([])
            print("note: audit/dx_keys.json was not read; only the listed words (REAL) count as terms of their own", file=sys.stderr)
        for a in sys.argv[2:]:
            print(f"{grade(a, json.loads(sys.argv[1])):8}{a}")
        sys.exit(0)
    set_vocab(vocab_of([k for k, _ in SELFTEST + SELFTEST_SHORT] + [{"f": [["adenoma"], ["satisfactory"], ["lgsil"], ["nsclc"], ["typical"], ["thyroid"], ["granuloma"], ["sarcoma"]]},
                                                                                {"f": [["adenosquamous"], ["microfollicular"], ["macrofollicular"], ["myoepithelioma"], ["subacute"]]}]))
    bad = [(a, grade(a, k), w) for k, t in SELFTEST + SELFTEST_SHORT for a, w in t if grade(a, k) != w]
    bad += [(a, b, "the listed word is read as its neighbour") for a, b in SELFTEST_REAL if grade(a, {"f": [[b]]}) != "none" or grade(b, {"f": [[b]]}) != "full"]
    bad += [("REAL", sorted(REAL), "differs from the words of SELFTEST_REAL")] if sorted(REAL) != sorted(a for a, _ in SELFTEST_REAL) else []
    hsil = SELFTEST[4][0]
    bad += [(a, grade(a, hsil, CTX), w) for a, w in SELFTEST_CTX if grade(a, hsil, CTX) != w]
    cin = {"f": [["cin 2|cin 3|cin ii|cin iii"]]}
    bad += [(a, grade(a, cin, CTX), w) for a, w in SELFTEST_RANGE if grade(a, cin, CTX) != w]
    bad += [(a, grade(a, k, cx), w) for k, cx, t in SELFTEST_TIER + SELFTEST_LABEL + SELFTEST_JOIN + SELFTEST_ALSO for a, w in t if grade(a, k, cx) != w]
    bad += [(a, grade(a, hsil, None, True), w) for a, w in SELFTEST_WHOLE if grade(a, hsil, None, True) != w]
    bad += [(a, grade(a, NOT_NILM, None, True), w) for a, w in SELFTEST_WHOLE2 if grade(a, NOT_NILM, None, True) != w]
    print("dxmatch selftest", "FAILED " + str(bad) if bad else "ok")
    sys.exit(1 if bad else 0)
