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
IGNORE_RE = re.compile(r"^(?:case of the month\b.*|click on (?:the )?images?.*|copyright\b.*|site by visual flair.*|"
                       r"&nbsp;|\*+|back to top|home)$", re.I)


def linearize(soup):
    body = soup.body or soup
    for t in body(["script", "style", "noscript"]):
        t.decompose()
    for t in body.find_all(BLOCK_TAGS):
        t.insert_before("\n")
        t.insert_after("\n")
    for t in body.find_all("img"):
        t.replace_with("")
    txt = body.get_text()
    out = []
    for l in txt.split("\n"):
        l = re.sub(r"\s+", " ", l.replace("\xa0", " ")).strip()
        if l:
            out.append(l)
    return out


def match_heading(line, cur):
    if len(line) > 600:
        return None
    if cur == "answers" and re.match(r"^(?:question|q)\s*\d+\s*[:.)]", line, re.I):
        return None
    for k, rx in HEAD_RES:
        m = rx.match(line)
        if not m:
            continue
        rest = m.group(2).strip()
        # a bare word with no colon must be short (a real heading line)
        if not rest and len(line) > 60:
            continue
        if k in ("history",) and m.group(1).lower() == "case" and not re.search(r":", line):
            continue
        if k == "findings" and m.group(1).lower() in ("course", "outcome", "imaging") and ":" not in line:
            continue
        if k == "diagnosis" and m.group(1).lower() == "interpretation" and ":" not in line:
            continue
        return k, m.group(1).strip(), rest
    return None


def sectionize(lines):
    """Return list of (section_key, heading_label, [lines]) plus caption lines."""
    secs = [["pre", None, []]]
    captions = []  # (num, letter, extra, text)
    cur = "pre"
    for line in lines:
        if IGNORE_RE.match(line):
            continue
        if FIG_LABEL_RE.match(line):
            continue
        fm = FIG_RE.match(line)
        if fm and cur not in ("references",):
            captions.append((int(fm.group(1)), (fm.group(2) or "").lower(), fm.group(3) or "",
                             fm.group(4).strip()))
            continue
        h = match_heading(line, cur)
        if h:
            k, label, rest = h
            cur = k
            secs.append([k, label, []])
            if rest:
                fm = FIG_RE.match(rest)
                if k == "legend" and fm:
                    captions.append((int(fm.group(1)), (fm.group(2) or "").lower(), fm.group(3) or "",
                                     fm.group(4).strip()))
                else:
                    secs[-1][2].append(rest)
            continue
        secs[-1][2].append(line)
    return secs, captions


def join(lines):
    t = " ".join(lines).strip()
    return re.sub(r"\s+", " ", t) or None


def para(lines):
    t = "\n".join(lines).strip()
    return t or None


OPT_PREFIX = re.compile(r"^\(?([a-hA-H])[.)]\s+|^\(([a-hA-H])\)\s*")
STEM_START = re.compile(r"^(?:\d+\s*[.)]\s*|q(?:uestion)?\s*\d+\s*[:.)]\s*)", re.I)


def parse_questions(lines):
    qs = []
    for l in lines:
        is_stem = bool(STEM_START.match(l)) or l.rstrip().endswith(("?", ":")) or \
            re.search(r"\bEXCEPT\b", l) or (not qs)
        if OPT_PREFIX.match(l) and qs:
            is_stem = False
        if is_stem:
            stem = STEM_START.sub("", l).strip()
            qs.append({"question": stem, "options": []})
        else:
            opt = OPT_PREFIX.sub("", l).strip()
            qs[-1]["options"].append(opt)
    return qs


ANS_RES = [
    re.compile(r"^(?:q(?:uestion)?\s*)?(\d+)\s*[.):\-–]?\s*(?:the\s+)?(?:correct\s+)?(?:answer\s*(?:is|:)?\s*)?"
               r"\(?([a-hA-H])\b\)?(?:[.):\-–]\s*(.*)|\s*$)", re.I),
    re.compile(r"^(?:q(?:uestion)?\s*)?(\d+)\s*[.):\-–]\s*.*?correct\s+answer\s*(?:is|:)?\s*\(?([a-hA-H])\b\)?[.:]?\s*(.*)$", re.I),
    re.compile(r"^()\(?([a-hA-H])\)?[.)]?\s*$"),
    re.compile(r"^()(?:the\s+)?correct\s+answer\s*(?:is|:)?\s*\(?([a-hA-H])\b\)?[.:]?\s*(.*)$", re.I),
    re.compile(r"^()answer\s*:?\s*\(?([a-hA-H])\b\)?[.:]?\s*(.*)$", re.I),
]


def parse_answers(lines):
    """Return list of (qnum or None, letter) and explanatory lines."""
    keys, expl = [], []
    for l in lines:
        for rx in ANS_RES:
            m = rx.match(l)
            if m:
                n = int(m.group(1)) if m.group(1) else None
                keys.append((n, m.group(2).upper()))
                rest = (m.group(3) or "").strip() if m.lastindex and m.lastindex >= 3 else ""
                if rest:
                    expl.append(rest)
                break
        else:
            expl.append(l)
    return keys, expl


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
            out[urllib.parse.unquote(href).lower()] = urllib.parse.urljoin(dir_url, href)
    return out


def collect_images(soup, page_url, m):
    """Ordered list of {full, thumb}. Prefers the anchor target wrapping a thumbnail."""
    items = []
    seen = set()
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
    # text links to images without thumbnails, in the case's own image folder
    for a in soup.find_all("a", href=True):
        if a.find("img"):
            continue
        h = a["href"].strip()
        if not IMG_EXT.search(h.split("?")[0]):
            continue
        fu = urllib.parse.urljoin(page_url, h)
        if main_dir and fu.rsplit("/", 1)[0] == main_dir:
            items.append({"thumb": None, "full": fu})
    # resolve against the Apache directory listing: upgrade xxxsm.jpg -> xxx.jpg
    listings = {}
    out = []
    for it in items:
        cand = it["full"] or it["thumb"]
        d = cand.rsplit("/", 1)[0] + "/"
        if d not in listings:
            listings[d] = listing_files(norm_url(d), m)
        files = listings[d]
        name = urllib.parse.unquote(cand.rsplit("/", 1)[-1]).lower()
        if files and name not in files:
            # anchor target missing -> fall back to thumbnail
            if it["full"] and it["thumb"]:
                cand = it["thumb"]
                d = cand.rsplit("/", 1)[0] + "/"
                name = urllib.parse.unquote(cand.rsplit("/", 1)[-1]).lower()
        if not it["full"]:
            big = re.sub(r"(?i)(?:[-_ ]?sm|[-_ ]?small|[-_ ]?thumb)(\.\w+)$", r"\1", name)
            if big != name and big in listings.get(d, {}):
                cand = listings[d][big]
        key = norm_url(cand)
        if key in seen:
            continue
        seen.add(key)
        out.append({"url": key, "thumb": it["thumb"]})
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
        l = l.strip(" ,;")
        if l and not IGNORE_RE.match(l):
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
    for k, label, ls in secs:
        by.setdefault(k, []).append((label, ls))
        order.append((k, label, ls))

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

    qs = parse_questions(q_lines) if q_lines else []
    keys, expl = parse_answers(a_lines) if a_lines else ([], [])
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
        imgs.append({"_url": im["url"], "num": num, "letter": letter, "caption": cap})

    return {
        "id": cid, "year": year, "month": mon, "title": title, "index_label": idx_label,
        "source_url": url, "history": join(history_lines),
        "authors": clean_authors(authors_lines), "questions": qs,
        "answer_keys": keys, "diagnosis_sections": diag, "answer_diagnosis": answer_diag,
        "discussion": "\n\n".join(disc_parts) or None,
        "references": ref_lines, "images": imgs, "captions": captions,
        "section_labels": [(k, l) for k, l, _ in order],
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

#@@MAIN@@

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("crawl", "all"):
        crawl()
    if cmd in ("parse",):
        parse_all()
    if cmd in ("build", "all"):
        build()
