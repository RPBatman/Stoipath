#!/usr/bin/env python3
"""Scrape Society of Cytology Singapore CytoQuiz (CytoPage quiz answers) and the
Cytoweb "Practical Cytopathology" blog (blog.nus.edu.sg/cytoweb): Case of the Month,
CytoQuiz pages, Picture Atlas (thyroid, salivary gland) and the cyto-histologic
correlation case.

Usage (run with `python3 -I`, it parses downloaded HTML):
    python3 -I tools/scrape_sg_cytoquiz.py crawl    # WP REST API: pages + media (cached in raw/)
    python3 -I tools/scrape_sg_cytoquiz.py debug    # print token structure of each page
    python3 -I tools/scrape_sg_cytoquiz.py build    # parse -> cases.jsonl, download full-size images
    python3 -I tools/scrape_sg_cytoquiz.py all

Resumable: API responses cached in data/sg_cytoquiz/raw/, images skipped if present.
Polite: <=2 req/s, browser User-Agent, retries with exponential backoff.
Curated fields (organ, reporting system, category, diagnosis, history, MCQ) come from
tools/sg_cytoquiz_curation.json; everything else is parsed from the pages.
"""
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.parse

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "sg_cytoquiz")
RAW = os.path.join(OUT, "raw")
IMG = os.path.join(OUT, "images")
CASES = os.path.join(OUT, "cases.jsonl")
CURATION = os.path.join(ROOT, "tools", "sg_cytoquiz_curation.json")
API = "https://blog.nus.edu.sg/cytoweb/wp-json/wp/v2"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MIN_INTERVAL = 0.5
TODAY = datetime.date.today().isoformat()

# The Cytoweb "About" page states: "Website contents: Copyright (c) Dept of Pathology, NUH, Singapore
# 2020. This resource is for personal and non-commercial use. No one may modify, copy, save, distribute,
# transmit, display or publish any educational content including images ... without prior written
# permission by the Department of Pathology, National University Hospital, Singapore."
# Per the project brief we therefore record metadata + image URLs only and DO NOT download images.
# (Independently, every /files/ URL 302-redirects to bpb-us-w2.wpmucdn.com, which the proxy refuses.)
# Set SG_CYTOQUIZ_DOWNLOAD=1 only once written permission has been obtained.
DOWNLOAD_IMAGES = os.environ.get("SG_CYTOQUIZ_DOWNLOAD") == "1"
LICENSE = ("Copyright (c) Dept of Pathology, National University Hospital, Singapore. Personal and non-commercial "
           "use only; copying/saving/redistribution of images, text or quizzes requires prior written permission "
           "(blog.nus.edu.sg/cytoweb About page). Images not downloaded.")

_s = requests.Session()
_s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
_last = [0.0]


def fetch(url, tries=6):
    for k in range(tries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _s.get(url, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.RequestException(f"HTTP {r.status_code}")
            return r.status_code, r.content, r.headers
        except requests.RequestException as e:
            if k == tries - 1:
                print(f"[fail] {url}: {e}", file=sys.stderr)
                return None, b"", {}
            time.sleep(2 ** k)


# ---------------------------------------------------------------- crawl
def crawl():
    os.makedirs(RAW, exist_ok=True)
    for kind in ("pages", "media"):
        page = 1
        while True:
            fn = os.path.join(RAW, f"{kind}_{page}.json")
            if not os.path.exists(fn):
                st, body, hdr = fetch(f"{API}/{kind}?per_page=100&page={page}")
                if st != 200:
                    break
                open(fn, "wb").write(body)
                tp = int(hdr.get("X-WP-TotalPages", "1"))
                open(os.path.join(RAW, f"{kind}_totalpages"), "w").write(str(tp))
            tp = int(open(os.path.join(RAW, f"{kind}_totalpages")).read())
            if page >= tp:
                break
            page += 1
    print("pages:", len(load_pages()), "media:", len(load_media()))


def load_pages():
    out = []
    for f in sorted(glob.glob(os.path.join(RAW, "pages_*.json"))):
        out += json.load(open(f))
    return {p["id"]: p for p in out}


def load_media():
    out = []
    for f in sorted(glob.glob(os.path.join(RAW, "media_*.json"))):
        out += json.load(open(f))
    return out


# ---------------------------------------------------------------- tokenizer
BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "figcaption", "div",
         "blockquote", "pre", "dt", "dd", "tr", "ul", "ol", "table", "figure", "br", "hr"}


def ws(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def tokenize(html):
    """Linear token stream: dicts with type text|img|acc_head|video, plus in_acc flag."""
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["style", "script", "noscript"]):
        t.decompose()
    toks, buf = [], []
    state = {"in_acc": False, "acc": None, "li": False}

    def flush():
        txt = ws("".join(buf))
        buf.clear()
        if txt:
            toks.append({"type": "text", "text": txt, "in_acc": state["in_acc"], "acc": state["acc"],
                         "li": state["li"]})

    def walk(node):
        for ch in node.children:
            if isinstance(ch, NavigableString):
                if ch.__class__.__name__ in ("Comment", "Doctype", "ProcessingInstruction"):
                    continue
                buf.append(str(ch))
                continue
            if not isinstance(ch, Tag):
                continue
            cls = ch.get("class") or []
            if ch.name == "a" and re.search(r"\.(jpe?g|png|gif)$", ch.get("href") or "", re.I) and not ch.find("img"):
                flush()
                toks.append({"type": "img", "src": ch.get("href"), "href": ch.get("href"), "srcset": None,
                             "alt": None, "w": None, "h": None, "in_acc": state["in_acc"], "acc": state["acc"],
                             "textlink": True})
                continue
            if ch.name == "img":
                flush()
                a = ch.find_parent("a")
                toks.append({"type": "img", "src": ch.get("src"), "href": a.get("href") if a else None,
                             "srcset": ch.get("srcset"), "alt": ch.get("alt"),
                             "w": ch.get("width"), "h": ch.get("height"),
                             "in_acc": state["in_acc"], "acc": state["acc"]})
                continue
            if ch.name in ("iframe", "video", "source") or "wp-video" in cls:
                flush()
                src = ch.get("src") or ""
                if src:
                    toks.append({"type": "video", "src": src, "in_acc": state["in_acc"], "acc": state["acc"]})
                if ch.name != "iframe":
                    walk(ch)
                continue
            if "wmd-heading" in cls:
                flush()
                state["acc"] = ws(ch.get_text(" "))
                toks.append({"type": "acc_head", "text": state["acc"], "in_acc": True, "acc": state["acc"]})
                continue
            if "wmd-content" in cls:
                flush()
                prev = state["in_acc"]
                state["in_acc"] = True
                walk(ch)
                flush()
                state["in_acc"] = prev
                continue
            if "wmd-accordion" in cls:
                flush()
                walk(ch)
                flush()
                state["acc"] = None
                continue
            if ch.name in BLOCK:
                flush()
                prev_li = state["li"]
                if ch.name == "li":
                    state["li"] = True
                walk(ch)
                flush()
                state["li"] = prev_li
            else:
                walk(ch)
    walk(soup)
    flush()
    return toks


# ---------------------------------------------------------------- images
SIZE_RE = re.compile(r"-\d+x\d+(?=\.(?:jpe?g|png|gif|webp)$)", re.I)
SKIP_IMG = re.compile(r"cytoweb_ig|cytoweb_thyroid|EC-cells\.jpeg", re.I)


def media_index():
    idx = {}
    for m in load_media():
        if not m.get("mime_type", "").startswith("image/"):
            continue
        md = m.get("media_details") or {}
        src = m["source_url"]
        info = {"url": src, "w": md.get("width"), "h": md.get("height")}
        if md.get("original_image") and "-scaled." in src:
            info = {"url": src.rsplit("/", 1)[0] + "/" + md["original_image"], "w": None, "h": None}
        idx[src] = info
        for sz in (md.get("sizes") or {}).values():
            idx.setdefault(sz["source_url"], info)
    return idx


def resolve(tok, idx):
    """Return the URL of the largest version of an <img> the site serves."""
    cands = []
    for u in (tok.get("href"), tok.get("src")):
        if u and re.search(r"\.(jpe?g|png|gif|webp)(\?|$)", u, re.I):
            cands.append(u.split("?")[0])
    if tok.get("srcset"):
        best = max((p.strip().split() for p in tok["srcset"].split(",") if p.strip()),
                   key=lambda x: int(x[1][:-1]) if len(x) > 1 and x[1][:-1].isdigit() else 0)
        cands.append(best[0])
    for u in cands:
        for key in (u, SIZE_RE.sub("", u)):
            if key in idx:
                return idx[key]
    return {"url": SIZE_RE.sub("", cands[0]), "w": None, "h": None} if cands else None


CDN_BLOCKED = {}   # host -> error string, once the proxy refuses it


def download(url, dest_noext):
    """Download url -> dest. blog.nus.edu.sg 302-redirects every /files/ URL to the
    bpb-us-w2.wpmucdn.com CDN; if the proxy refuses that host we stop trying (no workaround).
    Returns (dest, w, h, cdn_url, ok)."""
    ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower() or ".jpg"
    dest = dest_noext + ext
    cdn = None
    if not os.path.exists(dest):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _s.get(url, timeout=60, allow_redirects=False)
        except requests.RequestException as e:
            print(f"[img fail] {url}: {e}", file=sys.stderr)
            return dest, None, None, None, False
        target = url
        if r.status_code in (301, 302, 303, 307, 308):
            cdn = target = urllib.parse.urljoin(url, r.headers.get("Location", ""))
            host = urllib.parse.urlsplit(target).hostname
            if host in CDN_BLOCKED:
                return dest, None, None, cdn, False
            try:
                r = _s.get(target, timeout=60)
            except requests.RequestException as e:
                CDN_BLOCKED[host] = str(e)[:200]
                print(f"[blocked] {host}: {e}", file=sys.stderr)
                return dest, None, None, cdn, False
        if r.status_code != 200 or len(r.content) < 500 or not r.headers.get("content-type", "").startswith("image"):
            print(f"[img fail] HTTP {r.status_code} {target}", file=sys.stderr)
            return dest, None, None, cdn, False
        open(dest, "wb").write(r.content)
    from PIL import Image
    with Image.open(dest) as im:
        w, h = im.size
    return dest, w, h, cdn, True


# ---------------------------------------------------------------- text helpers
NAV = re.compile(r"^(←|Back to|To Talking|To Cytopreparation|Unknown Case \d|\d{4} Cases$)|→$", re.I)
CREDIT = re.compile(r"^\(?\s*(Case writer|Case contributed by|Quiz written by)\s*:?\s*(.*?)\)?$", re.I)
CAPTION = re.compile(r"^(Figure|Fig\.|Image\b|Cytology \d|Histology \d|Case [A-D]\b|[A-D]\s*[-–:)]|Upper row|"
                     r"H&E|Inhibin|SSTR2|PAS)|\b(Pap|Papanicolaou|Diff[- ]?Quik|DQ|Hemacolou?r|HC|H&E|"
                     r"immunoperoxidase|\d+x)\b", re.I)


def section_text(toks):
    out = []
    for t in toks:
        if t["type"] != "text":
            continue
        out.append(("- " if t["li"] else "") + t["text"])
    return "\n".join(out)


def caption_for(toks, i, section=None, answer=False):
    """Short caption from an adjacent text token; section label prepended for answer images."""
    cap = None
    for j in (i - 1, i + 1):
        if 0 <= j < len(toks) and toks[j]["type"] == "text" and len(toks[j]["text"]) < 450 \
                and toks[j]["in_acc"] == toks[i]["in_acc"] and CAPTION.search(toks[j]["text"]) \
                and not NAV.search(toks[j]["text"]) and not toks[j]["text"].lower().startswith(("answer", "question")):
            cap = toks[j]["text"]
            break
    if cap is None and answer:
        j = i + 1
        if j < len(toks) and toks[j]["type"] == "text" and len(toks[j]["text"]) < 300 and toks[j]["in_acc"]:
            cap = toks[j]["text"]
    parts = []
    if answer:
        parts.append(f"[answer image{': ' + section if section else ''}]")
    if cap:
        parts.append(cap)
    c = " ".join(parts) or None
    if c and (re.search(r"histolog|resection", section or "", re.I) or re.match(r"Histolog", cap or "", re.I)) and \
            not re.search(r"cell block", section or "", re.I):
        c = "histology: " + c
    return c


def collect_images(toks, idx, cid, phase_filter=None, section_of=None):
    imgs, seen = [], set()
    for i, t in enumerate(toks):
        if t["type"] != "img" or not t.get("src") or SKIP_IMG.search(t["src"]):
            continue
        info = resolve(t, idx)
        url = info and info["url"]
        if not url or url in seen or "blog.nus.edu.sg" not in url:
            continue
        seen.add(url)
        answer = bool(t["in_acc"]) and "clinical history" not in (t.get("acc") or "").lower()
        sec = t.get("acc") if answer else None
        if sec and sec.startswith("+"):
            sec = sec.lstrip("+ ").strip()
        imgs.append({"original_url": url, "caption": caption_for(toks, i, sec, answer),
                     "phase": "answer" if answer else "question", "_w": info["w"], "_h": info["h"]})
    # download
    out = []
    for n, im in enumerate(imgs, 1):
        if not DOWNLOAD_IMAGES:
            out.append({"file": None, "original_url": im["original_url"], "width": im["_w"], "height": im["_h"],
                        "caption": im["caption"], "phase": im["phase"], "downloaded": False})
            continue
        dest, w, h, cdn, ok = download(im["original_url"], os.path.join(IMG, f"{cid}_{n}"))
        rec = {"file": os.path.relpath(dest, OUT) if ok else None, "original_url": im["original_url"],
               "width": w or im["_w"], "height": h or im["_h"], "caption": im["caption"], "phase": im["phase"],
               "downloaded": ok}
        if cdn:
            rec["cdn_url"] = cdn
        out.append(rec)
    return out


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}
CREDIT_BASE = ("Cytoweb – Practical Cytopathology (blog.nus.edu.sg/cytoweb), Cytopathology Team, Dept of Pathology, "
               "National University Hospital, Singapore (content developers: Bridget Wong, Zhen Qin Tan, Gaik Lan Lim, "
               "Noel Chia, Min En Nga)")


def title_of(p):
    return ws(BeautifulSoup(p["title"]["rendered"], "html.parser").get_text())


def split_credits(toks):
    authors, rest = [], []
    for t in toks:
        if t["type"] == "text":
            m = CREDIT.match(t["text"])
            if m:
                authors.append((m.group(1).capitalize(), m.group(2).strip()))
                continue
            if NAV.search(t["text"]) or t["text"] in ("Back to top of page",):
                continue
        rest.append(t)
    return authors, rest


# ---------------------------------------------------------------- builders
def build_cotm(pid, p, cur, idx):
    title = title_of(p)
    m = re.match(r"(\w+) (\d{4}):\s*(.*)", title)
    mon, year, short = MONTHS[m.group(1).lower()], int(m.group(2)), m.group(3)
    cid = f"sgcq-cotm-{year}-{mon:02d}"
    toks = tokenize(p["content"]["rendered"])
    authors, toks = split_credits(toks)
    first_acc = next((i for i, t in enumerate(toks) if t["type"] == "acc_head"), len(toks))
    hist, question, disc = [], [], []
    for t in toks[:first_acc]:
        if t["type"] != "text":
            continue
        txt = re.sub(r"^Clinical history\s*:?\s*", "", t["text"], flags=re.I).strip(" :")
        if not txt or re.fullmatch(r"[\w ]{1,25}:", t["text"]) or "youtube" in txt or txt.startswith("http"):
            continue
        # move trailing questions into `question`
        sents = re.split(r"(?<=[.?!])\s+", txt)
        for s in sents:
            (question if s.endswith("?") else hist).append(s)
    # accordion sections
    secs, cur_sec = [], None
    for t in toks[first_acc:]:
        if t["type"] == "acc_head":
            cur_sec = [t["text"], []]
            secs.append(cur_sec)
        elif t["in_acc"] and cur_sec is not None:
            cur_sec[1].append(t)
        elif t["type"] == "text":
            secs.append(["", [t]])
    for head, ts in secs:
        body = section_text(ts)
        if not body:
            continue
        if "clinical history" in head.lower():
            hist.append(body.replace("\n", " "))
            continue
        if head and body.lstrip("- ").rstrip(":").lower() .startswith(head.rstrip(":").lower()):
            body = body.split("\n", 1)[1] if "\n" in body else ""
        disc.append((head + ":\n" if head else "") + body)
    imgs = collect_images(toks, idx, cid)
    names = [a[1] for a in authors]
    rec = {
        "id": cid, "source": "sg_cytoquiz", "source_url": p["link"],
        "title": f"Cytoweb Case of the Month, {title}",
        "case_date": f"{year}-{mon:02d}",
        "organ_system": cur["organ_system"], "reporting_system": cur["reporting_system"],
        "specimen": cur.get("specimen"), "preparation": cur.get("preparation"), "stain": cur.get("stain"),
        "clinical_history": " ".join(hist) or None,
        "question": " ".join(question) or "What is your diagnosis?",
        "choices": [],
        "answer_category": cur.get("answer_category"), "answer_diagnosis": cur["answer_diagnosis"],
        "discussion": "\n\n".join(disc) or None,
        "images": imgs,
        "authors": names,
        "credit": CREDIT_BASE + (" – " + "; ".join(f"{a[0]}: {a[1]}" for a in authors) if authors else ""),
        "series": "Cytoweb Case of the Month",
        "video_urls": sorted({t["src"].split("?")[0] for t in toks if t["type"] == "video"}),
        "license": LICENSE,
        "retrieved": TODAY,
    }
    if short:
        rec["teaser_title"] = short
    return [rec]


def build_quiz(pid, p, cur, idx):
    m = re.search(r"(\w+) (\d{4})", cur["issue"])
    mon, year = MONTHS[m.group(1).lower()], int(m.group(2))
    cid = f"sgcq-quiz-{year}-{mon:02d}"
    toks = tokenize(p["content"]["rendered"])
    authors, toks = split_credits(toks)
    disc = section_text([t for t in toks if t["in_acc"]])
    imgs = collect_images(toks, idx, cid)
    names = [a[1] for a in authors]
    return [{
        "id": cid, "source": "sg_cytoquiz", "source_url": p["link"],
        "title": f"Society of Cytology Singapore CytoQuiz, {cur['issue']}",
        "case_date": f"{year}-{mon:02d}",
        "organ_system": cur["organ_system"], "reporting_system": cur["reporting_system"],
        "specimen": cur.get("specimen"), "preparation": None, "stain": None,
        "clinical_history": cur["clinical_history"], "question": cur["question"], "choices": cur["choices"],
        "answer_category": cur.get("answer_category"), "answer_diagnosis": cur["answer_diagnosis"],
        "discussion": disc or None, "images": imgs, "authors": names,
        "credit": "Society of Cytology Singapore, CytoQuiz (CytoPage newsletter); answers published on Cytoweb "
                  "(blog.nus.edu.sg/cytoweb)" + (" – quiz by " + "; ".join(names) if names else ""),
        "series": "SSC CytoQuiz (CytoPage)", "license": LICENSE, "retrieved": TODAY,
    }]


def build_atlas(pid, p, cur, idx):
    organ = cur["organ_system"]
    slug = "thyroid" if organ == "Thyroid" else "salivary"
    toks = tokenize(p["content"]["rendered"])
    _, toks = split_credits(toks)
    cases, section, curcase = [], None, None
    for t in toks:
        if t["type"] == "text" and not t["in_acc"]:
            if t["text"] in cur["sections"]:
                section = t["text"]
                continue
            mm = re.fullmatch(r"Case (\d+)", t["text"])
            if mm:
                curcase = {"n": int(mm.group(1)), "section": section, "toks": []}
                cases.append(curcase)
                continue
        if curcase is not None:
            curcase["toks"].append(t)
    out = []
    for c in cases:
        cid = f"sgcq-atlas-{slug}-{c['n']:02d}"
        texts = [t for t in c["toks"] if t["type"] == "text" and t["in_acc"]]
        texts = [t for t in texts if not re.fullmatch(r"_+", t["text"])]
        dx_line = texts[0]["text"] if texts else None
        dx = dx_line.split(";", 1)[1].strip() if dx_line and ";" in dx_line else dx_line
        imgs = collect_images(c["toks"], idx, cid)
        for im in imgs:
            if im["phase"] == "answer":
                im["caption"] = "[answer image: annotated] " + (dx or "")
        out.append({
            "id": cid, "source": "sg_cytoquiz", "source_url": p["link"],
            "title": f"Cytoweb Picture Atlas – {organ} FNA, case {c['n']}",
            "case_date": None, "organ_system": organ, "reporting_system": cur["reporting_system"],
            "specimen": cur["specimen"], "preparation": None, "stain": None,
            "clinical_history": None,
            "question": "Classical case: check your impression against the annotated pictures (what is the diagnosis / category?)",
            "choices": [],
            "answer_category": cur["sections"].get(c["section"]), "answer_diagnosis": dx,
            "discussion": "\n".join(("- " if t["li"] else "") + t["text"] for t in texts[1:]) or None,
            "images": imgs, "authors": [],
            "credit": CREDIT_BASE + " – Picture Atlas (mirrors NUS PathWeb cytopathology picture atlas)",
            "series": "Cytoweb Picture Atlas", "license": LICENSE, "retrieved": TODAY,
            "note": "Images with phase=answer are the annotated versions (labels reveal the diagnosis); show only after answering.",
        })
    return out


def build():
    os.makedirs(IMG, exist_ok=True)
    pages = load_pages()
    idx = media_index()
    cur = json.load(open(CURATION))
    recs = []
    for kind, fn in (("quiz", build_quiz), ("cotm", build_cotm), ("atlas", build_atlas)):
        for pid, c in cur[kind].items():
            recs += fn(int(pid), pages[int(pid)], c, idx)
    with open(CASES, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    n_img = sum(len(r["images"]) for r in recs)
    n_ok = sum(im["downloaded"] for r in recs for im in r["images"])
    if not DOWNLOAD_IMAGES:
        print("Image download disabled (site copyright: written permission required).")
    print(f"{len(recs)} cases, {n_img} images ({n_ok} downloaded) -> {CASES}")
    if CDN_BLOCKED:
        print("BLOCKED image hosts:", CDN_BLOCKED)


def debug(ids=None):
    pages = load_pages()
    for pid, p in sorted(pages.items()):
        if ids and pid not in ids:
            continue
        print(f"######## {pid} {p['link']} | {p['title']['rendered']}")
        for t in tokenize(p["content"]["rendered"]):
            flag = "A" if t["in_acc"] else "-"
            if t["type"] == "img":
                print(f"  {flag} IMG {t['src']} href={t['href']}")
            elif t["type"] == "text":
                print(f"  {flag} {'LI ' if t['li'] else ''}{t['text'][:150]}")
            else:
                print(f"  {flag} {t['type'].upper()} {t.get('text') or t.get('src')}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("crawl", "all"):
        crawl()
    if cmd == "debug":
        debug({int(x) for x in sys.argv[2:]} or None)
    if cmd in ("build", "all"):
        build()
