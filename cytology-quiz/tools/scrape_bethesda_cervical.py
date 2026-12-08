#!/usr/bin/env python3
"""Scrape the Bethesda System for Reporting Cervical Cytology online atlas
(https://bethesda.soc.wisc.edu/) into data/bethesda_cervical/.

Steps (all resumable; every HTTP response is cached under data/bethesda_cervical/_raw/):
  1. Search/GetInterpretations (POST JSON) -> full item list (Id, Name, Keywords, PrepType, Image, ChapterFigure)
     Search/GetKeywords -> keyword vocabulary
  2. ViewItem.aspx?id=N for every listed item (criteria, notes, magnification, image + BIRST graph links)
  3. Probe ids in gaps and above the max id until 50 consecutive empty pages
  4. Walk selftest.aspx (ASP.NET postbacks): question page, submit, answer page, next ... until results
  5. Download every image (the fancybox "large" link == the only size the site serves)
  6. Build cases.jsonl

Politeness: one request at a time, minimum interval = robots.txt Crawl-delay (10 s at time of writing)
unless --delay is given (never below 0.34 s, i.e. <= 3 req/s), retries with exponential backoff.

Run:  python3 -I tools/scrape_bethesda_cervical.py [--delay SECONDS] [--build-only]
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import date

import requests
from PIL import Image

BASE = "https://bethesda.soc.wisc.edu/"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "data", "bethesda_cervical"))
IMG_DIR = os.path.join(OUT, "images")
RAW = os.path.join(OUT, "_raw")
CASES = os.path.join(OUT, "cases.jsonl")
MISS_RUN = 50
SKIPPED = []  # (site id, reason) for items left out of a build because downloads are incomplete

CHAPTERS = {  # Bethesda System 3rd edition (2015) chapter titles, as used by the atlas
    "1": "Specimen Adequacy",
    "2": "Non-Neoplastic Findings",
    "3": "Endometrial Cells: The How and When of Reporting",
    "4": "Atypical Squamous Cells",
    "5": "Squamous Epithelial Cell Abnormalities",
    "6": "Glandular Epithelial Cell Abnormalities",
    "7": "Other Malignant Neoplasms",
    "8": "Anal Cytology",
    "9": "Adjunctive Testing",
}
PREP = {
    "ThinPrep": "ThinPrep",
    "Surepath": "SurePath",
    "Conventional": "conventional smear",
    "Liquid Based Preparation (LBP)": "liquid-based preparation (type not stated)",
    "Histology": "histology section",
}


# ----------------------------------------------------------------------------- HTTP
class Fetcher:
    def __init__(self, delay):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        self.delay = delay
        self.last = 0.0
        self.count = 0

    def _wait(self):
        dt = time.time() - self.last
        if dt < self.delay:
            time.sleep(self.delay - dt)
        self.last = time.time()

    def req(self, method, url, tries=5, **kw):
        for attempt in range(tries):
            self._wait()
            self.count += 1
            try:
                r = self.s.request(method, url, timeout=60, **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                return r
            except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
                back = min(120, 5 * 2 ** attempt)
                print(f"  ! {method} {url}: {e}; retry in {back}s", flush=True)
                time.sleep(back)
        raise RuntimeError(f"giving up on {url}")


def robots_delay():
    try:
        r = requests.get(BASE + "robots.txt", headers={"User-Agent": UA}, timeout=30)
        txt = r.content.decode("utf-16") if r.content[:2] in (b"\xff\xfe", b"\xfe\xff") else r.text
        m = re.search(r"(?im)^\s*crawl-delay\s*:\s*([\d.]+)", txt)
        return float(m.group(1)) if m else None
    except Exception:
        return None


def wjson(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def wtext(path, txt):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(txt)
    os.replace(tmp, path)


def rtext(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ----------------------------------------------------------------------------- parsing helpers
def clean(s):
    if s is None:
        return None
    s = re.sub(r"(?i)<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def view_divs(page, prefix):
    """Return {DivName: (label, text)} for <div id="{prefix}_divX" class="ViewDiv">."""
    out = {}
    for m in re.finditer(r'<div id="%s_div(\w+)" class="ViewDiv">(.*?)</div>' % re.escape(prefix), page, re.S):
        body = m.group(2)
        lab = re.search(r"<strong>(.*?)</strong>", body, re.S)
        label = clean(lab.group(1)).rstrip(":") if lab else None
        text = clean(re.sub(r"<strong>.*?</strong>", "", body, count=1, flags=re.S))
        out[m.group(1)] = (label, text)
    return out


def href_of(page, elem_id):
    m = re.search(r'<a id="%s"[^>]*href="([^"]*)"' % re.escape(elem_id), page)
    return html.unescape(m.group(1)) if m else None


def abs_url(href):
    p = href.replace("\\", "/")
    p = urllib.parse.unquote(p)
    return urllib.parse.urljoin(BASE, urllib.parse.quote(p, safe="/:"))


def hidden_fields(page):
    return {m.group(1): html.unescape(m.group(2)) for m in
            re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', page)}


# ----------------------------------------------------------------------------- steps
def get_lists(F):
    p = os.path.join(RAW, "interpretations.json")
    if not os.path.exists(p):
        r = F.req("POST", BASE + "Search/GetInterpretations", data=json.dumps({"ShowBirstOnly": False}),
                  headers={"Content-Type": "application/json; charset=utf-8",
                           "X-Requested-With": "XMLHttpRequest"})
        r.raise_for_status()
        wjson(p, r.json())
    k = os.path.join(RAW, "keywords.json")
    if not os.path.exists(k):
        r = F.req("GET", BASE + "Search/GetKeywords", headers={"X-Requested-With": "XMLHttpRequest"})
        r.raise_for_status()
        wjson(k, r.json())
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def item_path(i):
    return os.path.join(RAW, "items", f"{i:04d}.html")


def is_item(page):
    # nonexistent ids return the page template with an empty hlkLargeImage (no href) and no text
    return bool(re.search(r'AtlasInterpretation_hlkLargeImage"[^>]*\bhref=', page))


def get_item(F, i):
    p = item_path(i)
    if os.path.exists(p):
        return rtext(p)
    r = F.req("GET", BASE + f"ViewItem.aspx?id={i}")
    r.raise_for_status()
    wtext(p, r.text)
    return r.text


def probe(F, known):
    pp = os.path.join(RAW, "probe.json")
    res = json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else {}
    hi = max(known)
    gaps = [i for i in range(1, hi) if i not in known]
    for i in gaps:
        if str(i) not in res:
            res[str(i)] = is_item(get_item(F, i))
            wjson(pp, res)
    i, misses = hi + 1, 0
    while misses < MISS_RUN:
        if str(i) not in res:
            res[str(i)] = is_item(get_item(F, i))
            wjson(pp, res)
        misses = 0 if res[str(i)] else misses + 1
        i += 1
    return res


def download(F, url, dest_noext, ext):
    """Download url to dest_noext+ext (resumable). TIFF is converted to PNG for browser use."""
    final = dest_noext + (".png" if ext in (".tif", ".tiff") else ext)
    if os.path.exists(final) and os.path.getsize(final) > 0:
        return final
    r = F.req("GET", url)
    r.raise_for_status()
    ctype = r.headers.get("Content-Type", "")
    if not ctype.startswith("image/"):
        raise RuntimeError(f"not an image: {url} ({ctype})")
    raw_path = dest_noext + ext
    with open(raw_path + ".part", "wb") as f:
        f.write(r.content)
    os.replace(raw_path + ".part", raw_path)
    if final != raw_path:
        with Image.open(raw_path) as im:
            im.load()
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGB")
            im.save(final + ".part", format="PNG")
        os.replace(final + ".part", final)
        os.remove(raw_path)
    return final


def selftest(F):
    """Walk the self test once. Each step's HTML is cached; a complete walk is marked by results.html."""
    d = os.path.join(RAW, "selftest")
    done = os.path.join(d, "results.html")
    if os.path.exists(done):
        return
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):  # partial walk: restart cleanly (server state is per session)
        os.remove(os.path.join(d, f))
    page = F.req("GET", BASE + "selftest.aspx").text
    n = 0
    while True:
        m = re.search(r"Image (\d+) of (\d+)", page)
        if not m or "rblUserInterpretation" not in page:
            break
        n = int(m.group(1))
        wtext(os.path.join(d, f"q{n:02d}.html"), page)
        f = hidden_fields(page)
        # The site reveals the reference interpretation only after an answer is submitted;
        # submit the first option (NILM) so as to add exactly one vote per image.
        f["ctl00$ContentPlaceHolder1$rblUserInterpretation"] = "1"
        f["ctl00$ContentPlaceHolder1$btnSubmitAnswer"] = "Submit"
        page = F.req("POST", BASE + "selftest.aspx", data=f).text
        wtext(os.path.join(d, f"a{n:02d}.html"), page)
        f = hidden_fields(page)
        f["ctl00$ContentPlaceHolder1$btnNextImage"] = "Next Image"
        page = F.req("POST", BASE + "selftest.aspx", data=f).text
        print(f"  selftest image {n} done", flush=True)
    wtext(done, page)


# ----------------------------------------------------------------------------- answer mapping
OVERRIDES = {182: "HSIL", 186: "HSIL"}  # two-panel figures (A/B): report the higher-grade finding

NILM_WORDS = r"trichomonas|candida|actinomyces|repair|atroph|herpes|cytomegalovirus|histiocyte|histocyte|" \
             r"microglandular|menstrual|metaplasia|endocervical cells|reactive|parakeratosis|hyperkeratosis|" \
             r"isospora|taenia|leptothrix|shift in vaginal flora"


def categorize(name, chapter, prep):
    t = (name or "").lower()
    t = re.sub(r"^\s*(fig\.?\s*)?\d+\.\d+\w*\s*(\"alternate\")?\s*", "", t)
    if prep == "Histology":
        return None
    if re.search(r"\bvs\.?\b|versus|borderline\)", t) and not re.search(r"satisfactory", t):
        return None
    if re.search(r"endometrial cells (are )?(present in|shed by) a woman", t):
        return "endometrial cells (woman >=45 y)"
    if re.search(r"^other malignant neoplasm", t):
        return "other malignant neoplasm"
    cats = []
    t2 = t
    if re.search(r"unsatisfactory", t2):
        cats.append("unsatisfactory")
    if re.search(r"asc-h|asc:-h|cannot exclu\w* a high", t2):
        cats.append("ASC-H")
        t2 = re.sub(r"cannot exclu\w* a high[- ]grade squamous intraepithelial lesion", "", t2)
    if re.search(r"asc-us|undetermined significance|uncertain significance", t2):
        cats.append("ASC-US")
    if re.search(r"\blsil\b|low-grade squamous", t2):
        cats.append("LSIL")
    if re.search(r"\bhsil\b|high[- ]grade squamous", t2):
        cats.append("HSIL")
    if re.search(r"squamous cell carcinoma", t2):
        cats.append("SCC")
    if re.search(r"atypical endocervical|atypical glandular", t2):
        cats.append("AGC")
    if re.search(r"atypical endometrial", t2):
        cats.append("AGC")
    if re.search(r"adeno?carcinoma in situ|\bais\b", t2):
        cats.append("AIS")
        t2 = re.sub(r"adeno?carcinoma in situ", "", t2)
    if re.search(r"adeno?carcinoma|adnocarcinoma|ovarian serous carcinoma|metastatic (gastric|colon|breast) carcinoma",
                 t2):
        cats.append("adenocarcinoma")
    if chapter == "7" and not cats:
        cats.append("other malignant neoplasm")
    if re.search(r"\bnilm\b|negative for (squamous )?intraepithelial", t2):
        cats.append("NILM")
    if not cats and re.search(NILM_WORDS, t2):
        cats.append("NILM")
    if not cats and re.search(r"\bsatisfactory", t2):
        cats.append("satisfactory for evaluation")
    cats = list(dict.fromkeys(cats))
    # adequacy statement + interpretation: keep the interpretation
    if len(cats) > 1 and "satisfactory for evaluation" in cats:
        cats.remove("satisfactory for evaluation")
    if len(cats) == 1:
        return cats[0]
    if len(cats) > 1:
        return " + ".join(cats)
    return None


# ----------------------------------------------------------------------------- build
def ahash(path, n=16):
    with Image.open(path) as im:
        g = im.convert("L").resize((n, n), Image.LANCZOS)
        px = list(g.tobytes())
    avg = sum(px) / len(px)
    return int("".join("1" if p > avg else "0" for p in px), 2)


def build(items, probe_res):
    today = date.today().isoformat()
    kw_vocab = None
    records = []
    hashes = {}
    by_id = {x["Id"]: x for x in items}
    for sid in sorted(by_id):
        x = by_id[sid]
        if not os.path.exists(item_path(sid)):
            SKIPPED.append((sid, "item page not downloaded"))
            continue
        page = rtext(item_path(sid))
        pre = "ContentPlaceHolder1_AtlasInterpretation"
        divs = view_divs(page, pre)
        chap, _, fig = (x.get("ChapterFigure") or "").partition(" - ")
        chap, fig = chap.strip(), fig.strip()
        title = clean(x.get("Name")) or (divs.get("Interpretation", (None, None))[1])
        interp = divs.get("Interpretation", (None, None))[1] or title
        criteria = divs.get("CytoCriteria", (None, None))[1]
        notes = divs.get("Notes", (None, None))[1]
        mag = divs.get("Magnification", (None, None))[1]
        prep_raw = divs.get("TypeOfPrep", (None, None))[1] or x.get("PrepType")
        other_divs = {lab: txt for k, (lab, txt) in divs.items()
                      if k not in ("Interpretation", "CytoCriteria", "Notes", "Magnification", "TypeOfPrep")}
        href = href_of(page, pre + "_hlkLargeImage") or x.get("Image")
        small = re.search(r'<img id="%s_imgSmall" src="([^"]*)"' % pre, page)
        url = abs_url(href)
        ext = os.path.splitext(urllib.parse.unquote(url))[1].lower() or ".jpg"
        stem = f"bwisc-{sid:04d}_1"
        fpath = os.path.join(IMG_DIR, stem + (".png" if ext in (".tif", ".tiff") else ext))
        if not os.path.exists(fpath) and not url.lower().endswith("/no_image.jpg"):
            SKIPPED.append((sid, "image not downloaded"))
            continue
        w = h = None
        if os.path.exists(fpath) and not url.lower().endswith("/no_image.jpg"):
            with Image.open(fpath) as im:
                w, h = im.size
            hashes[sid] = ahash(fpath)
        birst = None
        bhref = href_of(page, pre + "_hlkLargeBirstImage")
        if bhref:
            bstem = f"bwisc-{sid:04d}_birst"
            bext = os.path.splitext(bhref)[1].lower() or ".jpg"
            bpath = os.path.join(IMG_DIR, bstem + (".png" if bext in (".tif", ".tiff") else bext))
            if not os.path.exists(bpath):
                SKIPPED.append((sid, "BIRST graph not downloaded"))
                continue
            with Image.open(bpath) as im:
                bw, bh = im.size
            birst = {"file": os.path.relpath(bpath, OUT), "original_url": abs_url(bhref), "width": bw, "height": bh,
                     "caption": "BIRST participant interpretation statistics (reveals the answer)"}
        diag = re.sub(r"^\s*(Fig\.?\s*)?\d+\.\d+\w*\s*(\"alternate\")?\s*", "", interp or "").strip(" .;:,") or None
        fm = re.match(r"\s*(?:Fig\.?\s*)?(\d+\.\d+\w*)", title or "")
        figure_number = fm.group(1) if fm else (fig or None)
        cat = categorize(title, chap, x.get("PrepType"))
        if sid in OVERRIDES:
            cat = OVERRIDES[sid]
        disc = []
        if criteria:
            disc.append("Cytomorphologic criteria: " + criteria)
        if notes:
            disc.append("Explanatory notes: " + notes)
        for lab, txt in other_divs.items():
            if txt:
                disc.append(f"{lab}: {txt}")
        anal = chap == "8" or re.search(r"\banal\b", (x.get("Keywords") or "").lower())
        histo = x.get("PrepType") == "Histology"
        kws = [k.strip() for k in (x.get("Keywords") or "").split(",") if k.strip()]
        caption = title if (interp is None or interp == title) else interp
        rec = {
            "id": f"bwisc-{sid:04d}",
            "source": "bethesda_cervical",
            "source_url": BASE + f"ViewItem.aspx?id={sid}",
            "organ_system": "Gynecologic" if not anal else "Anal",
            "reporting_system": "Bethesda (cervical)",
            "specimen": "Histology" if histo else ("Anal Pap test" if anal else "Cervical Pap test"),
            "preparation": PREP.get(prep_raw) if prep_raw else None,
            "stain": None if (histo or chap == "9") else "Papanicolaou",
            "clinical_history": None,
            "question": None,
            "answer_category": cat,
            "answer_diagnosis": diag,
            "discussion": " ".join(disc) or None,
            "images": [{"file": os.path.relpath(fpath, OUT), "original_url": url, "width": w, "height": h,
                        "caption": caption}],
            "credit": "Image from The Bethesda System for Reporting Cervical Cytology online atlas "
                      "(bethesda.soc.wisc.edu), American Society of Cytopathology / University of Wisconsin",
            "retrieved": today,
            "extra": {
                "site_item_id": sid,
                "chapter": chap or None,
                "chapter_title": CHAPTERS.get(chap),
                "figure_label": fig or None,
                "figure_number": figure_number,
                "atlas_series": ("BIRST" if "BIRST" in fig else "Bethesda 2001 atlas" if fig.startswith("BETHESDA2001")
                                 else "Bethesda 2014 atlas"),
                "title": title,
                "title_truncated_by_site": len(x.get("Name") or "") >= 100,
                "keywords": kws,
                "magnification": mag,
                "preparation_as_listed": prep_raw,
                "thumbnail_url": abs_url(small.group(1)) if small else None,
                "birst_graph": birst,
                "converted_from_tiff": ext in (".tif", ".tiff"),
            },
        }
        if url.lower().endswith("/no_image.jpg"):  # site placeholder: no real image for this item
            rec["images"] = []
            rec["extra"]["image_missing_on_site"] = True
            if os.path.exists(fpath):
                os.remove(fpath)
        records.append(rec)

    # ---- self test
    st_dir = os.path.join(RAW, "selftest")
    st_records = []
    if os.path.exists(os.path.join(st_dir, "results.html")):
        qs = sorted(f for f in os.listdir(st_dir) if re.match(r"q\d+\.html$", f))
        for qf in qs:
            n = int(qf[1:3])
            q = rtext(os.path.join(st_dir, qf))
            a = rtext(os.path.join(st_dir, f"a{n:02d}.html"))
            pre = "ContentPlaceHolder1_SelfTestInformationControl"
            qd, ad = view_divs(q, pre), view_divs(a, pre)
            options = [clean(o) for o in re.findall(r'<label for="ContentPlaceHolder1_rblUserInterpretation_\d+">(.*?)</label>', q)]
            stats = []
            tb = re.search(r'<table[^>]*id="ContentPlaceHolder1_grdInterpretations".*?</table>', a, re.S)
            if tb:
                for row in re.findall(r"<tr>(.*?)</tr>", tb.group(0), re.S):
                    cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
                    if len(cells) == 3:
                        stats.append({"interpretation": cells[0], "count": int(cells[1].replace(",", "")),
                                      "percent": float(cells[2].rstrip("%"))})
            tot = re.search(r"([\d,]+) interpretations were submitted", a)
            href = href_of(q, pre + "_hlkLargeImage")
            url = abs_url(href)
            ext = os.path.splitext(urllib.parse.unquote(url))[1].lower() or ".jpg"
            fpath = os.path.join(IMG_DIR, f"bwisc-st{n:02d}_1" + (".png" if ext in (".tif", ".tiff") else ext))
            with Image.open(fpath) as im:
                w, h = im.size
            hsh = ahash(fpath)
            best = sorted(((bin(hsh ^ v).count("1"), k) for k, v in hashes.items()))[:1]
            related = [f"bwisc-{best[0][1]:04d}"] if best and best[0][0] <= 12 else []
            interp = ad.get("Interpretation", (None, None))[1]
            notes = ad.get("Notes", (None, None))[1]
            hist = qd.get("ClinicHistory", (None, None))[1]
            prep_raw = qd.get("TypeOfPrep", (None, None))[1]
            st_records.append({
                "id": f"bwisc-st{n:02d}",
                "source": "bethesda_cervical",
                "source_url": BASE + "selftest.aspx",
                "organ_system": "Anal" if re.search(r"\banal\b", (hist or "").lower()) else "Gynecologic",
                "reporting_system": "Bethesda (cervical)",
                "specimen": "Anal Pap test" if re.search(r"\banal\b", (hist or "").lower()) else "Cervical Pap test",
                "preparation": PREP.get(prep_raw) if prep_raw else None,
                "stain": "Papanicolaou",
                "clinical_history": hist,
                "question": "Select Your Interpretation:",
                "answer_category": categorize(interp, "", prep_raw),
                "answer_diagnosis": interp,
                "discussion": ("Explanatory notes: " + notes) if notes else None,
                "images": [{"file": os.path.relpath(fpath, OUT), "original_url": url, "width": w, "height": h,
                            "caption": None}],
                "credit": "Image from The Bethesda System for Reporting Cervical Cytology online atlas self-test "
                          "(bethesda.soc.wisc.edu), American Society of Cytopathology / University of Wisconsin",
                "retrieved": today,
                "extra": {
                    "self_test_number": n,
                    "answer_options": options,
                    "participant_interpretations": stats,
                    "participant_total": int(tot.group(1).replace(",", "")) if tot else None,
                    "related_atlas_ids": related,
                    "related_match_distance": best[0][0] if best else None,
                },
            })
    tmp = CASES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records + st_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, CASES)
    return records, st_records


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=None, help="seconds between requests (default: robots Crawl-delay)")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--skip-selftest", action="store_true")
    a = ap.parse_args()
    for d in (IMG_DIR, RAW, os.path.join(RAW, "items")):
        os.makedirs(d, exist_ok=True)
    delay = a.delay
    if delay is None and not a.build_only:
        delay = robots_delay() or 1.0
    delay = max(delay or 1.0, 0.34)
    F = Fetcher(delay)
    print(f"delay {delay}s", flush=True)
    items = get_lists(F)
    known = {x["Id"] for x in items}
    failures = []
    if not a.build_only:
        if not a.skip_selftest:
            selftest(F)
            for qf in sorted(os.listdir(os.path.join(RAW, "selftest"))):
                if re.match(r"q\d+\.html$", qf):
                    q = rtext(os.path.join(RAW, "selftest", qf))
                    href = href_of(q, "ContentPlaceHolder1_SelfTestInformationControl_hlkLargeImage")
                    url = abs_url(href)
                    ext = os.path.splitext(urllib.parse.unquote(url))[1].lower() or ".jpg"
                    try:
                        download(F, url, os.path.join(IMG_DIR, f"bwisc-st{int(qf[1:3]):02d}_1"), ext)
                    except Exception as e:
                        failures.append((qf, str(e)))
        for n, sid in enumerate(sorted(known), 1):
            try:
                page = get_item(F, sid)
                pre = "ContentPlaceHolder1_AtlasInterpretation"
                href = href_of(page, pre + "_hlkLargeImage") or by_img(items, sid)
                url = abs_url(href)
                ext = os.path.splitext(urllib.parse.unquote(url))[1].lower() or ".jpg"
                if not url.lower().endswith("/no_image.jpg"):
                    download(F, url, os.path.join(IMG_DIR, f"bwisc-{sid:04d}_1"), ext)
                bh = href_of(page, pre + "_hlkLargeBirstImage")
                if bh:
                    bu = abs_url(bh)
                    download(F, bu, os.path.join(IMG_DIR, f"bwisc-{sid:04d}_birst"),
                             os.path.splitext(urllib.parse.unquote(bu))[1].lower() or ".jpg")
            except Exception as e:
                failures.append((sid, str(e)))
                print(f"  FAIL {sid}: {e}", flush=True)
            if n % 20 == 0:
                print(f"  items {n}/{len(known)} (requests so far {F.count})", flush=True)
        pr = probe(F, known)
        extra = sorted(int(k) for k, v in pr.items() if v and int(k) not in known)
        print(f"probe: unlisted live ids: {extra}", flush=True)
        wjson(os.path.join(RAW, "failures.json"), failures)
    recs, st = build(items, None)
    print(f"built {len(recs)} atlas records + {len(st)} self-test records; failures {failures}", flush=True)
    if SKIPPED:
        print(f"skipped {len(SKIPPED)} items (incomplete downloads; rerun without --build-only to resume): "
              f"{[i for i, _ in SKIPPED]}", flush=True)


def by_img(items, sid):
    for x in items:
        if x["Id"] == sid:
            return x.get("Image")
    return None


if __name__ == "__main__":
    main()
