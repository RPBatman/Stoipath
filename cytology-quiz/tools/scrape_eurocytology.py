#!/usr/bin/env python3
"""Scrape the Eurocytology e-learning platform (EFCS / EU Leonardo da Vinci project)
into data/eurocytology/{images/,cases.jsonl}.

Run with:  python3 -I tools/scrape_eurocytology.py [--no-images] [--static]

Sources
-------
* www.eurocytology.eu (current WordPress platform). All English "course" pages
  (training packages: cervical, LBC, respiratory, thyroid, head & neck, lymph node,
  breast, effusions, liver, pancreas, urinary, spleen, paediatric, ROSE, CSF ...)
  are enumerated through the public WP REST API (/wp-json/wp/v2/course), which
  returns the same content as the public HTML pages. Figures (image + caption,
  galleries with a "Figure x (a-c)" title) are turned into one record each.
  Images are served from the old Drupal path /sites/default/files/styles/max/...;
  the un-styled original /sites/default/files/images/<name> (largest, original
  bytes) is stored. Old links to lnx.eurocytology.eu are re-pointed to www.
* win.eurocytology.eu/static/eurocytology/ENG (legacy 2005-07 static site, with
  --static): image pages (*img*.html) whose image is not already captured from
  the WordPress site are added (same image bank, older captions).

Usage statement seen on the site (about/the-project, what-is-eurocytology):
"All the images are now protected by a watermark but static images as well as
virtual scans of the cases can be accessed for personal and teaching use."
Footer: "(c) All rights reserved Eurocytology".

Resumable: API/HTML responses cached under .cache/eurocytology/, images already
present (and decodable) are skipped. Polite: <= ~2.5 req/s, browser UA, retries
with backoff (the hosts reset connections frequently and return HTTP 999 when
they dislike a request; both are retried).
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
from io import BytesIO

import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "data", "eurocytology")
IMG_DIR = os.path.join(OUT_DIR, "images")
CACHE_DIR = os.path.join(ROOT, ".cache", "eurocytology")
WWW = "https://www.eurocytology.eu"
STATIC = "https://win.eurocytology.eu/static/eurocytology/"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
MIN_INTERVAL = 0.4
TODAY = datetime.date.today().isoformat()
LICENSE = ("Eurocytology (EFCS): 'All the images are now protected by a watermark but "
           "static images as well as virtual scans of the cases can be accessed for "
           "personal and teaching use.' (www.eurocytology.eu/about/the-project/); "
           "site footer: (c) All rights reserved Eurocytology.")

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.8"})
_last = [0.0]
failures = []


def _wait():
    dt = time.time() - _last[0]
    if dt < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - dt)
    _last[0] = time.time()


def fetch(url, binary=False, tries=8):
    """GET with retries; returns (status, content) - content bytes or text."""
    for i in range(tries):
        _wait()
        try:
            r = session.get(url, timeout=40)
        except requests.RequestException as e:
            time.sleep(min(30, 1.5 * (i + 1)))
            last = repr(e)
            continue
        if r.status_code in (200, 400, 403, 404, 410):
            return r.status_code, (r.content if binary else r.text)
        last = "HTTP %s" % r.status_code
        time.sleep(min(30, 2 * (i + 1)))
    failures.append({"url": url, "error": last})
    return 0, None


def cached(key, url):
    os.makedirs(CACHE_DIR, exist_ok=True)
    p = os.path.join(CACHE_DIR, re.sub(r"[^A-Za-z0-9_.=-]+", "_", key))
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    st, txt = fetch(url)
    if st != 200 and st != 400:
        return None
    with open(p, "w", encoding="utf-8") as f:
        f.write(txt)
    return txt


# ---------------------------------------------------------------- text helpers
def clean(s):
    if s is None:
        return None
    s = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ").replace("\u0092", "'").replace("\u0096", "-")
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


FIG_TITLE = re.compile(r"^(?:Fig(?:ure)?\.?)\s*[0-9][\w.\-]*\)?\s*(?:\([a-z]\s*[-–,]\s*[a-z]\)|\([a-z]\))?\s*[.:\-–]?\s*", re.I)
LETTER = re.compile(r"^\(?([a-h])\)\s+")


def strip_fig_label(t):
    return FIG_TITLE.sub("", t or "").strip() or t


# ------------------------------------------------------------------- organs
AREA_ORGAN = {
    14: "Gynecologic", 15: "Gynecologic", 16: "Lung", 17: "Thyroid", 18: "Head and neck",
    19: "Lymph node", 20: "Breast", 21: "Serous effusion", 22: "Liver", 23: "Pancreas",
    24: "Urine", 25: "Spleen", 27: "Paediatric (various sites)", 28: "Various (ROSE)",
    184: "Cerebrospinal fluid", 185: "Anal",
}
# legacy (2005-07) pages imported without a course_area
LEGACY_ORGAN = {
    "bronchioloalveolar-carcinoma": "Lung", "large-cell-carcinoma": "Lung",
    "small-cell-carcinoma": "Lung", "neuroendocrine-tumours-carcinoid-tumor": "Lung",
    "metastatic-tumours-2": "Lung", "squamous-cell-carcinoma-2": "Lung",
    "bronchial-reserve-cell-hyperplasia": "Lung", "adenocarcinoma": "Urine",
    "undifferentiated-carcinoma": "Head and neck",
}
SPECIMEN = {
    "Gynecologic": "Cervical cytology (Pap smear / LBC)", "Lung": "Respiratory cytology",
    "Thyroid": "Thyroid FNA", "Head and neck": "Head and neck / salivary gland cytology",
    "Lymph node": "Lymph node FNA", "Breast": "Breast FNA", "Serous effusion": "Serous effusion",
    "Liver": "Liver FNA", "Pancreas": "Pancreas FNA / biliary cytology", "Urine": "Urinary tract cytology",
    "Spleen": "Spleen FNA", "Cerebrospinal fluid": "Cerebrospinal fluid",
}

# ---------------------------------------------------------- Bethesda mapping
BETHESDA_RULES = [  # (regex on title/caption, category)
    (r"\bASC-?H\b|cannot exclude HSIL|cannot exclude high", "ASC-H"),
    (r"\bASC-?US\b|ASCUS|atypical squamous (epithelial )?cells? of (undetermined|uncertain) signi", "ASC-US"),
    (r"\bHSIL\b|\bCIN ?[23]\b|\bCIN ?II|high[- ]grade (squamous|dyskaryosis)|(moderate|severe) dyskaryosis|(?<!adeno)carcinoma in situ|\bmoderate dysplasia|\bsevere dysplasia", "HSIL"),
    (r"\bLSIL\b|\bCIN ?1\b|\bCIN ?I\b|low[- ]grade (squamous|dyskaryosis|SIL)|mild dyskaryosis|mild dysplasia|koilocyt", "LSIL"),
    (r"\badenocarcinoma in situ\b|\bAIS\b|\bCGIN\b", "AIS"),
    (r"atypical (endocervical|glandular|endometrial) cells|\bAGC\b|glandular neoplasia of uncertain", "AGC"),
    (r"squamous (cell )?carcinoma|keratini[sz]ing carcinoma", "Squamous cell carcinoma"),
    (r"adenocarcinoma|endometrial carcinoma", "Adenocarcinoma"),
    (r"unsatisfactory|inadequate", "Unsatisfactory"),
    (r"trichomona|candida|actinomyces|herpes|bacterial vaginosis|shift in (the )?flora|"
     r"clue cells|lactobacill|cytolysis|atroph|follicular cervicitis|repair|regenerat|reactive|"
     r"radiation|IUD|squamous metaplasia|metaplastic cells|superficial (squamous )?cells|"
     r"intermediate (squamous )?cells|parabasal|endocervical cells|"
     r"histiocytes|tubal metaplasia|hyperkeratosis|parakeratosis|"
     r"\bnormal\b|benign|negative for", "NILM"),
]
ABNORMAL = re.compile(r"endometrial cells|dyskaryo|dysplasia|\bSIL\b|HSIL|LSIL|CIN|carcinoma|malignan|atypi|ASC|AGC|AIS|neoplas|borderline|suspicious", re.I)


def bethesda(text):
    """Map site's (often UK/WHO) terms to a Bethesda cervical category if unambiguous."""
    if not text:
        return None
    if re.search(r"mimic|pitfall|differential|versus|\bvs\.?\b|resembl|confus|misdiagnos|at risk", text, re.I):
        return None
    hits = []
    for rx, cat in BETHESDA_RULES:
        if re.search(rx, text, re.I):
            if cat == "NILM" and ABNORMAL.search(text):
                continue
            if cat == "Adenocarcinoma" and "AIS" in hits:
                continue
            if cat not in hits:
                hits.append(cat)
    # "squamous cell carcinoma" + "HSIL" in a differential is ambiguous
    if "HSIL" in hits and "LSIL" in hits:
        return None
    if len(hits) == 1:
        return hits[0]
    return None


# ------------------------------------------------------- non-cytology filters
NONCYTO = re.compile(
    r"\bdiagram|\btable\b|\bchart\b|\bgraph\b|algorithm|flow ?chart|chamber\b|source:|"
    r"wikipedia|colposcop|speculum|spatula|cytobrush|endocervical brush|broom|cervex|"
    r"\bdevice|instrument|electron ?micrograph|hysterectomy|surgical specimen|"
    r"rates are|incidence|mortality|workflow|Dr George|title page|menstrual cycle|"
    r"target population|ovarian cycle|Ross and Wilson|screen ?shot|\bmap\b|"
    r"accuracy with|sensitivity|specificity|percentage of|number of (women|cases)|"
    r"\bcurve\b|logo|ThinPrep processor|SurePath processor|imager|vial|"
    r"(the )?microscope\b|equipment|needle (and|&) syringe|syringe holder|"
    r"cameco|ultrasound|\bCT\b scan|radiograph|x-ray|\bMRI?\b|endoscop|EBUS scope|"
    r"macroscop|gross (specimen|appearance)|processor|processing system|scanning system|"
    r"image analysis system|\bhttps?://|accessed from|WebPathology|\bdata taken|reporting rates|"
    r"\bresults of\b|\btrend\b|recommendations for|\bFIGO\b|TNM|vaccination|genome|"
    r"key proteins|(?:Figures?|Fig\.?) \d+[\w,. ]*(?:from|in) [A-Z]|reproduced from (?!the BSCC)|"
    r"(?:taken|adapted) from|Wilson & Jungner|model of the human papillomavirus", re.I)
GENERIC_HEAD = re.compile(
    r"^(introduction|images?|figures?|image library|pitfalls|diagnostic pitfalls|cytolog(y|ic|ical) "
    r"(diagnostic )?features|cytologic diagnostic features|cytological features|key features|"
    r"immunocytochemistry|differential diagnosis|reporting terminology|presentation|nucleus|nuclei|"
    r"cytoplasm|background|main points|clinical features|references|.*image library)$|^\d+[a-z]?\. ", re.I)
# always skipped (literature reproductions, web pictures, devices, charts)
HARD_SKIP = re.compile(
    r"\bhttps?://|(?:Figures?|Fig\.?) [\d.]+[\w,. ]*? (?:from|in) (?!the BSCC)[A-Z]|\(Ref|"
    r"smear taking devices|Preparation of a cervical smear|Screening a conventional|"
    r"examining a cervical smear|workflow|correlation between|reporting rates|processor|"
    r"image analysis system|scanning system|Taking the sample|Fixing a conventional|"
    r"Using a spatula|Devices for collecting|Modified from", re.I)
# chapters / legacy pages that are mostly anatomy, histology, epidemiology, methods:
# keep a figure there only if its own text says it is cytology
STRICT_PAGE = re.compile(
    r"/course/(the-uterus-and-cervix|anatomy-2|endocervical-canal|ectocervix|the-vagina|"
    r"the-female-genital-tract|histological-|clinical-presentation|epidemiology|introduction-to-hpv|"
    r"cervical-cancer-as-a-multi-stage|collection-of-specimens|guidelines-on-laboratory|"
    r"definition-of-quality|estimation-of|recommendations-for-management|clinical-trials|the-pap-test|"
    r"squamocolumnar-junction|biological-relationship|"
    r"cervical-cytology-2/(1|2|3|4|5|6|7|8|11|12)-|automation-and-liquid-based-cytology/(?!liquid-based-cytology)|"
    r"cerebrospinal-fluid|rapid-on-site)", re.I)
CYTO_WORD = re.compile(r"cytolog|smear|\bLBC\b|\bPap\b|aspirat|\bFNA\b|cell block|cytospin|"
                       r"preparation|sputum|\bMGG\b|staining\.", re.I)
HISTO = re.compile(r"LLETZ|cone biopsy|\bp16|^\W*(?:[a-h]\)\s*)?(?:histolog|tissue section|section (?:of|through|showing)|biopsy|"
                   r"cone biopsy|resection|excised|hysterectomy)|\(histology\)|histological section|"
                   r"H&E section|histology (?:of|showing|section)", re.I)
SKIP_FILE = re.compile(r"Pagina|table|logo|Minimum-sample|Screenshot", re.I)


# ---------------------------------------------------------------- image URLs
def original_candidates(src):
    """Largest-first candidate URLs for an <img src>."""
    src = html.unescape(src).strip()
    if src.startswith("file:") or src.startswith("data:"):
        return []
    u = urllib.parse.urljoin(WWW + "/", src)
    p = urllib.parse.urlsplit(u)
    path = p.path
    host = p.netloc
    if host in ("lnx.eurocytology.eu", "www.eurocytology.eu", "eurocytology.eu", "pixael.com"):
        if host == "pixael.com":
            path = re.sub(r"^/eurocit", "", path)
        m = re.match(r"^/sites/default/files/styles/[^/]+/public/(.+)$", path)
        cands = []
        if m:
            cands.append(WWW + "/sites/default/files/" + m.group(1))
            cands.append(WWW + path + ("?" + p.query if p.query else ""))
        else:
            # wp-content/uploads/...-1024x768.jpg -> original
            m2 = re.match(r"^(.*?)-\d+x\d+(\.\w+)$", path)
            if m2:
                cands.append(WWW + m2.group(1) + m2.group(2))
            cands.append(WWW + path)
        return cands
    return [u]


def img_ext(data):
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"GIF8":
        return ".gif"
    return None


def save_image(cands, base, no_images=False, cache={}):
    """Download the first candidate that is a real image; returns dict or None."""
    key = tuple(cands)
    if key in cache:
        return cache[key]
    for ext in (".jpg", ".png", ".gif"):
        fp = os.path.join(IMG_DIR, base + ext)
        if os.path.exists(fp):
            try:
                with Image.open(fp) as im:
                    w, h = im.size
                sc = os.path.join(CACHE_DIR, "sidecars", base + ext + ".json")
                meta = json.load(open(sc)) if os.path.exists(sc) else {}
                res = {"file": "images/" + base + ext, "original_url": meta.get("url", cands[0]),
                       "width": w, "height": h}
                cache[key] = res
                return res
            except Exception:
                os.remove(fp)
    if no_images:
        return {"file": None, "original_url": cands[0], "width": None, "height": None}
    for u in cands:
        st, data = fetch(u, binary=True, tries=6)
        if st != 200 or not data:
            continue
        ext = img_ext(data)
        if not ext:
            continue
        try:
            with Image.open(BytesIO(data)) as im:
                w, h = im.size
        except Exception:
            continue
        os.makedirs(IMG_DIR, exist_ok=True)
        fp = os.path.join(IMG_DIR, base + ext)
        with open(fp, "wb") as f:
            f.write(data)
        os.makedirs(os.path.join(CACHE_DIR, "sidecars"), exist_ok=True)
        with open(os.path.join(CACHE_DIR, "sidecars", base + ext + ".json"), "w") as f:
            json.dump({"url": u}, f)
        res = {"file": "images/" + base + ext, "original_url": u, "width": w, "height": h}
        cache[key] = res
        return res
    failures.append({"url": cands[0] if cands else None, "error": "image not retrievable"})
    cache[key] = None
    return None


# ------------------------------------------------------------- WP courses
def get_courses():
    out = []
    for page in range(1, 60):
        txt = cached("api_course_%d.json" % page,
                     WWW + "/wp-json/wp/v2/course?per_page=100&page=%d" % page)
        if not txt:
            break
        try:
            d = json.loads(txt)
        except ValueError:
            break
        if not isinstance(d, list) or not d:
            break
        out += d
    return out


def get_authors():
    txt = cached("api_authors.json", WWW + "/wp-json/wp/v2/authors?per_page=100")
    try:
        return {a["id"]: a["name"] for a in json.loads(txt)}
    except Exception:
        return {}


BLOCK_RX = re.compile(
    r"(?s)<figure\b.*?</figure>|<(ul|ol)\b[^>]*>.*?</\1>|<h([1-6])\b[^>]*>.*?</h\2>|"
    r"<p\b[^>]*>.*?</p>|<table\b.*?</table>|<img\b[^>]*>")


def blocks_of(content):
    s = re.sub(r'(?s)<div data-object_id=.*?</form>.*?</div></div></div>', "", content)
    s = re.sub(r"(?s)<style\b.*?</style>|<script\b.*?</script>", "", s)
    out = []
    for m in BLOCK_RX.finditer(s):
        g = m.group(0)
        imgs = re.findall(r'<img\b[^>]*?\ssrc="([^"]+)"', g)
        if g.startswith("<figure"):
            cap = re.search(r"(?s)<figcaption[^>]*>(.*?)</figcaption>", g)
            if imgs:
                out.append(("img", imgs, clean(cap.group(1)) if cap else None))
            elif cap:
                out.append(("p", clean(cap.group(1))))
        elif imgs:
            t = clean(re.sub(r"<img\b[^>]*>", " ", g))
            out.append(("img", imgs, None))
            if t:
                out.append(("p", t))
        elif m.group(2):
            t = clean(g)
            if t:
                out.append(("h", int(m.group(2)), t))
        elif g.startswith("<ul") or g.startswith("<ol"):
            items = [clean(x) for x in re.findall(r"(?s)<li\b[^>]*>(.*?)</li>", g)]
            items = [x for x in items if x]
            if items:
                out.append(("list", "; ".join(items)))
        else:
            t = clean(g)
            if t:
                out.append(("p", t))
    return out


def groups_of(blocks):
    """Turn blocks into figure groups: dicts(title, images[(src, caption)], legend, heads, context)."""
    groups = []
    heads = {}
    ctx = []          # text since last heading
    cur = None        # open titled group
    run = None        # open run of uncaptioned images
    used = set()      # legend paragraphs already attached to a run

    def head_path():
        return [heads[k] for k in sorted(heads)]

    def close_run(next_text=None):
        nonlocal run
        if run:
            if next_text and len(next_text) <= 900 and not FIG_TITLE.match(next_text):
                run["legend"] = next_text
                run["legend_pos"] = "after"
                used.add(next_text)
            elif run.get("prev_p") and len(run["prev_p"]) <= 900 and run["prev_p"] not in used:
                run["legend"] = run["prev_p"]
                run["legend_pos"] = "before"
            groups.append(run)
        run = None

    prev = None
    for b in blocks:
        kind = b[0]
        if kind == "h":
            text = b[2]
            if FIG_TITLE.match(text):
                close_run()
                cur = {"title": text, "images": [], "captions": [], "heads": head_path(),
                       "context": " ".join(ctx)[-1500:]}
                groups.append(cur)
                prev = b
                continue
            close_run()
            cur = None
            lvl = b[1]
            heads = {k: v for k, v in heads.items() if k < lvl}
            heads[lvl] = text
            ctx = []
        elif kind in ("p", "list"):
            text = b[1]
            if not text:
                continue
            if kind == "p" and FIG_TITLE.match(text):
                close_run()
                cur = {"title": text, "images": [], "captions": [], "heads": head_path(),
                       "context": " ".join(ctx)[-1500:]}
                groups.append(cur)
            elif cur is not None and kind == "p" and LETTER.match(text):
                cur["captions"].append(text)
            elif cur is not None and kind == "p" and not cur["images"] and len(text) < 600 \
                    and not cur["captions"]:
                cur["captions"].append(text)  # descriptive line directly under the title
            else:
                if run:
                    close_run(text if kind == "p" else None)
                cur = None
                ctx.append(text)
        elif kind == "img":
            srcs, cap = b[1], b[2]
            if cur is not None and not (cap and FIG_TITLE.match(cap) and cur["images"]):
                for s_ in srcs:
                    cur["images"].append((s_, cap if len(srcs) == 1 else None))
                if cap and len(srcs) > 1:
                    cur["captions"].append(cap)
                prev = b
                continue
            cur = None
            if cap:
                close_run()
                groups.append({"title": cap if FIG_TITLE.match(cap) else None,
                               "images": [(s, cap) for s in srcs], "captions": [],
                               "heads": head_path(), "context": " ".join(ctx)[-1500:]})
            else:
                if run is None:
                    run = {"title": None, "images": [], "captions": [], "heads": head_path(),
                           "context": " ".join(ctx)[-1500:],
                           "prev_p": prev[1] if prev and prev[0] == "p" else None}
                for s in srcs:
                    run["images"].append((s, None))
        prev = b
    close_run()
    return [g for g in groups if g["images"]]


def course_root(c, byid):
    seen = set()
    while c.get("parent") and c["parent"] in byid and c["id"] not in seen:
        seen.add(c["id"])
        c = byid[c["parent"]]
    return c


def organ_of(c, root):
    for a in list(c.get("course_area") or []) + list(root.get("course_area") or []):
        if a in AREA_ORGAN:
            return AREA_ORGAN[a]
    return LEGACY_ORGAN.get(root["slug"], LEGACY_ORGAN.get(c["slug"], "Gynecologic"))


def root_author(root, authors):
    names = [authors[a] for a in root.get("authors") or [] if a in authors]
    if names:
        return [re.sub(r"^[a-z]\)\s*", "", n) for n in names]
    t = clean(root["content"]["rendered"]) or ""
    m = re.search(r"Authors?(?: \(V[\d.]+\))?:\s*(.{3,60}?)\s+(?:The |On completion|Introduction)", t)
    if m:
        return [m.group(1).strip()]
    if root["slug"] == "paediatric-cytology":
        return ["Helena Barroca"]
    return []


def stain_prep(text):
    t = text or ""
    stain = None
    if re.search(r"\bMGG\b|May[- ]Gr[uü]nwald|Giemsa", t, re.I):
        stain = "MGG / Giemsa"
    elif re.search(r"Diff[- ]?Quik", t, re.I):
        stain = "Diff-Quik"
    elif re.search(r"\bPap(anicolaou)?\b(?! test| smear)", t, re.I):
        stain = "Papanicolaou"
    elif re.search(r"\bH&E\b|ha?ematoxylin[- ]and[- ]eosin|hematoxylin- eosin", t, re.I):
        stain = "H&E"
    prep = None
    if re.search(r"\bLBC\b|liquid[- ]based|ThinPrep|SurePath", t, re.I):
        prep = ("ThinPrep" if re.search("ThinPrep", t) else "SurePath" if re.search("SurePath", t)
                else "liquid-based (LBC)")
    elif re.search(r"conventional (smear|preparation)", t, re.I):
        prep = "conventional smear"
    elif re.search(r"cell ?block", t, re.I):
        prep = "cell block"
    elif re.search(r"cytospin", t, re.I):
        prep = "cytospin"
    return stain, prep


def short_label(text, maxlen=90):
    """Leading label of a caption (before ':' / ' - ' / '.')."""
    if not text:
        return None
    t = LETTER.sub("", strip_fig_label(text)).strip()
    if len(t) <= maxlen:
        return t.rstrip(". ")
    m = re.match(r"^(.{3,%d}?)(?::\s| [–—-] |\.\s)" % maxlen, t)
    if m:
        return m.group(1).strip()
    return None


def build_wp(no_images):
    courses = get_courses()
    authors = get_authors()
    byid = {c["id"]: c for c in courses}
    print("courses:", len(courses), file=sys.stderr)
    records = []
    seen_files = {}
    stats = {"groups": 0, "skipped_noncyto": 0, "skipped_histo": 0, "skipped_dup": 0,
             "skipped_nonenglish": 0}
    for c in sorted(courses, key=lambda x: x["id"]):
        root = course_root(c, byid)
        link = c["link"]
        if re.search(r"/course/(cervice-2|il-|citologia|.*-italian)", link):
            stats["skipped_nonenglish"] += 1
            continue
        blocks = blocks_of(c["content"]["rendered"])
        groups = groups_of(blocks)
        if not groups:
            continue
        organ = organ_of(c, root)
        auth = root_author(root, authors)
        page_title = clean(c["title"]["rendered"])
        root_title = clean(root["title"]["rendered"])
        k = 0
        for g in groups:
            stats["groups"] += 1
            imgs = []
            for src, cap in g["images"]:
                if cap and re.fullmatch(r"\(?[a-h]?\)?\s*caption here\.?", cap, re.I):
                    cap = None
                fname = urllib.parse.urlsplit(html.unescape(src)).path.rsplit("/", 1)[-1]
                if not fname or SKIP_FILE.search(fname) or src.startswith("file:"):
                    stats["skipped_noncyto"] += 1
                    continue
                if fname in seen_files:
                    stats["skipped_dup"] += 1
                    continue
                imgs.append((src, cap, fname))
            if not imgs:
                continue
            title = g["title"]
            caps = [cap for _, cap, _ in imgs if cap] + g["captions"]
            legend = g.get("legend")
            alltext = " ".join(x for x in [title] + caps + [legend] if x)
            if NONCYTO.search(alltext) and not re.search(r"cytolog|smear|aspirat|FNA|LBC|\bcells?\b", alltext, re.I):
                stats["skipped_noncyto"] += len(imgs)
                continue
            if NONCYTO.search(alltext) and re.search(r"\bdiagram|\btable\b|\bgraph\b|\bchart\b|source:|wikipedia|logo|title page|Ross and Wilson|electron ?micrograph", alltext, re.I):
                stats["skipped_noncyto"] += len(imgs)
                continue
            img_histo = [bool(cap and (HISTO.search(cap) or (re.search(r"histolog", cap, re.I)
                              and not re.search(r"cytolog|smear|aspirat|\bFNA\b|\bLBC\b", cap, re.I))))
                         for _, cap, _ in imgs]
            group_histo = bool(HISTO.search(" ".join(x for x in [title, legend] + g["captions"] if x) or "")) and \
                not re.search(r"cytolog|smear|aspirat|\bFNA\b|LBC|cell block|cytospin|sputum|brush|urine|effusion", alltext, re.I)
            if all(img_histo) or group_histo:
                stats["skipped_histo"] += len(imgs)
                continue
            if not caps and not legend and not title:
                # no caption at all: keep only morphology sections (heading gives context)
                if organ == "Gynecologic" and not re.search(
                        r"cytolog|abnormal|lesion|carcinoma|infection|organism|cell|HSIL|LSIL|ASC|AGC|reactive|benign|normal",
                        " ".join(g["heads"] + [page_title]), re.I):
                    stats["skipped_noncyto"] += len(imgs)
                    continue
            if HARD_SKIP.search(alltext) and "BSCC" not in alltext:
                stats["skipped_noncyto"] += len(imgs)
                continue
            if STRICT_PAGE.search(link) and not CYTO_WORD.search(alltext):
                stats["skipped_noncyto"] += len(imgs)
                continue
            lead = " ".join(x for x in [title, legend] if x) or (caps[0] if caps else "")
            if lead and HISTO.search(lead) and not CYTO_WORD.search(lead):
                stats["skipped_histo"] += len(imgs)
                continue
            k += 1
            rid = "euroc-%d-%02d" % (c["id"], k)
            out_imgs = []
            for j, (src, cap, fname) in enumerate(imgs, 1):
                cands = original_candidates(src)
                if not cands:
                    continue
                base = "%s_%d" % (rid, j)
                res = save_image(cands, base, no_images)
                if not res:
                    continue
                seen_files[fname] = rid
                capt = cap
                if not capt and g["captions"] and len(imgs) > 1:
                    lc = [x for x in g["captions"] if LETTER.match(x) and LETTER.match(x).group(1) == "abcdefgh"[j - 1]]
                    capt = lc[0] if lc else None
                if not capt and len(imgs) == 1:
                    capt = " ".join(g["captions"]) or legend or (strip_fig_label(title) if title else None)
                if capt and img_histo[j - 1]:
                    capt = capt + " [histology]"
                res = dict(res)
                res["caption"] = capt
                res["source_filename"] = fname
                out_imgs.append(res)
            if not out_imgs:
                continue
            # answer
            label = None
            if title:
                label = LETTER.sub("", strip_fig_label(title))
                label = re.split(r"\s\([a-h]\)\s", label)[0].strip(" .")
                if FIG_TITLE.match(label) or len(label) < 3:
                    label = short_label(caps[0]) if caps else None
            elif len({c2 for _, c2, _ in imgs if c2}) == 1 and caps:
                label = short_label(caps[0])
            elif legend:
                label = short_label(legend)
            heads = [h for h in g["heads"] if h and h != page_title]
            section = heads[-1] if heads else None
            if not label:
                label = section or page_title
                answer_note = "answer taken from the page/section heading (no figure caption on source)"
            else:
                answer_note = None
            answer_diag = label
            if title:
                quals = []
            elif organ == "Gynecologic":
                quals = [x for x in [page_title] if x and not GENERIC_HEAD.search(x)]
            else:
                quals = [x for x in [section, page_title] if x and not GENERIC_HEAD.search(x)]
            qual = quals[0].rstrip(" :") if quals else None
            if qual and label and not answer_note and qual.lower() not in label.lower() \
                    and label.lower() not in qual.lower():
                answer_diag = "%s \u2014 %s" % (qual, label)
            cat = None
            rep = "none"
            if organ == "Gynecologic":
                cat = bethesda(label) if label else None
                if not cat and not (label and ABNORMAL.search(label)) and not (label and re.search(
                        r"mimic|pitfall|versus|\bvs\b|differential", label, re.I)):
                    cat = bethesda(answer_diag)
                if not cat and not (title or caps):
                    cat = None
                if cat:
                    rep = "Bethesda (cervical)"
            disc_parts = []
            if title:
                disc_parts.append(title)
            for x in g["captions"]:
                if x not in disc_parts:
                    disc_parts.append(x)
            for x in [cap for _, cap, _ in imgs if cap]:
                if x not in disc_parts:
                    disc_parts.append(x)
            if legend and legend not in disc_parts:
                disc_parts.append(legend)
            if g.get("context"):
                disc_parts.append("Course text: " + g["context"])
            stain, prep = stain_prep(alltext + " " + (g.get("context") or ""))
            rec = {
                "id": rid,
                "source": "eurocytology",
                "source_url": link,
                "title": " > ".join([x for x in [root_title if root is not c else None, page_title] + heads if x]),
                "organ_system": organ,
                "reporting_system": rep,
                "specimen": SPECIMEN.get(organ),
                "preparation": prep,
                "stain": stain,
                "clinical_history": None,
                "question": None,
                "answer_category": cat,
                "answer_diagnosis": answer_diag,
                "discussion": " ".join(disc_parts) or None,
                "images": out_imgs,
                "credit": "Eurocytology e-learning platform (www.eurocytology.eu), European Federation of "
                          "Cytology Societies (EFCS) / Eurocytology project partners" +
                          ("; course author(s): " + ", ".join(auth) if auth else ""),
                "retrieved": TODAY,
                "authors": auth or None,
                "course": root_title,
                "section": section,
                "license": LICENSE,
            }
            if answer_note:
                rec["note"] = answer_note
            if legend:
                rec["legend_position"] = g.get("legend_pos")
            records.append(rec)
    print(json.dumps(stats), file=sys.stderr)
    return records, seen_files


# -------------------------------------------------------- legacy static site
def static_pages():
    """Crawl the legacy ENG static site; returns {url: html}."""
    start = [STATIC + "ENG/Contents.html", STATIC + "ENG/TP1CONTENT.html",
             STATIC + "ENG/TP2CONTENT.html", STATIC + "ENG/TP3content.html"]
    seen, queue, pages = set(), list(start), {}
    while queue:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        key = "static_" + hashlib.md5(u.encode()).hexdigest() + ".html"
        p = os.path.join(CACHE_DIR, key)
        if os.path.exists(p):
            t = open(p, encoding="latin-1").read()
        else:
            st, data = fetch(u, binary=True)
            if st != 200 or not data:
                continue
            os.makedirs(CACHE_DIR, exist_ok=True)
            open(p, "wb").write(data)
            t = data.decode("latin-1")
        pages[u] = t
        t2 = re.sub(r"(?s)<!--.*?-->", "", t)
        for m in re.finditer(r'''(?:href|src)\s*=\s*["']([^"']+)["']''', t2, re.I):
            h = html.unescape(m.group(1)).strip()
            if h.startswith(("mailto:", "javascript:", "#", "file:")):
                continue
            a = urllib.parse.urljoin(u, h).split("#")[0].replace(" ", "%20")
            if a.startswith(STATIC + "ENG/") and re.search(r"\.html?$", a, re.I) and a not in seen:
                queue.append(a)
    return pages


def build_static(seen_files, no_images, start_n, wp_records=()):
    seen_lower = {k.lower() for k in seen_files}
    wp_caps = {(i.get("caption") or "").lower() for r in wp_records for i in r["images"]}
    pages = static_pages()
    print("static pages:", len(pages), file=sys.stderr)
    recs = []
    n = start_n
    for u, t in sorted(pages.items()):
        if not re.search(r"img\w*\.html?$", u, re.I):
            continue
        body = re.sub(r"(?s)<!--.*?-->|<style.*?</style>|<script.*?</script>", "", t)
        imgs = [i for i in re.findall(r'<img[^>]*src="([^"]+)"', body, re.I)
                if not re.search(r"bar\.jpg|ldvlogo|Arrows/|logo|partners", i, re.I)]
        if not imgs:
            continue
        fname = imgs[0].rsplit("/", 1)[-1]
        if fname.lower() in seen_lower:
            continue
        mod = re.search(r'(?s)class="style52"[^>]*>(.*?)</', body)
        module = clean(mod.group(1)) if mod else None
        after = body[body.lower().find(imgs[0].lower()):]
        after = after[after.find(">") + 1:]
        after = re.split(r"(?i)>\s*Return\s*<", after)[0]
        after = re.sub(r"<[^>]*$", "", after)
        text = clean(after) or ""
        # histology / anatomy illustrations of the legacy package (checked visually)
        if re.search(r"cervical/mod7img1|mod3contEimg", u) or re.search(
                r"^(Main salivary glands|Structure of)", text):
            continue
        if not text or text.lower() in wp_caps:
            continue
        if HARD_SKIP.search(text) or NONCYTO.search(text) or (
                (HISTO.search(text) or re.search(r"histolog", text, re.I)) and not CYTO_WORD.search(text)):
            continue
        if module and re.search(r"anatomy|histology of the cervix|epidemiology", module, re.I) \
                and not CYTO_WORD.search(text):
            continue
        rid = "euroc-s-" + re.sub(r"[^A-Za-z0-9]+", "-", urllib.parse.unquote(
            u[len(STATIC + "ENG/"):]).rsplit(".", 1)[0]).strip("-").lower()
        src = urllib.parse.urljoin(u, imgs[0])
        res = save_image([src], rid + "_1", no_images)
        if not res:
            continue
        seen_lower.add(fname.lower())
        organ = "Gynecologic" if "/cervical/" in u else (
            "Lung" if "/respiratory/" in u else "Thyroid" if "/Thyroid/" in u else
            "Head and neck" if "head%20and%20neck" in u else "Lymph node" if "/lymphnode/" in u else
            "Breast" if "/breast/" in u else "Serous effusion" if "/effusions/" in u else
            "Liver" if "/liver/" in u else "Pancreas" if "/pancreas/" in u else
            "Urine" if "/urinary/" in u else "Spleen" if "/spleen/" in u else None)
        cap = text
        cat = bethesda(cap) if organ == "Gynecologic" else None
        rec = {
            "id": rid, "source": "eurocytology", "source_url": u, "title": module,
            "organ_system": organ, "reporting_system": "Bethesda (cervical)" if cat else "none",
            "specimen": SPECIMEN.get(organ), "preparation": stain_prep(cap)[1], "stain": stain_prep(cap)[0],
            "clinical_history": None, "question": None, "answer_category": cat,
            "answer_diagnosis": short_label(cap) or cap[:120],
            "discussion": cap, "images": [dict(res, caption=cap, source_filename=fname)],
            "credit": "Eurocytology legacy training package (win.eurocytology.eu, EU Leonardo da Vinci "
                      "project 2005-07: Imperial College London, Karolinska Institutet, Pomeranian "
                      "Medical University and partner cytology societies)",
            "retrieved": TODAY, "license": LICENSE,
        }
        recs.append(rec)
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--static", action="store_true", help="also add legacy static-site images not on WP")
    ap.add_argument("--dump-groups", metavar="URLRX", help="debug: print parsed groups for matching pages")
    args = ap.parse_args()
    if args.dump_groups:
        for c in get_courses():
            if re.search(args.dump_groups, c["link"]):
                print("=====", c["link"])
                for g in groups_of(blocks_of(c["content"]["rendered"])):
                    print(json.dumps({k: v for k, v in g.items() if k != "context"}, ensure_ascii=False)[:800])
        return
    os.makedirs(OUT_DIR, exist_ok=True)
    recs, seen = build_wp(args.no_images)
    if args.static:
        recs += build_static(seen, args.no_images, 0, recs)
    with open(os.path.join(OUT_DIR, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(CACHE_DIR, "run_summary.json"), "w") as f:
        json.dump({"records": len(recs), "images": sum(len(r["images"]) for r in recs),
                   "failures": failures}, f, indent=1)
    print("records:", len(recs), "images:", sum(len(r["images"]) for r in recs),
          "failures:", len(failures), file=sys.stderr)


if __name__ == "__main__":
    main()
