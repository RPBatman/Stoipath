#!/usr/bin/env python3
"""BC Cancer CytoSleuth quiz (gynecologic 1-9, non-gynecologic 01-18) + cytotechnology-site
Case-01..18 (same cases as non-gyn CytoSleuth; used as an alternate source of image links).

All answer/feedback panels are in the page HTML (collapsed accordion), so no interaction needed.
Usage:  python3 -I tools/scrape_bccancer.py [crawl|images|build|all]
"""
import datetime
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scrape_common import ROOT, cached_get, download_image, image_size, clean, block_text
from bs4 import BeautifulSoup, Tag

KEY, PREFIX = "bccancer", "bcc"
BASE = "https://www.bccancer.bc.ca"
QUIZ = BASE + "/health-professionals/education-development/cytosleuth-quiz"
OUT = os.path.join(ROOT, "data", KEY)
RAW = os.path.join(OUT, "_raw")
IMG = os.path.join(OUT, "images")
CREDIT = "BC Cancer CytoSleuth quiz, Cytopathology files of BC Cancer (www.bccancer.bc.ca)"


def case_list():
    st, html = cached_get(QUIZ, RAW, name="index.html")
    links = sorted(set(re.findall(r'href="(/health-professionals/education-development/cytosleuth-quiz/'
                                  r'(?:gynecologic|non-gynecologic)-cytology/case-\d+)"', html)))
    out = []
    for l in links:
        kind = "gyn" if "/gynecologic-cytology/" in l else "ngyn"
        n = int(l.rsplit("-", 1)[1])
        out.append((kind, n, BASE + l))
    out.sort()
    return out


def crawl():
    cases = case_list()
    print("cases listed:", len(cases))
    for kind, n, url in cases:
        cached_get(url, RAW, name="%s-%02d.html" % (kind, n))
        if kind == "ngyn":
            cached_get(BASE + "/cytotechnology-site/Pages/Case-%02d.aspx" % n, RAW, name="ct-%02d.html" % n)


def abs_url(u):
    return urllib.parse.urljoin(BASE + "/", urllib.parse.quote(u, safe="/:%?=&#"))


def img_entry(img):
    a = img.find_parent("a")
    href = a.get("href") if a else None
    if href and not re.search(r"\.(jpe?g|png|gif|tiff?|bmp)$", href, re.I):
        href = None
    return {"src": abs_url(img["src"]), "href": abs_url(href) if href else None,
            "alt": clean(img.get("alt")) or None}


CORRECT_RE = re.compile(r"(that is\s*)?correct\s*!", re.I)


def parse_page(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        s = BeautifulSoup(f.read(), "html.parser")
    rt = s.find(id=re.compile(r"RichHtmlField$"))
    if rt is None:
        return None
    title_el = rt.find("h2")
    title = clean(title_el.get_text(" ", strip=True).replace("\u200b", "")) if title_el else None
    acc = rt.find(id="accordion") or rt.find(class_="panel-group")
    acc_top = acc
    while acc_top is not None and acc_top.parent is not rt:
        acc_top = acc_top.parent
    # history + question images: everything before the accordion
    hist_parts, qimgs, question = [], [], None
    for el in rt.children:
        if el is acc_top:
            break
        if not isinstance(el, Tag) or el is title_el:
            continue
        for img in (el.find_all("img") if el.name != "img" else [el]):
            qimgs.append(img_entry(img))
        t = clean(el.get_text(" ", strip=True).replace("\u200b", ""))
        if not t:
            continue
        if re.match(r"(select|view the images)", t, re.I):
            question = t
            continue
        hist_parts.append(t)
    panels = []
    in_panels = set()
    for head in (acc.find_all(class_="panel-heading") if acc else []):
        sp = head.find("span")
        choice = clean((sp or head).get_text(" ", strip=True).replace("\u200b", ""))
        a = head.find("a", href=True)
        body = None
        if a and a["href"].startswith("#"):
            body = acc.find(id=a["href"][1:])
        if body is None:
            body = head.find_next_sibling("div")
        btxt = body.get_text(" ", strip=True) if body else ""
        is_correct = bool(re.search(r"\bcorrect\s*!", btxt, re.I)) and not re.search(r"\bincorrect\b|sorry", btxt, re.I)
        m = None
        if body:
            for para in body.find_all("p"):
                pt = para.get_text(" ", strip=True)
                if "correct diagnosis is" in pt.lower():
                    m = clean(re.sub(r"(?is)^.*?correct diagnosis is\s*:?", "", pt).strip().rstrip("."))
        imgs = []
        if body:
            for img in body.find_all("img"):
                in_panels.add(id(img))
                e = img_entry(img)
                h5 = img.find_previous(["h5", "h4", "h3"])
                e["context"] = clean(h5.get_text(" ", strip=True).replace("\u200b", "")) if h5 and body in h5.parents else None
                imgs.append(e)
            for a in body.find_all("a", href=True):
                if a.find("img") or not re.search(r"\.(jpe?g|png|gif|tiff?)$", a["href"], re.I):
                    continue
                u = abs_url(a["href"])
                imgs.append({"src": u, "href": u, "alt": clean(a.get_text(" ", strip=True).replace("\u200b", "")),
                             "context": "histology" if "histolog" in a.get_text().lower() else None})
        panels.append({"choice": choice, "correct": is_correct, "stated_dx": m, "body": body, "imgs": imgs})
    # everything after the question images that is not inside an answer panel
    tail_txt, tail_imgs = [], []
    if acc_top is not None:
        for img in acc_top.find_all("img"):
            if id(img) not in in_panels:
                e = img_entry(img)
                h = img.find_previous(["h5", "h4", "h3"])
                e["context"] = clean(h.get_text(" ", strip=True).replace("\u200b", "")) if h else None
                tail_imgs.append(e)
        for el in acc_top.find_next_siblings():
            for img in el.find_all("img"):
                e = img_entry(img)
                h = img.find_previous(["h5", "h4", "h3"])
                e["context"] = clean(h.get_text(" ", strip=True).replace("\u200b", "")) if h else None
                tail_imgs.append(e)
            t = clean(el.get_text(" ", strip=True).replace("\u200b", ""))
            if t:
                tail_txt.append(t)
        # credits sometimes live inside the accordion wrapper
        for para in acc_top.find_all("p"):
            if "submitted by" in para.get_text().lower():
                tail_txt.append(clean(para.get_text(" ", strip=True).replace("\u200b", "")))
    return {"title": title, "history": hist_parts, "question": question, "qimgs": qimgs,
            "panels": panels, "tail_txt": tail_txt, "tail_imgs": tail_imgs}


def discussion_from(body):
    b = BeautifulSoup(str(body), "html.parser")
    for p in b.find_all("p"):
        t = p.get_text(" ", strip=True).lower()
        if t.startswith("you answered") or t.startswith("that is correct") or t.startswith("correct!") \
                or "back to images" in t or t in ("histology",):
            p.decompose()
    for a in b.find_all("a"):
        if a.get_text(strip=True).lower() in ("back to images", "histology"):
            li = a.find_parent("li")
            (li or a).decompose()
    for img in b.find_all("img"):
        img.decompose()
    return block_text(b)


def collect(kind, n):
    p = parse_page(os.path.join(RAW, "%s-%02d.html" % (kind, n)))
    alt = None
    if kind == "ngyn" and os.path.exists(os.path.join(RAW, "ct-%02d.html" % n)):
        alt = parse_page(os.path.join(RAW, "ct-%02d.html" % n))
    return p, alt


def all_images(p, alt):
    """Ordered list of (url, caption, kind) - question images first, then answer-panel images."""
    out, seen = [], set()

    def add(e, cap, histo=False):
        url = e["href"] or e["src"]
        if url in seen or e["src"] in seen:
            return
        seen.add(url)
        seen.add(e["src"])
        out.append({"url": url, "caption": cap, "histology": histo})

    qsrc = p["qimgs"]
    alt_by_src = {}
    if alt:
        for e in alt["qimgs"]:
            alt_by_src[e["src"]] = e
    for e in qsrc:
        a = alt_by_src.get(e["src"])
        if a and a["href"] and not e["href"]:
            e = dict(e, href=a["href"])
        add(e, e["alt"])
    correct = [pp for pp in p["panels"] if pp["correct"]]
    others = [pp for pp in p["panels"] if not pp["correct"]]
    for pp in correct + others:
        for e in pp["imgs"]:
            ctx = e.get("context") or ""
            m = re.search(r"Case (\d+)", ctx)
            if m and int(m.group(1)) != n_current[0]:
                continue  # image of a different case misplaced in this panel
            histo = bool(re.search(r"histolog|biops", ctx + " " + (e["alt"] or "") + " " + e["src"] + " " + (pp["choice"] or ""), re.I)) \
                or bool(re.search(r"bx", os.path.basename(e["src"]), re.I))
            cap = ctx or e["alt"]
            if re.match(r"(?i)histolog", pp["choice"] or "") and not cap:
                cap = "histology"
            if histo and (not cap or "histolog" not in cap.lower()):
                cap = "histology" + (": " + cap if cap else "")
            add(e, cap, histo)
    for e in p["tail_imgs"]:
        ctx = e.get("context") or ""
        histo = bool(re.search(r"histolog|biops", ctx + " " + (e["alt"] or ""), re.I)) \
            or bool(re.search(r"bx", os.path.basename(e["src"]), re.I))
        cap = ctx or e["alt"]
        if histo and (not cap or "histolog" not in cap.lower()):
            cap = "histology" + (": " + cap if cap else "")
        add(e, cap, histo)
    return out


n_current = [0]


def images():
    for kind, n, url in case_list():
        n_current[0] = n
        p, alt = collect(kind, n)
        if not p:
            continue
        for k, im in enumerate(all_images(p, alt), 1):
            dest = os.path.join(IMG, "%s-%s%02d_%d" % (PREFIX, "g" if kind == "gyn" else "ng", n, k))
            if not download_image(im["url"], dest, referer=url):
                print("  missing", kind, n, im["url"])


def find_image(d):
    for ext in (".jpg", ".png", ".gif", ".tif", ".webp", ".bmp"):
        if os.path.exists(d + ext):
            return d + ext
    return None


ORGAN_HINTS = [
    (r"thyroid", "Thyroid"), (r"parotid|salivary|submandibular", "Salivary"), (r"breast", "Breast"),
    (r"urine|urinalysis|bladder", "Urine"), (r"liver|hepat", "Liver"), (r"lung|bronch|sputum", "Lung"),
    (r"pleural|ascit|peritoneal|effusion", "Serous effusion"), (r"lymph node|inguinal|axilla", "Lymph node"),
    (r"CSF|cerebrospinal", "CSF"), (r"pancrea", "Pancreas"), (r"bone|vertebra|spine|femur|tibia", "Bone"),
    (r"kidney|renal", "Kidney"), (r"soft tissue|thigh|arm", "Soft tissue"), (r"ovar", "Ovary"),
]


def build():
    today = datetime.date.today().isoformat()
    recs = []
    for kind, n, url in case_list():
        n_current[0] = n
        p, alt = collect(kind, n)
        if not p:
            print("  unparsable", kind, n)
            continue
        correct = [pp for pp in p["panels"] if pp["correct"]]
        stated = [pp["stated_dx"] for pp in p["panels"] if pp["stated_dx"]]
        ans = None
        if correct:
            ans = re.sub(r"^[A-H]\)\s*", "", correct[0]["choice"] or "").strip()
        elif stated:
            ans = max(set(stated), key=stated.count)
            for pp in p["panels"]:  # the panel whose choice matches the stated diagnosis
                if re.sub(r"^[A-H]\)\s*", "", pp["choice"] or "").strip().lower().rstrip(".") == ans.lower():
                    correct = [pp]
        disc = discussion_from(correct[0]["body"]) if correct else \
            (discussion_from(p["panels"][0]["body"]) if p["panels"] else None)
        history = clean("\n".join(p["history"]))
        imgs = []
        for k, im in enumerate(all_images(p, alt), 1):
            f = find_image(os.path.join(IMG, "%s-%s%02d_%d" % (PREFIX, "g" if kind == "gyn" else "ng", n, k)))
            if not f:
                continue
            w, h = image_size(f)
            imgs.append({"file": os.path.relpath(f, OUT), "original_url": im["url"], "width": w,
                         "height": h, "caption": im["caption"]})
        tail = " ".join(p["tail_txt"])
        m = re.search(r"Submitted by:?\s*(.+)", tail)
        authors = clean(m.group(1).replace("\u200b", "")) if m else None
        organ = "Gynecologic" if kind == "gyn" else None
        if kind != "gyn":
            for rx, name in ORGAN_HINTS:
                if re.search(rx, history or "", re.I):
                    organ = name
                    break
        spec = None
        if kind == "gyn":
            spec = "Cervical Pap test" if re.search(r"pap|smear|cervi", history or "", re.I) else None
        else:
            mm = re.match(r"((?:FNA|Fine needle aspirat\w*|[A-Z][a-z]+ (?:fluid|washing|brushing|urine|specimen))[^,:;]*)", history or "")
            spec = clean(mm.group(1)) if mm else None
        prep = None
        if re.search(r"thinprep", history or "", re.I):
            prep = "ThinPrep"
        elif re.search(r"surepath", history or "", re.I):
            prep = "SurePath"
        elif kind == "gyn" and re.search(r"smear", history or "", re.I):
            prep = "conventional smear"
        rec = {
            "id": "%s-%s%02d" % (PREFIX, "g" if kind == "gyn" else "ng", n),
            "source": KEY,
            "source_url": url,
            "alt_url": (BASE + "/cytotechnology-site/Pages/Case-%02d.aspx" % n) if alt else None,
            "title": p["title"],
            "organ_system": organ,
            "reporting_system": None,
            "specimen": spec,
            "preparation": prep,
            "stain": None,
            "clinical_history": history,
            "question": p["question"],
            "choices": [pp["choice"] for pp in p["panels"] if re.match(r"^[A-H]\)", pp["choice"] or "")],
            "answer_category": None,
            "answer_diagnosis": ans,
            "discussion": disc,
            "images": imgs,
            "authors": authors,
            "credit": CREDIT + ((". Submitted by: " + authors) if authors else ""),
            "license": "No explicit licence on the case pages; BC Cancer / PHSA website content.",
            "retrieved": today,
        }
        if not correct:
            rec["note"] = "no panel marked correct; answer taken from 'The correct diagnosis is' text"
        recs.append(rec)
    with open(os.path.join(OUT, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases,", sum(len(r["images"]) for r in recs), "images")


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
