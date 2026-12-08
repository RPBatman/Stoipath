#!/usr/bin/env python3
"""Scrape the IARC (WHO) screening-group cytology atlases on screening.iarc.fr.

1. "Cytopathology of the uterine cervix - digital atlas" (IARC CancerBase No. 8,
   Frappart L, Fontaniere B, Lucas E, Sankaranarayanan R, 2004)
   -> data/iarc_cervix/   (one record per atlas image; ids iarc-<imageId>)
2. Cytology images inside the "Atlas of breast cancer early detection" (FNAC
   reporting-terminology figures + case studies that contain FNAC smears)
   -> data/iarc_breast/   (ids iarcbr-...)

The site is now a static archive behind a Vue SPA: each legacy PHP page is stored
as /pages/<page.php>/<hash>.html and /pages/<page.php>/index.json maps the
(sorted, url-encoded) query string to that file.  We read those directly.

Largest image: the fancybox target pic/<Id>.jpg (756x570); list pages only show
pic/s<Id>.jpg thumbnails (100x75).

Usage: python3 -I tools/scrape_iarc_cervix.py   (run from cytology-quiz/)
Resumable: HTML cached in data/<src>/_raw/, images skipped if present.
"""
import datetime
import html
import json
import os
import re
import struct
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://screening.iarc.fr"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
TODAY = datetime.date.today().isoformat()
MIN_INTERVAL = 0.4  # <= 3 req/s

CERVIX_DIR = os.path.join(HERE, "data", "iarc_cervix")
BREAST_DIR = os.path.join(HERE, "data", "iarc_breast")

LICENSE = ("© International Agency for Research on Cancer (IARC/WHO). Cervix atlas copyright page: '© IARC 2003 ... All rights reserved' "
           "(Protocol 2 of the Universal Copyright Convention); IARC 'welcomes requests for permission "
           "to reproduce or translate its publications' (atlascopyright.php). Site footer links IARC "
           "Terms of use (publications.iarc.fr/Terms-Of-Use, not reachable from here). "
           "Copied for private educational self-assessment only; do not redistribute without IARC permission.")
CERVIX_CREDIT = ("Image from IARC, Histopathology and Cytopathology of the Uterine Cervix - Digital Atlas "
                 "(IARC CancerBase No. 8), eds. Frappart L, Fontanière B, Lucas E, Sankaranarayanan R; "
                 "International Agency for Research on Cancer / WHO (screening.iarc.fr)")
BREAST_CREDIT = ("Image from IARC, Atlas of Breast Cancer Early Detection, "
                 "International Agency for Research on Cancer / WHO (screening.iarc.fr)")

_last = [0.0]
_lock = threading.Lock()


def _throttle():
    with _lock:
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()


def fetch(url, binary=False, tries=5):
    for attempt in range(tries):
        _throttle()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                ctype = r.headers.get("Content-Type", "")
            return data, ctype
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            if code == 404:
                return None, ""
            print(f"  retry {attempt+1} {url}: {e}", file=sys.stderr)
            time.sleep(2 ** attempt)
    return None, ""


_idx_cache = {}


def page_index(page):
    if page not in _idx_cache:
        raw, _ = fetch(f"{BASE}/pages/{page}/index.json")
        _idx_cache[page] = json.loads(raw.decode("utf-8")) if raw else {}
    return _idx_cache[page]


def qkey(query):
    """Same key normalisation the SPA uses: decode, re-encode, sort."""
    parts = [p for p in query.lstrip("?").split("&") if p]
    out = []
    for p in parts:
        k, _, v = p.partition("=")
        k = urllib.parse.unquote_plus(k)
        v = urllib.parse.unquote_plus(v)
        out.append(f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}")
    return "&".join(sorted(out))


def get_page(raw_dir, page, query):
    """Return (html_text, archive_url) for legacy page?query, cached."""
    idx = page_index(page)
    key = qkey(query)
    if key not in idx:
        return None, None
    fname = idx[key][0]
    os.makedirs(raw_dir, exist_ok=True)
    cache = os.path.join(raw_dir, f"{page}__{fname}")
    url = f"{BASE}/pages/{page}/{fname}"
    if os.path.exists(cache):
        return open(cache, encoding="utf-8").read(), url
    raw, _ = fetch(url)
    if raw is None:
        return None, url
    text = raw.decode("utf-8", errors="replace")
    with open(cache, "w", encoding="utf-8") as f:
        f.write(text)
    return text, url


def clean(s):
    if s is None:
        return None
    s = re.sub(r"(?i)<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def jpeg_size(data):
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        L = struct.unpack(">H", data[i + 2:i + 4])[0]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + L
    return None


def png_size(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    return None


def download(url, dest):
    """Download image; return (w,h) or None. Skips existing valid files."""
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        data = open(dest, "rb").read()
    else:
        data, ctype = fetch(url, binary=True)
        if not data or "text/html" in ctype:
            return None
        if not (jpeg_size(data) or png_size(data)):
            return None
        with open(dest, "wb") as f:
            f.write(data)
    return jpeg_size(data) or png_size(data)


# --------------------------------------------------------------------------- cervix

# IARC category code -> Bethesda (cervical) category, only where unambiguous.
CAT_MAP = {
    "A1": "unsatisfactory",
    "D1": "NILM", "D2": "NILM", "D2a": "NILM", "D2b": "NILM", "D2c": "NILM",
    "D3": "NILM", "D5": "NILM", "D5a": "NILM", "D5b": "NILM", "D6": "NILM",
    "E1a": "NILM", "E1b": "NILM", "E1c": "NILM", "E1d": "NILM", "E1e": "NILM", "E1g": "NILM",
    "E2": "NILM", "E2a": "NILM", "E2b": "NILM", "E2c": "NILM", "E2d": "NILM", "E2e": "NILM",
    "E2f1": "NILM", "E2f2": "NILM", "E2f4": "NILM",
    "E2f3": "endometrial cells (woman >=40 y, Bethesda 2001)",
    "F1a1a": "ASC-US", "F1a1c": "ASC-US",
    "F1a2a": "ASC-H",
    "F1b": "LSIL",
    "F1c2": "HSIL", "F1c4": "HSIL",
    "F1d": "SCC",
    "F2a": "AGC", "F2b": "AIS", "F2c": "adenocarcinoma",
    "G1": "adenocarcinoma",
    "G2": "other malignant neoplasm",
    # deliberately unmapped: A2* (preparation methods), F1/F1a/F1a1/F1a2/F1c/F2 (headers),
    # F1a1b "ASC-US, yes or no?", F1a2b "ASC-H or HSIL?", F1c1 "LSIL or HSIL?"
}
PREP_HINT = {"A2b": "liquid-based preparation", "A2e": "liquid-based preparation",
             "A2a": "conventional smear", "A2d": "conventional smear"}
HISTO_RE = re.compile(r"histological section|tissue section|section of the (cervix|biopsy)|\bH&E\b|haematoxylin[- ]eosin|hematoxylin[- ]eosin", re.I)


def parse_tree(main_html):
    """Return ordered list of (cat, label, path[list of ancestor labels])."""
    out = []
    i = main_html.find("Material & Methods")
    seg = main_html[i - 300:]
    seg = seg[:seg.find("</div></div>", seg.find("Malignant lymphoma"))] if "Malignant lymphoma" in seg else seg
    heading = None
    stack = {}
    token_re = re.compile(
        r'<h4 class="panel-title">(?P<h>[^<]+)</h4>'
        r'|<div class="list-group-item-(?P<lvl>\d)">(?:<A href="/atlascyto(?:_list|beth|stain)?\.php\?cat=(?P<cat>[^&"]+)[^"]*">)?(?P<lab>[^<]+)'
        r'|<A class="list-group-item-3" href="/atlascyto_list\.php\?cat=(?P<cat3>[^&"]+)[^"]*">(?P<lab3>[^<]+)', re.I)
    for m in token_re.finditer(seg):
        if m.group("h"):
            heading = clean(m.group("h"))
            stack = {0: heading}
        elif m.group("lvl"):
            lvl = int(m.group("lvl"))
            lab = clean(m.group("lab"))
            stack = {k: v for k, v in stack.items() if k < lvl}
            stack[lvl] = lab
            if m.group("cat"):
                out.append((m.group("cat"), lab, [stack[k] for k in sorted(stack) if k < lvl]))
        else:
            lab = clean(m.group("lab3"))
            out.append((m.group("cat3"), lab, [stack[k] for k in sorted(stack) if k < 3]))
    return out


def parse_list(list_html):
    rows = []
    for m in re.finditer(r'<Tr><Td><a href="/atlascyto_detail\.php\?Id=([^&"]+)&cat=([^&"]*)&flag=0&lang=1">'
                         r'.*?<Td valign = top>(.*?)</Td></Tr>', list_html, re.S | re.I):
        rows.append((m.group(1), m.group(2), clean(m.group(3))))
    return rows


def parse_detail(det_html):
    title = None
    m = re.search(r"<h1>(.*?)&nbsp;", det_html, re.S)
    if m:
        title = clean(m.group(1))
    imgs = []
    for m in re.finditer(r'<a class="fancybox"[^>]*href="([^"]+)"[^>]*>.*?</a>(?:<br>)*\s*<i>(.*?)</i>', det_html, re.S | re.I):
        imgs.append((m.group(1), clean(m.group(2))))
    if not imgs:
        for m in re.finditer(r'<a class="fancybox"[^>]*href="(pic/[^"]+)"', det_html, re.I):
            imgs.append((m.group(1), None))
    return title, imgs


def scrape_cervix():
    raw_dir = os.path.join(CERVIX_DIR, "_raw")
    img_dir = os.path.join(CERVIX_DIR, "images")
    os.makedirs(img_dir, exist_ok=True)
    main, main_url = get_page(raw_dir, "atlascyto.php", "lang=1")
    tree = parse_tree(main)
    print(f"cervix: {len(tree)} menu categories", file=sys.stderr)
    # list pages archived but not linked from the menu (e.g. F1, F2): derive path from parent code
    known = {c for c, _, _ in tree}
    by_code = {c: (lab, path) for c, lab, path in tree}
    extra_names = {"F1": "Abnormalities of squamous cells", "F2": "Abnormalities of glandular cells"}
    for k in page_index("atlascyto_list.php"):
        q = dict(urllib.parse.parse_qsl(k))
        c = q.get("cat")
        if q.get("lang") != "1" or not c or c in known or c == "null":
            continue
        parent = next((c[:n] for n in range(len(c) - 1, 0, -1) if c[:n] in by_code), None)
        path = (by_code[parent][1] + [by_code[parent][0]]) if parent else []
        tree.append((c, extra_names.get(c, f"(unlisted category {c})"), path))
        known.add(c)
    # prefetch detail pages + images in parallel (global throttle keeps <= 2.5 req/s)
    jobs = []
    for cat, label, path in tree:
        lst, _ = get_page(raw_dir, "atlascyto_list.php", f"cat={cat}&lang=1")
        for iid, rcat, _cap in parse_list(lst or ""):
            jobs.append((iid, rcat))

    def pre(job):
        iid, rcat = job
        det, _ = get_page(raw_dir, "atlascyto_detail.php", f"Id={iid}&cat={rcat}&flag=0&lang=1")
        _, imgs = parse_detail(det) if det else (None, [])
        for k, (href, _c) in enumerate(imgs or [(f"pic/{iid}.jpg", None)], 1):
            ext = os.path.splitext(href)[1].lower() or ".jpg"
            fname = f"iarc-{iid}" + (f"_{k}" if len(imgs) > 1 else "") + ext
            download(urllib.parse.urljoin(BASE + "/", href.replace(" ", "%20")), os.path.join(img_dir, fname))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(pre, jobs))
    print(f"prefetched {len(jobs)} rows", file=sys.stderr)
    seen = set()
    records = []
    failures = []
    for cat, label, path in tree:
        lst, lst_url = get_page(raw_dir, "atlascyto_list.php", f"cat={cat}&lang=1")
        if lst is None:
            continue
        rows = parse_list(lst)
        print(f"  {cat:6s} {len(rows):3d}  {' > '.join(path + [label])}", file=sys.stderr)
        for n, (iid, rcat, list_caption) in enumerate(rows, 1):
            if iid in seen:
                continue
            seen.add(iid)
            det, det_url = get_page(raw_dir, "atlascyto_detail.php", f"Id={iid}&cat={rcat}&flag=0&lang=1")
            title, imgs = (parse_detail(det) if det else (None, []))
            if not imgs:
                imgs = [(f"pic/{iid}.jpg", None)]
            images = []
            for k, (href, cap) in enumerate(imgs, 1):
                src = urllib.parse.urljoin(BASE + "/", href.replace(" ", "%20"))
                ext = os.path.splitext(href)[1].lower() or ".jpg"
                fname = f"iarc-{iid}" + (f"_{k}" if len(imgs) > 1 else "") + ext
                size = download(src, os.path.join(img_dir, fname))
                if not size:
                    failures.append((iid, src))
                    continue
                caption = cap or list_caption
                if caption and HISTO_RE.search(caption):
                    caption = "histology: " + caption
                images.append({"file": f"images/{fname}", "original_url": src,
                               "width": size[0], "height": size[1], "caption": caption,
                               "thumbnail_url": f"{BASE}/pic/s{iid}.jpg"})
            if not images:
                continue
            legend = imgs[0][1] or list_caption
            bcat = CAT_MAP.get(cat)
            cat_path = " > ".join(path + [label])
            disc = f"IARC atlas section: {cat_path}. Legend: {legend}" if legend else f"IARC atlas section: {cat_path}."
            prep = PREP_HINT.get(cat)
            if not prep and legend:
                if re.search(r"liquid[- ]based|thinprep|surepath|\bLBC\b", legend, re.I):
                    prep = "liquid-based preparation"
            records.append({
                "id": f"iarc-{iid}",
                "source": "iarc_cervix",
                "source_url": f"{BASE}/atlascyto_detail.php?Id={iid}&cat={rcat}&flag=0&lang=1",
                "archive_url": det_url,
                "organ_system": "Gynecologic",
                "reporting_system": "Bethesda (cervical)" if bcat else "none",
                "specimen": "Cervical cytology (Pap)",
                "preparation": prep,
                "stain": "Papanicolaou" if not (legend and re.search(r"\b(MGG|Giemsa|H&E)\b", legend)) else None,
                "clinical_history": None,
                "question": None,
                "answer_category": bcat,
                "answer_diagnosis": title or label,
                "discussion": disc,
                "images": images,
                "credit": CERVIX_CREDIT,
                "license": LICENSE,
                "retrieved": TODAY,
                "title": title or label,
                "atlas_category_code": cat,
                "atlas_category_path": path + [label],
                "atlas_order": n,
            })
    return records, failures


# --------------------------------------------------------------------------- breast

CYTO_RE = re.compile(r"\b(?:smears?|Giemsa|MGG|FNAC|aspirat\w*|cytolog\w*|cytospin)\b|\bPap\s*[;,)x×]|\bPAP x", re.I)
HISTO_B_RE = re.compile(r"\b(H&E|Section|Cut section|Gross|core needle biopsy|histolog\w*|MRM slices)\b", re.I)


def fancy_items(page_html):
    out = []
    for m in re.finditer(r'<a class="fancybox"[^>]*?title="([^"]*)"[^>]*?href="([^"]+)"', page_html, re.I | re.S):
        out.append((clean(m.group(1)), m.group(2)))
    return out


def breast_text_sections(page_html):
    """Plain text of the case body (between the 'Click on the pictures' hint and the inline script)."""
    i = page_html.find("Click on the pictures")
    j = page_html.find("jQuery(document)", i if i >= 0 else 0)
    seg = page_html[i:j] if i >= 0 else page_html
    seg = re.sub(r"(?is)<script.*?</script>", " ", seg)
    seg = re.sub(r'(?is)<a class="fancybox".*?</a>', " ", seg)
    seg = seg.replace("&#8227;", " ; ").replace("&#8226;", " ; ")
    t = clean(seg) or ""
    t = re.sub(r"^Click on the pictures to magnify and display the legends\s*", "", t)
    t = re.sub(r"(\s*;\s*)+", " ; ", t)
    return t


def field(text, label, stops):
    m = re.search(re.escape(label) + r"\s*:?\s*(.*?)\s*(?=" + "|".join(re.escape(x) for x in stops) + r"|$)", text, re.S)
    if not m:
        return None
    v = m.group(1).strip(" ;")
    return v or None


def scrape_breast():
    raw_dir = os.path.join(BREAST_DIR, "_raw")
    img_dir = os.path.join(BREAST_DIR, "images")
    os.makedirs(img_dir, exist_ok=True)
    records, failures = [], []

    def save(prefix_id, items, page_url):
        images = []
        for k, (cap, href) in enumerate(items, 1):
            src = urllib.parse.urljoin(BASE + "/", urllib.parse.quote(href, safe="/()"))
            ext = os.path.splitext(href)[1].lower() or ".jpg"
            fname = f"{prefix_id}_{k}{ext}"
            size = download(src, os.path.join(img_dir, fname))
            if not size:
                failures.append((prefix_id, src))
                continue
            if re.search(r"\b(Gross|Cut section|MRM slices|Macroscop)", cap or "", re.I) and not CYTO_RE.search(cap or ""):
                cap = "gross (histology correlation): " + cap
            elif HISTO_B_RE.search(cap or "") and not CYTO_RE.search(cap or ""):
                cap = "histology: " + cap
            images.append({"file": f"images/{fname}", "original_url": src,
                           "width": size[0], "height": size[1], "caption": cap})
        return images

    # (a) FNAC reporting terminology figures (C1-C5) and stain comparison smears
    for idx_no, section in ((123, "Reporting terminology"), (121, "Staining procedure")):
        page, url = get_page(raw_dir, "atlasbreastdetail.php", f"Index={idx_no:03d}&e=")
        if not page:
            continue
        for cap, href in fancy_items(page):
            if not re.search(r"\((Pap|Giemsa|H&E|MGG)[;,]", cap or ""):
                continue  # equipment / tables, not micrographs
            m = re.match(r"(C[1-5]):\s*(.*?)\.?\s*\(", cap)
            rid = f"iarcbr-fig-{re.sub(r'[^0-9a-z]+', '', href.lower().split('/')[-1].rsplit('.', 1)[0])}"
            imgs = save(rid, [(cap, href)], url)
            if not imgs:
                continue
            records.append({
                "id": rid, "source": "iarc_breast",
                "source_url": f"{BASE}/atlasbreastdetail.php?Index={idx_no:03d}&e=",
                "archive_url": url,
                "organ_system": "Breast", "reporting_system": "none",
                "specimen": "Breast fine-needle aspiration",
                "preparation": "conventional smear",
                "stain": (re.search(r"\((Pap|Giemsa|H&E|MGG)", cap).group(1)).replace("Pap", "Papanicolaou"),
                "clinical_history": None, "question": None,
                "answer_category": f"{m.group(1)} ({m.group(2)})" if m else None,
                "answer_diagnosis": m.group(2) if m else cap,
                "discussion": f"IARC Atlas of breast cancer early detection, Cytopathology of the breast > {section}. "
                              "Categories C1-C5 are the atlas's breast FNAC reporting categories (not IAC Yokohama). Legend: " + cap,
                "images": imgs, "credit": BREAST_CREDIT, "license": LICENSE, "retrieved": TODAY,
                "title": section,
            })

    # (b) case studies (atlasbreastdiag_detail.php) that contain cytology smears
    idx = page_index("atlasbreastdiag_detail.php")
    case_keys = {}
    for k in idx:
        if not k or "Id=" not in k:
            continue
        q = dict(urllib.parse.parse_qsl(k, keep_blank_values=True))
        cid = q.get("Id")
        # prefer the variant with a FinalDiag (gives the diagnosis label); keep first otherwise
        if cid and (cid not in case_keys or (q.get("FinalDiag") and not case_keys[cid].get("FinalDiag"))):
            case_keys[cid] = q
    # case-list labels: FinalDiag code -> label (from the breast menu)
    menu, _ = get_page(raw_dir, "atlasbreast.php", "lang=1")
    diag_label = {}
    for m in re.finditer(r'atlasbreastdiag_list\.php\?FinalDiag=([^&"]+)&e=[^"]*"[^>]*>([^<]+)', menu or ""):
        diag_label[urllib.parse.unquote(m.group(1))] = clean(m.group(2))
    print(f"breast: {len(case_keys)} case ids", file=sys.stderr)
    for cid in sorted(case_keys):
        q = case_keys[cid]
        query = urllib.parse.urlencode(q)
        page, url = get_page(raw_dir, "atlasbreastdiag_detail.php", query)
        if not page:
            continue
        items = fancy_items(page)
        cyto = [(c, h) for c, h in items if CYTO_RE.search(c or "") and not re.search(r"H&E|mammogra|ultrasound|\bMRI\b|\bCBE\b", c or "", re.I)]
        if not cyto:
            continue
        histo = [(c, h) for c, h in items if (c, h) not in cyto and HISTO_B_RE.search(c or "")]
        rid = f"iarcbr-case-{cid}"
        imgs = save(rid, cyto + histo, url)
        if not imgs:
            continue
        text = breast_text_sections(page)
        fd = q.get("FinalDiag") or None
        fd_label = diag_label.get(fd, fd)
        age = field(text, "Age", ["Clinical presentation", "Mammography", "Ultrasound"])
        pres = field(text, "Clinical presentation", ["Mammography", "Ultrasound", "MRI", "Breast composition", "Cytology", "BI-RADS"])
        cyto_desc = field(text, "Cytological description", ["; Reporting category", "Reporting category", "; Diagnosis"])
        rep_cat = field(text, "Reporting category", ["; Diagnosis", "Diagnosis:"])
        cyto_dx = field(text, "; Diagnosis", ["; Comments", "Histopathology", "Case summary"])
        histo = field(text, "Histological type", ["; Histological grade", "Histological grade"])
        summary = field(text, "Case summary", ["Learning points"])
        learning = field(text, "Learning points", ["\x00"])
        sample = field(text, "Type of sample", ["; Site of biopsy", "Site of biopsy"])
        hist_parts = [f"Age {age}." if age else None, pres]
        clinical = " ".join(x for x in hist_parts if x) or None
        disc = []
        if cyto_desc:
            disc.append("Cytology: " + cyto_desc)
        if rep_cat or cyto_dx:
            disc.append(f"Cytology report: {rep_cat or '?'} - {cyto_dx or '?'}")
        if histo:
            disc.append("Histopathology: " + histo)
        if summary:
            disc.append("Case summary: " + summary)
        if learning:
            disc.append("Learning points: " + learning)
        records.append({
            "id": rid, "source": "iarc_breast",
            "source_url": f"{BASE}/atlasbreastdiag_detail.php?{query}",
            "archive_url": url,
            "organ_system": "Breast", "reporting_system": "none",
            "specimen": f"Breast {sample}" if sample else "Breast fine-needle aspiration",
            "preparation": "conventional smear",
            "stain": None,
            "clinical_history": clinical,
            "question": None,
            "answer_category": rep_cat,
            "answer_diagnosis": cyto_dx or fd_label,
            "discussion": " ".join(disc) or None,
            "final_diagnosis_histology": histo,
            "case_list_label": fd_label,
            "page_text": text,
            "images": imgs, "credit": BREAST_CREDIT, "license": LICENSE, "retrieved": TODAY,
            "title": f"IARC breast atlas case {cid}",
        })
    return records, failures


def write(dirpath, records):
    os.makedirs(dirpath, exist_ok=True)
    keep = {os.path.basename(i["file"]) for r in records for i in r["images"]}
    imgdir = os.path.join(dirpath, "images")
    for f in os.listdir(imgdir):
        if f not in keep:
            os.remove(os.path.join(imgdir, f))  # orphans from earlier runs
    with open(os.path.join(dirpath, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    which = sys.argv[1:] or ["cervix", "breast"]
    if "cervix" in which:
        recs, fails = scrape_cervix()
        write(CERVIX_DIR, recs)
        print(f"cervix: {len(recs)} records, {sum(len(r['images']) for r in recs)} images, {len(fails)} failures", file=sys.stderr)
        for f in fails:
            print("  FAIL", f, file=sys.stderr)
    if "breast" in which:
        recs, fails = scrape_breast()
        write(BREAST_DIR, recs)
        print(f"breast: {len(recs)} records, {sum(len(r['images']) for r in recs)} images, {len(fails)} failures", file=sys.stderr)
        for f in fails:
            print("  FAIL", f, file=sys.stderr)


if __name__ == "__main__":
    main()
