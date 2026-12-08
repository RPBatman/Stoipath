#!/usr/bin/env python3
"""Scrape Papanicolaou Society of Cytopathology "Case of the Month" (2002-2026).

Usage (run with `python3 -I` since it parses downloaded HTML):
    python3 -I tools/scrape_papsoc_cotm.py crawl    # fetch index, case pages, answer pages (cached)
    python3 -I tools/scrape_papsoc_cotm.py images   # download full-size images (cached)
    python3 -I tools/scrape_papsoc_cotm.py build    # parse cached pages -> cases.jsonl
    python3 -I tools/scrape_papsoc_cotm.py all

Resumable: every HTTP response is cached under data/papsoc_cotm/raw/ and images
under data/papsoc_cotm/images/; reruns only fetch what is missing.
Polite: <=2 req/s, browser-like User-Agent, retries with exponential backoff.
"""
import datetime
import hashlib
import html as htmlmod
import json
import os
import re
import sys
import time
import urllib.parse

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "papsoc_cotm")
RAW = os.path.join(OUT, "raw")
IMG = os.path.join(OUT, "images")
MANIFEST = os.path.join(RAW, "manifest.json")
CASES = os.path.join(OUT, "cases.jsonl")

INDEX_API = "https://www.papsociety.org/wp-json/wp/v2/pages/120"
INDEX_URL = "https://www.papsociety.org/case-of-the-month/"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
ALLOWED = {"papsociety.com", "www.papsociety.com", "papsociety.org", "www.papsociety.org"}
MIN_INTERVAL = 0.5  # seconds between requests (<= 2 req/s)

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
          "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
_last = [0.0]


def norm_url(u):
    """papsociety.com is reachable only over https through the proxy."""
    p = urllib.parse.urlsplit(u)
    host = p.netloc.lower()
    if host in ("papsociety.com", "www.papsociety.com"):
        host = "papsociety.com"
    return urllib.parse.urlunsplit(("https", host, p.path, p.query, ""))


def fetch(url, binary=False, tries=6):
    """GET with rate limiting and exponential backoff. Returns (status, bytes)."""
    url = norm_url(url)
    host = urllib.parse.urlsplit(url).netloc
    if host not in ALLOWED:
        raise ValueError("host not allowed: " + host)
    delay = 2.0
    for attempt in range(tries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _session.get(url, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            return r.status_code, r.content
        except (requests.RequestException,) as e:
            print("  retry %d %s: %s" % (attempt + 1, url, e), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    return None, b""


def cache_path(url):
    p = urllib.parse.urlsplit(norm_url(url))
    name = (p.netloc + p.path).strip("/").replace("/", "__") or "root"
    if p.query:
        name += "_" + hashlib.md5(p.query.encode()).hexdigest()[:8]
    return os.path.join(RAW, name)


def load_manifest():
    if os.path.exists(MANIFEST):
        with open(MANIFEST) as f:
            return json.load(f)
    return {"pages": {}, "index_links": [], "listing_pages": [], "failures": {}}


def save_manifest(m):
    tmp = MANIFEST + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f, indent=1, sort_keys=True)
    os.replace(tmp, MANIFEST)


def get_cached(url, m, force=False):
    """Fetch url into the raw cache (once). Returns bytes or None."""
    key = norm_url(url)
    path = cache_path(key)
    if not force and os.path.exists(path) and m["pages"].get(key, {}).get("status") == 200:
        with open(path, "rb") as f:
            return f.read()
    status, body = fetch(key)
    m["pages"][key] = {"status": status, "file": os.path.basename(path)}
    if status == 200:
        with open(path, "wb") as f:
            f.write(body)
        m["failures"].pop(key, None)
        return body
    m["failures"][key] = status
    return None


def decode(b):
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("latin-1", "replace")


# ---------------------------------------------------------------- crawl
def case_key_from_url(u):
    """cotm14/cotmapr14.html -> (2014, 4, 'apr14'). Returns None if not a case page."""
    fn = urllib.parse.urlsplit(u).path.rsplit("/", 1)[-1].lower()
    m = re.match(r"cotm([a-z]+?)(\d{2})(ans|answer|a|b|2)?\.html?$", fn)
    if not m:
        return None
    mon, yy = m.group(1), int(m.group(2))
    year = 2000 + yy
    # double-month pages such as octnov04 / novdec04 -> first month
    mnum = None
    for k, v in MONTHS.items():
        if mon.startswith(k):
            mnum = v
            break
    return year, mnum, mon + m.group(2)


def crawl():
    os.makedirs(RAW, exist_ok=True)
    m = load_manifest()
    body = get_cached(INDEX_API, m, force=True)
    data = json.loads(decode(body))
    content = data["content"]["rendered"]
    links = []
    for href, text in re.findall(r'href="([^"]+)"[^>]*>(.*?)</a>', content, re.S):
        href = htmlmod.unescape(href)
        label = re.sub(r"<[^>]+>", "", htmlmod.unescape(text)).replace("\xa0", " ").strip()
        links.append({"url": href, "label": label})
    m["index_links"] = links
    # also keep the rendered public page for provenance
    get_cached(INDEX_URL, m, force=True)
    save_manifest(m)

    targets = []
    for l in links:
        u = norm_url(l["url"])
        if u not in targets:
            targets.append(u)
    # discover unlinked case pages from Apache directory listings cotm02..cotm26
    listing = []
    years = sorted({int(re.search(r"/cotm(\d\d)/", t).group(1)) for t in targets
                    if re.search(r"/cotm(\d\d)/", t)})
    for yy in range(min(years + [2]), max(years + [26]) + 1):
        lu = "https://papsociety.com/cotm%02d/" % yy
        b = get_cached(lu, m)
        if not b:
            continue
        for href in re.findall(r'href="([^"?]+\.html?)"', decode(b), re.I):
            u = norm_url(urllib.parse.urljoin(lu, href))
            listing.append(u)
            if u not in targets:
                targets.append(u)
    m["listing_pages"] = sorted(set(listing))
    save_manifest(m)

    # fetch case pages, then follow same-site html links (answer / discussion pages)
    seen = set()
    queue = list(targets)
    while queue:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        print("page", u)
        b = get_cached(u, m)
        save_manifest(m)
        if not b:
            continue
        soup = BeautifulSoup(decode(b), "lxml")
        for a in soup.find_all("a", href=True):
            nu = urllib.parse.urljoin(u, a["href"].strip())
            p = urllib.parse.urlsplit(nu)
            if p.scheme not in ("http", "https") or p.netloc.lower() not in ALLOWED:
                continue
            if "/cotm" in p.path.lower() and re.search(r"\.html?$", p.path, re.I):
                nu = norm_url(nu)
                if nu not in seen:
                    queue.append(nu)
    save_manifest(m)
    print("pages cached:", sum(1 for v in m["pages"].values() if v["status"] == 200),
          "failures:", m["failures"])


# ---------------------------------------------------------------- parse
BLOCK_TAGS = ['p', 'div', 'br', 'li', 'tr', 'td', 'th', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
              'blockquote', 'table', 'ol', 'ul', 'hr', 'dd', 'dt', 'center']
IMG_EXT = re.compile(r"\.(jpe?g|gif|png|tiff?|bmp)$", re.I)

H = r"\s*[:.\-–—]?\s*"
HEADINGS = [
    ("divider", r"diagnosis\s*(?:&|and)\s*discussion"),
    ("history", r"(?:case|clinical|patient)\s+(?:history|presentation|summary)|history|case"),
    ("authors", r"authors?|(?:case\s+)?contributed\s+by|contributors?|acknowledge?ments?|submitted\s+by"),
    ("questions", r"questions?(?:\s*\d+)?|multiple choice questions?"),
    ("answers", r"answers?(?:\s+key)?(?:\s+to\s+the(?:\s+questions?)?)?|answer\s+key|correct answers?"),
    ("legend", r"image\s+fig(?:ure)?s|image\s+figures|image\s+legends?|figure\s+legends?|legends?|"
               r"images?(?:\s+\d+\s*[-–]\s*\d+\w*)?|figur?e?s+(?:\s*\d+\w*\s*[-–]\s*\d+\w*)?|"
               r"figures?\s+\d+\w*\s*[-–]\s*\d+\w*"),
    ("diagnosis", r"(?:final\s+|cytologic(?:al)?\s+|fna\s+|histologic(?:al)?\s+|surgical\s+|cytology\s+|"
                  r"pathologic(?:al)?\s+|cytopathologic\s+|interpretation\s*/\s*)?diagnos[ie]s|interpretation"),
    ("references", r"references?|suggested\s+readings?|bibliography|selected\s+references?"),
    ("discussion", r"discussion|comments?|teaching\s+points?|key\s+(?:features|points)"),
    ("findings", r"cytolog(?:ic|ical|y)\s+(?:findings|features|description)|microscopic\s+(?:description|findings)|"
                 r"histolog(?:ic|ical|y)\s+(?:findings|features|description)|"
                 r"(?:surgical\s+|clinical\s+|patient\s+)?follow[\s-]?up|surgical\s+correlation|"
                 r"differential\s+diagnos[ie]s?|differential\s+to\s+consider|treatment\s+and\s+prognosis|"
                 r"epidemiology\s+and\s+etiology|immunohistochemi\w*(?:\s+stains?)?|ancillary\s+(?:studies|tests?)|"
                 r"molecular\s+(?:studies|findings|testing|analysis)|flow\s+cytometry(?:\s+findings)?|"
                 r"gross\s+(?:findings|description)|radiolog\w*\s+findings|imaging(?:\s+findings)?|"
                 r"histopathology|outcome|course|cytomorphology|special\s+stains?"),
]
HEAD_RES = [(k, re.compile(r"^(" + p + r")(?:\s*:\s*|\s*$|\s*[.\-–—]\s+(?=[A-Z0-9]))(.*)$", re.I))
            for k, p in HEADINGS]
FIG_RE = re.compile(r"^(?:fig(?:ure)?s?\.?|(?:cytologic\s+)?images?)\s*\.?\s*(\d+)\s*([a-z])?"
                    r"((?:\s*(?:and|,|&|-|–|to)\s*\d*[a-z]?)*)\s*[:.\-–)]\s*(.+)$", re.I)
FIG_LABEL_RE = re.compile(r"^(?:fig(?:ure)?s?\.?|images?)\s*\d+[a-z]?\s*[.:]?\s*$", re.I)
IGNORE_RE = re.compile(r"^(?:case of the month\b.*|to discuss this case.*|check back .*for the answer.*|click on (?:the )?images?.*|copyright\b.*|site by visual flair.*|"
                       r"&nbsp;|\*+|back to top|home)$", re.I)


def linearize(soup):
    body = soup.body or soup
    for t in body(["script", "style", "noscript"]):
        t.decompose()
    for t in body.find_all(BLOCK_TAGS):
        t.insert_before("\n")
        t.insert_after("\n")
    # inline bold run-in headings ("... text. <b>Discussion:</b> ...") start a new line
    for t in body.find_all(["b", "strong", "u", "i", "em", "span"]):
        tx = re.sub(r"\s+", " ", t.get_text(" ")).strip()
        if tx and len(tx) < 60 and (tx.endswith(":") or tx.isupper()) and match_heading(tx, None):
            t.insert_before("\n")
    for t in body.find_all("li"):
        depth = len(t.find_parents(["ol", "ul"]))
        t.insert(0, "\x02%d\x03" % depth)
    for t in body.find_all("img"):
        t.replace_with("")
    txt = body.get_text()
    out = []
    pending = None
    for l in txt.split("\n"):
        l = re.sub(r"\s+", " ", l.replace("\xa0", " ")).strip()
        marks = re.findall("\x02(\\d+)\x03", l)
        l = re.sub("\x02\\d+\x03", "", l).strip()
        if marks:
            pending = marks[-1]
        if not l:
            continue
        if pending is not None:
            l = "\x02%s\x03" % pending + l
            pending = None
        out.append(l)
    return out


CONTRIB_RE = re.compile(r"^\*?\s*(?:this\s+)?(?:case|images?|photos?)?(?:\s+and\s+(?:photos|images))?\s*"
                        r"(?:is\s+|was\s+|were\s+)?(?:contri\w*buted|provided|submitted|presented)(?:\s+by)?\b\s*:?\s*(.*)$",
                        re.I)


def match_heading(line, cur, depth=0):
    if len(line) < 400:
        mc = CONTRIB_RE.match(line)
        if mc and (re.match(r"^\*?\s*(?:this|case|images?|photos?|contri)", line, re.I)):
            return "authors", "Contributed by", mc.group(1).strip()
    if cur == "answers" and re.match(r"^(?:question|q)\s*\d+\b|^questions?\s*:?\s*$", line, re.I):
        return None
    for k, rx in HEAD_RES:
        m = rx.match(line)
        if not m:
            continue
        rest = m.group(2).strip()
        if len(line) > 600 and not re.match(r"^" + re.escape(m.group(1)) + r"\s*:", line):
            continue
        # a bare word with no colon must be short (a real heading line)
        if not rest and len(line) > 60:
            continue
        # list items (answer options) are headings only when written as "Heading:"
        if depth and not re.match(r"^" + re.escape(m.group(1)) + r"\s*:", line):
            continue
        if k in ("history",) and m.group(1).lower() == "case" and not re.search(r":", line):
            continue
        if k == "findings" and m.group(1).lower() in ("course", "outcome", "imaging") and ":" not in line:
            continue
        if k == "diagnosis" and m.group(1).lower() == "interpretation" and ":" not in line:
            continue
        return k, m.group(1).strip(), rest
    return None


MARK_RE = re.compile("^\x02(\\d+)\x03\\s*")


def split_mark(line):
    m = MARK_RE.match(line)
    if m:
        return int(m.group(1)), line[m.end():].strip()
    return 0, line


def sectionize(lines):
    """Return list of [section_key, heading_label, [lines], [li-depths]] plus caption lines."""
    secs = [["pre", None, [], []]]
    captions = []  # (num, letter, extra, text)
    cur = "pre"
    for raw in lines:
        depth, line = split_mark(raw)
        line = re.sub(r"^[•·●▪\-*]\s+", "", line)
        if not line or IGNORE_RE.match(line):
            continue
        if FIG_LABEL_RE.match(line):
            continue
        fm = FIG_RE.match(line)
        if fm and re.match(r"^\d+[a-z]?\s*:?$", fm.group(4).strip(), re.I):
            cur = "legend"
            secs.append(["legend", line, [], []])
            continue
        if fm and cur not in ("references",):
            captions.append((int(fm.group(1)), (fm.group(2) or "").lower(), fm.group(3) or "",
                             fm.group(4).strip()))
            continue
        h = match_heading(line, cur, depth)
        if h:
            k, label, rest = h
            cur = k
            secs.append([k, label, [], []])
            if rest:
                fm = FIG_RE.match(rest)
                if k == "legend" and fm:
                    captions.append((int(fm.group(1)), (fm.group(2) or "").lower(), fm.group(3) or "",
                                     fm.group(4).strip()))
                else:
                    secs[-1][2].append(rest)
                    secs[-1][3].append(depth)
            continue
        secs[-1][2].append(line)
        secs[-1][3].append(depth)
    return secs, captions


def join(lines):
    t = " ".join(lines).strip()
    return re.sub(r"\s+", " ", t) or None


def para(lines):
    t = "\n".join(lines).strip()
    return t or None


OPT_PREFIX = re.compile(r"^\(?([a-hA-H])[.)]\s+|^\(([a-hA-H])\)\s*")
STEM_START = re.compile(r"^(?:\d+\s*[.)]\s*|q(?:uestion)?\s*\d*\s*[:.)]\s*)", re.I)
STEM_WORDS = re.compile(r"^(?:what|which|how|where|when|who|why|based|according|among|select|choose|identify|"
                        r"true or false|the (?:most|best|nature|next|two|following)|these|this|in (?:this|the)|"
                        r"further|all of the following)\b", re.I)


def _split_inline_options(opts):
    out = []
    for o in opts:
        parts = re.split(r"\s+(?=[b-h]\.\s)", o)
        if len(parts) > 1:
            first, rest = parts[0], parts[1:]
            out.append(first)
            for p in rest:
                out.append(re.sub(r"^[b-h]\.\s+", "", p))
        else:
            out.append(o)
    return out


def parse_questions(lines, depths=None):
    depths = depths or [0] * len(lines)
    qs = []
    n = len(lines)
    for i, (l, d) in enumerate(zip(lines, depths)):
        nxt = depths[i + 1] if i + 1 < n else None
        textual = bool(STEM_START.match(l)) or l.rstrip().endswith(("?", ":")) or \
            bool(re.search(r"\bEXCEPT\b", l)) or not qs or \
            (bool(STEM_WORDS.match(l)) and len(qs[-1]["options"]) >= 3 and len(l) > 25)
        structural = nxt is not None and nxt > d
        is_stem = textual or structural
        if qs and d and nxt is not None and not structural and qs[-1]["options"] and \
                d > min(x for x in depths if x) and not STEM_START.match(l):
            is_stem = False  # deeper list item = option even if it ends with "?"
        if OPT_PREFIX.match(l) and qs:
            is_stem = False
        if is_stem:
            stem = STEM_START.sub("", l).strip()
            if qs and not qs[-1]["options"] and not qs[-1]["question"].endswith(("?", ":")):
                qs[-1]["question"] = stem  # drop a lead-in line such as "Q: <history>"
                continue
            qs.append({"question": stem, "options": []})
        else:
            if not qs:
                qs.append({"question": "", "options": []})
            qs[-1]["options"].append(OPT_PREFIX.sub("", l).strip())
    for q in qs:
        q["options"] = _split_inline_options(q["options"])
    return [q for q in qs if q["question"] or q["options"]]


LETTER = r"\(?([a-hA-H])\b\)?"
QNUM_RE = re.compile(r"^(?:q(?:uestion)?\s*#?\s*)(\d+)\s*[:.)\-–]?\s*(.*)$", re.I)
CORRECT_RE = re.compile(r"(?:the\s+)?correct\s+an\w*\s*(?:is|:|=)?\s*(?:option\s+)?" + LETTER + r"(?:[.):,\-–]\s*|\s+|$)(.*)$", re.I)
NUM_LETTER_RE = re.compile(r"^(\d+)\s*[.):\-–]?\s*(?:answer\s*[:=]?\s*)?" + LETTER + r"(?:[.):,\-–]\s*(.*)|\s*$)", re.I)
LETTER_ONLY_RE = re.compile(r"^" + LETTER + r"(?:[.),:\-–]\s*(.*)|\s*$)")
ANSWER_RE = re.compile(r"^answer\s*[:=]?\s*" + LETTER + r"(?:[.):,\-–]\s*(.*)|\s*$)", re.I)
CITE_RE = re.compile(r"(?:\b(?:19|20)\d{2}\b.*\d+\s*[:\-–]\s*\d+|et al\.|\bdoi\b|PMID)", re.I)


def parse_answers(lines):
    """Return list of (qnum or None, letter), explanatory lines and stray reference lines."""
    keys, expl, refs = [], [], []
    tentative = []  # (index in keys, index in expl, line): bare-letter keys
    explicit = False
    qn = None
    for l in lines:
        m = QNUM_RE.match(l)
        if m and re.match(r"^q", l, re.I):
            qn = int(m.group(1))
            rest = m.group(2).strip()
            mm = CORRECT_RE.search(rest) or LETTER_ONLY_RE.match(rest) or ANSWER_RE.match(rest)
            if mm:
                explicit = True
                keys.append((qn, mm.group(1).upper()))
                tail = (mm.group(2) or "").strip()
                expl.append("Question %d: %s" % (qn, tail or "answer " + mm.group(1).upper()))
            elif rest:
                expl.append(l)
            continue
        mm = CORRECT_RE.match(l) or ANSWER_RE.match(l)
        if mm:
            explicit = explicit or qn is not None
            keys.append((qn, mm.group(1).upper()))
            tail = (mm.group(2) or "").strip()
            expl.append(("Question %d: " % qn if qn else "") + (tail or "answer " + mm.group(1).upper()))
            continue
        mm = NUM_LETTER_RE.match(l)
        if mm and not CITE_RE.search(l):
            keys.append((int(mm.group(1)), mm.group(2).upper()))
            if mm.group(3):
                expl.append("%s. %s" % (mm.group(1), mm.group(3).strip()))
            continue
        mm = LETTER_ONLY_RE.match(l)
        if mm and (len(l) < 200 or not explicit):
            tentative.append((len(keys), len(expl), l))
            keys.append((None, mm.group(1).upper()))
            expl.append(mm.group(2).strip() if mm.group(2) else None)
            continue
        if CITE_RE.search(l) and len(l) < 400 and re.match(r"^(?:\d+\.\s*)?[A-Z][A-Za-z'\-]+\s+[A-Z]{1,3}\b", l):
            refs.append(l)
            continue
        expl.append(l)
    if explicit and tentative:
        # "C. Calretinin is ..." lines explain options; they are not answer keys
        drop = {k for k, _, _ in tentative}
        for _, ei, line in tentative:
            expl[ei] = line
        keys = [k for i, k in enumerate(keys) if i not in drop]
    return keys, [e for e in expl if e], refs


def attach_answers(qs, keys):
    seq = 0
    for n, letter in keys:
        idx = (n - 1) if n else seq
        seq = idx + 1
        if 0 <= idx < len(qs):
            qs[idx]["answer"] = letter
            oi = ord(letter) - 65
            if 0 <= oi < len(qs[idx]["options"]):
                qs[idx]["answer_text"] = qs[idx]["options"][oi]


STAINS = [("Papanicolaou", r"\bpap(?:anicolaou)?\b(?:[- ]stain\w*)?|papanicolaou"),
          ("Diff-Quik", r"diff[- ]?qui[c]?k|\bDQ\b|romanowsky|wright[- ]giemsa|\bgiemsa\b|may[- ]gr[uü]nwald"),
          ("H&E", r"\bH\s?&\s?E\b|hematoxylin[- ]and[- ]eosin|\bHE\b stain"),
          ("immunostains", r"immuno(?:histo|cyto)?chemi|immunoperoxidase|\bIHC\b|immunostain"),
          ("special stains", r"\bPAS\b|mucicarmine|GMS|grocott|congo red|alcian|trichrome|ziehl|AFB|reticulin|fontana")]
PREPS = [("ThinPrep", r"thin[- ]?prep"), ("SurePath", r"sure[- ]?path"),
         ("liquid-based preparation", r"liquid[- ]based"),
         ("cytospin", r"cytospin"), ("smear", r"\bsmears?\b|direct smear|air[- ]dried|alcohol[- ]fixed"),
         ("touch preparation", r"touch (?:prep|imprint)"),
         ("cell block", r"cell[- ]?block"), ("core biopsy", r"core (?:needle )?biops")]


def detect(text, table):
    found = []
    for name, rx in table:
        if re.search(rx, text or "", re.I):
            found.append(name)
    return "; ".join(found) or None


def img_key(url):
    base = urllib.parse.unquote(url.rsplit("/", 1)[-1])
    base = re.sub(r"\.\w+$", "", base)
    base = re.sub(r"(?i)(?:[-_ ]?sm|[-_ ]?small|[-_ ]?thumb)$", "", base)
    m = re.search(r"(\d+)\s*([a-zA-Z])?(?![\d])", base)
    if not m:
        return None, ""
    letter = (m.group(2) or "").lower()
    if letter and re.search(r"\d+\s*[a-zA-Z]{2,}", base[m.start():]):
        letter = ""
    return int(m.group(1)), letter


def listing_files(dir_url, m):
    b = get_cached(dir_url, m)
    if not b:
        return {}
    out = {}
    for href in re.findall(r'href="([^"?]+)"', decode(b)):
        if IMG_EXT.search(href):
            name = urllib.parse.unquote(href.rsplit("/", 1)[-1]).lower()
            out[name] = urllib.parse.urljoin(dir_url, href)
    return out


THUMB_RE = re.compile(r"(?:sm|small|thumb|thmb|thb)$")


def norm_name(n):
    n = urllib.parse.unquote(n.rsplit("/", 1)[-1]).lower()
    n = re.sub(r"\.\w+$", "", n)
    return re.sub(r"[\s_\-]+", "", n)


def is_thumb_name(n):
    return bool(THUMB_RE.search(norm_name(n)))


def resolve_in_listing(cand, files):
    """Map a referenced image URL to an existing file, tolerating the site's broken links
    (case, spaces, missing full-size). Prefer the full-size file."""
    name = urllib.parse.unquote(cand.rsplit("/", 1)[-1]).lower()
    if not files:
        return cand, None
    nn = THUMB_RE.sub("", norm_name(name))
    fulls = [u for f, u in files.items() if not is_thumb_name(f) and norm_name(f) == nn]
    if fulls:
        return fulls[0], True
    if name in files:
        return files[name], not is_thumb_name(name)
    thumbs = [u for f, u in files.items() if is_thumb_name(f) and THUMB_RE.sub("", norm_name(f)) == nn]
    if thumbs:
        return thumbs[0], False
    return cand, None  # not on server


def collect_images(soup, page_url, m):
    """Ordered list of {url, thumb, linked, alternates}. Prefers the full-size file
    behind each thumbnail; adds unlinked full-size figures found in the case folder."""
    items = []
    dirs = []
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        if not src or src.startswith("data:"):
            continue
        su = urllib.parse.urljoin(page_url, src.strip())
        if "/images/cotm/" not in su.lower():
            continue
        a = img.find_parent("a", href=True)
        full = None
        if a and IMG_EXT.search(a["href"].split("?")[0]):
            full = urllib.parse.urljoin(page_url, a["href"].strip())
        items.append({"thumb": su, "full": full})
        dirs.append(su.rsplit("/", 1)[0])
    main_dir = max(set(dirs), key=dirs.count) if dirs else None
    for a in soup.find_all("a", href=True):
        if a.find("img"):
            continue
        h = a["href"].strip()
        if not IMG_EXT.search(h.split("?")[0]):
            continue
        fu = urllib.parse.urljoin(page_url, h)
        if main_dir and fu.rsplit("/", 1)[0] == main_dir:
            items.append({"thumb": None, "full": fu})
    listings = {}
    out, seen = [], set()
    for it in items:
        # the thumbnail decides which figure this is; the anchor may point elsewhere
        cand = it["full"] or it["thumb"]
        if it["full"] and it["thumb"]:
            same = THUMB_RE.sub("", norm_name(it["thumb"])) == norm_name(it["full"]) and \
                it["full"].rsplit("/", 1)[0] == it["thumb"].rsplit("/", 1)[0]
            if not same:
                cand = it["full"]
        d = cand.rsplit("/", 1)[0] + "/"
        if d not in listings:
            listings[d] = listing_files(norm_url(d), m)
        url, is_full = resolve_in_listing(cand, listings[d])
        if is_full is not True and it["full"] and it["thumb"] and cand != it["thumb"]:
            d2 = it["thumb"].rsplit("/", 1)[0] + "/"
            listings.setdefault(d2, listing_files(norm_url(d2), m))
            u2, f2 = resolve_in_listing(it["thumb"], listings[d2])
            if f2 is not None and (is_full is None or f2):
                url, is_full = u2, f2
        key = norm_url(url)
        if key in seen:
            continue
        seen.add(key)
        out.append({"url": key, "thumb": it["thumb"], "linked": True,
                    "full_size": bool(is_full), "on_server": is_full is not None, "alternates": []})
    # unlinked full-size figures in the case folder
    if main_dir:
        files = listings.get(main_dir + "/") or listing_files(norm_url(main_dir + "/"), m)
        used_keys = {img_key(o["url"]): o for o in out}
        for f, u in sorted(files.items(), key=lambda x: img_key(x[0])[0] or 0):
            nu = norm_url(u)
            if is_thumb_name(f) or nu in seen:
                continue
            k = img_key(nu)
            if k[0] is None:
                continue
            if k in used_keys:
                used_keys[k]["alternates"].append(nu)
            else:
                out.append({"url": nu, "thumb": None, "linked": False, "full_size": True,
                            "on_server": True, "alternates": []})
                used_keys[k] = out[-1]
            seen.add(nu)
    return out, main_dir, listings


def download_image(url, dest_base, m):
    """Download (cached) and return (relpath, w, h, bytes)."""
    from PIL import Image
    ext = (re.search(r"\.(\w+)$", url.split("?")[0]) or [None, "jpg"])[1].lower()
    if ext == "jpeg":
        ext = "jpg"
    path = dest_base + "." + ext
    if not os.path.exists(path):
        status, body = fetch(url)
        if status != 200 or not body:
            m["failures"][url] = status
            return None
        with open(path + ".part", "wb") as f:
            f.write(body)
        os.replace(path + ".part", path)
    try:
        with Image.open(path) as im:
            w, h = im.size
    except Exception as e:  # noqa
        m["failures"][url] = "bad image: %s" % e
        return None
    return os.path.relpath(path, OUT), w, h, os.path.getsize(path)


def caption_map(captions):
    cm = {}
    for num, letter, extra, text in captions:
        nums = [num]
        # "Figures 1 and 2: ..." / "Figure 1-3: ..."
        rng = re.findall(r"\d+", extra)
        if rng and re.search(r"[-–]|to", extra) and len(rng) == 1:
            nums = list(range(num, int(rng[0]) + 1))
        elif rng:
            nums += [int(x) for x in rng]
        for n in nums:
            k = (n, letter)
            if text not in cm.get(k, []):
                cm.setdefault(k, []).append(text)
    return cm


def find_caption(cm, num, letter, order):
    if num is None:
        num = order
    for k in ((num, letter), (num, "")):
        if k in cm:
            return " ".join(cm[k])
    # caption given per sub-letter but image has none
    sub = [" ".join(v) for (n, l), v in sorted(cm.items()) if n == num]
    return " ".join(sub) or None


def clean_authors(lines):
    out = []
    for l in lines:
        l = re.sub(r"^(?:this case (?:is|was) )?(?:contributed|submitted|presented) by:?\s*", "", l, flags=re.I)
        l = re.sub(r"\S+@\S+", "", l)
        l = l.strip(" ,;*")
        if not l or IGNORE_RE.match(l):
            continue
        if re.match(r"^(?:by|e-?mail|ph(?:one)?\b.*|fax\b.*|tel\b.*|psc case of the month|affiliations|"
                    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4})$",
                    l, re.I):
            continue
        out.append(l)
    return out


def parse_case(url, raw, m, idx_label):
    soup = BeautifulSoup(decode(raw), "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else None
    images, main_dir, listings = collect_images(soup, url, m)
    lines = linearize(BeautifulSoup(decode(raw), "lxml"))
    secs, captions = sectionize(lines)

    by = {}
    order = []
    q_depths = []
    for k, label, ls, ds in secs:
        by.setdefault(k, []).append((label, ls))
        order.append((k, label, ls))
        if k == "questions":
            q_depths += ds

    history_lines = []
    for k, label, ls in order:
        if k in ("pre", "history"):
            history_lines += ls
    # text that appears after 'Diagnosis & Discussion' without own heading
    authors_lines = []
    for label, ls in by.get("authors", []):
        authors_lines += ls
    q_lines = []
    for label, ls in by.get("questions", []):
        q_lines += ls
    a_lines = []
    for label, ls in by.get("answers", []):
        a_lines += ls
    ref_lines = []
    for label, ls in by.get("references", []):
        ref_lines += ls
    diag = []
    for label, ls in by.get("diagnosis", []):
        t = join(ls)
        if t:
            diag.append((label, t))

    qs = parse_questions(q_lines, q_depths) if q_lines else []
    keys, expl, extra_refs = parse_answers(a_lines) if a_lines else ([], [], [])
    ref_lines += extra_refs
    attach_answers(qs, keys)

    disc_parts = []
    for k, label, ls in order:
        if k in ("divider", "findings", "diagnosis", "discussion") and ls:
            head = label if (k != "divider" and label) else None
            body = para(ls)
            disc_parts.append((head + ": " if head else "") + body)
        if k == "answers" and expl:
            pass
    if expl:
        disc_parts.append("Answers: " + "\n".join(expl))
    if ref_lines:
        disc_parts.append("References:\n" + "\n".join(ref_lines))

    answer_diag = None
    if diag:
        answer_diag = "; ".join(("%s: %s" % (l, t)) if len(diag) > 1 else t for l, t in diag)
    else:
        for q in qs:
            if re.search(r"diagnos|what is (?:this|the) (?:lesion|entity|tumou?r|neoplasm)|most likely", q["question"], re.I) \
                    and q.get("answer_text"):
                answer_diag = q["answer_text"]
                break

    cm = caption_map(captions)
    year, mon, _ = case_key_from_url(url)
    cid = "pscotm-%04d-%02d" % (year, mon)
    imgs = []
    for i, im in enumerate(images, 1):
        num, letter = img_key(im["url"])
        cap = find_caption(cm, num, letter, i)
        imgs.append(dict(im, _url=im["url"], num=num, letter=letter, caption=cap))

    return {
        "id": cid, "year": year, "month": mon, "title": title, "index_label": idx_label,
        "source_url": url, "history": join(history_lines),
        "authors": clean_authors(authors_lines), "questions": qs,
        "answer_keys": keys, "diagnosis_sections": diag, "answer_diagnosis": answer_diag,
        "discussion": "\n\n".join(disc_parts) or None,
        "references": ref_lines, "images": imgs, "captions": captions,
        "section_labels": [(k, l) for k, l, _ in order],
        "answers_raw": a_lines,
    }

# ---------------------------------------------------------------- build
def case_pages(m):
    pages = []
    labels = {}
    for l in m["index_links"]:
        u = norm_url(l["url"])
        if case_key_from_url(u):
            if u not in pages:
                pages.append(u)
            if l["label"]:
                labels.setdefault(u, l["label"])
    for u in m.get("listing_pages", []):
        if case_key_from_url(u) and u not in pages:
            pages.append(u)
    return pages, labels


def parse_all():
    m = load_manifest()
    pages, labels = case_pages(m)
    parsed = []
    for u in pages:
        raw = get_cached(u, m)
        if not raw:
            print("MISSING page", u)
            continue
        rec = parse_case(u, raw, m, labels.get(u))
        rec["linked_from_index"] = u in labels or any(norm_url(l["url"]) == u for l in m["index_links"])
        parsed.append(rec)
    save_manifest(m)
    parsed.sort(key=lambda r: (r["year"], r["month"]))
    ids = {}
    for r in parsed:
        if r["id"] in ids:
            r["id"] += "b"
        ids[r["id"]] = 1
    with open(os.path.join(RAW, "parsed.json"), "w") as f:
        json.dump(parsed, f, indent=1, ensure_ascii=False)
    return parsed, m

CURATION = os.path.join(os.path.dirname(os.path.abspath(__file__)), "papsoc_cotm_curation.json")


def best_image(im, dest_base, m):
    """Download the referenced image and any same-figure alternates; keep the largest."""
    got = download_image(im["url"], dest_base, m)
    best = (got, im["url"]) if got else (None, None)
    for alt in im.get("alternates", []):
        alt_dir = os.path.join(RAW, "alt_images")
        os.makedirs(alt_dir, exist_ok=True)
        ab = os.path.join(alt_dir, hashlib.md5(alt.encode()).hexdigest()[:12])
        ag = download_image(alt, ab, m)
        if not ag:
            continue
        if not best[0] or ag[1] * ag[2] > best[0][1] * best[0][2]:
            from PIL import Image
            src = os.path.join(OUT, ag[0])
            out = dest_base + ".png"
            with Image.open(src) as imx:
                imx.save(out)
            if best[0] and os.path.join(OUT, best[0][0]) != out:
                os.remove(os.path.join(OUT, best[0][0]))
            best = ((os.path.relpath(out, OUT), ag[1], ag[2], os.path.getsize(out)), alt)
    return best


def fmt_questions(qs):
    out = []
    for i, q in enumerate(qs, 1):
        s = "%d. %s" % (i, q["question"])
        if q["options"]:
            s += " " + " ".join("(%s) %s" % (chr(65 + j), o) for j, o in enumerate(q["options"]))
        out.append(s)
    return "\n".join(out) or None


def build():
    parsed, m = parse_all()
    with open(CURATION) as f:
        cur = json.load(f)
    os.makedirs(IMG, exist_ok=True)
    today = datetime.date.today().isoformat()
    records, report = [], {"excluded": [], "no_images": [], "no_answer": [], "missing_images": [],
                           "thumb_only": [], "orphans_added": [], "alternates_used": []}
    for r in parsed:
        c = cur.get(r["id"], {})
        if c.get("exclude"):
            report["excluded"].append((r["id"], c.get("note")))
            continue
        hist = r["history"]
        if c.get("clinical_history_strip_prefix") and hist and hist.startswith(c["clinical_history_strip_prefix"]):
            hist = hist[len(c["clinical_history_strip_prefix"]):].strip()
        if "clinical_history" in c:
            hist = c["clinical_history"]
        qs = [] if c.get("choices_clear") else r["questions"]
        choices = []
        for q in qs:
            ch = {"question": q["question"], "options": q["options"], "answer": q.get("answer")}
            if q.get("answer_text"):
                ch["answer_text"] = q["answer_text"]
            choices.append(ch)
        authors = c.get("authors", r["authors"])
        refs = c.get("references", r["references"])
        disc = c["discussion"] if "discussion" in c else r["discussion"]
        diag = c["answer_diagnosis"] if "answer_diagnosis" in c else r["answer_diagnosis"]
        caps_text = " ".join(i["caption"] or "" for i in r["images"])
        images = []
        n = 0
        for im in r["images"]:
            if not im["on_server"]:
                report["missing_images"].append((r["id"], im["url"]))
                continue
            n += 1
            base = os.path.join(IMG, "%s_%d" % (r["id"], n))
            got, used = best_image(im, base, m)
            if not got and im.get("thumb") and norm_url(im["thumb"]) != im["url"]:
                # full-size file refused by the server (e.g. 403): keep the thumbnail
                got = download_image(norm_url(im["thumb"]), base, m)
                used = norm_url(im["thumb"])
                if got:
                    im = dict(im, full_size=False)
                    report["missing_images"].append((r["id"], im["url"] + " (full size refused; thumbnail kept)"))
            if not got:
                n -= 1
                report["missing_images"].append((r["id"], im["url"]))
                continue
            if not im["full_size"]:
                report["thumb_only"].append((r["id"], used))
            if not im["linked"]:
                report["orphans_added"].append((r["id"], used))
            if used != im["url"]:
                report["alternates_used"].append((r["id"], used))
            images.append({"file": got[0], "original_url": used, "width": got[1], "height": got[2],
                           "bytes": got[3], "caption": im["caption"],
                           "linked_on_page": im["linked"], "full_size": im["full_size"]})
        if not images:
            report["no_images"].append(r["id"])
        if not diag or not disc:
            report["no_answer"].append(r["id"])
        month_name = MONTH_NAMES[r["month"]]
        au = "; ".join(authors) if authors else None
        rec = {
            "id": r["id"],
            "source": "papsoc_cotm",
            "source_url": r["source_url"],
            "title": "Papanicolaou Society of Cytopathology Case of the Month, %s %d" % (month_name, r["year"]),
            "case_date": "%04d-%02d" % (r["year"], r["month"]),
            "organ_system": c.get("organ_system"),
            "reporting_system": c.get("reporting_system"),
            "specimen": c.get("specimen"),
            "preparation": c.get("preparation") or detect(caps_text + " " + (hist or ""), PREPS),
            "stain": c.get("stain") or detect(caps_text, STAINS) or detect(hist, STAINS),
            "clinical_history": hist,
            "question": fmt_questions(qs),
            "choices": choices,
            "answer_category": c.get("answer_category"),
            "answer_diagnosis": diag,
            "discussion": disc,
            "references": refs,
            "images": images,
            "authors": authors,
            "credit": "Papanicolaou Society of Cytopathology Case of the Month, %s %d%s (papsociety.org)" % (
                month_name, r["year"], ("; contributed by " + au) if au else ""),
            "retrieved": today,
        }
        if c.get("note"):
            rec["note"] = c["note"]
        records.append(rec)
    with open(CASES + ".tmp", "w") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(CASES + ".tmp", CASES)
    save_manifest(m)
    with open(os.path.join(RAW, "build_report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print("cases:", len(records), "images:", sum(len(r["images"]) for r in records))
    print(json.dumps({k: len(v) for k, v in report.items()}))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("crawl", "all"):
        crawl()
    if cmd in ("parse",):
        parse_all()
    if cmd in ("build", "all"):
        build()
