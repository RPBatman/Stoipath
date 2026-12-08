#!/usr/bin/env python3
"""Scrape the International Academy of Cytology "IAC CytoQuiz" (www.cytology-iac.org).

Usage (run with `python3 -I` since it parses downloaded HTML):
    python3 -I tools/scrape_iac.py            # crawl + images + build (resumable)

What exists on the site (Dec 2026):
  * IAC CytoQuiz (2026-): ~24 MCQ cases. The list comes from the data-quiz-items
    attribute on /welcome-to-the-iac-quiz-cases/; each case is rendered by
    admin-ajax.php?action=iac_load_quiz_modal&question_id=<id> (history, question,
    4 choices with the correct one flagged data-choice="1", answer statistics,
    reference, 2-4 images with WordPress srcset).
  * Legacy monthly quizzes /blog/quizzes/<month>-<year>/ (2010-2018, 65 posts):
    the pages still exist but are empty shells (no images, no text) - nothing to
    capture. Recorded in data/iac/_raw/legacy_quizzes.json for the report.
  * Webinars / Cells in Session / virtual slides: members-only -> skipped.

Resumable: raw responses cached in data/iac/_raw/, images in data/iac/images/.
Polite: <=2 req/s, browser User-Agent, retries with exponential backoff.
"""
import datetime
import html as htmlmod
import json
import os
import re
import sys
import time
import urllib.parse

import requests
from bs4 import BeautifulSoup
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "iac")
RAW = os.path.join(OUT, "_raw")
IMG = os.path.join(OUT, "images")
CASES = os.path.join(OUT, "cases.jsonl")
BASE = "https://www.cytology-iac.org"
WELCOME = BASE + "/welcome-to-the-iac-quiz-cases/"
MODAL = BASE + "/wp-admin/admin-ajax.php?action=iac_load_quiz_modal&question_id=%d&quiz_modal=1"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MIN_INTERVAL = 0.5

_s = requests.Session()
_s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
_last = [0.0]

CATEGORY_ORGAN = {
    "breast": "Breast", "effusions": "Serous effusion",
    "gastrointestinal-tract": "Gastrointestinal", "gynecology": "Gynecologic",
    "lung": "Lung", "lymph-node": "Lymph node", "salivary-gland": "Salivary",
    "thyroid": "Thyroid", "urinary-tract": "Urine",
}


def fetch(url, tries=6, method="GET"):
    delay = 2.0
    for attempt in range(tries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _s.request(method, url, timeout=60, allow_redirects=True)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            return r
        except requests.RequestException as e:
            print("  retry %d %s: %s" % (attempt + 1, url, e), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("giving up on " + url)


def cached(url, name):
    path = os.path.join(RAW, name)
    if os.path.exists(path):
        return open(path, encoding="utf-8").read()
    r = fetch(url)
    r.raise_for_status()
    with open(path, "w", encoding="utf-8") as f:
        f.write(r.text)
    return r.text


def clean(t):
    t = htmlmod.unescape(t or "")
    return re.sub(r"\s+", " ", t).strip() or None


def largest_src(img):
    """Return the largest URL offered by an <img> (srcset max, then un-suffixed original)."""
    cands = []
    for part in (img.get("srcset") or "").split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w"):
            cands.append((int(bits[1][:-1]), bits[0]))
    if img.get("src"):
        cands.append((int(img.get("width") or 0), img["src"]))
    cands.sort(reverse=True)
    best = cands[0][1]
    # WordPress: foo-1024x768.jpg / foo-scaled.jpg -> foo.jpg (the uploaded original)
    # (uploads larger than 2560 px are stored as foo-scaled.jpg by WordPress)
    orig = re.sub(r"-(\d+x\d+|scaled)(\.\w+)$", r"\2", best)
    stem, ext = os.path.splitext(orig)
    for cand in (orig, stem + "-scaled" + ext):
        if cand == best:
            continue
        try:
            r = fetch(cand, method="HEAD")
        except RuntimeError:
            continue
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return cand
    return best


def download(url, dest):
    if not os.path.exists(dest):
        r = fetch(url)
        r.raise_for_status()
        with open(dest + ".part", "wb") as f:
            f.write(r.content)
        os.replace(dest + ".part", dest)
    with Image.open(dest) as im:
        return im.size


def parse_modal(text):
    s = BeautifulSoup(text, "html.parser")
    root = s.find(class_="iac-quiz-modal-content")
    d = {
        "title": clean(root.get("data-question-title")),
        "author": clean(root.get("data-author-name")),
        "author_institutes": clean(root.get("data-author-institutes")),
    }
    desc = s.find(class_="quiz-modal__case-description")
    d["history"] = clean(desc.get_text(" ")) if desc else None
    # images
    imgs = []
    for fig in s.select(".quiz-modal__images figure"):
        im = fig.find("img")
        if not im:
            continue
        cap = fig.find("figcaption")
        imgs.append({"img": im, "caption": clean(cap.get_text(" ")) if cap else None})
    d["imgs"] = imgs
    # full text, used to find headings (references / discussion / question)
    form = s.find("form", class_="quiz-modal__form")
    choices, correct = [], None
    if form:
        for inp in form.find_all("input", attrs={"name": "choice"}):
            lab = form.find("label", attrs={"for": inp.get("id")})
            if lab is None:
                lab = inp.find_parent(class_="form-check")
            txt = clean(lab.get_text(" ")) if lab else None
            choices.append(txt)
            if inp.get("data-choice") == "1":
                correct = txt
    d["choices"], d["correct"] = choices, correct
    # question prompt: heading immediately before the form / choices
    q = None
    if form and form.find("h5"):
        q = clean(form.find("h5").get_text(" "))
    d["question_prompt"] = q
    # answer statistics
    stats = {}
    full = s.get_text("\n")
    m = re.search(r"Answer statistics:(.*?)Next Question\?", full, re.S)
    if m:
        lines = [l.strip() for l in m.group(1).split("\n") if l.strip()]
        for a, b in zip(lines[::2], lines[1::2]):
            stats[a] = b
    d["stats"] = stats
    # references + discussion blocks (headings inside the case container)
    d["references"], d["discussion"] = None, None
    for h in s.find_all(["h4", "h5", "h6", "strong"]):
        ht = clean(h.get_text(" ")) or ""
        if re.match(r"(Literature )?References?", ht, re.I) or re.match(r"Discussion", ht, re.I):
            parts = []
            for sib in h.find_next_siblings():
                if sib.name in ("h4", "h5", "h6"):
                    break
                parts.append(clean(sib.get_text(" ")) or "")
            if not parts and h.parent is not None:
                parts = [clean(h.parent.get_text(" ").replace(h.get_text(" "), "", 1)) or ""]
            val = " ".join(p for p in parts if p) or None
            key = "references" if ht.lower().startswith(("lit", "ref")) else "discussion"
            if val and not d[key]:
                d[key] = val
    return d


def main():
    for p in (RAW, IMG):
        os.makedirs(p, exist_ok=True)
    today = datetime.date.today().isoformat()

    welcome = cached(WELCOME, "welcome.html")
    ws = BeautifulSoup(welcome, "html.parser")
    items = json.loads(ws.find(attrs={"data-quiz-items": True})["data-quiz-items"])
    print("CytoQuiz items:", len(items))

    # also cross-check the questions sitemap for unlisted questions
    sm = cached(BASE + "/wp-sitemap-posts-questions-1.xml", "sitemap_questions.xml")
    sm_urls = re.findall(r"<loc>([^<]+)</loc>", sm)
    listed = {i["url"].rstrip("/") for i in items}
    extra = [u for u in sm_urls if u.rstrip("/") not in listed]
    if extra:
        print("WARNING questions in sitemap but not in quiz list:", extra)

    # legacy monthly quizzes: record that they are empty
    smq = cached(BASE + "/wp-sitemap-posts-quizzes-1.xml", "sitemap_quizzes.xml")
    legacy = []
    for u in re.findall(r"<loc>([^<]+)</loc>", smq):
        slug = u.rstrip("/").rsplit("/", 1)[-1]
        h = cached(u, "legacy_" + slug + ".html")
        c = BeautifulSoup(h, "html.parser").find(id="question_content")
        txt = clean(c.get_text(" ")) if c else ""
        legacy.append({"url": u, "text": txt, "images": len(c.find_all("img")) if c else 0})
    with open(os.path.join(RAW, "legacy_quizzes.json"), "w") as f:
        json.dump(legacy, f, indent=1)
    print("legacy quizzes:", len(legacy), "with content:",
          sum(1 for l in legacy if l["images"] or len(l["text"] or "") > 40))

    recs = []
    for it in items:
        qid = it["id"]
        page = cached(it["url"], "q_%d.html" % qid)
        cat = re.search(r"question_category-([a-z0-9-]+)", page)
        cat = cat.group(1) if cat else None
        modal = cached(MODAL % qid, "modal_%d.html" % qid)
        d = parse_modal(modal)
        num = re.match(r"Q\s*(\d+)", it["title"])
        num = int(num.group(1)) if num else it["index"] + 1
        rid = "iac-cq%02d" % num
        images = []
        for k, im in enumerate(d["imgs"], 1):
            url = largest_src(im["img"])
            ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower() or ".jpg"
            fn = "images/%s_%d%s" % (rid, k, ext)
            w, h = download(url, os.path.join(OUT, fn))
            images.append({"file": fn, "original_url": url, "width": w, "height": h,
                           "caption": im["caption"]})
        hist = d["history"]
        question = None
        # the description usually ends with the question sentence ("Which ...?")
        if hist:
            m = re.search(r"([^.?:]*[?:])\s*$", hist)
            if m:
                question = clean(m.group(1))
                hist = hist[:m.start()].strip() or None
        if not question:
            question = d["question_prompt"]
        disc = []
        if d["discussion"]:
            disc.append(d["discussion"])
        if d["stats"]:
            disc.append("Participant answers: " + "; ".join("%s %s" % (k, v) for k, v in d["stats"].items()))
        if d["references"]:
            disc.append("Reference: " + d["references"])
        authors = d["author"] or it.get("author")
        inst = d["author_institutes"] or it.get("author_institutes")
        organ = CATEGORY_ORGAN.get(cat)
        if organ is None:  # uncategorised question: fall back on the title keywords
            for kw, org in (("thyroid", "Thyroid"), ("pleural", "Serous effusion"), ("ascites", "Serous effusion"),
                            ("pulmonary", "Lung"), ("cervical cytology", "Gynecologic")):
                if kw in (it["title"] or "").lower():
                    organ = org
                    break
        rep, cat_ans = None, None
        m = re.match(r"(Malignant-(?:Secondary|Primary) \(MAL-[SP]\))", d["correct"] or "")
        if m and organ == "Serous effusion" or (m and "ascites" in (hist or "").lower()):
            rep, cat_ans = "International System (serous fluid)", m.group(1)
        rec = {
            "id": rid,
            "source": "iac",
            "source_url": it["url"],
            "title": clean(it["title"]),
            "organ_system": organ,
            "reporting_system": rep,
            "specimen": None,
            "preparation": None,
            "stain": None,
            "clinical_history": hist,
            "question": question,
            "choices": d["choices"],
            "answer_category": cat_ans,
            "answer_diagnosis": d["correct"],
            "discussion": "\n".join(disc) or None,
            "images": images,
            "credit": "IAC CytoQuiz, International Academy of Cytology (www.cytology-iac.org). Case submitted by %s%s%s" % (
                authors or "unknown",
                (", " + inst) if inst else "",
                ("; series in charge: %s" % it["reviewer"]) if it.get("reviewer") else ""),
            "authors": authors,
            "case_date": None,
            "quiz_category": cat,
            "retrieved": today,
        }
        recs.append(rec)
        print(rid, rec["organ_system"], len(images), "imgs |", (d["correct"] or "")[:60])

    recs.sort(key=lambda r: r["id"])
    with open(CASES, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases to", CASES)


if __name__ == "__main__":
    main()
