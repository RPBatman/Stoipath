#!/usr/bin/env python3
"""Scrape CytoJournal (Cytopathology Foundation; open access, CC BY-NC-SA) quiz cases
and cytology-image-centred case reports.

Text comes from the JATS XML that PMC serves through NCBI E-utilities (efetch db=pmc)
and, for articles not (yet) in PMC, from the JATS XML that cytojournal.com publishes at
/content/105/<year>/<vol>/<issue>/xml/<id>.xml.

Images come from cytojournal.com (/content/.../img/<graphic>.png, the only and
therefore largest size the journal site serves; often 1-4k px).  PMC's own /bin/ figure
files sit behind a reCAPTCHA challenge for scripted clients, so they are recorded as
"pmc_url" but not downloaded.

Tier 1: articles whose subject is "Quiz Case"/"CytoJournal Quiz Case".
Tier 2: case reports / case series with at least one cytology figure, marked
         "note": "case report".

Usage (python3 -I, since it parses downloaded files):
    python3 -I tools/scrape_cytojournal.py fetch    # E-utilities + cytojournal.com (cached)
    python3 -I tools/scrape_cytojournal.py images   # download figures (cached)
    python3 -I tools/scrape_cytojournal.py build    # -> data/cytojournal/cases.jsonl
    python3 -I tools/scrape_cytojournal.py all

Resumable: all responses are cached under data/cytojournal/raw/; images under
data/cytojournal/images/.  Polite: <=2 req/s per host, retries with backoff.
Manual corrections live in tools/cytojournal_curation.json (keyed by record id).
"""
import datetime
import html as htmlmod
import json
import os
import re
import ssl
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import urllib.parse
import xml.etree.ElementTree as ET

import requests
from requests.adapters import HTTPAdapter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "cytojournal")
RAW = os.path.join(OUT, "raw")
IMG = os.path.join(OUT, "images")
CASES = os.path.join(OUT, "cases.jsonl")
CURATION = os.path.join(ROOT, "tools", "cytojournal_curation.json")

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SITE = "https://cytojournal.com"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
XL = "{http://www.w3.org/1999/xlink}href"
MIN_INTERVAL = 0.5
TODAY = datetime.date.today().isoformat()


class TLS12Adapter(HTTPAdapter):
    """cytojournal.com resets TLS 1.3 handshakes through the proxy; TLS 1.2 works."""

    def init_poolmanager(self, *a, **kw):
        ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE"))
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        kw["ssl_context"] = ctx
        return super().init_poolmanager(*a, **kw)


_s = requests.Session()
_s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8", "Connection": "close"})
_s.mount("https://cytojournal.com", TLS12Adapter())
_s.mount("https://www.cytojournal.com", TLS12Adapter())
_last = {}
_lock = threading.Lock()
WORKERS = 2  # concurrent requests to cytojournal.com (slow server: 5-15 s per response; resets when slower)


def _throttle(host):
    with _lock:
        wait = MIN_INTERVAL - (time.time() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()


def fetch(url, data=None, tries=12):
    host = urllib.parse.urlsplit(url).netloc
    delay = 2.0
    for attempt in range(tries):
        _throttle(host)
        try:
            r = (_s.post(url, data=data, timeout=(20, 90)) if data
                 else _s.get(url, timeout=(20, 90)))
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            return r.status_code, r.content, r.headers.get("content-type", "")
        except requests.RequestException as e:
            print("  retry %d %s: %s" % (attempt + 1, url, str(e)[:120]), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 1.5, 30)
    return None, b"", ""


def cached(path, url, data=None, binary=False, ok=(200,)):
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    st, body, _ = fetch(url, data)
    if st not in ok:
        print("  FAIL %s -> %s" % (url, st), file=sys.stderr)
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    return body


# ----------------------------------------------------------------------------- fetch

def eutils_ids():
    p = os.path.join(RAW, "esearch.json")
    q = urllib.parse.urlencode({"db": "pmc", "term": '"CytoJournal"[journal]', "retmax": 5000,
                                "retmode": "json", "tool": "cytoquiz"})
    body = cached(p, EUTILS + "/esearch.fcgi?" + q)
    return json.loads(body)["esearchresult"]["idlist"]


def fetch_pmc():
    ids = eutils_ids()
    os.makedirs(os.path.join(RAW, "pmc"), exist_ok=True)
    todo = [i for i in ids if not os.path.exists(os.path.join(RAW, "pmc", "PMC%s.xml" % i))]
    print("PMC: %d ids, %d to fetch" % (len(ids), len(todo)))
    for k in range(0, len(todo), 100):
        chunk = todo[k:k + 100]
        st, body, _ = fetch(EUTILS + "/efetch.fcgi",
                            data={"db": "pmc", "id": ",".join(chunk), "tool": "cytoquiz"})
        if st != 200:
            print("  efetch failed", st)
            continue
        root = ET.fromstring(body)
        for a in root.findall("article"):
            pmcid = art_id(a, "pmcid") or ("PMC%s" % art_id(a, "pmc"))
            with open(os.path.join(RAW, "pmc", "%s.xml" % pmcid), "wb") as f:
                f.write(ET.tostring(a, encoding="utf-8"))


def site_category(cat):
    """All article links in a cytojournal.com category listing (all pages)."""
    out, page = [], 1
    while True:
        url = SITE + "/category/%s/" % cat + ("page/%d/" % page if page > 1 else "")
        body = cached(os.path.join(RAW, "site", "cat_%s_%d.html" % (cat, page)), url, ok=(200, 404))
        if not body:
            break
        h = body.decode("utf-8", "replace")
        links = re.findall(r'<h\d[^>]*>\s*<a href="(https://cytojournal\.com/[^"]+)"[^>]*>([^<]+)', h)
        out += [(u, htmlmod.unescape(t).strip()) for u, t in links]
        if not re.search(r'/category/%s/page/%d/' % (cat, page + 1), h):
            break
        page += 1
    return out


def slugify(t):
    t = htmlmod.unescape(t).lower()
    t = re.sub(r"[‘’'“”\"]", "", t)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:200]


def site_page_for(key, title, doi, known=None, derivable=False):
    """Find + cache the cytojournal.com article page whose citation_doi == doi.
    Tries category-listing URL / title slug first; site search only as a fallback."""
    p = os.path.join(RAW, "site", "page_%s.html" % key)
    if os.path.exists(p):
        return open(p, "rb").read().decode("utf-8", "replace")
    miss = os.path.join(RAW, "site", "nomatch_%s" % key)
    if os.path.exists(miss):
        return None
    tried = set()

    def try_url(u):
        if u in tried:
            return None
        tried.add(u)
        st, body, _ = fetch(u, tries=4)
        if st != 200:
            return None
        h = body.decode("utf-8", "replace")
        m = re.search(r'citation_doi" content="([^"]+)', h)
        if m and doi and m.group(1).strip().lower() == doi.lower():
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(body)
            return h
        return None

    for u in ([known] if known else []) + [SITE + "/" + slugify(title) + "/"]:
        h = try_url(u)
        if h:
            return h
    if derivable:
        return None  # figure URLs can be derived without the (slow) article page
    q = " ".join(re.findall(r"[A-Za-z0-9]+", title)[:8])
    st, body, _ = fetch(SITE + "/?s=" + urllib.parse.quote_plus(q), tries=4)
    if st == 200:
        for u in re.findall(r'href="(https://cytojournal\.com/[a-z0-9-]{15,}/)"', body.decode("utf-8", "replace")):
            if "/category/" in u or u.rstrip("/").rsplit("/", 1)[-1] in ("cytopathology-foundation", "peer-review-policies"):
                continue
            h = try_url(u)
            if h:
                return h
            if len(tried) > 8:
                break
    print("  no site page for", key, title[:60], file=sys.stderr)
    if st == 200:
        os.makedirs(os.path.dirname(miss), exist_ok=True)
        open(miss, "w").close()
    return None


def fetch_site():
    arts = load_pmc()
    sel = select(arts)
    print("selected from PMC: %d" % len(sel))
    listed = []
    for cat in ("quiz-case", "case-report", "case-series"):
        listed += [(cat, u, t) for u, t in site_category(cat)]
    by_title = {norm(t): u for _, u, t in listed}
    # Article pages are slow (often >10 s, then reset); only fetch them when the figure
    # URLs cannot be derived from the JATS graphic names (BMC-era articles).
    items = [kv for kv in sorted(sel.items()) if not derived_images(kv[1])]
    with open(os.path.join(RAW, "site_urls.json"), "w") as f:
        json.dump({k: by_title[norm(a["title"])] for k, a in sel.items() if norm(a["title"]) in by_title}, f, indent=0)
    with ThreadPoolExecutor(WORKERS) as ex:
        for i, _ in enumerate(ex.map(lambda kv: site_page_for(kv[0], kv[1]["title"], kv[1]["doi"],
                                                              known=by_title.get(norm(kv[1]["title"]))), items)):
            if i % 5 == 0:
                print("  site pages: %d/%d" % (i, len(items)), flush=True)
    # articles listed on cytojournal.com but absent from PMC
    pmc_titles = {norm(a["title"]) for a in arts.values()}
    pmc_dois = {(a["doi"] or "").lower() for a in arts.values()}
    extra = []
    for cat, u, t in listed:
        if norm(t) in pmc_titles:
            continue
        slug = u.rstrip("/").rsplit("/", 1)[-1]
        p = os.path.join(RAW, "site", "page_site-%s.html" % slug[:80])
        body = cached(p, u)
        if not body:
            continue
        h = body.decode("utf-8", "replace")
        m = re.search(r'citation_doi" content="([^"]+)', h)
        if m and m.group(1).lower() in pmc_dois:
            continue
        m = re.search(r'citation_pdf_url" content="([^"]+)/pdf/([^"/]+)\.pdf', h)
        if not m:
            continue
        xurl = "%s/xml/%s.xml" % (m.group(1), m.group(2))
        if cached(os.path.join(RAW, "site", "xml_site-%s.xml" % slug[:80]), xurl):
            extra.append((cat, u, t))
    print("site-only articles: %d" % len(extra))
    with open(os.path.join(RAW, "site_only.json"), "w") as f:
        json.dump(extra, f, indent=1)


# ----------------------------------------------------------------------------- parse

def norm(s):
    return re.sub(r"[^a-z0-9]", "", htmlmod.unescape(s or "").lower())


def art_id(a, typ):
    for i in a.iter("article-id"):
        if i.get("pub-id-type") == typ:
            return (i.text or "").strip()
    return None


def clean(s):
    s = s.replace(" ", " ")
    s = re.sub(r"\[\s*[,–\-\s]*\]", "", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" ?\n ?", "\n", s)
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    return s.strip()


SKIP_TAGS = {"fig", "table-wrap", "list", "disp-formula", "supplementary-material", "fn"}


def text_of(el, skip_lists=True):
    """Plain text; drops bibliography xrefs and (optionally) nested lists/figs."""
    parts = []

    def rec(e):
        tag = e.tag
        if tag in SKIP_TAGS and (tag != "list" or skip_lists):
            if e.tail:
                parts.append(e.tail)
            return
        if tag == "xref" and e.get("ref-type") in ("bibr", "fn"):
            if e.tail:
                parts.append(e.tail)
            return
        if tag == "sup" and all(c.tag == "xref" and c.get("ref-type") == "bibr" for c in e) and \
                not re.sub(r"[\[\]\s,\-–\d]", "", "".join(e.itertext())):
            if e.tail:
                parts.append(e.tail)
            return
        if e.text:
            parts.append(e.text)
        for c in e:
            rec(c)
        if e.tag == "list-item":
            parts.append(" ")
        if e.tail:
            parts.append(e.tail)

    if el.text:
        parts.append(el.text)
    for c in el:
        rec(c)
    return clean("".join(parts))


ADMIN = re.compile(r"competing|conflict|authorship|ethic|abbreviation|peer.?review|availability|"
                   r"author(s)?'? contribution|funding|acknowledg|declaration|financial|consent|"
                   r"artificial intelligence|use of ai|references?$|supplementary", re.I)


def linearize(body):
    """Body -> list of blocks: {t: h|p|list|fig|table, text, items, path, admin}."""
    out = []

    def rec(el, path):
        for c in el:
            tag = c.tag
            admin = any(ADMIN.search(x) for x in path)
            if tag == "sec":
                tt = c.find("title")
                title = text_of(tt) if tt is not None else ""
                adm = admin or bool(ADMIN.search(title))
                if title:
                    out.append({"t": "h", "text": title, "path": path, "admin": adm, "level": len(path)})
                rec(c, path + [title])
            elif tag in ("p", "disp-quote", "boxed-text", "def-list"):
                if tag == "p":
                    txt = text_of(c)
                    if txt:
                        out.append({"t": "p", "text": txt, "path": path, "admin": admin})
                    for sub in c:
                        if sub.tag == "list":
                            out.append(list_block(sub, path, admin))
                        elif sub.tag == "fig":
                            out.append(fig_block(sub, path))
                        elif sub.tag == "table-wrap":
                            out.append(table_block(sub, path, admin))
                else:
                    rec(c, path)
            elif tag == "list":
                out.append(list_block(c, path, admin))
            elif tag == "fig":
                out.append(fig_block(c, path))
            elif tag == "fig-group":
                for f in c.findall("fig"):
                    out.append(fig_block(f, path))
            elif tag == "table-wrap":
                out.append(table_block(c, path, admin))

    rec(body, [])
    return out


def list_block(el, path, admin):
    items = []
    for li in el.findall("list-item"):
        t = text_of(li, skip_lists=False)
        if t:
            items.append(t)
    return {"t": "list", "items": items, "text": "\n".join("- " + i for i in items), "path": path,
            "admin": admin}


def fig_block(f, path):
    lab = f.find("label")
    cap = f.find("caption")
    g = f.find(".//graphic")
    return {"t": "fig", "id": f.get("id"), "label": text_of(lab) if lab is not None else "",
            "caption": text_of(cap) if cap is not None else "",
            "graphic": g.get(XL) if g is not None else None, "path": path, "admin": False, "text": ""}


def table_block(t, path, admin):
    lab = t.find("label")
    cap = t.find("caption")
    s = " ".join(x for x in [text_of(lab) if lab is not None else "",
                             text_of(cap) if cap is not None else ""] if x)
    rows = []
    for tr in t.iter("tr"):
        cells = [text_of(c) for c in tr if c.tag in ("td", "th")]
        if any(cells):
            rows.append(" | ".join(cells))
    return {"t": "table", "text": "[Table] " + s + ("\n" + "\n".join(rows) if rows else ""),
            "path": path, "admin": admin}


def parse_article(a, origin):
    meta = a.find("front/article-meta")
    title = text_of(meta.find("title-group/article-title"))
    subs = [text_of(x) for x in meta.iter("subject")]
    doi = art_id(a, "doi")
    pmcid = art_id(a, "pmcid") or (("PMC" + art_id(a, "pmc")) if art_id(a, "pmc") else None)
    year = None
    for pd in meta.findall("pub-date"):
        y = pd.find("year")
        if y is not None:
            year = y.text
            if pd.get("pub-type") in ("epub", "ppub") or pd.get("date-type") == "pub":
                break
    vol = meta.findtext("volume")
    elo = meta.findtext("elocation-id") or meta.findtext("fpage")
    authors = []
    for c in meta.iter("contrib"):
        if c.get("contrib-type") != "author":
            continue
        n = c.find("name")
        if n is not None:
            authors.append(" ".join(x for x in [n.findtext("given-names"), n.findtext("surname")] if x))
    lic = meta.find(".//license")
    lic_url = None
    lic_text = None
    if lic is not None:
        lic_url = lic.get(XL)
        el = lic.find(".//ext-link")
        if not lic_url and el is not None:
            lic_url = el.get(XL)
        if not lic_url:
            m = re.search(r"https?://creativecommons\.org/licenses/[a-z\-]+/[\d.]+", "".join(lic.itertext()))
            lic_url = m.group(0) if m else None
        lic_text = text_of(lic)
    kw = [text_of(k) for k in meta.iter("kwd")]
    abst = meta.find("abstract")
    body = a.find("body")
    blocks = linearize(body) if body is not None else []
    # floating figures
    fg = a.find("floats-group")
    if fg is not None:
        for f in fg.iter("fig"):
            blocks.append(fig_block(f, ["floats"]))
    return {"origin": origin, "title": title, "subjects": subs, "type": a.get("article-type"),
            "doi": doi, "pmcid": pmcid, "year": year, "volume": vol, "elocation": elo,
            "authors": authors, "license_url": lic_url, "license_text": lic_text, "keywords": kw,
            "abstract": text_of(abst) if abst is not None else None, "blocks": blocks}


def load_pmc():
    arts = {}
    d = os.path.join(RAW, "pmc")
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        a = ET.parse(os.path.join(d, fn)).getroot()
        p = parse_article(a, "pmc")
        arts[p["pmcid"] or fn[:-4]] = p
    return arts


CYTO_WORDS = re.compile(r"papanicolaou|\bpap\b|diff[- ]?quik|diff[- ]?quick|giemsa|\bMGG\b|may[- ]gr|"
                        r"romanowsky|field'?s? stain|smear|aspirat|\bFNA|\bFNAC|cytolog|cytospin|"
                        r"thinprep|surepath|liquid[- ]based|cell[- ]?block|touch (prep|imprint)|imprint|"
                        r"squash|crush prep|brush|wash|lavage|effusion|fluid|urine|sputum|rapid on.?site|"
                        r"\bROSE\b|toluidine|ultrafast|hemacolor|leishman|wright", re.I)
HISTO_WORDS = re.compile(r"\bH\s?&\s?E\b|hematoxylin|haematoxylin|histolog|resect|excision|biopsy|"
                         r"specimen section|tissue section|core|lobectomy|-ectomy|ectomy\b", re.I)
IHC_WORDS = re.compile(r"immunohisto|immunocyto|immunostain|\bIHC\b|\bICC\b|positiv|negativ|"
                       r"in situ hybrid|\bFISH\b|staining for|stain for", re.I)
RADIO_WORDS = re.compile(r"\bCT\b|computed tomograph|\bMRI\b|magnetic resonance|ultraso|sonograph|"
                         r"radiograph|x-ray|\bPET\b|endoscop|gross|photograph|clinical (photo|picture|image)|"
                         r"scan\b|mammogra|\bimaging", re.I)


def fig_kind(cap):
    cyto = bool(CYTO_WORDS.search(cap))
    histo = bool(HISTO_WORDS.search(cap))
    if cyto and re.search(r"cell[- ]?block", cap, re.I) and not re.search(r"resect|excision|biopsy|ectomy", cap, re.I):
        histo = False
    ihc = bool(IHC_WORDS.search(cap))
    radio = bool(RADIO_WORDS.search(cap))
    if cyto and histo:
        return "cytology+histology"
    if cyto:
        return "cytology"
    if histo:
        return "histology"
    if ihc:
        return "immunostain"
    if radio:
        return "radiology/gross"
    return "other"


def is_quiz(a):
    return any("quiz" in s.lower() for s in a["subjects"])


def is_case_report(a):
    s = " ".join(a["subjects"]).lower()
    return ("case report" in s or "case series" in s or a["type"] == "case-report") and not is_quiz(a)


def select(arts):
    sel = {}
    for k, a in arts.items():
        figs = [b for b in a["blocks"] if b["t"] == "fig"]
        if is_quiz(a):
            sel[k] = a
        elif is_case_report(a) and figs:
            kinds = [fig_kind(f["label"] + " " + f["caption"]) for f in figs]
            ncy = sum(1 for x in kinds if x.startswith("cytology"))
            if ncy >= 1 and ncy / len(kinds) >= 0.34:
                sel[k] = a
    return sel


# ----------------------------------------------------------------------------- quiz logic

QHEAD = re.compile(r"^(q(uestion)?\s*(no\.?|number|#)?\s*1\b|q1\b|questions?\b|quiz questions?\b|"
                   r"morphology quiz|what is your (interpretation|diagnosis)|question\s*:|quiz$)", re.I)
QPARA = re.compile(r"^\s*(q\s*\.?\s*1\b|q1\b|question\s*(no\.?|number|#)?\s*1\b|question\s*[:.\-–]|"
                   r"1\s*[.)]\s*(what|which)\b|"
                   r"quiz( question)?\s*1?\s*[:.]|what is (the|your) (most )?(likely |possible |best |probable |"
                   r"cytologic(al)? |cytomorphologic(al)? |differential |final )?(interpretation|diagnosis)\b|"
                   r"which (one )?of the following)", re.I)
ANS = re.compile(r"^\s*(answers?\b|ans\b|correct answer|key\s*:|the (best |correct )?answer|"
                 r"the correct (cyto\w* |cytologic\w* |cytopatholog\w* )?(interpretation|diagnosis|answer)|"
                 r"(q|a)\s*\.?\s*1\s*[:.\-–)]|1\s*:\s*option|to q1)", re.I)
CHOICE = re.compile(r"^\s*\(?([a-hA-H])[\).:]\s+(.+)$", re.S)
_LT = r"\(?([a-hA-H])\)?(?=\s*[.:,;)\-–]|\s*$|\s+[A-Z(“\"])"
LETTER_PATS = [
    re.compile(r"(?:interpretation|answer|diagnosis)\s*(?:is|=)?\s*[:,\-–]?\s*(?:option\s*|choice\s*#?\s*)?" + _LT, re.I),
    re.compile(r"^\s*(?:answers?|ans|a1|q1|1|to q1)\s*(?:to (?:question\s*)?(?:#\s*|number\s*)?1)?\s*[:.\-–)]?\s*"
               r"(?:option\s*|choice\s*#?\s*)?" + _LT, re.I),
    re.compile(r"q\s*1\s*[-:.)\u2013]\s*" + _LT, re.I),
    re.compile(r"(?:option|choice\s*#?)\s*" + _LT, re.I),
    re.compile(r"\bis\s*[:\-\u2013]?\s*" + _LT),
    re.compile(r"^\s*" + _LT),
]


def is_answer(t):
    if not ANS.search(t):
        return False
    if t.rstrip().endswith("?") and len(t) < 300:
        return False
    if re.match(r"^\s*q\s*\.?\s*1\s*[:.\-\u2013)]\s*(what|which|identify|how|name|the findings|on review)", t, re.I):
        return False
    return True


def find_letter(s):
    s = s.strip()
    for rx in LETTER_PATS:
        m = rx.search(s[:200])
        if m:
            return m.group(1).upper()
    return None


def first_question(blocks):
    for i, b in enumerate(blocks):
        if b["admin"]:
            continue
        if b["t"] == "h" and QHEAD.search(b["text"]) and not re.search(r"additional|answer|cme", b["text"], re.I):
            return i
        if b["t"] == "p" and QPARA.search(b["text"]):
            return i
    return None


def strip_qprefix(s):
    return re.sub(r"^\s*(q(uestion)?\s*(no\.?|number|#)?\s*1\s*[:.\-–]?\s*|question\s*[:.\-–]\s*|1\s*[.)]\s*)",
                  "", s, flags=re.I).strip()


def split_inline_choices(s):
    parts = re.split(r"\s*\(([a-hA-H])\)\s*", s)
    if len(parts) >= 5:
        return parts[0].strip(), [p.strip() for p in parts[2::2] if p.strip()]
    parts = re.split(r"\s+([a-hA-H])[\.\)]\s+", " " + s)
    if len(parts) >= 7:
        return parts[0].strip(), [p.strip() for p in parts[2::2] if p.strip()]
    return s, []


def parse_quiz(a):
    B = [b for b in a["blocks"]]
    qi = first_question(B)
    res = {"history": None, "question": None, "choices": [], "answer_raw": None, "answer_letter": None,
           "answer_text": None, "discussion": None, "parse_ok": False}
    if qi is None:
        hist = [b["text"] for b in B if b["t"] == "p" and not b["admin"]][:1]
        res["history"] = "\n".join(hist) or None
        res["discussion"] = render(B[1:])
        return res
    hist = [b["text"] for b in B[:qi] if b["t"] == "p" and not b["admin"]]
    res["history"] = "\n".join(hist) or None
    j = qi
    q = B[qi]
    if q["t"] == "h":
        nxt = qi + 1 if qi + 1 < len(B) else None
        while nxt is not None and nxt < len(B) and B[nxt]["t"] in ("fig", "table"):
            nxt += 1
        if nxt is not None and nxt < len(B) and B[nxt]["t"] in ("p", "h") and \
                (B[nxt]["text"].rstrip().endswith("?") or QPARA.search(B[nxt]["text"]) or B[nxt]["t"] == "h"
                 or (nxt + 1 < len(B) and B[nxt + 1]["t"] == "list" and len(B[nxt]["text"]) < 400)
                 or re.match(r"^(q\s*\d|what|which|identify|name)", B[nxt]["text"], re.I)) and \
                not is_answer(B[nxt]["text"]):
            qtext = B[nxt]["text"]
            j = nxt
        else:
            qtext = q["text"]
    else:
        qtext = q["text"]
    qtext, inline = split_inline_choices(qtext)
    res["question"] = strip_qprefix(qtext) or qtext
    choices = list(inline)
    k = j + 1
    while k < len(B) and not choices:
        b = B[k]
        if b["t"] == "list":
            choices = b["items"]
            k += 1
            break
        if b["t"] == "p":
            if is_answer(b["text"]):
                break
            m = CHOICE.match(b["text"])
            if m:
                while k < len(B) and B[k]["t"] == "p" and CHOICE.match(B[k]["text"]) and not is_answer(B[k]["text"]):
                    choices.append(CHOICE.match(B[k]["text"]).group(2).strip())
                    k += 1
                break
            pre, inl = split_inline_choices(b["text"])
            if inl and len(pre) < 5:
                choices = inl
                k += 1
                break
            break
        if b["t"] in ("h",):
            break
        k += 1
    res["choices"] = [re.sub(r"[.;]\s*$", "", c).strip() for c in choices]
    # answer
    ai = None
    for m in range(k, min(len(B), k + 12)):
        b = B[m]
        if b["admin"]:
            continue
        if b["t"] == "h" and re.match(r"^answers?\b", b["text"], re.I) and not re.search(r"additional", b["text"], re.I):
            nx = next((x for x in range(m + 1, len(B)) if B[x]["t"] == "p"), None)
            if nx is not None:
                ai = nx
            break
        if b["t"] == "p" and is_answer(b["text"]):
            ai = m
            break
        if b["t"] == "p" and re.match(r"^please see", b["text"], re.I):
            continue
        if b["t"] == "h" and re.search(r"explanation|discussion", b["text"], re.I):
            nx = next((x for x in range(m + 1, len(B)) if B[x]["t"] == "p"), None)
            if nx is not None and (is_answer(B[nx]["text"]) or find_letter(B[nx]["text"][:40])):
                ai = nx
            break
        if b["t"] == "h" and re.search(r"additional|question", b["text"], re.I):
            break
    if ai is not None:
        raw = B[ai]["text"]
        letter = find_letter(raw)
        nxt = [x for x in range(ai + 1, min(len(B), ai + 6)) if B[x]["t"] == "p"][:2]
        for x in nxt:
            if (letter and len(raw) >= 25) or len(raw) >= 140 or \
                    re.match(r"^\s*(Q|question)\s*\d", B[x]["text"], re.I):
                break
            raw = raw + " " + B[x]["text"]
            letter = letter or find_letter(raw)
        res["answer_raw"] = raw[:600]
        if not letter and res["choices"]:
            head = norm(raw[:250])
            hits = [(len(norm(c)), i) for i, c in enumerate(res["choices"]) if len(norm(c)) > 3 and norm(c) in head]
            if hits:
                letter = chr(65 + max(hits)[1])
        if letter and res["choices"] and ord(letter) - 65 < len(res["choices"]):
            res["answer_letter"] = letter
            res["answer_text"] = res["choices"][ord(letter) - 65]
        else:
            first = re.split(r"(?<=[.)])\s+(?=[A-Z])", raw, maxsplit=1)[0]
            t = re.sub(r"^\s*(answers?|ans|correct answer)\s*(to\s+(question\s*)?(#\s*|number\s*)?\d+)?\s*[:.\-–]?\s*",
                       "", first, flags=re.I)
            t = re.sub(r"^\s*(q|a)\s*\.?\s*1\s*[:.\-–]\s*", "", t, flags=re.I)
            t = re.sub(r"^\(?[a-hA-H]\)\s*", "", t)
            res["answer_text"] = t.strip().rstrip(".") or None
            if letter:
                res["answer_letter"] = letter
        res["discussion"] = render(B[ai:])
        res["parse_ok"] = True
    else:
        res["discussion"] = render(B[k:])
    return res


def render(blocks):
    out = []
    for b in blocks:
        if b["admin"] or b["t"] == "fig":
            continue
        if b["t"] == "h":
            out.append("\n" + b["text"].upper() if b.get("level", 0) == 0 else "\n" + b["text"])
        elif b["text"]:
            out.append(b["text"])
    s = "\n".join(out).strip()
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s or None


# ----------------------------------------------------------------------------- case reports

CASE_SEC = re.compile(r"case (report|presentation|history|description|summary|details|study)|clinical "
                      r"(history|summary|presentation|details|information)|patient|history|report of (the|a) case", re.I)
STOP_SENT = re.compile(r"aspirat|\bFNA|FNAC|cytolog|smear|cytospin|cell block|biops|histolog|histopath|diagnos|"
                       r"immunohisto|\bIHC\b|consistent with|suggestive of|confirm|revealed (a |an )?(malignan|tumou?r|neoplas|carcinoma|lymphoma)|"
                       r"papanicolaou|pap test|pap smear|thinprep|surepath|stain|microscop|examination of the|"
                       r"excis|resect|ectomy|tumou?r cells|malignan|carcinoma|sarcoma|lymphoma|metasta|neoplas", re.I)


def split_sentences(t):
    return re.split(r"(?<=[.!?])\s+(?=[A-Z(])", t)


def case_history(a):
    B = a["blocks"]
    start = None
    for i, b in enumerate(B):
        if b["t"] == "h" and CASE_SEC.search(b["text"]) and not b["admin"]:
            start = i
            break
    if start is None:
        for i, b in enumerate(B):
            if b["t"] == "p" and not b["admin"] and re.search(r"\b\d+[- ](year|month|day|week)s?[- ]old|\byear-old", b["text"]):
                start = i - 1
                break
        if start is None:
            return None
    sents = []
    lvl = B[start].get("level", 0) if start >= 0 and B[start]["t"] == "h" else 99
    for b in B[start + 1:]:
        if b["t"] == "h" and b.get("level", 0) <= lvl:
            break
        if b["t"] != "p":
            continue
        for s in split_sentences(b["text"]):
            if STOP_SENT.search(s):
                return " ".join(sents) or None
            sents.append(s)
        if len(" ".join(sents)) > 900:
            break
    return " ".join(sents) or None


def dx_from_title(t):
    s = t
    if ":" in s:
        head = s.split(":", 1)[0]
        if len(head.split()) > 2:
            s = head
    s = re.split(r"\s+[\-\u2013\u2014]\s+(?=(a |an )?(report|case|cytolog|rare|unusual|diagnos|review|fna|fine))", s, maxsplit=1,
                 flags=re.I)[0]
    s = re.sub(r",?\s*(diagnosed|detected|identified) (on|by|in|using) .*$", "", s, flags=re.I)
    s = re.sub(r",?\s*(a|with a|and a) (case report|report of a case|review of the literature).*$", "", s, flags=re.I)
    s = re.sub(r"^((the )?(diagnosis|cytodiagnosis|cytology|cytomorphology|cytopathology|cytologic(al)? (features|findings|diagnosis)|"
               r"cytopatholog(ic|ical) (features|findings|diagnosis)|cytomorpholog(ic|ical) (features|findings)|"
               r"fine[- ]needle aspiration( cytology| biopsy)?( diagnosis| findings)?|FNAC?( diagnosis| findings)?|"
               r"[a-z ]{0,30}fluid cytology|urine cytology|imprint cytology)\s+(of|in)\s+)", "", s, flags=re.I)
    s = s.strip(" .:")
    return (s[0].upper() + s[1:]) if s else t


# ----------------------------------------------------------------------------- metadata helpers

ORGANS = [
    ("Thyroid", r"thyroid|hashimoto|goit(er|re)"),
    ("Salivary", r"salivary|parotid|submandibular|sublingual|pleomorphic adenoma|warthin|palate"),
    ("Breast", r"breast|mammary|nipple"),
    ("Serous effusion", r"pleural|peritoneal|ascit|effusion|pericardial|serous fluid"),
    ("Urine", r"urine|urinary|bladder wash|hematuria|urothelial"),
    ("Gynecologic", r"cervical (pap|smear|cytolog)|pap (smear|test)|cervicovaginal|vaginal|endometri|uterine|uterus|ovar|vulv"),
    ("Pancreas", r"pancrea"),
    ("Liver", r"liver|hepat"),
    ("Lung", r"lung|pulmonary|bronch|bal\b|sputum|mediastin|subcarinal|thymus|thymic"),
    ("Lymph node", r"lymph node|lymphaden|lymphadenitis|lymphoma"),
    ("CNS", r"brain|cerebr|spinal|csf|cerebrospinal|sellar|pituitar|meninge"),
    ("Kidney/adrenal", r"kidney|renal|adrenal"),
    ("Skin/subcutis", r"scalp|skin|subcutaneous|cutaneous|ear lobe"),
    ("Soft tissue/bone", r"soft tissue|soft-tissue|bone|sarcoma|ankle|gluteal|thigh|retroperiton"),
    ("Head and neck", r"neck|nasal|orbit|oral|tongue|jaw|temporomandibular|pharyn"),
    ("Gastrointestinal", r"gastric|stomach|duoden|colon|rect|esophag|gallbladder|bile|biliary"),
    ("Male genital", r"testi|scrot|prostat|inguinal"),
]


def guess_organ(*texts):
    t = " ".join(x for x in texts if x).lower()
    for name, rx in ORGANS:
        if re.search(rx, t):
            return name
    return None


STAINS = [("Papanicolaou", r"papanicolaou|\bpap\b(?! test| smear)|\bpap stain"), ("Diff-Quik", r"diff[- ]?qui(k|ck)"),
          ("May-Grunwald-Giemsa", r"may[- ]gr|\bMGG\b"), ("Giemsa", r"(?<!grunwald )(?<!grünwald )giemsa"),
          ("H&E", r"\bH\s?&\s?E\b|hematoxylin and eosin|haematoxylin and eosin"), ("Romanowsky", r"romanowsky"),
          ("Leishman", r"leishman"), ("Toluidine blue", r"toluidine")]
PREPS = [("ThinPrep", r"thinprep"), ("SurePath", r"surepath"), ("liquid-based", r"liquid[- ]based"),
         ("cell block", r"cell[- ]?block"), ("cytospin", r"cytospin"), ("touch/imprint", r"touch prep|imprint"),
         ("squash/crush", r"squash|crush prep"), ("smear", r"smear")]


def detect(rules, text):
    found = []
    for name, rx in rules:
        if re.search(rx, text, re.I) and name not in found:
            found.append(name)
    return "; ".join(found) or None


SPECIMEN = [(r"endoscopic ultrasound|EUS[- ]FNA", "EUS-guided FNA"), (r"bronchoalveolar lavage|\bBAL\b", "Bronchoalveolar lavage"),
            (r"pleural (fluid|effusion)", "Pleural fluid"), (r"ascit|peritoneal (fluid|wash)", "Peritoneal fluid/ascites"),
            (r"pericardial", "Pericardial fluid"), (r"cerebrospinal|\bCSF\b", "Cerebrospinal fluid"),
            (r"urine|bladder wash", "Urine"), (r"pap (smear|test)|cervical smear|cervicovaginal", "Cervical Pap test"),
            (r"squash|crush prep|intraoperative", "Intraoperative squash/touch preparation"),
            (r"touch prep|imprint", "Touch preparation"), (r"sputum", "Sputum"), (r"brush", "Brushing"),
            (r"fine[- ]needle aspiration|\bFNA|FNAC", "Fine-needle aspiration")]


def guess_specimen(text):
    for rx, name in SPECIMEN:
        if re.search(rx, text, re.I):
            return name
    return None


def first_sentence(s, n=300):
    s = s or ""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "..."


# ----------------------------------------------------------------------------- images

def site_images(h):
    """Ordered unique /content/.../img/*.png figure URLs on a site page (no inline formulas)."""
    out = []
    for src in re.findall(r'src="(/content/[^"]+/img/[^"]+\.(?:png|jpe?g|gif))"', h):
        if re.search(r"inline|-i\d+\.|formula|eq\d", src, re.I):
            continue
        u = SITE + src
        if u not in out:
            out.append(u)
    return out


def derived_images(a):
    """cytojournal.com figure URLs built from the JATS graphic names (Cytojournal-*/CJ-* era):
    /content/105/<pub year>/<volume>/1/img/<graphic>.png.  Empty for BMC-era names."""
    figs = [b for b in a["blocks"] if b["t"] == "fig"]
    if not figs or not a.get("year") or not a.get("volume"):
        return []
    out = []
    for f in figs:
        g = f["graphic"] or ""
        if not re.match(r"^(Cytojournal|CJ)-", g):
            return []
        base = re.sub(r"\.\w{3,4}$", "", g)
        out.append("%s/content/105/%s/%s/1/img/%s.png" % (SITE, a["year"], a["volume"], base))
    return out


def article_images(a, h):
    return site_images(h) if h else derived_images(a)


def site_alts(h):
    out = {}
    for tag in re.findall(r"<img\b[^>]*>", h):
        m = re.search(r'src="(/content/[^"]+/img/[^"]+)"', tag)
        a = re.search(r'alt="([^"]*)"', tag)
        if m:
            out[SITE + m.group(1)] = a.group(1) if a else ""
    return out


def map_figures(figs, simgs, alts, tablelike=lambda u: False):
    """{fig index: site image URL}.  Same count -> by order.  Otherwise (site pages of old
    articles also show tables as images, shifting the g-numbers) match captions against
    the img alt text, then give unmatched figures the remaining caption-less images in order."""
    if len(figs) == len(simgs):
        return {i: u for i, u in enumerate(simgs)}
    out, used = {}, set()
    for i, f in enumerate(figs):
        c = norm(f["caption"])[:60]
        if len(c) < 15:
            continue
        for u in simgs:
            a = norm(htmlmod.unescape(alts.get(u, "")))[:60]
            if u not in used and a and (a.startswith(c[:40]) or c.startswith(a[:40])):
                out[i] = u
                used.add(u)
                break
    rest = [u for u in simgs if u not in used and not alts.get(u)]
    rest.sort(key=lambda u: tablelike(u))  # stable: table-shaped images (wide, short) last
    for i in range(len(figs)):
        if i not in out and rest:
            out[i] = rest.pop(0)
    return out


def fig_num(name):
    m = re.search(r"-g(\d+)\.\w+$", name or "")
    if m:
        return int(m.group(1))
    m = re.search(r"-(\d+)\.\w+$", name or "")
    return int(m.group(1)) if m else None


def image_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return (None, None)


# ----------------------------------------------------------------------------- build

def all_articles():
    """{key: (article, site_html)} for selected PMC articles plus site-only ones."""
    arts = load_pmc()
    sel = select(arts)
    out = {}
    for k, a in sel.items():
        p = os.path.join(RAW, "site", "page_%s.html" % k)
        h = open(p, "rb").read().decode("utf-8", "replace") if os.path.exists(p) else None
        out[k] = (a, h)
    so = os.path.join(RAW, "site_only.json")
    if os.path.exists(so):
        for cat, u, t in json.load(open(so)):
            slug = u.rstrip("/").rsplit("/", 1)[-1][:80]
            xp = os.path.join(RAW, "site", "xml_site-%s.xml" % slug)
            hp = os.path.join(RAW, "site", "page_site-%s.html" % slug)
            if not os.path.exists(xp):
                continue
            try:
                root = ET.parse(xp).getroot()
            except ET.ParseError as e:
                print("  bad site xml", xp, e, file=sys.stderr)
                continue
            a = parse_article(root, "cytojournal.com")
            if not (is_quiz(a) or a["pmcid"] is None):
                continue
            sel1 = select({"x": a})
            if not sel1:
                continue
            h = open(hp, "rb").read().decode("utf-8", "replace")
            a["site_url"] = u
            out["site-" + slug] = (a, h)
    return out


def record_id(a):
    v = a.get("volume") or "x"
    e = re.sub(r"[^0-9A-Za-z]", "", a.get("elocation") or "") or "x"
    return "cj-%s-%s" % (str(v).zfill(2), e.zfill(2))


def fetch_images():
    jobs = []
    for k, (a, h) in sorted(all_articles().items()):
        rid = record_id(a)
        for i, u in enumerate(article_images(a, h), 1):
            ext = os.path.splitext(urllib.parse.urlsplit(u).path)[1].lower() or ".png"
            p = os.path.join(IMG, "%s_%d%s" % (rid, i, ext))
            if not os.path.exists(p):
                jobs.append((u, p))
    print("images to fetch: %d" % len(jobs), flush=True)
    os.makedirs(IMG, exist_ok=True)

    def one(job):
        u, p = job
        st, body, ct = fetch(u)
        if st == 404:
            print("  image 404", u, file=sys.stderr)
            return False
        if st == 200 and ct.startswith("image/"):
            with open(p + ".part", "wb") as f:
                f.write(body)
            os.replace(p + ".part", p)
            return True
        print("  image fail", u, st, ct, file=sys.stderr)
        return False

    with ThreadPoolExecutor(WORKERS) as ex:
        n = sum(1 for ok in ex.map(one, jobs) if ok)
    print("downloaded %d images" % n)


def build():
    cur = json.load(open(CURATION)) if os.path.exists(CURATION) else {}
    su = os.path.join(RAW, "site_urls.json")
    site_urls = json.load(open(su)) if os.path.exists(su) else {}
    recs = []
    seen = set()
    for k, (a, h) in sorted(all_articles().items(), key=lambda kv: (kv[1][0].get("year") or "", kv[0])):
        quiz = is_quiz(a)
        rid = record_id(a)
        if rid in seen:
            rid = rid + "-" + (a["pmcid"] or k)
        seen.add(rid)
        site_url = a.get("site_url") or site_urls.get(k)
        if h and not site_url:
            m = re.search(r'citation_fulltext_html_url" content="([^"]+)', h)
            site_url = m.group(1) if m else None
        pmc_url = "https://pmc.ncbi.nlm.nih.gov/articles/%s/" % a["pmcid"] if a["pmcid"] else None
        figs = [b for b in a["blocks"] if b["t"] == "fig"]
        simgs = article_images(a, h)
        def _path(u):
            ext = os.path.splitext(urllib.parse.urlsplit(u).path)[1].lower() or ".png"
            return os.path.join(OUT, "images/%s_%d%s" % (rid, simgs.index(u) + 1, ext))

        def _tablelike(u):
            w, hh = image_size(_path(u)) if os.path.exists(_path(u)) else (None, None)
            return bool(w and hh and w / hh > 2.2)

        assign = map_figures(figs, simgs, site_alts(h) if h else {}, _tablelike)
        images = []
        for idx, f in enumerate(figs, 1):
            u = assign.get(idx - 1)
            cap = clean((f["label"] + " " + f["caption"]).strip())
            kind = fig_kind(cap)
            img = {"file": None, "original_url": u, "width": None, "height": None,
                   "caption": ("[histology] " + cap) if kind == "histology" else cap, "image_type": kind}
            if a["pmcid"] and f["graphic"]:
                g = f["graphic"] if re.search(r"\.\w{3,4}$", f["graphic"]) else f["graphic"] + ".jpg"
                img["pmc_url"] = "https://pmc.ncbi.nlm.nih.gov/articles/%s/bin/%s" % (a["pmcid"], g)
            if u:
                i_site = simgs.index(u) + 1
                ext = os.path.splitext(urllib.parse.urlsplit(u).path)[1].lower() or ".png"
                rel = "images/%s_%d%s" % (rid, i_site, ext)
                if os.path.exists(os.path.join(OUT, rel)):
                    img["file"] = rel
                    img["width"], img["height"] = image_size(os.path.join(OUT, rel))
            images.append(img)
        used = {i["original_url"] for i in images}
        alts = site_alts(h) if h else {}
        for i_site, u in enumerate(simgs, 1):
            if u in used:
                continue
            # figure shown on cytojournal.com but absent from the PMC XML
            ext = os.path.splitext(urllib.parse.urlsplit(u).path)[1].lower() or ".png"
            rel = "images/%s_%d%s" % (rid, i_site, ext)
            cap = clean(htmlmod.unescape(alts.get(u, ""))) or "Image shown on the cytojournal.com article page without caption (probably a table rendered as an image)"
            kind = fig_kind(cap)
            img = {"file": None, "original_url": u, "width": None, "height": None,
                   "caption": ("[histology] " + cap) if kind == "histology" else cap, "image_type": kind,
                   "note": "on cytojournal.com page only (not in PMC XML); caption from image alt text"}
            if os.path.exists(os.path.join(OUT, rel)):
                img["file"] = rel
                img["width"], img["height"] = image_size(os.path.join(OUT, rel))
            images.append(img)
        allcap = " ".join(i["caption"] for i in images)
        if quiz:
            q = parse_quiz(a)
            history, question = q["history"], q["question"]
            choices = q["choices"]
            ans_dx = q["answer_text"]
            discussion = q["discussion"]
            parse_ok = q["parse_ok"]
            ans_letter = q["answer_letter"]
            ans_raw = q["answer_raw"]
        else:
            history = case_history(a)
            question = None
            choices = []
            ans_dx = dx_from_title(a["title"])
            disc_parts = []
            if a["abstract"]:
                disc_parts.append("ABSTRACT\n" + a["abstract"])
            r = render(a["blocks"])
            if r:
                disc_parts.append(r)
            discussion = "\n\n".join(disc_parts) or None
            parse_ok = True
            ans_letter = ans_raw = None
        lic = a["license_url"]
        if lic:
            lic = lic.replace("http://", "https://").rstrip("/") + "/"
        rec = {
            "id": rid,
            "source": "cytojournal",
            "source_url": site_url or pmc_url or ("https://doi.org/" + a["doi"] if a["doi"] else None),
            "title": a["title"],
            "organ_system": guess_organ(a["title"], history, " ".join(a["keywords"])),
            "reporting_system": None,
            "specimen": guess_specimen((history or "") + " " + a["title"] + " " + allcap),
            "preparation": detect(PREPS, allcap),
            "stain": detect(STAINS, allcap),
            "clinical_history": history,
            "question": question,
            "choices": choices,
            "answer_category": None,
            "answer_diagnosis": ans_dx,
            "discussion": discussion,
            "images": images,
            "credit": "CytoJournal (Cytopathology Foundation), %s. %s%s. %s" % (
                a["year"], ", ".join(a["authors"][:6]), " et al." if len(a["authors"]) > 6 else "",
                ("doi:" + a["doi"]) if a["doi"] else ""),
            "retrieved": TODAY,
            "authors": a["authors"],
            "case_date": a["year"],
            "doi": a["doi"],
            "pmcid": a["pmcid"],
            "pmc_url": pmc_url,
            "license": lic,
            "license_statement": a["license_text"],
            "article_subject": "; ".join(a["subjects"]),
            "keywords": a["keywords"],
            "text_source": "PMC JATS XML via NCBI E-utilities" if a["origin"] == "pmc" else "cytojournal.com JATS XML",
        }
        if not quiz:
            rec["note"] = "case report"
            rec["clinical_history_auto"] = True
            rec["answer_from_title"] = True
        else:
            rec["answer_letter"] = ans_letter
            rec["answer_choice"] = ans_dx
            rec["answer_raw"] = ans_raw
            if not parse_ok:
                rec["parse_warning"] = "answer not located automatically"
        c = cur.get(rid)
        if c:
            for kk, vv in c.items():
                if kk.startswith("_"):
                    continue
                rec[kk] = vv
            if "answer_letter" in c and "answer_choice" not in c and rec.get("choices"):
                i = ord(c["answer_letter"]) - 65
                if 0 <= i < len(rec["choices"]):
                    rec["answer_choice"] = rec["choices"][i]
            rec["curated"] = sorted(k2 for k2 in c if not k2.startswith("_"))
        if c and c.get("_exclude"):
            continue
        recs.append(rec)
    os.makedirs(OUT, exist_ok=True)
    with open(CASES, "w") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    nq = sum(1 for r in recs if r.get("note") != "case report")
    ni = sum(1 for r in recs for i in r["images"] if i["file"])
    print("wrote %d records (%d quiz, %d case reports), %d images on disk" % (len(recs), nq, len(recs) - nq, ni))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("fetch", "all"):
        fetch_pmc()
        fetch_site()
    if cmd in ("images", "all"):
        fetch_images()
    if cmd in ("build", "all"):
        build()
