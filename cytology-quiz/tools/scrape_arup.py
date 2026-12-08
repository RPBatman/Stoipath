#!/usr/bin/env python3
"""ARUP Laboratories archived cytopathology case reports (C01-C16) - arup.utah.edu.

The case-report index also lists hematopathology cases H01-H03 (blood/bone marrow; skipped:
not cytology). Old URLs /education/case-reportsN/CaseN.php redirect to
/education/case-reports/cytopathology-case-NN.

LICENCE: every case page states "Unlicensed publication ... of these digital images ... without
written permission is strictly prohibited. Limited use for teaching is permitted." Per the
project brief, images are NOT downloaded: records hold metadata, text and image URLs only
("file": null). Figure captions/sizes come from each case's Micro Slide Viewer slideshow.xml.
Usage:  python3 -I tools/scrape_arup.py [crawl|build|all]
"""
import datetime
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scrape_common import ROOT, cached_get, clean, block_text
from bs4 import BeautifulSoup
import warnings
warnings.filterwarnings("ignore")

KEY, PREFIX = "arup", "arup"
BASE = "https://arup.utah.edu"
INDEX = BASE + "/education/case-reports"
OUT = os.path.join(ROOT, "data", KEY)
RAW = os.path.join(OUT, "_raw")
LICENSE = ("(c) Brian Collins, MD and ARUP Laboratories, Inc. Unlicensed publication of these images "
           "without written permission is prohibited; limited use for teaching permitted; images must "
           "carry 'copyrighted material: www.arup.utah.edu'. Images NOT downloaded.")


def case_list():
    st, html = cached_get(INDEX, RAW, name="index.html")
    return sorted(set(re.findall(r'href="(/education/case-reports/cytopathology-case-\d+)"', html)))


def crawl():
    cases = case_list()
    print("cytopathology cases:", len(cases))
    for path in cases:
        n = int(path.rsplit("-", 1)[1])
        st, html = cached_get(BASE + path, RAW, name="case-%02d.html" % n)
        m = re.search(r"""(?:window\.open\('|href=")([^'"]*Slideshow/index\.html)['"]""", html)
        if m:
            xml = urllib.parse.urljoin(BASE + m.group(1), "slideshow.xml")
            cached_get(urllib.parse.quote(xml, safe=":/%"), RAW, name="case-%02d.slideshow.xml" % n)


ORGANS = [(r"pap test|uterine cervix|vagin", "Gynecologic", "Cervical Pap test"), (r"thyroid", "Thyroid", None),
          (r"parotid|salivary", "Salivary", None), (r"urine", "Urine", "Urine"), (r"lung", "Lung", None),
          (r"pancrea", "Pancreas", None), (r"adrenal", "Adrenal", None), (r"gastric|stomach", "Gastrointestinal", None),
          (r"vitreous", "Eye (vitreous)", "Vitreous fluid"), (r"mesenter|retroperiton", "Soft tissue/abdomen", None),
          (r"breast", "Breast", None), (r"lymph", "Lymph node", None)]


def build():
    today = datetime.date.today().isoformat()
    recs = []
    for path in case_list():
        n = int(path.rsplit("-", 1)[1])
        url = BASE + path
        with open(os.path.join(RAW, "case-%02d.html" % n), encoding="utf-8") as f:
            s = BeautifulSoup(f.read(), "html.parser")
        art = s.find("article")
        subtitle = art.find("h2")
        subtitle = clean(subtitle.get_text(" ", strip=True)) if subtitle else None
        body = art.find(class_=re.compile(r"field--name-body"))
        # authors / editor: leading p.large paragraphs
        authors, editor = [], None
        for p in body.find_all("p", class_="large"):
            t = clean(p.get_text(" ", strip=True))
            if t and t.lower().startswith("editor"):
                editor = re.sub(r"^editor:\s*", "", t, flags=re.I)
            elif t:
                authors.append(t)
        # history = plain paragraphs before the first accordion
        hist = []
        first_acc = body.find(class_="accordion")
        for el in body.children:
            if el is first_acc:
                break
            if getattr(el, "name", None) == "p" and "large" not in (el.get("class") or []):
                t = clean(el.get_text(" ", strip=True))
                if t:
                    hist.append(t)
        sections = []
        for acc in body.find_all(class_="accordion"):
            head = clean(acc.get_text(" ", strip=True))
            cont = acc.find_next_sibling(class_="accordion-container")
            sections.append((head, block_text(cont) if cont else None, cont))
        answer = None
        for head, txt, _ in sections:
            m = re.match(r"(?i)final diagnosis(?: and discussion)?\s*:?\s*(.*)", head or "")
            if m and m.group(1):
                answer = clean(m.group(1))
        disc = clean("\n".join("%s\n%s" % (h, t or "") for h, t, _ in sections
                                if not re.match(r"(?i)references?$", h or "")))
        # figures: links to "Original Files/FigureN.jpg" (largest) + slideshow captions
        figs = {}
        for a in body.find_all("a", href=True):
            if re.search(r"\.(jpe?g|png|gif|tiff?)$", a["href"], re.I):
                u = urllib.parse.urljoin(BASE, urllib.parse.quote(a["href"], safe="/:%"))
                m = re.search(r"(?i)fig(?:ure)?[ _-]?(\d+)", os.path.basename(a["href"]))
                key = int(m.group(1)) if m else len(figs) + 100
                figs.setdefault(key, {"original_url": u})
        xml_path = os.path.join(RAW, "case-%02d.slideshow.xml" % n)
        viewer = None
        if os.path.exists(xml_path):
            m = re.search(r"""(?:window\.open\('|href=")([^'"]*Slideshow/index\.html)['"]""", str(body))
            viewer = urllib.parse.urljoin(BASE, urllib.parse.quote(m.group(1), safe="/:%")) if m else None
            xs = BeautifulSoup(open(xml_path, encoding="utf-8", errors="replace").read(), "html.parser")
            for i, sl in enumerate(xs.find_all("slide"), 1):
                cap = urllib.parse.unquote(sl.get("caption") or "")
                m = re.search(r"(?i)fig(?:ure)?\s*(\d+)", cap) or re.search(r"(\d+)", sl.get("src", ""))
                key = int(m.group(1)) if m else i
                album = sl.find_parent("album")
                apath = urllib.parse.unquote(album.get("path", "")) if album else ""
                slide_url = urllib.parse.urljoin(viewer or BASE, (apath + "/" if apath else "") + sl.get("src", ""))
                d = figs.setdefault(key, {"original_url": None})
                d["caption"] = clean(cap)
                d["viewer_image_url"] = slide_url
                d["viewer_size"] = [int(sl.get("width", 0) or 0), int(sl.get("height", 0) or 0)]
        imgs = []
        for key in sorted(figs):
            d = figs[key]
            cap = d.get("caption")
            if cap and re.search(r"(?i)\b(H&E|resection|surgical|histolog|core biopsy)\b", cap) and \
                    not re.search(r"(?i)cell ?block", cap):
                cap = "histology: " + cap
            imgs.append({"file": None, "original_url": d.get("original_url") or d.get("viewer_image_url"),
                         "width": None, "height": None, "caption": cap,
                         "viewer_image_url": d.get("viewer_image_url"),
                         "viewer_size": d.get("viewer_size")})
        title_txt = subtitle or ""
        organ, spec = None, None
        for text in (title_txt, " ".join(hist)):
            for rx, o, sp in ORGANS:
                if re.search(rx, text, re.I):
                    organ, spec = o, sp
                    break
            if organ:
                break
        if spec is None:
            m = re.match(r"(.*?)\s+(?:on|of|in)\s+(?:an?\s+)?\d+-Year", title_txt)
            spec = clean(m.group(1)) if m else None
        prep = "liquid-based" if re.search(r"liquid-based", title_txt, re.I) else None
        rec = {
            "id": "%s-c%02d" % (PREFIX, n),
            "source": KEY,
            "source_url": url,
            "title": "Cytopathology Case %02d: %s" % (n, subtitle),
            "organ_system": organ,
            "reporting_system": None,
            "specimen": spec,
            "preparation": prep,
            "stain": None,
            "clinical_history": clean("\n".join(hist)),
            "question": None,
            "answer_category": None,
            "answer_diagnosis": answer,
            "discussion": disc,
            "images": imgs,
            "images_downloaded": False,
            "wsi_url": None,
            "viewer_url": viewer,
            "authors": "; ".join(authors) or None,
            "editor": editor,
            "credit": "ARUP Laboratories archived cytopathology case report (arup.utah.edu); "
                      + "; ".join(authors) + ((". Editor: " + editor) if editor else ""),
            "license": LICENSE,
            "retrieved": today,
        }
        recs.append(rec)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases,", sum(len(r["images"]) for r in recs), "image references")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(RAW, exist_ok=True)
    if cmd in ("crawl", "all"):
        crawl()
    if cmd in ("build", "all"):
        build()
