#!/usr/bin/env python3
"""USC Cytopathology Fellowship "Case of the Week/Month" posts (sites.usc.edu/cytopath).

Uses the public WordPress REST API (posts + pages). Images: the original upload is
resolved via /wp-json/wp/v2/media/<id> (source_url), falling back to stripping -WxH.
Narrative case reports: the title is the diagnosis, so it only goes to answer_diagnosis.
Usage:  python3 -I tools/scrape_usc_cotm.py [crawl|images|build|all]
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scrape_common import (ROOT, cached_get, download_image, image_size, clean, block_text,
                            wp_original_candidates)
from bs4 import BeautifulSoup, Tag

KEY, PREFIX = "usc_cotm", "usc"
API = "https://sites.usc.edu/cytopath/wp-json/wp/v2"
OUT = os.path.join(ROOT, "data", KEY)
RAW = os.path.join(OUT, "_raw")
IMG = os.path.join(OUT, "images")
CREDIT = ("USC Keck School of Medicine Cytopathology Fellowship, Case of the Month "
          "(sites.usc.edu/cytopath)")
# pages that only duplicate a post (same case) - skipped; the longest version is kept
DUP_PAGES = {3111: 3129, 2010: 3129, 2550: 2553}


def load(name):
    with open(os.path.join(RAW, name), encoding="utf-8") as f:
        return json.load(f)


def crawl():
    cached_get(API + "/posts?per_page=100", RAW, name="posts.json")
    cached_get(API + "/pages?per_page=100", RAW, name="pages.json")
    posts = load("posts.json")
    print("posts:", len(posts))
    for p in posts + [pg for pg in load("pages.json") if pg["id"] in DUP_PAGES]:
        for mid in re.findall(r"wp-image-(\d+)", p["content"]["rendered"]):
            cached_get(API + "/media/%s" % mid, RAW, name="media-%s.json" % mid)


def items():
    """(id, link, title, date, html) for every case; duplicate pages replace their post if longer."""
    posts = {p["id"]: p for p in load("posts.json")}
    pages = {p["id"]: p for p in load("pages.json")}
    for pid, post_id in DUP_PAGES.items():
        pg, po = pages.get(pid), posts.get(post_id)
        if pg and po and len(pg["content"]["rendered"]) > len(po["content"]["rendered"]) * 1.2:
            po = dict(po)
            po["content"] = pg["content"]
            po["alt_link"] = pg["link"]
            posts[post_id] = po
    out = []
    for p in sorted(posts.values(), key=lambda x: x["date"]):
        title = clean(BeautifulSoup(p["title"]["rendered"], "html.parser").get_text(" "))
        raw = BeautifulSoup(p["title"]["rendered"], "html.parser").get_text(" ").replace("\u00a0", " ")
        out.append({"id": p["id"], "link": p["link"], "alt_link": p.get("alt_link"), "title": title, "raw_title": raw,
                    "date": p["date"][:10], "html": p["content"]["rendered"]})
    return out


def media_original(mid):
    path = os.path.join(RAW, "media-%s.json" % mid)
    if not os.path.exists(path):
        return None
    try:
        m = load("media-%s.json" % mid)
    except Exception:
        return None
    return m.get("source_url")


def media_meta(mid):
    if not mid or not os.path.exists(os.path.join(RAW, "media-%s.json" % mid)):
        return None
    try:
        m = load("media-%s.json" % mid)
        d = m.get("media_details") or {}
        return {"width": d.get("width"), "height": d.get("height")}
    except Exception:
        return None


def image_list(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for img in soup.find_all("img"):
        m = re.search(r"wp-image-(\d+)", " ".join(img.get("class") or []))
        orig = media_original(m.group(1)) if m else None
        cands = []
        if orig:
            cands.append(orig)
        a = img.find_parent("a")
        if a and re.search(r"\.(jpe?g|png|gif)$", a.get("href", ""), re.I):
            cands += wp_original_candidates(a["href"])
        srcset = img.get("srcset")
        if srcset:
            best = max(((int(w), u) for u, w in re.findall(r"(\S+)\s+(\d+)w", srcset)), default=None)
            if best:
                cands += wp_original_candidates(best[1])
        cands += wp_original_candidates(img["src"])
        cands = list(dict.fromkeys(c for c in cands if c))
        # caption: figcaption, else the next paragraph if it starts with "Fig"
        cap = None
        fig = img.find_parent("figure")
        if fig and fig.find("figcaption"):
            cap = clean(fig.find("figcaption").get_text(" ", strip=True))
        else:
            nxt = (fig or img).find_next(["p", "figure"])
            if nxt is not None and nxt.name == "p" and re.match(r"\s*fig", nxt.get_text(), re.I):
                cap = clean(nxt.get_text(" ", strip=True))
        out.append({"cands": cands, "caption": cap, "media_id": m.group(1) if m else None})
    return out


def images():
    for it in items():
        for k, im in enumerate(image_list(it["html"]), 1):
            dest = os.path.join(IMG, "%s-%d_%d" % (PREFIX, it["id"], k))
            got = None
            for c in im["cands"]:
                got = download_image(c, dest, referer=it["link"])
                if got:
                    im["url"] = c
                    break
            if not got:
                print("  missing", it["id"], im["cands"][:1])


def find_image(d):
    for ext in (".jpg", ".png", ".gif", ".tif", ".webp", ".jpeg"):
        if os.path.exists(d + ext):
            return d + ext
    return None


AUTHOR_RE = re.compile(r"\b(M\.?D\.?|D\.?O\.?|MPH|MSPH|PhD)\b")
HIST_HEAD = re.compile(r"^\s*(clinical\s+(history|summary|information|presentation)|history)\s*:?\s*", re.I)
STOP_HEAD = re.compile(r"^\s*(cytolog|cytopatholog|microscop|smear|diff[- ]?qui|pap\b|on diff|on pap|cell ?block|"
                       r"finding|description|discussion|diagnos|final|h&e|immuno|ancillary|positive stains|"
                       r"molecular|initial work|fig|image|ebus-guided|the (diff|pap|smears|aspirate|fna)|"
                       r"(fna|fine[- ]needle)[^.]{0,60}(showed|revealed|demonstrat))", re.I)


def split_title(t, raw=None):
    if raw:
        parts = re.split(r"\s{3,}", raw.strip(), maxsplit=1)
        if len(parts) == 2 and AUTHOR_RE.search(parts[1]):
            dx0, au0 = split_title(parts[0])
            return dx0, clean(" ".join(x for x in (au0, parts[1]) if x))
    t = re.sub(r"\s+", " ", t.replace(" ", " ")).strip()
    raw = t
    m = re.match(r"^(.*?)(?::|\s(?=(?:Dr\.?\s)?[A-Z][a-zA-Z.\-]+(?:\s[A-Z]\.)?\s[A-Z][a-zA-Z\-]+,?\s*(?:MD|M\.D|DO)\b)|"
                 r",\s(?=[A-Z][A-Za-z.\-]+\s[A-Z][A-Za-z.\-]+,\s*(?:MD|M\.D)))", t)
    dx = m.group(1) if m else t
    dx = dx.strip(" .,:")
    authors = clean(raw[len(m.group(0)):]) if m else None
    if dx.isupper():
        dx = dx.capitalize()
    return dx, authors


def blocks(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for el in soup.find_all(["p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "figcaption", "td", "th"]):
        if el.find(["p", "li"]):
            continue
        t = clean(el.get_text(" ", strip=True))
        has_img = el.find("img") is not None or (el.find_parent("figure") is not None)
        out.append({"text": t, "img": has_img or el.find("img") is not None,
                    "caption": el.name == "figcaption"})
    return out


def build():
    today = datetime.date.today().isoformat()
    recs = []
    blocked_imgs = [0]
    for it in items():
        rec_note = []
        dx, title_authors = split_title(it["title"], it.get("raw_title"))
        bl = blocks(it["html"])
        # authors line: first non-empty block if it looks like names + degrees
        authors = title_authors
        start = 0
        for i, b in enumerate(bl):
            if not b["text"]:
                continue
            if (AUTHOR_RE.search(b["text"]) or (len(b["text"]) < 80 and "," in b["text"] and
                                                not re.search(r"\d|:", b["text"]))) \
                    and len(b["text"]) < 120 and not re.search(r"year|old|present|history", b["text"], re.I):
                authors = authors or b["text"]
                start = i + 1
            break
        hist, rest, in_hist, done = [], [], False, False
        for b in bl[start:]:
            t = b["text"]
            if b["img"] and not t:
                done = True
                continue
            if not t:
                continue
            if b["caption"]:
                continue
            if not done:
                if HIST_HEAD.match(t):
                    in_hist = True
                    t2 = HIST_HEAD.sub("", t, count=1).strip()
                    if t2:
                        hist.append(t2)
                    continue
                if STOP_HEAD.match(t) or b["img"]:
                    done = True
                    rest.append(t)
                    continue
                hist.append(t)
            else:
                rest.append(t)
        history = clean("\n".join(hist))
        if history and len(history) > 1500:  # long free text: keep first paragraph(s) only
            keep, n = [], 0
            for h in hist:
                keep.append(h)
                n += len(h)
                if n > 600:
                    rest = hist[len(keep):] + rest
                    break
            history = clean("\n".join(keep))
        final_dx = None
        for i, t in enumerate(rest):
            m = re.match(r"^\s*(final\s+(cytologic\s+)?diagnosis|diagnosis)\s*:?\s*(.*)$", t, re.I)
            if m:
                final_dx = clean(m.group(3)) or (rest[i + 1] if i + 1 < len(rest) else None)
                if final_dx and len(final_dx) > 150:
                    final_dx = None
                break
        imgs = []
        for k, im in enumerate(image_list(it["html"]), 1):
            f = find_image(os.path.join(IMG, "%s-%d_%d" % (PREFIX, it["id"], k)))
            w = h = None
            if f:
                w, h = image_size(f)
            else:
                blocked_imgs[0] += 1
            cap = im["caption"]
            if cap and re.search(r"resect|surgical|excision|histolog|biops|lobectomy|whipple", cap, re.I) \
                    and not re.search(r"cell ?block", cap, re.I):
                cap = "histology: " + cap
            meta = media_meta(im.get("media_id"))
            if not f and meta:
                w, h = meta.get("width"), meta.get("height")
            imgs.append({"file": os.path.relpath(f, OUT) if f else None,
                         "original_url": im["cands"][0] if im["cands"] else None,
                         "width": w, "height": h, "caption": cap})
        if any(i["file"] is None for i in imgs):
            rec_note.append("image files not downloaded: CDN host bpb-us-w1.wpmucdn.com refused by proxy "
                            "(width/height from WordPress media metadata)")
        stain = None
        txt_all = " ".join(b["text"] or "" for b in bl)
        stains = [s for s, rx in (("Diff-Quik", r"diff[- ]?qui"), ("Papanicolaou", r"\bpap\b|papanicolaou"),
                                  ("H&E", r"h&e|h&amp;e")) if re.search(rx, txt_all, re.I)]
        stain = ", ".join(stains) or None
        rec = {
            "id": "%s-%d" % (PREFIX, it["id"]),
            "source": KEY,
            "source_url": it["link"],
            "title": it["title"],
            "case_date": it["date"],
            "organ_system": None,
            "reporting_system": None,
            "specimen": None,
            "preparation": "cell block" if re.search(r"cell ?block", txt_all, re.I) else None,
            "stain": stain,
            "clinical_history": history,
            "question": None,
            "answer_category": None,
            "answer_diagnosis": final_dx or dx,
            "discussion": clean("\n".join(rest)),
            "images": imgs,
            "authors": authors,
            "credit": CREDIT + ((". " + authors) if authors else ""),
            "retrieved": today,
        }
        if it.get("alt_link"):
            rec["alt_url"] = it["alt_link"]
        if final_dx and final_dx != dx:
            rec["title_diagnosis"] = dx
        words = [w for w in re.findall(r"[a-z]{6,}", dx.lower())
                 if w not in ("carcinoma", "metastatic", "malignant", "tumor", "neoplasm", "masquerading",
                              "presenting", "mimicking", "always", "urothelial", "nodule", "thyroid", "pancreas",
                              "parotid", "abdominal")]
        leak = sorted(set(w for w in words if w in (history or "").lower()))
        if leak:
            rec_note.append("clinical history mentions diagnosis term(s): " + ", ".join(leak))
        if rec_note:
            rec["note"] = "; ".join(rec_note)
        recs.append(rec)
    with open(os.path.join(OUT, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases,", sum(len(r["images"]) for r in recs), "images (",
          blocked_imgs[0], "not downloaded)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(IMG, exist_ok=True)
    if cmd in ("crawl", "all"):
        crawl()
    if cmd in ("images", "all"):
        images()
    if cmd in ("build", "all"):
        build()
