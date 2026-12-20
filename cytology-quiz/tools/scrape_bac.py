#!/usr/bin/env python3
"""Index the British Association for Cytopathology monthly Case Studies (metadata only).

Usage (run with `python3 -I`; it parses downloaded HTML):
    python3 -I tools/scrape_bac.py

Enumeration: /sitemap.xml -> sitemaps-1-section-caseStudies-1-sitemap.xml (all case
study pages + their PDF attachments) and the /case-studies listing (publication dates).

Access / licence: the case-study pages and their PDF slide decks are public, but the
BAC terms and conditions (https://www.britishcytology.org.uk/terms-and-conditions)
state "Reproduction is prohibited other than in accordance with the copyright notice"
(no copyright notice granting reuse is published). Per the project brief we therefore
record case metadata, the short public clinical summary shown on each page and the
source URLs only - NO images and no PDF text are copied. The matching "quizzes"
(/quizzes/...) are members-only (login) and are not touched.

Resumable (HTML cached in data/bac/_raw), polite (<=2 req/s).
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "bac")
RAW = os.path.join(OUT, "_raw")
CASES = os.path.join(OUT, "cases.jsonl")
BASE = "https://www.britishcytology.org.uk"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MIN_INTERVAL = 0.5
_s = requests.Session()
_s.headers.update({"User-Agent": UA})
_last = [0.0]
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                      "august", "september", "october", "november", "december"], 1)}

# Diagnoses named by the source itself in the page title or the public PDF file name.
# Everything else is left null (the answer is only inside the PDF, which we do not copy).
ANSWERS = {
    "april-2024-case-study-urethral-washings": "Small cell neuroendocrine carcinoma (urethral washings)",
    "august-2025-case-study-calretinin-expression-in-high-grade-invasive-breast-carcinoma": "High-grade invasive breast carcinoma with calretinin expression",
    "december-2024-case-study-acinic-cell-carcinoma-with-high-grade-transformation": "Acinic cell carcinoma with high-grade transformation",
    "october-2025-case-study-hodgkin-lymphoma-in-ebus": "Hodgkin lymphoma (EBUS-FNA)",
    "july-2026-case-study-sarcoma": "Sarcoma in a pleural fluid",
    "may-case-study-metastatic-adenocarcinoma-in-ascitic-fluid": "Metastatic adenocarcinoma in ascitic fluid",
    "october-2024-case-study-bronchial-cytology-showing-squamous-cell-carcinoma": "Squamous cell carcinoma with unusual (spindle cell) morphology",
    "june-24-case-study-unusual-finding-in-a-suspected-haematoma-of-breast": "Ewing sarcoma of breast (per source PDF file name)",
    "june-2023-case-study-urine-cytology-and-ethylene-glycol-poisoning": "Urinary crystals in ethylene glycol poisoning",
    "march-2026-case-study-synovial-fluid-aspiration-of-a-joint-following-total-hip-replacement": "Metallosis after total hip replacement (per source PDF file name)",
    "february-2026-case-study-an-fna-of-thyroid-showing-a-common-malignancy": "Papillary thyroid carcinoma (per source PDF file name)",
    "may-2026-case-study-benign-thyroid-cytology": "Benign thyroid nodule (Thy2 / Bethesda II)",
    "july-2026-case-study-fna-thyroid-thy3a": "Thy3a (UK RCPath thyroid category; several cases)",
    "august-case-study-cytology-histology-correlation-confirms-an-unusual-variant-of-a-common-malignancy": "Pseudoglandular (acantholytic) squamous cell carcinoma (per source PDF file name)",
    "may-2025-case-study-urine-cytology": "Urothelial carcinoma",
}
CATEGORIES = {
    "may-2026-case-study-benign-thyroid-cytology": ("Bethesda (thyroid)", "II. Benign"),
}
ORGAN_RULES = [
    (r"cervical|gynae|dyskaryosis|vaginal|vault", "Gynecologic", "Cervical/vaginal cytology"),
    (r"thyroid", "Thyroid", "Thyroid FNA"),
    (r"parotid|submandibular|salivary|acinic", "Salivary", "Salivary gland FNA"),
    (r"pleural", "Serous effusion", "Pleural fluid"),
    (r"ascit", "Serous effusion", "Ascitic fluid"),
    (r"synovial", "Synovial fluid", "Synovial fluid"),
    (r"urine|urethral|urinary", "Urine", "Urine / urinary tract sample"),
    (r"ebus|station 7|eus of station|mediastinal|bronch|respiratory|rose", "Lung", "EBUS/EUS-FNA or bronchial sample"),
    (r"pancrea", "Pancreas", "EUS-FNA pancreas"),
    (r"breast", "Breast", "Breast"),
    (r"lymphoma|neck lump", "Lymph node", "Lymph node FNA"),
    (r"soft tissue|sarcoma", "Soft tissue", None),
]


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
    if not os.path.exists(path):
        r = fetch(url)
        r.raise_for_status()
        with open(path, "w", encoding="utf-8") as f:
            f.write(r.text)
    return open(path, encoding="utf-8").read()


def clean(t):
    t = htmlmod.unescape(t or "")
    return re.sub(r"\s+", " ", t).strip() or None


def main():
    os.makedirs(RAW, exist_ok=True)
    today = datetime.date.today().isoformat()
    sm = cached(BASE + "/sitemaps-1-section-caseStudies-1-sitemap.xml", "sitemap_caseStudies.xml")
    pages = [u for u in re.findall(r"<loc>([^<]+)</loc>", sm) if "/case-studies/" in u]
    listing = BeautifulSoup(cached(BASE + "/case-studies", "listing.html"), "html.parser")
    # listing cards (date + heading) are in the same order as the sitemap entries;
    # their links are login-modal toggles, so pair them by position and sanity-check.
    cards = listing.select("li.image-card")
    dates = {}
    if len(cards) == len(pages):
        for c, u in zip(cards, pages):
            slug = u.rstrip("/").rsplit("/", 1)[-1]
            over = clean(c.select_one(".image-card__overline").get_text(" "))
            head = clean(c.select_one(".image-card__heading").get_text(" "))
            dates[slug] = (over, head)
    else:
        print("WARNING: listing/sitemap count mismatch", len(cards), len(pages))
    print("case-study pages:", len(pages), "dated in listing:", len(dates))

    pdfmeta_path = os.path.join(RAW, "pdf_head.json")
    pdfmeta = json.load(open(pdfmeta_path)) if os.path.exists(pdfmeta_path) else {}
    recs, ids = [], set()
    for url in pages:
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        s = BeautifulSoup(cached(url, "page_%s.html" % slug[:120]), "html.parser")
        main_el = s.find("main") or s.body
        for t in main_el(["script", "style", "form"]):
            t.decompose()
        title = clean(main_el.find(class_="hero-small__heading").get_text(" "))
        intro = main_el.find(class_="hero-small__intro")
        author = clean(intro.get_text(" ")) if intro else None
        assets = []
        for a in main_el.find_all("a", href=True):
            h = urllib.parse.urljoin(BASE, a["href"])
            if h.lower().endswith(".pdf") or "youtu" in h:
                if h not in assets:
                    assets.append(h)
        # public clinical summary: body text outside hero and asset cards
        for t in main_el.select(".hero-small, .cards, .asset-card, [class*=modal]"):
            t.decompose()
        lines = []
        for el in main_el.find_all(["p", "li", "h2", "h3"]):
            if el.find(["p", "li"]):
                continue
            t = clean(el.get_text(" "))
            if not t or re.match(r"(click (here|on the link)|download|view the case study)", t, re.I):
                continue
            if re.match(r"(clinical information|screening history:?|clinical information obtained.*)$", t, re.I):
                continue
            if t not in lines:
                lines.append(t)
        history = " ".join(l if l.endswith((".", ":", "?")) else l + "." for l in lines) or None
        # date: "Month YYYY" in the listing heading, else the listing publication date
        over, head = dates.get(slug, (None, None))
        pub = None
        m = re.match(r"(\d{2}) (\w+) (\d{4})", over or "")
        if m:
            pub = "%s-%02d-%s" % (m.group(3), MONTHS[m.group(2).lower()], m.group(1))
        m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\b.*?\b(20\d\d)\b",
                      head or "", re.I)
        if m and "case study" in (head or "").lower()[:40]:
            case_date = "%s-%02d" % (m.group(2), MONTHS[m.group(1).lower()])
        else:
            case_date = pub[:7] if pub else None
        if slug.startswith("june-24-"):  # "June 24 Case Study" = June 2024
            case_date = "2024-06"
        rid = "bac-%s" % (case_date or slug[:20])
        k = 2
        while rid in ids:
            rid = "bac-%s-%d" % (case_date, k)
            k += 1
        ids.add(rid)
        organ, specimen = None, None
        for pat, org, spec in ORGAN_RULES:
            if re.search(pat, (title or "") + " " + slug, re.I):
                organ, specimen = org, spec
                break
        if organ is None:  # fall back on the public clinical summary
            for pat, org, spec in ORGAN_RULES:
                if re.search(pat, history or "", re.I):
                    organ, specimen = org, spec
                    break
        pdfs = [a for a in assets if a.lower().endswith(".pdf")]
        for p in pdfs:
            if p not in pdfmeta:
                r = fetch(p, method="HEAD")
                pdfmeta[p] = {"status": r.status_code, "type": r.headers.get("content-type"),
                              "bytes": int(r.headers.get("content-length") or 0)}
        rep, cat = CATEGORIES.get(slug, (None, None))
        rec = {
            "id": rid,
            "source": "bac",
            "source_url": url,
            "title": title,
            "listing_title": head,
            "organ_system": organ,
            "reporting_system": rep,
            "specimen": specimen,
            "preparation": None,
            "stain": None,
            "clinical_history": history,
            "question": None,
            "answer_category": cat,
            "answer_diagnosis": ANSWERS.get(slug),
            "discussion": None,
            "images": [],
            "credit": "British Association for Cytopathology monthly Case Study (www.britishcytology.org.uk); case by %s" % (author or "unknown"),
            "authors": author,
            "case_date": case_date,
            "published": pub,
            "source_document": pdfs[0] if pdfs else None,
            "source_documents": [dict(url=p, **pdfmeta.get(p, {})) for p in pdfs] + [{"url": a, "type": "video"} for a in assets if "youtu" in a],
            "license": "BAC website terms: reproduction prohibited except per copyright notice; images/PDF content not copied",
            "note": "metadata only - full case (images, answer, discussion) is in the linked PDF/video on the BAC site",
            "retrieved": today,
        }
        recs.append(rec)
    with open(pdfmeta_path, "w") as f:
        json.dump(pdfmeta, f, indent=1)
    recs.sort(key=lambda r: r["id"])
    with open(CASES, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for r in recs:
        print(r["id"], r["organ_system"], "|", r["title"][:60], "|", (r["answer_diagnosis"] or "")[:40])
    print("wrote", len(recs))


if __name__ == "__main__":
    main()
