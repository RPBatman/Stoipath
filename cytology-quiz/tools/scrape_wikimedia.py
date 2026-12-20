#!/usr/bin/env python3
"""Scrape cytopathology images from Wikimedia Commons into
data/wikimedia/{images/,cases.jsonl}.  One record = one image.

Walks Category:Cytopathology (and subcategories, depth <= 4, skipping branches
that are clearly not cytopathology), fetches imageinfo + extmetadata via the
Commons API (generator=categorymembers), derives answer_diagnosis from the file
description (bold term, or "micrograph/cytology of/showing X" phrase); files
whose description gives no diagnosis are skipped.  Originals are downloaded from
upload.wikimedia.org (shared cache .cache/commons_originals with
tools/scrape_librepath.py).

Run with:  python3 -I tools/scrape_wikimedia.py [--dry]
Resumable; <= 1 req/s; honours Retry-After on HTTP 429.
"""
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
from io import BytesIO

import requests
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "data", "wikimedia")
IMG_DIR = os.path.join(OUT_DIR, "images")
CACHE = os.path.join(ROOT, ".cache", "wikimedia")
ORIG_CACHE = os.path.join(ROOT, ".cache", "commons_originals")
API = "https://commons.wikimedia.org/w/api.php"
UA = "CytologyQuizBot/0.1 (non-commercial educational image collection; python-requests)"
# give up waiting out HTTP 429 rate limiting after this many hours (env WM_DEADLINE_HOURS)
DEADLINE = time.time() + 3600 * float(os.environ.get("WM_DEADLINE_HOURS", "8"))
TODAY = datetime.date.today().isoformat()
DRY = "--dry" in sys.argv
ROOT_CAT = "Category:Cytopathology"
MAX_DEPTH = 4

# subcategory names that leave cytopathology (people, histology, haematology, generic cell biology...)
SKIP_CAT = re.compile(
    r"cytopathologists|people|histopatholog|histology|\bH&E\b|hematoxylin|haematolog|hematolog|blood (film|smear)|"
    r"peripheral blood|bone marrow|leukocyte|erythrocyte|platelet|semen|sperm|microbiology|bacteria\b|"
    r"cell biology|cell culture|cultured cells|electron microscop|fluorescence|cytogenetic|karyotyp|"
    r"logos|diagrams|charts|books|documents|equipment|instruments|microscopes|videos|animal|veterinary|"
    r"plants?\b|botany|chromosome|urinalysis|microscopic examination of the urine|urine sediment|urinary casts?|crystals in urine", re.I)

# below the root, a subcategory is followed only if its name says it is cytology
KEEP_CAT = re.compile(r"cytopath|cytolog|pap test|pap smear|papanicolaou|hurthle|aspirat|\bFNA\b|fine[- ]needle|"
                      r"smear|effusion|cerebrospinal fluid", re.I)

S = requests.Session()
S.headers["User-Agent"] = UA
_last = {}
failures = []


def _wait(host):
    dt = time.time() - _last.get(host, 0)
    if dt < 1.0:
        time.sleep(1.0 - dt)
    _last[host] = time.time()


def get(url, params=None, binary=False, tries=8):
    host = urllib.parse.urlparse(url).hostname
    delay = 3.0
    err = None
    i = 0
    while i < tries:
        i += 1
        _wait(host)
        try:
            r = S.get(url, params=params, timeout=120)
            if r.status_code == 200:
                return r.content if binary else r.json()
            err = "HTTP %d" % r.status_code
            if r.status_code == 404:
                break
            if r.status_code == 429:
                ra = r.headers.get("retry-after")
                wait = min(int(ra) if ra and ra.isdigit() else 60, 900)
                if time.time() > DEADLINE:
                    err = "HTTP 429 (rate limited; deadline reached)"
                    break
                print("  429 from %s; sleeping %ds" % (host, wait), file=sys.stderr)
                time.sleep(wait)
                i -= 1
                continue  # 429s do not count as attempts (until DEADLINE)
        except (requests.RequestException, ValueError) as e:
            err = repr(e)
        print("  retry %d %s: %s" % (i + 1, url[:120], err), file=sys.stderr)
        time.sleep(delay)
        delay *= 2
    failures.append("%s (%s)" % (url, err))
    return None


def api(params):
    return get(API, dict(params, format="json", formatversion="2"))


def fetch_original(url):
    os.makedirs(ORIG_CACHE, exist_ok=True)
    clean_url = url.split("?")[0]
    name = urllib.parse.unquote(clean_url.rsplit("/", 1)[1])
    h = hashlib.md5(clean_url.encode()).hexdigest()[:8]
    path = os.path.join(ORIG_CACHE, h + "_" + re.sub(r"[^A-Za-z0-9._-]", "_", name))
    if os.path.exists(path):
        return path
    data = get(clean_url, binary=True)
    if not data:
        return None
    try:
        with Image.open(BytesIO(data)) as im:
            im.size
    except Exception:
        failures.append(clean_url + " (not an image)")
        return None
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return path


def prefetch(urls):
    """Download originals into the shared cache in round-robin passes: one attempt per file per pass,
    so an intermittent 429 from upload.wikimedia.org only skips that file until the next pass."""
    os.makedirs(ORIG_CACHE, exist_ok=True)

    def cpath(u):
        name = urllib.parse.unquote(u.rsplit("/", 1)[1])
        h = hashlib.md5(u.encode()).hexdigest()[:8]
        return os.path.join(ORIG_CACHE, h + "_" + re.sub(r"[^A-Za-z0-9._-]", "_", name))
    todo = [u.split("?")[0] for u in dict.fromkeys(urls)]
    todo = [u for u in todo if not os.path.exists(cpath(u))]
    npass = 0
    while todo and time.time() < DEADLINE:
        npass += 1
        left, got = [], 0
        for u in todo:
            if time.time() > DEADLINE:
                left.append(u)
                continue
            _wait("upload.wikimedia.org")
            time.sleep(1.0)  # <= 0.5 req/s on the media host
            try:
                r = S.get(u, timeout=120, headers={"User-Agent": UA})
            except requests.RequestException:
                left.append(u)
                continue
            if r.status_code == 200:
                try:
                    with Image.open(BytesIO(r.content)) as im:
                        im.size
                except Exception:
                    continue
                with open(cpath(u) + ".part", "wb") as f:
                    f.write(r.content)
                os.replace(cpath(u) + ".part", cpath(u))
                got += 1
            elif r.status_code == 404:
                continue
            else:
                left.append(u)
        print("  prefetch pass %d: +%d downloaded, %d left" % (npass, got, len(left)), file=sys.stderr)
        todo = left
        if todo:
            time.sleep(60 if got else 180)
    return len(todo)


def place_image(url, dest):
    if os.path.exists(dest):
        try:
            with Image.open(dest) as im:
                return im.size
        except Exception:
            os.remove(dest)
    src = fetch_original(url)
    if not src:
        return None
    if dest.endswith(".png") and src.lower().endswith((".tif", ".tiff")):
        # browsers cannot show TIFF: store a lossless PNG conversion of the full-size original
        with Image.open(src) as im:
            im.save(dest, "PNG")
    else:
        shutil.copyfile(src, dest)
    with Image.open(dest) as im:
        return im.size


def strip_html(t):
    if not t:
        return None
    t = re.sub(r"(?s)<ul class=\"gallery.*?</ul>", " ", t)
    t = re.sub(r"(?s)<div class=\"mw-heading.*?</div>", " ", t)
    t = re.sub(r"(?s)<table.*?</table>", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip() or None


def em(info, k):
    try:
        return info["extmetadata"][k]["value"]
    except (KeyError, TypeError):
        return None


# ---------------------------------------------------------------- diagnosis
NOT_DX = re.compile(r"^(micrograph|micrographs|cytology|cytopathology|pap stain|pap test|diff-quik|field stain|"
                    r"h&e|he|stain|high mag|low mag|very high mag|intermediate mag|fine needle aspiration|"
                    r"fna|smear|liquid-based cytology|thinprep|surepath|cytopathology specimen|related images|"
                    r"pap smear|papanicolaou stain|wright stain|giemsa|cytospin|image|images|related)\.?$", re.I)
TECH = re.compile(r"\b(stain|staining|magnification|mag\.?)\b", re.I)


def tidy(dx):
    dx = re.sub(r"\s+", " ", dx).strip(" .,;:-")
    dx = re.sub(r"^(an?|the)\s+", "", dx, flags=re.I)
    return dx


def english(desc_html):
    """Prefer the English description block if multilingual."""
    m = re.search(r'(?s)<div class="description (?:mw-content-ltr )?en"[^>]*>(.*?)</div>', desc_html or "")
    if m:
        return m.group(1)
    m = re.search(r'(?s)lang="en"[^>]*>(.*?)</div>', desc_html or "")
    return m.group(1) if m else desc_html


SPEC_TAIL = re.compile(
    r"(?i)(\s*\((?:FNA|Pap|Giemsa|Diff|H&E|smear)[^)]*\))|"
    r"(,?\s*(?:FNA|fine[- ]needle aspirat\w*|Pap stain|Giemsa stain|Diff-Quik|liquid-based Pap|ThinPrep Pap|ThinPrep|"
    r"SurePath Pap smear|CSF|cytology|cytospin prep|smear|pleural fluid cytology|bronchial washing|GMS)\s*)+$")
BAD_DX = re.compile(r"(?i)^(fluid|an?|the|\d+|for current version.*|diagram.*|.*stained microtome section.*|"
                    r"image contributed.*|pathological and histological.*|.*see notes?)$")


def ok_dx(dx):
    if not dx:
        return None
    dx = re.sub(r"^[a-z]{2}:", "", dx.strip())
    dx = re.sub(r"\(\d{6,}\)", "", dx)  # flickr ids
    dx = SPEC_TAIL.sub("", dx)
    dx = SPEC_TAIL.sub("", dx)
    dx = tidy(dx)
    if not dx or len(dx) < 4 or len(dx) > 150 or NOT_DX.match(dx) or BAD_DX.match(dx):
        return None
    return dx[0].upper() + dx[1:]


def diagnosis_from(desc_html, file_title):
    if not desc_html:
        return None, None
    en = english(desc_html)
    en = re.sub(r"(?s)<div class=\"mw-heading.*", "", en)  # drop 'Related images' galleries
    en = re.sub(r"(?s)<ul class=\"gallery.*?</ul>", "", en)
    text = strip_html(en) or ""
    # 1. bold term (Nephron / Librepath style: "Micrograph showing <b>navicular cells</b>")
    for b in re.findall(r"(?s)<b>(.*?)</b>", en):
        b = tidy(strip_html(b) or "")
        if b and not TECH.search(b):
            d = ok_dx(b)
            if d:
                return d, text
    first = re.split(r"(?<=[a-z0-9)])\.\s", text, maxsplit=1)[0]
    # 2. description opens with the (Flickr-style) file title, e.g. "Carcinoid Tumor of Lung, FNA Pathological ..."
    t = re.sub(r"\.[A-Za-z]{3,4}$", "", file_title.split(":", 1)[-1])
    t = re.sub(r"\s*\(\d{6,}\)\s*$", "", t).strip()
    if t and text.lower().startswith(t.lower()[:max(12, len(t) - 4)]) and not re.search(r"(?i)^(img|dsc|image|figure)", t):
        d = ok_dx(t)
        if d:
            return d, text
    pats = [
        r"(?i)\b(?:photo)?micrographs?(?: set)?\s+(?:of|showing|demonstrating|depicting|with)\s+(.+?)(?:\.\s|\.$|;|\(|, (?:pap|diff|h&e|field|papanicolaou|giemsa|wright)|$)",
        r"(?i)^(?:\w+ )?cytopathology ((?:suspicious for )?.+?)(?:[,.(]|$)",
        r"(?i)\b(?:cytology|cytopathology|fine[- ]needle aspirat\w*|FNA|pap (?:smear|test)|smear|aspirate)\s+(?:of|showing|demonstrating|depicting|with)\s+(.+?)(?:\.\s|\.$|;|\(|, (?:pap|diff|h&e|field|papanicolaou|giemsa|wright)|$)",
        r"(?i)^typical appearance of (.+?) in\b",
        r"(?i)^(.{4,80}?) (?:seen )?(?:in|on) (?:an? |the )?(?:cytolog|effusion|pap|thinprep|surepath|cerebrospinal|csf|bronchial|pleural|fine|fna|urine)",
        r"(?i)\b(?:diagnosis|dx)\s*[:=]\s*(.+?)(?:\.\s|\.$|;|$)",
    ]
    for rx in pats:
        m = re.search(rx, first) or (re.search(rx, text) if "micrograph" in rx else None)
        if m:
            dx = re.sub(r"(?i)\s+(?:in|on|from) (?:a |an |the )?(?:pap|cytology|fine|fna|smear|liquid|thinprep|surepath|cytospin|cell block|bronchial|urine|pleural|peritoneal|specimen|aspirat)\b.*$", "", m.group(1))
            d = ok_dx(dx)
            if d:
                return d, text
    return None, text


# hand corrections where the description-derived diagnosis is garbled (keyed by file title without "File:")
DX_OVERRIDE = {
    "Acantholytic cell and multinucleated giant cell on a smear taken from a vesicular lesion of herpes simplex infection.jpg":
        "Herpes simplex infection (Tzanck smear: acantholytic cell and multinucleated giant cell)",
    "Pneumocystis jiroveci-Foamy alveolar cast in a bronchial washing specimen.jpg": "Pneumocystis jirovecii (foamy alveolar cast)",
    "Cytology of herpes simplex on Pap test.png": "Herpes simplex virus infection",
    "Herpes on Pap test, original.jpg": "Herpes simplex virus infection",
    "Pap smear showing clamydia in the vacuoles 500x H&E.jpg": "Chlamydia (vacuolar inclusions)",
    "Human Lung Cells (6680207077).jpg": None,
    "Herpes infection on ThinPrep Pap smear (4131420362).jpg": "Herpes simplex virus infection",
    "Microscopy of a bronchoalveolar lavage sample.jpg": "E-cigarette or vaping use-associated lung injury (lipid-laden macrophages)",
    "Pneumoycystis in bronchial washing specimen-GMS stain (4962473396).jpg": "Pneumocystis jirovecii",
    "Cholesterol crystals in pleural fluid microscopy.jpg": "Cholesterol crystals in pleural fluid",
    "Pus cells and RBCs in Methylene blue wet mount of pleural fluid.jpg": "Purulent pleural fluid (pus cells)",
    "Colloid on Cytospin Prep of Thyroid FNA (3595808412).jpg": "Colloid (thyroid FNA, cytospin preparation)",
    "Pap, Interpreted as ASC-US (8097128692).jpg": "Atypical squamous cells of undetermined significance (ASC-US)",
    "ThinPrep Pap smear HPV.jpeg": "LSIL (HPV cytopathic effect, koilocytes)",
}
CATEGORY_RULES = [  # (regex on dx/title, reporting_system, answer_category) - only unambiguous mappings
    (r"Bethesda category III\b|atypia of undetermined significance", "Bethesda (thyroid)", "Atypia of undetermined significance"),
    (r"Bethesda category IV\b", "Bethesda (thyroid)", "Follicular neoplasm"),
    (r"\bASC-US\b", "Bethesda (cervical)", "ASC-US"),
    (r"\bLSIL\b", "Bethesda (cervical)", "LSIL"),
    (r"\(AUC\)", "Paris", "Atypical urothelial cells (AUC)"),
    (r"suspicious for high-grade urothelial", "Paris", "Suspicious for high-grade urothelial carcinoma (SHGUC)"),
    (r"\(HGUC\)", "Paris", "High-grade urothelial carcinoma (HGUC)"),
    (r"\(LGUN\)", "Paris", "Low-grade urothelial neoplasm (LGUN)"),
]


# whole files that are not cytopathology cases (blood/marrow films, veterinary, logos, diagrams, histology)
SKIP_FILE = re.compile(r"(?i)blood smear|blood film|bone marrow|peripheral blood|mononucl|myelodysplas|leukemia|"
                       r"canine|\bdog\b|feline|veterinar|logo|diagram|system for reporting|flowchart|"
                       r"^histology of|histological examination|microtome section|hematoxylin and eosin stain\. multinodular")


ORGAN_RX = [
    (r"thyroid", "Thyroid"), (r"breast", "Breast"), (r"salivary|parotid|submandibular|warthin", "Salivary"),
    (r"pap (test|smear)|cervi|gyn|endometri|vagin|squamous intraepithelial|\bLSIL\b|\bHSIL\b|\bASC-|navicular|parabasal|koilocyt|endocervical|trichomon|candida.*pap",
     "Gynecologic"),
    (r"urine|urothel|bladder|urinary", "Urine"), (r"\bCSF\b|cerebrospinal", "CSF"),
    (r"pleura|peritone|ascit|effusion|mesotheli", "Serous effusion"),
    (r"lung|pulmonary|bronch|sputum|\bBAL\b|alveol|pneumocyst", "Lung"), (r"pancrea", "Pancreas"),
    (r"lymph node|lymphoma|hodgkin", "Lymph node"), (r"liver|hepat", "Liver"), (r"\bkidney|\brenal", "Kidney"), (r"adrenal", "Adrenal"),
    (r"brain|glio|astrocyt|mening|\bCNS\b", "CNS"), (r"soft tissue|sarcoma", "Soft tissue"), (r"\bbone\b", "Bone"),
]


def organ_for(blob):
    for rx, o in ORGAN_RX:
        if re.search(rx, blob, re.I):
            return o
    return None


def stain_for(blob):
    if re.search(r"diff[ -]?quik|romanowsky|field stain|giemsa|may[- ]gr", blob, re.I):
        return "Romanowsky (Diff-Quik/Field/Giemsa)"
    if re.search(r"\bpap\b|papanicolaou", blob, re.I):
        return "Papanicolaou"
    if re.search(r"\bH&E\b|hematoxylin and eosin", blob, re.I):
        return "H&E"
    return None


def prep_for(blob):
    for rx, p in [(r"thinprep", "ThinPrep"), (r"surepath", "SurePath"), (r"liquid[- ]based", "liquid-based preparation"),
                  (r"cell block", "cell block"), (r"cytospin", "cytospin"), (r"touch prep|imprint", "touch preparation")]:
        if re.search(rx, blob, re.I):
            return p
    return None


# --------------------------------------------------------------------- crawl
def crawl():
    path = os.path.join(CACHE, "tree.json")
    tree = json.load(open(path)) if os.path.exists(path) else {}
    queue = [(ROOT_CAT, 0, [])]
    seen = set()
    skipped = []
    while queue:
        cat, depth, trail = queue.pop(0)
        if cat in seen:
            continue
        seen.add(cat)
        if cat not in tree:
            subs, cont = [], {}
            while True:
                d = api(dict(action="query", list="categorymembers", cmtitle=cat, cmtype="subcat", cmlimit=500, **cont))
                if not d:
                    break
                subs += [x["title"] for x in d["query"]["categorymembers"]]
                if "continue" not in d:
                    break
                cont = d["continue"]
            tree[cat] = dict(subs=subs)
            json.dump(tree, open(path, "w"))
        tree[cat]["depth"] = depth
        tree[cat]["trail"] = trail
        print("  " * depth + cat, file=sys.stderr)
        if depth < MAX_DEPTH:
            for s in tree[cat]["subs"]:
                if SKIP_CAT.search(s) or not KEEP_CAT.search(s):
                    skipped.append(s)
                    continue
                queue.append((s, depth + 1, trail + [cat]))
    json.dump(tree, open(path, "w"))
    return {c: tree[c] for c in seen}, skipped


def files_in(cat):
    path = os.path.join(CACHE, "files_" + hashlib.md5(cat.encode()).hexdigest() + ".json")
    if os.path.exists(path):
        return json.load(open(path))
    out, cont = {}, {}
    while True:
        d = api(dict(action="query", generator="categorymembers", gcmtitle=cat, gcmtype="file", gcmlimit=50,
                     prop="imageinfo", iiprop="url|size|mime|extmetadata", iiextmetadatalanguage="en",
                     iiextmetadatafilter="ImageDescription|Artist|Credit|LicenseShortName|LicenseUrl|UsageTerms|"
                                         "Categories|ObjectName|DateTimeOriginal", **cont))
        if not d:
            return None
        for p in d.get("query", {}).get("pages", []):
            if p.get("imageinfo"):
                out[p["title"]] = p["imageinfo"][0]
        if "continue" not in d:
            break
        cont = d["continue"]
    json.dump(out, open(path, "w"))
    return out


def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    cats, skipped = crawl()
    print("categories: %d (skipped branches: %s)" % (len(cats), skipped), file=sys.stderr)
    files = {}
    for cat in sorted(cats, key=lambda c: cats[c]["depth"]):
        fs = files_in(cat)
        if fs is None:
            continue
        for t, info in fs.items():
            files.setdefault(t, dict(info=info, cats=[]))["cats"].append(cat)
    print("files: %d" % len(files), file=sys.stderr)
    ids_path = os.path.join(CACHE, "ids.json")
    IDS = json.load(open(ids_path)) if os.path.exists(ids_path) else {}
    nxt = max([int(v.split("-")[1]) for v in IDS.values()] + [0]) + 1
    if not DRY:
        pre = []
        for title in sorted(files):
            info = files[title]["info"]
            if (info.get("mime") or "").startswith("image/") and info.get("mime") != "image/svg+xml":
                dx, desc = diagnosis_from(em(info, "ImageDescription"), title)
                if (dx or title[5:] in DX_OVERRIDE) and not SKIP_FILE.search(title + " " + (desc or "")[:300]):
                    pre.append(info["url"])
        left = prefetch(pre)
        print("prefetch: %d originals still missing" % left, file=sys.stderr)
    records, no_dx, other = [], [], []
    for title in sorted(files):
        info = files[title]["info"]
        mime = info.get("mime") or ""
        if not mime.startswith("image/") or mime in ("image/svg+xml",):
            other.append(title)
            continue
        dx, desc = diagnosis_from(em(info, "ImageDescription"), title)
        if title[5:] in DX_OVERRIDE:
            dx = DX_OVERRIDE[title[5:]]
            if dx is None:
                other.append(title + " (no diagnosis: generic stock image)")
                continue
        if dx:
            dx = re.sub(r"^(?:Cytopathology|Cytology) of ", "", dx)
            dx = re.sub(r"^(?:Cytopathology )?suspicious for ", "Suspicious for ", dx, flags=re.I)
            dx = re.sub(r"^(?:of|with) ", "", dx, flags=re.I)
            dx = re.sub(r"(?i)^.*? showing an? (.+?) typical of (.+)$", r"\2 (\1)", dx)
            dx = dx.replace("adenocarcinoma(", "adenocarcinoma (")
            dx = re.sub(r"-\s*Pleural fluid cell block.*$", "(pleural fluid cell block)", dx).replace("adenocarcnioma", "adenocarcinoma")
            dx = re.sub(r"\s*,?\s*FNA \(\d\)$", "", dx)
            dx = dx[0].upper() + dx[1:]
        if SKIP_FILE.search(title + " " + (desc or "")[:300]):
            other.append(title + " (not a cytopathology case)")
            continue
        if not dx:
            no_dx.append(title)
            continue
        if title not in IDS:
            IDS[title] = "wmc-%04d" % nxt
            nxt += 1
        rid = IDS[title]
        url = info["url"].split("?")[0]
        ext = os.path.splitext(url)[1].lower() or ".jpg"
        tiff = ext in (".tif", ".tiff")
        if tiff:
            ext = ".png"
        fn = "images/%s_1%s" % (rid, ext)
        size = (info.get("width"), info.get("height")) if DRY else place_image(url, os.path.join(OUT_DIR, fn))
        pending = False
        if not size:
            # download failed (e.g. upload.wikimedia.org rate limiting): keep metadata in cases_pending.jsonl
            pending = True
            size = (info.get("width"), info.get("height"))
        lic = strip_html(em(info, "LicenseShortName"))
        author = strip_html(em(info, "Artist"))
        ccats = em(info, "Categories") or ""
        blob = " ".join([title, desc or "", ccats, " ".join(files[title]["cats"])])
        rs, cat = "none", None
        for rx, r_s, c in CATEGORY_RULES:
            if re.search(rx, title + " " + dx, re.I):
                rs, cat = r_s, c
                break
        records.append(dict(
            id=rid, source="wikimedia", source_url=info.get("descriptionurl"),
            title=title, organ_system=organ_for(blob), reporting_system=rs,
            specimen=None, preparation=prep_for(blob), stain=stain_for(blob),
            clinical_history=None, question=None, answer_category=cat,
            answer_diagnosis=dx, discussion=("Wikimedia Commons file description: " + desc[:1500]) if desc else None,
            images=[dict(file=fn, original_url=url, width=size[0], height=size[1], caption=(desc or "")[:600] or None,
                         **({"note": "original is TIFF; stored as lossless PNG conversion"} if tiff else {}))],
            credit="%s, via Wikimedia Commons (%s)" % (author or "unknown author", lic or "licence not stated"),
            license=lic, license_url=em(info, "LicenseUrl"), authors=author,
            commons_categories=files[title]["cats"], retrieved=TODAY,
            _pending=pending,
        ))
    json.dump(IDS, open(ids_path, "w"))
    out = os.path.join(CACHE, "dry_cases.jsonl") if DRY else os.path.join(OUT_DIR, "cases.jsonl")
    done = [r for r in records if not r["_pending"]]
    pend = [r for r in records if r["_pending"]]
    for r in records:
        r.pop("_pending")
    with open(out, "w") as fo:
        for r in done:
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    # records whose image could not be downloaded yet (metadata only; rerun the script to complete)
    pend_path = os.path.join(os.path.dirname(out), "cases_pending.jsonl")
    if pend:
        with open(pend_path, "w") as fo:
            for r in pend:
                r["note"] = "image not yet downloaded (upload.wikimedia.org rate-limited); rerun scraper"
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    elif os.path.exists(pend_path):
        os.remove(pend_path)
    print("complete records: %d; pending (image not downloaded): %d" % (len(done), len(pend)))
    json.dump(dict(no_dx=no_dx, other=other), open(os.path.join(CACHE, "skipped.json"), "w"), indent=0)
    print("wrote %d records; skipped %d without diagnosis, %d non-raster" % (len(records), len(no_dx), len(other)))
    if failures:
        print("FAILURES (%d):\n  %s" % (len(failures), "\n  ".join(failures[:50])), file=sys.stderr)


if __name__ == "__main__":
    main()
