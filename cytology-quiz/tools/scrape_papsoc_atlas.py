#!/usr/bin/env python3
"""Scrape the Papanicolaou Society of Cytopathology Image Atlas (Coppermine gallery)
at https://www.papsociety.org/atlas/ into data/papsoc_atlas/{images/,cases.jsonl}.

Run with:  python3 -I tools/scrape_papsoc_atlas.py [--probe-max-album 80]

Resumable: every fetched HTML page is cached under CACHE_DIR, and images already
present in images/ (and decodable) are not downloaded again. Polite: <= ~2.5 req/s,
browser-like User-Agent, retries with exponential backoff.
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.parse
from io import BytesIO

import requests
from bs4 import BeautifulSoup
from PIL import Image

BASE = "https://www.papsociety.org/atlas/"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # cytology-quiz/
OUT_DIR = os.path.join(ROOT, "data", "papsoc_atlas")
IMG_DIR = os.path.join(OUT_DIR, "images")
CACHE_DIR = os.path.join(ROOT, ".cache", "papsoc_atlas")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
MIN_INTERVAL = 0.4  # seconds between requests (<= 2.5 req/s)

CREDIT = ("Image courtesy of the Papanicolaou Society of Cytopathology Image Atlas "
          "(www.papsociety.org/atlas); The Bethesda System for Reporting Thyroid "
          "Cytopathology. Used for educational purposes with credit to the "
          "Papanicolaou Society of Cytopathology and The Bethesda System for "
          "Reporting Thyroid Cytopathology.")

# Coppermine category id -> Bethesda thyroid diagnostic category
BETHESDA = {
    2: ("I", "Nondiagnostic"),
    3: ("II", "Benign"),
    4: ("III", "Atypia of undetermined significance (AUS)"),
    5: ("IV", "Follicular neoplasm"),
    6: ("V", "Suspicious for malignancy"),
    7: ("VI", "Malignant"),
}

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
_last = [0.0]
failures = []


def _wait():
    dt = time.time() - _last[0]
    if dt < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - dt)
    _last[0] = time.time()


def fetch(url, binary=False, tries=5):
    """GET with retries/backoff. Returns (status, content) ; status 404 is not retried."""
    delay = 2.0
    for attempt in range(tries):
        _wait()
        try:
            r = session.get(url, timeout=60)
            if r.status_code == 404:
                return 404, None
            if r.status_code == 200:
                return 200, (r.content if binary else r.content.decode("utf-8", "replace"))
            err = "HTTP %d" % r.status_code
        except requests.RequestException as e:
            err = repr(e)
        print("  retry %d %s: %s" % (attempt + 1, url, err), file=sys.stderr)
        time.sleep(delay)
        delay *= 2
    return -1, None


def cache_path(key):
    return os.path.join(CACHE_DIR, re.sub(r"[^A-Za-z0-9_.=-]+", "_", key) + ".html")


def get_page(rel):
    """Fetch an atlas page (relative URL), cached on disk."""
    p = cache_path(rel)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    st, txt = fetch(BASE + rel)
    if st != 200:
        failures.append({"url": BASE + rel, "status": st})
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(txt)
    return txt


def clean(s):
    if s is None:
        return None
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


# ---------------------------------------------------------------- enumeration
def parse_category_page(txt):
    """Return (list of (album_id, album_name)), max page number."""
    soup = BeautifulSoup(txt, "html.parser")
    albums = []
    seen = set()
    for a in soup.select("span.alblink a[href^='thumbnails.php?album=']"):
        m = re.match(r"thumbnails\.php\?album=(\d+)$", a["href"])
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            albums.append((int(m.group(1)), clean(a.get_text())))
    if not albums:  # fallback: any album link with text
        for a in soup.find_all("a", href=re.compile(r"^thumbnails\.php\?album=\d+$")):
            aid = int(a["href"].split("=")[1])
            t = clean(a.get_text())
            if t and aid not in seen:
                seen.add(aid)
                albums.append((aid, t))
    pages = [int(x) for x in re.findall(r"albums on (\d+) page\(s\)", txt)]
    return albums, max(pages) if pages else 1


def enumerate_categories():
    root = get_page("index.php")
    cats = {}
    soup = BeautifulSoup(root, "html.parser")
    for a in soup.find_all("a", href=re.compile(r"^index\.php\?cat=\d+$")):
        cid = int(a["href"].split("=")[1])
        t = clean(a.get_text())
        if cid > 1 and t:
            cats[cid] = t
    albums = {}  # aid -> dict
    for cid, cname in sorted(cats.items()):
        page, npages = 1, 1
        while page <= npages:
            rel = "index.php?cat=%d" % cid + ("&page=%d" % page if page > 1 else "")
            txt = get_page(rel)
            if txt is None:
                break
            al, np_ = parse_category_page(txt)
            npages = max(npages, np_)
            for aid, aname in al:
                albums.setdefault(aid, {"album_id": aid, "album": aname,
                                        "cat_id": cid, "category": cname})
            page += 1
    return cats, albums


def probe_albums(albums, cats, max_id):
    """Look for public albums not linked from category pages."""
    extra = {}
    for aid in range(1, max_id + 1):
        if aid in albums:
            continue
        txt = get_page("thumbnails.php?album=%d" % aid)
        if not txt or "displayimage.php" not in txt:
            continue
        soup = BeautifulSoup(txt, "html.parser")
        crumbs = soup.find_all("a", href=re.compile(r"^(index\.php\?cat=\d+|thumbnails\.php\?album=%d)$" % aid))
        cid, cname, aname = None, None, None
        for c in crumbs:
            if c["href"].startswith("index.php?cat="):
                cid = int(c["href"].split("=")[1]); cname = clean(c.get_text())
            else:
                aname = aname or clean(c.get_text())
        extra[aid] = {"album_id": aid, "album": aname, "cat_id": cid,
                      "category": cname or cats.get(cid), "unlisted": True}
    return extra


def album_pids(aid):
    pids = []
    page, npages = 1, 1
    while page <= npages:
        rel = "thumbnails.php?album=%d" % aid + ("&page=%d" % page if page > 1 else "")
        txt = get_page(rel)
        if txt is None:
            break
        for p in re.findall(r"displayimage\.php\?album=%d&(?:amp;)?pid=(\d+)" % aid, txt):
            if int(p) not in pids:
                pids.append(int(p))
        m = re.findall(r"files on (\d+) page\(s\)", txt)
        if m:
            npages = max(npages, int(m[-1]))
        else:
            np2 = [int(x) for x in re.findall(r"thumbnails\.php\?album=%d&(?:amp;)?page=(\d+)" % aid, txt)]
            npages = max([npages] + np2)
        page += 1
    return pids


# ---------------------------------------------------------------- image page
def parse_display(txt):
    soup = BeautifulSoup(txt, "html.parser")
    d = {}
    h1 = soup.find("h1", class_="pic_title")
    d["title"] = clean(h1.get_text()) if h1 else None
    cap = soup.find("div", class_="pic_caption") or soup.find(class_="pic_caption")
    d["caption"] = clean(cap.get_text(" ")) if cap else None
    img = soup.find("img", src=re.compile(r"albums/"))
    d["display_src"] = img["src"] if img else None
    fs = re.search(r"displayimage\.php\?pid=(\d+)&(?:amp;)?fullsize=1", txt)
    d["has_fullsize_popup"] = bool(fs)
    info = {}
    hdr = soup.find("td", class_="tableh2", string=re.compile("File information"))
    rows = hdr.find_parent("table").find_all("tr") if hdr else []
    for tr in rows:
        tds = tr.find_all("td")
        if len(tds) != 2:
            continue
        k = clean(tds[0].get_text()).rstrip(":") if tds[0].get_text().strip() else None
        if not k:
            continue
        if k.startswith("Rating"):
            m = re.search(r"\((\d+) votes\)", k)
            info["Rating votes"] = int(m.group(1)) if m else None
            continue
        if k in ("Favorites", "URL"):
            continue
        if k == "Keywords":
            kws = [clean(a.get_text()) for a in tds[1].find_all("a")]
            kws = [k2.strip(" ,;") for k2 in kws if k2 and k2.strip(" ,;")]
            info[k] = kws
            continue
        if k == "Album name":
            links = tds[1].find_all("a")
            info["Uploader"] = clean(links[0].get_text()) if len(links) > 1 else None
            info[k] = clean(links[-1].get_text()) if links else clean(tds[1].get_text())
            continue
        info[k] = clean(tds[1].get_text(" "))
    d["info"] = info
    # breadcrumb: category and album
    bc = {}
    for a in soup.find_all("a", href=re.compile(r"^(index\.php\?cat=\d+|thumbnails\.php\?album=\d+)$")):
        if a["href"].startswith("index.php?cat=") and "cat_id" not in bc:
            bc["cat_id"] = int(a["href"].split("=")[1]); bc["category"] = clean(a.get_text())
        elif a["href"].startswith("thumbnails.php?album=") and "album_id" not in bc and clean(a.get_text()):
            bc["album_id"] = int(a["href"].split("=")[1]); bc["album"] = clean(a.get_text())
    d["breadcrumb"] = bc
    return d


def parse_fullsize(txt):
    m = re.search(r'<img[^>]*src="(albums/[^"]+)"[^>]*id="fullsize_image"', txt) or \
        re.search(r'<img[^>]*id="fullsize_image"[^>]*src="(albums/[^"]+)"', txt)
    return html.unescape(m.group(1)) if m else None


def img_dims(b):
    with Image.open(BytesIO(b)) as im:
        im.load()
        return im.size, im.format


SIDE_DIR = os.path.join(CACHE_DIR, "sidecars")


def side(dest, ext):
    os.makedirs(SIDE_DIR, exist_ok=True)
    return os.path.join(SIDE_DIR, os.path.basename(dest) + ext)


def download_best(display_src, fullsize_src, dest_base):
    """Download original (non-prefixed) image; fall back to normal_/thumb_ only on 404.
    Returns dict with file path, url, width, height, variant, bytes."""
    dirn, fn = display_src.rsplit("/", 1)
    bare = re.sub(r"^(normal_|thumb_)", "", fn)
    cands = []
    if fullsize_src:
        cands.append(("original(fullsize popup)", fullsize_src))
    cands.append(("original", "%s/%s" % (dirn, bare)))
    cands.append(("normal", "%s/normal_%s" % (dirn, bare)))
    cands.append(("thumb", "%s/thumb_%s" % (dirn, bare)))
    ext = os.path.splitext(bare)[1].lower() or ".jpg"
    dest = dest_base + ext
    seen = set()
    for variant, rel in cands:
        url = BASE + urllib.parse.quote(rel, safe="/%")
        if url in seen:
            continue
        seen.add(url)
        if os.path.exists(dest) and os.path.exists(side(dest, ".src")):
            with open(side(dest, ".src")) as f:
                meta = json.load(f)
            with open(dest, "rb") as f:
                b = f.read()
            try:
                (w, h), _ = img_dims(b)
                meta.update(width=w, height=h, bytes=len(b), file=dest)
                return meta
            except Exception:
                pass
        st, b = fetch(url, binary=True)
        if st == 404 or b is None:
            failures.append({"url": url, "status": st, "variant": variant})
            continue
        try:
            (w, h), fmt = img_dims(b)
        except Exception as e:
            failures.append({"url": url, "status": "undecodable: %r" % e, "variant": variant})
            continue
        meta = {"original_url": url, "variant": variant.split("(")[0]}
        with open(dest, "wb") as f:
            f.write(b)
        with open(side(dest, ".src"), "w") as f:
            json.dump(meta, f)
        meta.update(width=w, height=h, bytes=len(b), file=dest)
        return meta
    return None


def check_normal_smaller(display_src, w, h):
    """Verify the intermediate (normal_) image is not bigger than what we stored."""
    dirn, fn = display_src.rsplit("/", 1)
    bare = re.sub(r"^(normal_|thumb_)", "", fn)
    url = BASE + urllib.parse.quote("%s/normal_%s" % (dirn, bare), safe="/%")
    st, b = fetch(url, binary=True)
    if st != 200:
        return None
    (nw, nh), _ = img_dims(b)
    return {"normal_width": nw, "normal_height": nh, "original_larger": w * h >= nw * nh}


# ---------------------------------------------------------------- mapping
def diag_from_album(album, cat_id):
    a = album or ""
    a2 = re.sub(r"^MALIGNANT:\s*", "", a)
    if a2.lower() == "other" or a2.lower().startswith("other ("):
        label = BETHESDA.get(cat_id, ("", ""))[1]
        m = re.match(r"other \((.*)\)", a2, re.I)
        if m and cat_id == 7:
            return m.group(1)
        return "%s: %s" % (label, a2) if label else a2
    m = re.match(r"Other \((.*)\)$", a2)
    if m:
        return m.group(1)
    return a2


def specimen_prep(info, album):
    prep_raw = info.get("Type of Preparation")
    alb = (album or "").lower()
    if "frozen section" in alb:
        specimen = "Thyroid, frozen section"
    elif prep_raw and re.match(r"histolog", prep_raw, re.I):
        specimen = "Thyroid, histologic section (surgical follow-up)"
    elif prep_raw and re.search(r"fine needle|fna", prep_raw, re.I):
        specimen = "Thyroid fine-needle aspiration"
    else:
        specimen = "Thyroid fine-needle aspiration" if prep_raw else None
    prep = None
    p = (prep_raw or "").lower()
    if "thinprep" in p:
        prep = "ThinPrep"
    elif "surepath" in p:
        prep = "SurePath"
    elif "liquid" in p or "liquid based" in alb:
        prep = "liquid-based preparation"
    elif p.startswith("histolog"):
        prep = "histologic section"
    elif "cell block" in p:
        prep = "cell block"
    elif "frozen" in p or "frozen section" in alb:
        prep = "frozen section"
    elif "smear" in p or "fine needle" in p or "fna" in p:
        prep = "conventional smear" if "smear" in p else None
    return specimen, prep, prep_raw


def stain_norm(s):
    if not s:
        return None
    t = s.lower()
    if "pap" in t and "diff" in t:
        return "Papanicolaou and Diff-Quik"
    if "pap" in t:
        return "Papanicolaou"
    if "diff" in t:
        return "Diff-Quik"
    if "romanowsky" in t or "giemsa" in t or "wright" in t:
        return "Romanowsky (modified Giemsa)" if "giemsa" in t else "Romanowsky"
    if re.search(r"h\s*(&|and)\s*e|hematoxylin", t):
        return "H&E"
    if len(t.strip()) <= 2:
        return None  # ambiguous abbreviation (raw value kept in source_meta)
    return s


GENERIC_ALBUMS = ("metastatic tumors", "other", "carcinoma with mixed features", "non-hodgkin lymphoma",
                  "suspicious for metastatic carcinoma")


def build_record(pid, alb, d, img, today, normal_chk):
    info = d["info"]
    cat_id = alb.get("cat_id")
    roman, bcat = BETHESDA.get(cat_id, (None, None))
    specimen, prep, prep_raw = specimen_prep(info, alb.get("album"))
    stain = stain_norm(info.get("Type of Stain"))
    if stain is None and "romanowsky" in (alb.get("album") or "").lower():
        stain = "Romanowsky"
    if stain is None and "papanicolaou stain" in (alb.get("album") or "").lower() \
            and (info.get("Type of Stain") or "P").strip().upper() == "P":
        stain = "Papanicolaou"
    desc = info.get("Image Description")
    title = d["title"]
    cap_parts = [x for x in (title, d.get("caption")) if x]
    if desc and all(desc.lower() != c.lower() for c in cap_parts):
        cap_parts.append(desc)
    caption = " | ".join(cap_parts) or None
    disc = []
    if bcat:
        disc.append("Bethesda category %s (%s). Album: %s." % (roman, bcat, alb.get("album")))
    if title:
        disc.append("Title: %s" % title.rstrip())
    if desc:
        disc.append("Description: %s" % desc)
    if info.get("Keywords"):
        disc.append("Keywords: %s" % ", ".join(info["Keywords"]))
    if info.get("Magnification"):
        disc.append("Magnification: %s" % info["Magnification"])
    answer_dx = diag_from_album(alb.get("album"), cat_id)
    if any(g in (alb.get("album") or "").lower() for g in GENERIC_ALBUMS):
        spec = desc or title
        if spec and spec.lower().rstrip(".") not in answer_dx.lower():
            answer_dx = "%s: %s" % (answer_dx, spec.rstrip("."))
    rel_file = os.path.relpath(img["file"], OUT_DIR) if img else None
    file_info = {k: v for k, v in info.items() if k not in ("Keywords",)}
    rec = {
        "id": "psatlas-%04d" % pid,
        "source": "papsoc_atlas",
        "source_url": BASE + "displayimage.php?album=%d&pid=%d" % (alb["album_id"], pid),
        "organ_system": "Thyroid",
        "reporting_system": "Bethesda (thyroid)",
        "specimen": specimen,
        "preparation": prep,
        "stain": stain,
        "clinical_history": None,
        "question": None,
        "answer_category": bcat,
        "answer_diagnosis": answer_dx,
        "discussion": " ".join(x if x.endswith(".") else x + "." for x in disc) or None,
        "images": [{
            "file": rel_file,
            "original_url": img["original_url"] if img else None,
            "width": img["width"] if img else None,
            "height": img["height"] if img else None,
            "caption": caption,
        }],
        "credit": CREDIT,
        "retrieved": today,
        # extra (non-schema) provenance block: raw atlas metadata
        "source_meta": {
            "pid": pid,
            "album_id": alb["album_id"],
            "album": alb.get("album"),
            "category_id": cat_id,
            "category": alb.get("category"),
            "bethesda_category_number": roman,
            "title": title,
            "image_description": desc,
            "keywords": info.get("Keywords") or [],
            "type_of_preparation": prep_raw,
            "type_of_stain": info.get("Type of Stain"),
            "magnification": info.get("Magnification"),
            "file_information": file_info,
            "image_variant": img["variant"] if img else None,
            "image_bytes": img["bytes"] if img else None,
            "intermediate_check": normal_chk,
            "unlisted_album": bool(alb.get("unlisted")),
            "is_histology": bool(re.match(r"histolog|frozen", (prep_raw or "").lower())
                                 or "frozen section" in (alb.get("album") or "").lower()),
        },
    }
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe-max-album", type=int, default=80)
    ap.add_argument("--no-normal-check", action="store_true")
    args = ap.parse_args()
    os.makedirs(IMG_DIR, exist_ok=True)
    today = datetime.date.today().isoformat()

    cats, albums = enumerate_categories()
    print("categories:", cats)
    extra = probe_albums(albums, cats, max(args.probe_max_album, max(albums) + 10))
    if extra:
        print("unlisted albums found:", extra)
    albums.update(extra)

    records, summary = [], {}
    for aid in sorted(albums, key=lambda a: (albums[a]["cat_id"] or 99, a)):
        alb = albums[aid]
        pids = album_pids(aid)
        summary[aid] = {"album": alb["album"], "category": alb["category"], "n": len(pids)}
        print("album %d [%s] %s: %d images" % (aid, alb["category"], alb["album"], len(pids)))
        for pid in pids:
            txt = get_page("displayimage.php?album=%d&pid=%d" % (aid, pid))
            if txt is None:
                continue
            d = parse_display(txt)
            fs_src = None
            if d["has_fullsize_popup"]:
                ftxt = get_page("displayimage.php?pid=%d&fullsize=1" % pid)
                fs_src = parse_fullsize(ftxt) if ftxt else None
            if not d["display_src"]:
                failures.append({"pid": pid, "status": "no display image"})
                continue
            img = download_best(d["display_src"], fs_src,
                                os.path.join(IMG_DIR, "psatlas-%04d_1" % pid))
            if img is None:
                failures.append({"pid": pid, "status": "all image variants failed"})
            chk = None
            if img and not args.no_normal_check:
                chkp = side(img["file"], ".chk")
                if os.path.exists(chkp):
                    with open(chkp) as f:
                        chk = json.load(f)
                else:
                    chk = check_normal_smaller(d["display_src"], img["width"], img["height"])
                    with open(chkp, "w") as f:
                        json.dump(chk, f)
            # cross-check dimensions against "File information"
            dim = d["info"].get("Dimensions")
            if img and dim:
                m = re.match(r"(\d+) x (\d+)", dim)
                if m and (int(m.group(1)), int(m.group(2))) != (img["width"], img["height"]):
                    failures.append({"pid": pid, "status": "dimension mismatch site=%s got=%dx%d"
                                     % (dim, img["width"], img["height"])})
            records.append(build_record(pid, alb, d, img, today, chk))

    records.sort(key=lambda r: r["id"])
    with open(os.path.join(OUT_DIR, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(CACHE_DIR, "run_summary.json"), "w") as f:
        json.dump({"albums": summary, "failures": failures, "n_records": len(records)}, f, indent=1)
    print("records:", len(records), "failures:", len(failures))
    for x in failures:
        print("  FAIL", x)


if __name__ == "__main__":
    main()
