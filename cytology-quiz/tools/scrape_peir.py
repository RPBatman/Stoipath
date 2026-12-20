#!/usr/bin/env python3
"""Scrape UAB PEIR cytopathology content into data/peir/{images/,cases.jsonl}.

Two parts:
  1. "Cytologically Yours" wiki (Case of the Week 2013-2014 + monthly Unknowns),
     MediaWiki API at https://peirmost.ifx.uab.edu/api.php (the canonical host
     peir.path.uab.edu fails TLS verification through the proxy, so the mirror
     host peirmost.ifx.uab.edu, which serves the same wiki and /images/, is used).
  2. PEIR Digital Library (Piwigo) images tagged "cytology" (tag id 1999), via the
     Piwigo web API at https://peirmost.ifx.uab.edu/library/ws.php.

Run with:  python3 -I tools/scrape_peir.py
Resumable (wikitext / API responses cached under .cache/peir, images skipped if
already present and decodable); polite (<= ~2 req/s), browser UA, retries.

Licence: "PEIR Image Database User License Agreement" (wiki page
Pathology_Education_Instructional_Resource:License): non-profit, non-commercial
educational use, insubstantial portions, attribution required with the notice
"(c) Copyright UAB Department of Pathology. All rights reserved."
"""
import datetime
import html
import json
import os
import re
import sys
import time
from io import BytesIO

import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "data", "peir")
IMG_DIR = os.path.join(OUT_DIR, "images")
CACHE = os.path.join(ROOT, ".cache", "peir")
API = "https://peirmost.ifx.uab.edu/api.php"
LIB_API = "https://peirmost.ifx.uab.edu/library/ws.php"
WIKI_PAGE = "https://peirmost.ifx.uab.edu/wiki/"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
MIN_INTERVAL = 0.5
TODAY = datetime.date.today().isoformat()
NOTICE = "© Copyright UAB Department of Pathology. All rights reserved."
LICENSE = ("PEIR Image Database User License Agreement: non-profit, non-commercial "
           "educational use with attribution (" + NOTICE + ")")

S = requests.Session()
S.headers.update({"User-Agent": UA})
_last = [0.0]
failures = []


def _wait():
    dt = time.time() - _last[0]
    if dt < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - dt)
    _last[0] = time.time()


def get(url, params=None, binary=False, tries=5):
    delay = 2.0
    for i in range(tries):
        _wait()
        try:
            r = S.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return r.content if binary else r.json()
            err = "HTTP %d" % r.status_code
            if r.status_code == 404:
                break
        except (requests.RequestException, ValueError) as e:
            err = repr(e)
        print("  retry %d %s: %s" % (i + 1, url, err), file=sys.stderr)
        time.sleep(delay)
        delay *= 2
    failures.append(url)
    return None


def cached_json(name, url, params):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        return json.load(open(path))
    d = get(url, params)
    if d is not None:
        json.dump(d, open(path, "w"))
    return d


def save_image(url, dest):
    """Download url to dest (unless already present & decodable). Return (w, h) or None."""
    if os.path.exists(dest):
        try:
            with Image.open(dest) as im:
                return im.size
        except Exception:
            os.remove(dest)
    data = get(url, binary=True)
    if not data:
        return None
    try:
        with Image.open(BytesIO(data)) as im:
            size = im.size
    except Exception:
        failures.append(url + " (not an image)")
        return None
    with open(dest, "wb") as f:
        f.write(data)
    return size


# --------------------------------------------------------------------- wikitext
def clean(t):
    if t is None:
        return None
    t = re.sub(r"(?s)<gallery.*?</gallery>", " ", t)
    t = re.sub(r"\[\[Category:[^\]]*\]\]", "", t)
    t = re.sub(r"(?s)<ref[^>]*?/>|<ref.*?</ref>", "", t)
    t = t.replace("__NOGLOSSARY__", "")
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = re.sub(r"'''?", "", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    lines = []
    for ln in t.split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"^(=+)\s*(.*?)\s*=+$", ln)
        if m:
            lines.append(m.group(2) + ":")
            continue
        ln = re.sub(r"^[*#:]+\s*", "- ", ln)
        lines.append(ln)
    out = " ".join(lines)
    out = re.sub(r"\s+", " ", out).strip()
    return out or None


# Curated per-page facts (diagnoses are stated in the page; organ/specimen from the
# page text). reporting_system/answer_category only where unambiguous.
CUR = {
    "CoW: 20131111": dict(organ="Bone", specimen="CT-guided biopsy of spinal (vertebral) lesion, touch preparation",
                          dx="Metastatic prostatic adenocarcinoma (touch prep: positive for malignancy)"),
    "CoW: 20131118": dict(organ="Lung", specimen="Lung nodule (right lower lobe) cytology",
                          dx="Mucinous adenocarcinoma of lung (bronchioloalveolar carcinoma, mucinous type); cytology: mucinous neoplasm present",
                          rs="WHO lung cytology", cat="Suspicious for malignancy"),
    "CoW: 20131125": dict(organ="Thyroid", specimen="Thyroid FNA (left lobe nodule)",
                          dx="Granulomatous (subacute) thyroiditis", rs="Bethesda (thyroid)", cat="Benign",
                          redact=[r"This is called consistent with subacute thyroiditis\.?"]),
    "CoW: 20131202": dict(organ="Lymph node", specimen="Retroperitoneal (para-aortic) lymph node FNA",
                          dx="Classical Hodgkin lymphoma, favor mixed cellularity type (cytology: positive for malignancy, differential melanoma vs Hodgkin lymphoma)"),
    "CoW: 20131209": dict(organ="Lung", specimen="EBUS-guided FNA, lung lesion",
                          dx="Metastatic renal cell carcinoma (rapid diagnosis: non-small cell carcinoma)",
                          rs="WHO lung cytology", cat="Malignant",
                          redact=[r"suspicious for a hemorrhagic renal cell carcinoma"]),
    "CoW: 20131216": dict(organ="Lung", specimen="Hilar lung mass / mediastinal lymph node cytology",
                          dx="Small cell carcinoma", rs="WHO lung cytology", cat="Malignant"),
    "CoW: 20140106": dict(organ="Serous effusion", specimen="Pleural fluid (thoracentesis)",
                          dx="Metastatic melanoma", rs="International System (serous fluid)", cat="Malignant (MAL)"),
    "CoW: 20140113": dict(organ="Lung", specimen="Bronchoscopic cytology, right hilar mass",
                          dx="Small cell carcinoma", rs="WHO lung cytology", cat="Malignant"),
    "CoW: 20140120": dict(organ="Serous effusion", specimen="Peritoneal fluid (therapeutic paracentesis)",
                          dx="Metastatic adenocarcinoma, consistent with papillary serous carcinoma",
                          rs="International System (serous fluid)", cat="Malignant (MAL)"),
    "CoW: 20140206": dict(organ="Bone", specimen="CT-guided FNA/biopsy, proximal humerus lesion",
                          dx="Conventional high-grade osteosarcoma, sclerotic type (cytology: high-grade sarcoma, favor osteosarcoma)"),
    "CoW: 20140213": dict(organ="Pancreas", specimen="FNA of pancreatic head mass",
                          dx="Metastatic prostate carcinoma (PSA positive, CK7 and CA19.9 negative)",
                          redact=[r"The differential diagnosis included pancreatic adenocarcinoma and metastatic prostate cancer\.?"]),
    "CoW: 20140220": dict(organ="Thyroid", specimen="Thyroid FNA (left lobe nodule)",
                          dx="Follicular neoplasm", rs="Bethesda (thyroid)", cat="Follicular neoplasm"),
    "CoW: 20140227": dict(organ="Lung", specimen="EBUS-guided FNA, right upper lobe nodule",
                          dx="Metastatic high-grade pleomorphic liposarcoma (cytology: positive for malignancy, favor liposarcoma)",
                          rs="WHO lung cytology", cat="Malignant"),
    "201310: Case 1": dict(organ="Lung", specimen=None, dx="Adenocarcinoma (lung)", rs="WHO lung cytology", cat="Malignant"),
    "201310: Case 2": dict(organ="Lung", specimen=None, dx="Small cell carcinoma", rs="WHO lung cytology", cat="Malignant"),
    "201310: Case 3": dict(organ="Lung", specimen="Bronchial brushing", dx="Melanoma (metastatic)", rs="WHO lung cytology", cat="Malignant"),
    "201310: Case 4": dict(organ="Lung", specimen="Bronchial brushing", dx="Squamous cell carcinoma", rs="WHO lung cytology", cat="Malignant"),
    "201310: Case 5": dict(organ="Lung", specimen="FNA of lung nodule", dx="Cryptococcus", rs="WHO lung cytology", cat="Benign"),
    "201310: Case 6": dict(organ="Lung", specimen="Bronchoalveolar lavage", dx="Aspergillus", rs="WHO lung cytology", cat="Benign"),
    "201310: Case 7": dict(organ="Lung", specimen="Bronchoalveolar lavage", dx="Strongyloides (hyperinfection)", rs="WHO lung cytology", cat="Benign"),
    "201311: Case 1": dict(organ="Thyroid", specimen="Thyroid FNA", dx="Lymphocytic (Hashimoto) thyroiditis", rs="Bethesda (thyroid)", cat="Benign"),
    "201311: Case 2": dict(organ="Thyroid", specimen="Thyroid FNA", dx="Follicular neoplasm", rs="Bethesda (thyroid)", cat="Follicular neoplasm"),
    "201311: Case 3": dict(organ="Thyroid", specimen="Thyroid FNA", dx="Papillary thyroid carcinoma", rs="Bethesda (thyroid)", cat="Malignant"),
    "201311: Case 4": dict(organ="Thyroid", specimen="Thyroid FNA", dx="Medullary thyroid carcinoma", rs="Bethesda (thyroid)", cat="Malignant"),
    "201311: Case 5": dict(organ="Thyroid", specimen="Thyroid FNA", dx="Follicular neoplasm, Hurthle cell (oncocytic) type", rs="Bethesda (thyroid)", cat="Follicular neoplasm"),
    "201312: Case 1": dict(organ="Breast", specimen="Breast FNA (ThinPrep)", dx="Breast carcinoma (surgical: invasive ductal carcinoma)", rs="IAC Yokohama (breast)", cat="Malignant"),
    "201312: Case 2": dict(organ="Breast", specimen="Breast FNA", dx="Papillary lesion (surgical: intraductal papilloma)"),
    "201312: Case 3": dict(organ="Breast", specimen="Breast FNA", dx="Fibroadenoma (cytology: proliferative lesion consistent with fibroadenoma)", rs="IAC Yokohama (breast)", cat="Benign"),
    "201312: Case 4": dict(organ="Breast", specimen="Breast core biopsy touch preparation", dx="Lactating adenoma (cytology: benign ductal epithelial cells with lactational changes)", rs="IAC Yokohama (breast)", cat="Benign"),
    "201312: Case 5": dict(organ="Breast", specimen="Breast FNA", dx="Adenocarcinoma (surgical: infiltrating ductal carcinoma)", rs="IAC Yokohama (breast)", cat="Malignant"),
    "201401: Case 1": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Pancreatic ductal adenocarcinoma", rs="Papanicolaou Society (pancreaticobiliary)", cat="Malignant"),
    "201401: Case 2": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Pancreatic neuroendocrine (endocrine) neoplasm", rs="Papanicolaou Society (pancreaticobiliary)", cat="Malignant"),
    "201401: Case 3": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Chronic pancreatitis", rs="Papanicolaou Society (pancreaticobiliary)", cat="Negative (for malignancy)"),
    "201401: Case 4": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Lymphoma (pancreatic)", rs="Papanicolaou Society (pancreaticobiliary)", cat="Malignant"),
    "201401: Case 5": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Mucinous pancreatic neoplasm (MCN / IPMN)", rs="Papanicolaou Society (pancreaticobiliary)", cat="Neoplastic: other"),
    "201401: Case 6": dict(organ="Pancreas", specimen="Pancreas FNA", dx="Pseudocyst", rs="Papanicolaou Society (pancreaticobiliary)", cat="Negative (for malignancy)"),
}

HISTO_SEC = re.compile(r"biopsy|surgical pathology|previous soft tissue", re.I)
RADIO_SEC = re.compile(r"^(radiology|ct|ultrasound)$", re.I)


def split_sections(text):
    """Yield (heading_path, body) chunks in order."""
    heads = []
    buf = []
    out = []
    for line in text.split("\n"):
        m = re.match(r"^\s*(=+)\s*(.*?)\s*=+\s*$", line)
        if m:
            out.append((list(heads), "\n".join(buf)))
            buf = []
            lvl = len(m.group(1))
            heads = [h for h in heads if h[0] < lvl] + [(lvl, m.group(2))]
        else:
            buf.append(line)
    out.append((list(heads), "\n".join(buf)))
    return out


def gallery_items(body):
    items = []
    for g in re.findall(r"(?s)<gallery[^>]*>(.*?)</gallery>", body):
        for ln in g.split("\n"):
            ln = ln.strip()
            if not ln:
                continue
            f, _, cap = ln.partition("|")
            f = re.sub(r"^(File|Image):", "", f.strip(), flags=re.I).strip()
            items.append((f, clean(cap) or ""))
    return items


def parse_wiki_page(title, text):
    key = re.sub(r"^Cytologically Yours: (Unknowns: )?", "", title)
    cur = CUR[key]
    is_cow = key.startswith("CoW")
    # diagnosis block (CoW) begins at the collapsible toggle / Final Diagnosis heading
    cut = re.search(r'<div class="usermessage|^\s*=+\s*(Final )?Diagnosis\s*=+', text, re.M)
    pre = text[:cut.start()] if cut else text
    post = text[cut.start():] if cut else ""
    # clinical history: everything before the Pathology/Cytology section
    m = re.search(r"^\s*=+\s*(Pathology|Cytology)\s*=+\s*$", pre, re.M)
    hist_raw = pre[:m.start()] if m else pre
    hist = clean(hist_raw)
    for rx in cur.get("redact", []):
        hist = re.sub(rx, "[...]", hist or "")
    # questions / answers
    qa = re.findall(r'(?s)<spoiler text="(.*?)">(.*?)</spoiler>', text)
    questions = [html.unescape(q).strip() for q, _ in qa]
    disc_parts = []
    for q, a in qa:
        ca = clean(a)
        if ca:
            disc_parts.append("Q: %s A: %s" % (html.unescape(q).strip(), ca))
    # teaching sections after the questions (unknowns) or diagnosis/discussion (CoW)
    if is_cow:
        tail = clean(re.sub(r"(?s)<spoiler.*?</spoiler>", "", post))
    else:
        mm = re.search(r"^\s*=+\s*(Additional Teaching Points|Cytologic Features|Differential Diagnosis|Surgical Pathology)\s*=+",
                       text, re.M)
        tail = clean(re.sub(r"(?s)<spoiler.*?</spoiler>", "", text[mm.start():])) if mm else None
    if tail:
        tail = re.sub(r"Click here to toggle the diagnosis[^.]*\.", "", tail).strip()
        disc_parts.append(tail)
    discussion = " | ".join(p for p in disc_parts if p) or None
    # images by section
    imgs = []
    for heads, body in split_sections(text):
        names = [h[1] for h in heads]
        kind = None
        if any(HISTO_SEC.search(n) for n in names):
            kind = "histology"
        elif any(RADIO_SEC.match(n) for n in names):
            kind = "radiology"
        elif any(re.search(r"immunohistochem", n, re.I) for n in names) and is_cow and key in ("CoW: 20131111",):
            kind = "histology"
        for f, cap in gallery_items(body):
            imgs.append(dict(name=f, caption=cap, kind=kind, section=" / ".join(names)))
        # galleries inside spoilers are picked up too (IHC images in unknowns)
    # dedupe preserving order
    seen = set()
    imgs = [i for i in imgs if not (i["name"] in seen or seen.add(i["name"]))]
    return cur, hist, questions, discussion, imgs, is_cow


def wiki_part(records):
    titles_d = cached_json("allpages.json", API, dict(action="query", list="allpages", apprefix="Cytologically",
                                                     aplimit=500, format="json"))
    titles = [p["title"] for p in titles_d["query"]["allpages"]]
    wt_path = os.path.join(CACHE, "wikitext.json")
    if os.path.exists(wt_path):
        wt = json.load(open(wt_path))
    else:
        wt = {}
        for i in range(0, len(titles), 50):
            d = get(API, dict(action="query", titles="|".join(titles[i:i + 50]), prop="revisions",
                              rvprop="content", rvslots="main", format="json", formatversion="2"))
            for p in d["query"]["pages"]:
                wt[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
        json.dump(wt, open(wt_path, "w"))
    case_titles = sorted(t for t in wt if re.search(r"(CoW: \d{8}|: Case \d+)$", t))
    # image info
    all_imgs = {}
    parsed = {}
    for t in case_titles:
        parsed[t] = parse_wiki_page(t, wt[t])
        for im in parsed[t][4]:
            all_imgs[im["name"]] = None
    ii_path = os.path.join(CACHE, "imageinfo.json")
    ii = json.load(open(ii_path)) if os.path.exists(ii_path) else {}
    need = [n for n in all_imgs if n not in ii]
    for i in range(0, len(need), 50):
        d = get(API, dict(action="query", titles="|".join("File:" + n for n in need[i:i + 50]), prop="imageinfo",
                          iiprop="url|size|mime", format="json", formatversion="2"))
        if not d:
            continue
        norm = {x["to"]: x["from"] for x in d["query"].get("normalized", [])}
        for p in d["query"]["pages"]:
            src = norm.get(p["title"], p["title"])[5:]
            ii[src] = p.get("imageinfo", [None])[0]
            ii[p["title"][5:]] = ii[src]
    json.dump(ii, open(ii_path, "w"))
    for t in case_titles:
        cur, hist, questions, discussion, imgs, is_cow = parsed[t]
        key = re.sub(r"^Cytologically Yours: (Unknowns: )?", "", t)
        if is_cow:
            rid = "peir-cow-" + key[5:]
            date = key[5:9] + "-" + key[9:11] + "-" + key[11:13]
        else:
            ym, cn = re.match(r"(\d{6}): Case (\d+)", key).groups()
            rid = "peir-unk-%s-%s" % (ym, cn)
            date = ym[:4] + "-" + ym[4:]
        images = []
        for n, im in enumerate(imgs, 1):
            info = ii.get(im["name"]) or ii.get(im["name"].replace("_", " "))
            if not info:
                failures.append("no imageinfo: " + im["name"])
                continue
            canon = info["url"]
            url = canon.replace("https://peir.path.uab.edu/", "https://peirmost.ifx.uab.edu/")
            ext = os.path.splitext(url)[1].lower() or ".jpg"
            fn = "images/%s_%d%s" % (rid, n, ext)
            size = save_image(url, os.path.join(OUT_DIR, fn))
            if not size:
                continue
            cap = im["caption"]
            if im["kind"]:
                cap = ("%s: %s" % (im["kind"], cap)).strip(": ").strip()
            images.append(dict(file=fn, original_url=url, canonical_url=canon, width=size[0], height=size[1],
                               caption=cap or None, section=im["section"]))
        rec = dict(
            id=rid, source="peir", source_url=WIKI_PAGE + t.replace(" ", "_"),
            canonical_url="https://peir.path.uab.edu/wiki/" + t.replace(" ", "_"),
            title=t, case_date=date,
            organ_system=cur["organ"], reporting_system=cur.get("rs", "none"),
            specimen=cur.get("specimen"), preparation=None, stain=None,
            clinical_history=hist, question=" / ".join(questions) if questions else None,
            answer_category=cur.get("cat"), answer_diagnosis=cur["dx"], discussion=discussion,
            images=images,
            credit=("UAB Department of Pathology, PEIR (Pathology Education Instructional Resource) wiki, "
                    "'Cytologically Yours' %s. %s" % ("Case of the Week" if is_cow else "Unknowns", NOTICE)),
            license=LICENSE, retrieved=TODAY,
        )
        records.append(rec)


# ---------------------------------------------------------------------- library
ORGAN_MAP = [
    (r"CERVIX|UTERUS|GYNECOLOGIC", "Gynecologic"), (r"URINE|URINARY", "Urine"), (r"PLEURAL FLUID|PERITONEAL|OVARY", "Serous effusion"),
    (r"THYROID", "Thyroid"), (r"BREAST", "Breast"), (r"LIVER|HEPATOBILIARY", "Liver"), (r"STOMACH|GASTROINTESTINAL", "Gastrointestinal"),
    (r"LYMPH", "Lymph node"), (r"LUNG|SPUTUM|RESPIRATORY", "Lung"), (r"BONE", "Bone"), (r"SOFT TISSUE", "Soft tissue"),
    (r"NERVOUS|CEREBROSPINAL|CSF", "CSF"), (r"TRACHOMA", "Conjunctiva"),
]
# blood smears / bacteriology / urinalysis / flagged-for-deletion: not cytopathology
SKIP_LIB = re.compile(r"HEMATOLOGIC: BLOOD|FIMBRIAL|URINARY CAST|TO BE DELETED", re.I)


def lib_part(records):
    d = cached_json("lib_tag1999.json", LIB_API, dict(format="json", method="pwg.tags.getImages", tag_id=1999, per_page=500))
    imgs = d["result"]["images"]
    skipped = []
    for im in sorted(imgs, key=lambda x: int(x["id"])):
        comment = (im.get("comment") or "").strip()
        if SKIP_LIB.search(comment):
            skipped.append(comment)
            continue
        info = cached_json("lib_info_%s.json" % im["id"], LIB_API,
                           dict(format="json", method="pwg.images.getInfo", image_id=im["id"]))
        info = info["result"] if info else {}
        rid = "peir-lib-%s" % im["id"]
        # largest derivative = original upload (element_url)
        url = im["element_url"]
        best = max(im["derivatives"].values(), key=lambda v: (v["width"] or 0) * (v["height"] or 0))
        if (best["width"] or 0) > im["width"]:
            url = best["url"]
        ext = os.path.splitext(url)[1].lower() or ".jpg"
        fn = "images/%s_1%s" % (rid, ext)
        size = save_image(url, os.path.join(OUT_DIR, fn))
        if not size:
            continue
        body = re.sub(r"^CYTOLOGY:\s*", "", comment)
        parts = [p.strip() for p in body.split(":")]
        # leading ALL-CAPS site tokens, rest is the diagnosis text
        site_tokens = []
        while len(parts) > 1 and re.fullmatch(r"[A-Z ]+", parts[0]) and len(parts[0]) < 25:
            site_tokens.append(parts.pop(0))
        dx_text = ": ".join(parts)
        dx_text = re.sub(r";?\s*(CERVICAL SMEARS: GYNECOLOGIC CYTOLOGY|NO OTHER INFO(RMATION)? AVAILABLE)\s*$", "", dx_text, flags=re.I)
        dx = dx_text.strip(" ;,.").capitalize() if dx_text.isupper() else dx_text.strip(" ;,.")
        organ = None
        for rx, o in ORGAN_MAP:
            if re.search(rx, comment, re.I):
                organ = o
                break
        stain = None
        if re.search(r"PAP STAIN", comment):
            stain = "Papanicolaou"
        elif re.search(r"IMMUNOPEROXIDASE|IMMUNOALKALINE|\bIAP\b", comment):
            stain = "Immunocytochemistry"
        elif re.search(r"Gram stain", comment, re.I):
            stain = "Gram"
        specimen = None
        if organ == "Gynecologic":
            specimen = "Cervical smear (Pap test)"
        elif re.search(r"URINE", comment):
            specimen = "Urine"
        elif re.search(r"PLEURAL FLUID", comment):
            specimen = "Pleural fluid"
        elif re.search(r"FINE NEEDLE ASPIRAT", comment, re.I):
            specimen = "Fine-needle aspiration"
        elif re.search(r"cerebrospinal", comment, re.I):
            specimen = "Cerebrospinal fluid"
        records.append(dict(
            id=rid, source="peir", source_url=im["page_url"],
            organ_system=organ, reporting_system="none", specimen=specimen,
            preparation="conventional smear" if organ == "Gynecologic" else None, stain=stain,
            clinical_history=None, question=None, answer_category=None,
            answer_diagnosis=dx, discussion="PEIR Digital Library description: " + comment,
            images=[dict(file=fn, original_url=url, width=size[0], height=size[1], caption=comment)],
            credit="UAB Department of Pathology, PEIR Digital Library%s. %s" % (
                (" (contributor: %s)" % info["author"]) if info.get("author") else "", NOTICE),
            authors=info.get("author"), license=LICENSE, retrieved=TODAY,
            note="Single-image record from the PEIR Digital Library (Piwigo tag 'cytology'); no clinical history.",
        ))
    print("library: skipped %d non-cytopathology images: %s" % (len(skipped), sorted(set(skipped))), file=sys.stderr)


def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    records = []
    wiki_part(records)
    lib_part(records)
    with open(os.path.join(OUT_DIR, "cases.jsonl"), "w") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote %d records; %d images" % (len(records), sum(len(r["images"]) for r in records)))
    if failures:
        print("FAILURES:\n  " + "\n  ".join(failures), file=sys.stderr)


if __name__ == "__main__":
    main()
