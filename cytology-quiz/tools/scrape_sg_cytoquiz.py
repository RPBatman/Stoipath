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
