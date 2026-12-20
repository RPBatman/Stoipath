#!/usr/bin/env python3
"""Scrape cytopathology images from Libre Pathology (https://librepathology.org)
into data/librepath/{images/,cases.jsonl}.  One record = one image.

Sources inside the wiki (MediaWiki API /w/api.php):
  * Quiz:* pages (e.g. Quiz:Pap test 1-3): image + choices + correct answer.
  * Case N pages in cytopathology (clinical history, site, hidden diagnosis).
  * Article images that are cytology (by filename / caption / section heading /
    Wikimedia Commons categories of the file); answer = the article (or, on
    overview pages such as "Thyroid cytopathology", the entity heading the
    image sits under, resolved through wiki redirects).

Images are hosted on Wikimedia Commons (Libre Pathology uses Commons as a foreign
file repository); file metadata (licence, author, Commons categories) comes from
the Libre Pathology API (imageinfo+extmetadata, proxied from Commons), originals
are downloaded from upload.wikimedia.org.  Downloaded originals are kept in a
shared cache (.cache/commons_originals) also used by tools/scrape_wikimedia.py.

Run with:  python3 -I tools/scrape_librepath.py
Resumable; polite; honours Retry-After on HTTP 429.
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
OUT_DIR = os.path.join(ROOT, "data", "librepath")
IMG_DIR = os.path.join(OUT_DIR, "images")
CACHE = os.path.join(ROOT, ".cache", "librepath")
ORIG_CACHE = os.path.join(ROOT, ".cache", "commons_originals")
API = "https://librepathology.org/w/api.php"
WIKI = "https://librepathology.org/wiki/"
UA_BROWSER = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0 Safari/537.36")
UA_WM = "CytologyQuizBot/0.1 (non-commercial educational image collection; python-requests)"
DRY = "--dry" in sys.argv  # build metadata only, no downloads (writes .cache/librepath/dry_cases.jsonl)
# give up waiting out HTTP 429 rate limiting after this many hours (env WM_DEADLINE_HOURS)
DEADLINE = time.time() + 3600 * float(os.environ.get("WM_DEADLINE_HOURS", "8"))
TODAY = datetime.date.today().isoformat()
SITE_LICENSE = "CC BY-NC-SA 4.0 (Libre Pathology text)"

S = requests.Session()
_last = {}
failures = []


def _wait(host, interval):
    dt = time.time() - _last.get(host, 0)
    if dt < interval:
        time.sleep(interval - dt)
    _last[host] = time.time()


def get(url, params=None, binary=False, tries=6):
    host = urllib.parse.urlparse(url).hostname
    wm = host.endswith("wikimedia.org")
    headers = {"User-Agent": UA_WM if wm else UA_BROWSER}
    delay = 3.0
    err = None
    i = 0
    while i < tries:
        i += 1
        _wait(host, 1.0 if wm else 0.5)
        try:
            r = S.get(url, params=params, timeout=120, headers=headers)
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
    p = dict(params, format="json", formatversion="2")
    return get(API, p)


def fetch_original(url):
    """Return local cached path of a Commons original (download if needed)."""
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
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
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
            _wait("upload.wikimedia.org", 1.0)
            time.sleep(1.0)  # <= 0.5 req/s on the media host
            try:
                r = S.get(u, timeout=120, headers={"User-Agent": UA_WM})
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
    shutil.copyfile(src, dest)
    with Image.open(dest) as im:
        return im.size


# ------------------------------------------------------------------- text utils
def strip_html(t):
    if not t:
        return None
    t = re.sub(r"(?s)<ul class=\"gallery.*?</ul>", " ", t)
    t = re.sub(r"(?s)<div class=\"mw-heading.*?</div>", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip() or None


def clean_wiki(t):
    if t is None:
        return None
    t = re.sub(r"(?s)<!--.*?-->", "", t)
    t = re.sub(r"(?s)<gallery.*?</gallery>", " ", t)
    t = re.sub(r"(?s)<ref[^>]*?/>|<ref.*?</ref>", "", t)
    t = re.sub(r"\[\[(?:Image|File|Category):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]", "", t, flags=re.I)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", t)
    for _ in range(3):
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"'''?", "", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    lines = []
    for ln in t.split("\n"):
        ln = ln.strip()
        if not ln or ln.startswith("{|") or ln.startswith("|") or ln.startswith("!"):
            continue
        m = re.match(r"^(=+)\s*(.*?)\s*=+$", ln)
        if m:
            lines.append(m.group(2) + ":")
            continue
        lines.append(re.sub(r"^[*#:]+\s*", "- ", ln))
    return re.sub(r"\s+", " ", " ".join(lines)).strip() or None


def caption_text(cap):
    if not cap:
        return ""
    cap = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", cap)
    cap = re.sub(r"'''?", "", cap)
    cap = re.sub(r"<[^>]+>", " ", cap)
    return re.sub(r"\s+", " ", html.unescape(cap)).strip()


# ------------------------------------------------------------- cytology tests
KW_STRONG = re.compile(
    r"cytolog|cytopath|\bFNA\b|FNAB|fine[ _-]needle|aspirate\b|aspiration (cytology|biopsy|smear)|"
    r"\bPap\b(?! meningioma)|Pap[ _-](test|smear|stain)|papanicolaou|diff[ _-]?quik|\bDQ\b|field[ _-]stain|"
    r"thinprep|surepath|touch[ _-]?prep|imprint|brushing|cytospin|bronchial[ _-]wash|\bBAL\b|"
    r"bronchoalveolar|peritoneal[ _-]wash|pleural[ _-]fluid|ascitic|effusion|urine|\bCSF\b|cerebrospinal|"
    r"\bROSE\b|smear|squash|romanowsky|liquid[ _-]based|sputum|cell[ _-]block", re.I)
KW_NEG = re.compile(r"alveolar proteinosis|aspiration pneumonia|\bH&E\b(?!.*smear)|histolog|frozen section|"
                    r"\bPAP\b(?=.*(proteinosis|low mag|high mag))", re.I)
GENERIC_HEAD = re.compile(r"^(images?|gallery|microscopic|cytology|cytopathology|features|histology|"
                          r"case \d+|other cases|notes|see also|dd|differential diagnosis|ihc|"
                          r"histology/cytology|grading|general|www|more images|additional images|"
                          r"image|cases|sign out|.*in a table|summary|malignant|benign|neoplastic and malignant|"
                          r"cancer|normal|.*- summary|morphologic subtypes|major cell types|waffle categories|normal cells|"
                          r"less common non-malignant cells|specific entities.*|abnormal cells|infectious organisms|"
                          r"epithelium|approaches to lung cancer|basics|normal .*|benign .* cytology|interpretation|"
                          r"specific stains|histopathology|architecture|other important .*|non-tumour|tumours|"
                          r"overview|clinical|cells|.*cytopathology|introduction|.*\bstain|.*\bstains)$", re.I)
CYTO_CAT = re.compile(r"cytolog|cytopath|fine[ -]needle|Pap test|Pap smear|Diff-Quik|cytospin|smear", re.I)

ORGAN_RX = [
    (r"thyroid", "Thyroid"), (r"breast", "Breast"), (r"salivary|parotid|submandibular|warthin|pleomorphic adenoma", "Salivary"),
    (r"\bpap\b|pap test|cervi|gyn|endometri|vagin|squamous intraepithelial|\bLSIL\b|\bHSIL\b|\bASC|navicular|parabasal|koilocyt|endocervical",
     "Gynecologic"),
    (r"urine|urothel|bladder|urinary", "Urine"), (r"\bCSF\b|cerebrospinal", "CSF"),
    (r"pleura|peritone|ascit|effusion|mesotheli", "Serous effusion"),
    (r"lung|pulmonary|bronch|sputum|\bBAL\b|alveol|pneumocyst", "Lung"), (r"pancrea", "Pancreas"),
    (r"lymph node|lymphoma|hodgkin", "Lymph node"), (r"liver|hepat", "Liver"), (r"\bkidney|\brenal", "Kidney"), (r"adrenal", "Adrenal"),
    (r"brain|glio|astrocyt|meningi|CNS|neuro", "CNS"), (r"head and neck", "Head and neck"),
    (r"soft tissue|sarcoma|skeletal muscle", "Soft tissue"), (r"bone", "Bone"),
]
GENERIC_PAGES = {
    "Cytopathology", "Stains", "Fungi", "Microorganisms", "Microphotography", "Neuropathology", "Neuropathology tumours",
    "Papanicolaou stain", "Nucleus-to-cytoplasm ratio", "Giant cells", "Gross pathology", "Molecular pathology",
    "Basics", "Diagnosis", "Salivary glands", "Salivary gland", "Viruses", "Bacteria", "Parasites", "Cytology",
    "Pap test", "Diff-Quik", "Field stain", "Romanowsky stain", "Immunohistochemistry", "Lung", "Thyroid", "Breast",
    "Kidney", "Liver", "Pancreas", "Lymph node", "Urine", "Head and neck pathology", "Pulmonary pathology",
    "Rapid on-site evaluation", "Waffle diagnosis", "Microscopy", "Malignant", "Benign", "Cancer",
    "Gynecologic pathology in tables", "Benign disease", "Microscopic", "Histology",
}
BOLD_BAD = re.compile(r"^(micrographs?|cytology|pap stain|h&e stain|diff-quik|field stain|related images?)$", re.I)


def desc_dx(info):
    """Diagnosis from the Commons description: first bold term (Nephron/Librepath style)."""
    try:
        d = info["extmetadata"]["ImageDescription"]["value"]
    except (KeyError, TypeError):
        return None
    d = re.sub(r"(?s)<div class=\"mw-heading.*", "", d)
    for b in re.findall(r"(?s)<b>(.*?)</b>", d):
        b = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", b))).strip(" .,;:")
        if b and len(b) < 100 and not BOLD_BAD.match(b) and not re.search(r"\b(stain|mag)\b", b, re.I):
            return b[0].upper() + b[1:]
    return None


OVERVIEW_ORGAN = {
    "Breast cytopathology": "Breast", "CNS cytopathology": "CNS", "CSF cytopathology": "CSF",
    "Gastrointestinal cytopathology": "Gastrointestinal", "Gynecologic cytopathology": "Gynecologic",
    "Head and neck cytopathology": "Head and neck", "Kidney cytopathology": "Kidney",
    "Mesothelial cytopathology": "Serous effusion", "Pulmonary cytopathology": "Lung",
    "Thyroid cytopathology": "Thyroid", "Urine cytopathology": "Urine",
}


def organ_for(*texts):
    blob = " ".join(t for t in texts if t)
    for rx, o in ORGAN_RX:
        if re.search(rx, blob, re.I):
            return o
    return None


def stain_for(blob):
    if re.search(r"diff[ -]?quik|\bDQ\b|romanowsky|field stain|giemsa", blob, re.I):
        return "Romanowsky (Diff-Quik/Field)"
    if re.search(r"\bpap\b|papanicolaou|pap stain", blob, re.I):
        return "Papanicolaou"
    if re.search(r"\bH&E\b|\bHE\b", blob):
        return "H&E"
    return None


BETHESDA_CERV = {
    "NILM": "NILM", "ASCUS": "ASC-US", "ASC-US": "ASC-US", "ASC-H": "ASC-H", "LSIL": "LSIL", "HSIL": "HSIL",
    "AIS": "AIS", "ADENOCARCINOMA": "Adenocarcinoma", "SCC": "Squamous cell carcinoma",
    "SQUAMOUS CELL CARCINOMA": "Squamous cell carcinoma", "AGC": "AGC",
}


# ----------------------------------------------------------------- page parsing
IMG_LINK = re.compile(r"\[\[\s*(?:Image|File)\s*:\s*([^|\]]+?)\s*((?:\|(?:[^\[\]]|\[\[[^\]]*\]\])*)?)\]\]", re.I)


def link_caption(opts):
    parts = [p.strip() for p in opts.split("|")[1:]] if opts else []
    parts = [p for p in parts if p and not re.match(
        r"^(thumb|thumbnail|frame|frameless|border|right|left|center|centre|none|upright.*|\d+(x\d+)?px|link=.*|alt=.*)$", p, re.I)]
    return parts[-1] if parts else ""


def norm_file(f):
    f = urllib.parse.unquote(f.strip()).replace("_", " ")
    f = re.sub(r"\s+", " ", f)
    return f[0].upper() + f[1:] if f else f


def iter_images(text):
    """Yield (heading_path_list, filename, caption, section_body) for each image occurrence."""
    heads = []
    sections = []  # (heads, lines)
    cur = []
    for line in text.split("\n"):
        m = re.match(r"^\s*(=+)\s*(.*?)\s*=+\s*$", line)
        if m:
            sections.append((list(heads), cur))
            cur = []
            lvl = len(m.group(1))
            heads = [h for h in heads if h[0] < lvl] + [(lvl, m.group(2).strip())]
        else:
            cur.append(line)
    sections.append((list(heads), cur))
    for hs, lines in sections:
        body = "\n".join(lines)
        in_gal = False
        for line in lines:
            if re.search(r"<gallery", line, re.I):
                in_gal = True
                line = re.sub(r"(?i)<gallery[^>]*>", "", line)
            if re.search(r"</gallery>", line, re.I):
                in_gal = False
                line = re.sub(r"(?i)</gallery>", "", line)
                if not line.strip():
                    continue
            if in_gal:
                m = re.match(r"^\s*(?:Image|File)?\s*:?\s*([^|]+\.(?:jpe?g|png|gif|tiff?|svg|webp))\s*(?:\|(.*))?$",
                             line.strip(), re.I)
                if m:
                    yield [h[1] for h in hs], norm_file(re.sub(r"^(Image|File)\s*:", "", m.group(1), flags=re.I)), \
                        (m.group(2) or ""), body
                continue
            for mm in IMG_LINK.finditer(line):
                yield [h[1] for h in hs], norm_file(mm.group(1)), link_caption(mm.group(2)), body


def parse_quiz(title, text):
    out = []
    for blk in re.finditer(r"(?s)\{([^{}]*?(?:\{\{[^{}]*\}\}[^{}]*?)*)\|type=\"\(\)\"\}\s*\n(.*?)(?=\n\s*\{|\n</quiz>)", text):
        head, opts = blk.group(1), blk.group(2)
        mm = IMG_LINK.search(head)
        if not mm:
            continue
        q = re.sub(r"<br\s*/?>|\{\{NoImageNotes\|.*", " ", head, flags=re.S).strip()
        choices, ans = [], None
        for ln in opts.split("\n"):
            ln = ln.strip()
            if ln[:1] in "+-" and len(ln) > 1:
                c = caption_text(ln[1:].strip())
                choices.append(c)
                if ln[0] == "+":
                    ans = c
        if ans:
            out.append(dict(file=norm_file(mm.group(1)), question=caption_text(q) or "Diagnosis?", choices=choices, answer=ans))
    return out


def hidden(text, label):
    m = re.search(r"\{\{hidden\|%s\|(.*?)\}\}\s*$" % re.escape(label), text, re.M | re.S | re.I)
    if not m:
        return None
    return caption_text(re.sub(r"</?center>", "", m.group(1)))


def section(text, name):
    m = re.search(r"^=+\s*%s\s*=+\s*$(.*?)(?=^=+)" % re.escape(name), text, re.M | re.S)
    return m.group(1).strip() if m else None


def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    # 1. all article wikitext
    pages_path = os.path.join(CACHE, "allpages.json")
    if os.path.exists(pages_path):
        P = json.load(open(pages_path))
    else:
        P, cont = {}, {}
        while True:
            d = api(dict(action="query", generator="allpages", gapnamespace=0, gaplimit=50,
                         gapfilterredir="nonredirects", prop="revisions", rvprop="content", rvslots="main", **cont))
            for p in d["query"]["pages"]:
                if "revisions" in p:
                    P[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
            if "continue" not in d:
                break
            cont = d["continue"]
        json.dump(P, open(pages_path, "w"))
    # 2. redirects (title -> target)
    red_path = os.path.join(CACHE, "redirects.json")
    if os.path.exists(red_path):
        RED = json.load(open(red_path))
    else:
        RED, cont, rtitles = {}, {}, []
        while True:
            d = api(dict(action="query", list="allpages", apnamespace=0, aplimit=500,
                         apfilterredir="redirects", **cont))
            rtitles += [p["title"] for p in d["query"]["allpages"]]
            if "continue" not in d:
                break
            cont = d["continue"]
        for i in range(0, len(rtitles), 50):
            d = api(dict(action="query", titles="|".join(rtitles[i:i + 50]), redirects=1))
            for r in (d or {}).get("query", {}).get("redirects", []):
                RED[r["from"]] = r["to"]
        json.dump(RED, open(red_path, "w"))

    def resolve(t):
        t = caption_text(t).strip()
        if not t:
            return None
        t = t[0].upper() + t[1:]
        if t in P:
            return t
        if t in RED and RED[t] in P:
            return RED[t]
        return None

    # 3. occurrences
    occ = []  # dict(file, page, kind, heads, caption, dx, extra...)
    for title, text in P.items():
        if title.startswith("Quiz"):
            for q in parse_quiz(title, text):
                occ.append(dict(file=q["file"], page=title, kind="quiz", heads=[], caption="", quiz=q, body=None))
            continue
        if re.match(r"Case \d+$", title):
            dx = hidden(text, "Diagnosis")
            for hs, f, cap, body in iter_images(text):
                occ.append(dict(file=f, page=title, kind="case", heads=hs, caption=caption_text(cap), body=body,
                                case=dict(dx=dx, hist=clean_wiki(section(text, "Provided clinical history")),
                                          site=clean_wiki(section(text, "Site")),
                                          more=hidden(text, "More history"),
                                          dd=hidden(text, "Differential diagnosis"),
                                          colleague=hidden(text, "Ask a colleague"))))
            continue
        for hs, f, cap, body in iter_images(text):
            occ.append(dict(file=f, page=title, kind="article", heads=hs, caption=caption_text(cap), body=body,
                            links=re.findall(r"\[\[([^|\]]+)", cap or "")))
    print("image occurrences: %d (unique files %d)" % (len(occ), len({o['file'] for o in occ})), file=sys.stderr)

    # 4. file metadata via Libre API (proxied Commons extmetadata)
    meta_path = os.path.join(CACHE, "fileinfo.json")
    META = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    files = sorted({o["file"] for o in occ})

    def prelim(o):
        blob = " ".join([o["file"], o["caption"], " / ".join(o["heads"]), o["page"]])
        return bool(KW_STRONG.search(blob)) or o["kind"] in ("quiz", "case") or o["page"] in OVERVIEW_ORGAN \
            or o["page"] == "Cytopathology"
    want = sorted({o["file"] for o in occ if prelim(o)})
    need = [f for f in want if f not in META]
    for i in range(0, len(need), 50):
        batch = need[i:i + 50]
        d = api(dict(action="query", titles="|".join("File:" + f for f in batch), prop="imageinfo",
                     iiprop="url|size|mime|extmetadata", iiextmetadatafilter=
                     "ImageDescription|Artist|Credit|LicenseShortName|LicenseUrl|UsageTerms|Categories|ObjectName"))
        if not d:
            continue
        norm = {x["to"]: x["from"] for x in d["query"].get("normalized", [])}
        for p in d["query"]["pages"]:
            src = norm.get(p["title"], p["title"])
            key = norm_file(src.split(":", 1)[1])
            info = (p.get("imageinfo") or [None])[0]
            META[key] = dict(info=info, repo=p.get("imagerepository"))
        json.dump(META, open(meta_path, "w"))
    print("file metadata: %d" % len(META), file=sys.stderr)

    # 5. decide cytology + diagnosis per occurrence
    def em(info, k):
        try:
            return info["extmetadata"][k]["value"]
        except (KeyError, TypeError):
            return None

    dropped = []
    cands = {}
    PRI = {"case": 0, "quiz": 1, "article": 2, "overview": 3}
    for o in occ:
        m = META.get(o["file"])
        if not m or not m.get("info"):
            continue
        info = m["info"]
        if not (info.get("mime") or "").startswith("image/") or info.get("mime") == "image/svg+xml":
            continue
        cats = em(info, "Categories") or ""
        desc = strip_html(em(info, "ImageDescription")) or ""
        hp = " / ".join(o["heads"])
        blob_img = " ".join([o["file"], o["caption"], cats])
        head_cyto = bool(re.search(r"cytolog|cytopath|\bFNA\b", hp, re.I)) and not re.search(r"histology/cytology", hp, re.I)
        is_cyto = bool(KW_STRONG.search(blob_img)) or bool(CYTO_CAT.search(cats)) or head_cyto \
            or o["page"] in OVERVIEW_ORGAN or (o["kind"] == "quiz" and "Pap test" in o["page"])
        if o["kind"] == "case":
            is_cyto = bool(KW_STRONG.search(" ".join([o["file"], o["caption"], cats, (o["case"]["site"] or "")]))
                           or CYTO_CAT.search(cats)) or (o["file"] in {x["file"] for x in occ if x["kind"] == "quiz" and "Pap" in x["page"]})
        if KW_NEG.search(o["file"] + " " + o["caption"]) and not CYTO_CAT.search(cats) and not head_cyto:
            is_cyto = False
        if not is_cyto:
            continue
        rec = dict(file=o["file"], page=o["page"], heads=o["heads"], caption=o["caption"], desc=desc, info=info,
                   cats=cats, body=o["body"])
        if o["kind"] == "quiz":
            q = o["quiz"]
            rec.update(kind="quiz", dx=q["answer"], question=q["question"], choices=q["choices"])
        elif o["kind"] == "case":
            if not o["case"]["dx"]:
                continue
            rec.update(kind="case", dx=o["case"]["dx"], case=o["case"])
        else:
            generic_page = o["page"] in OVERVIEW_ORGAN or o["page"] in GENERIC_PAGES
            overview = generic_page or \
                any(resolve(h) and resolve(h) != o["page"] and resolve(h) not in GENERIC_PAGES
                    for h in o["heads"] if not GENERIC_HEAD.match(h))
            dx = None
            if overview:
                for h in reversed(o["heads"]):
                    if GENERIC_HEAD.match(h) or h in GENERIC_PAGES or h in OVERVIEW_ORGAN:
                        continue
                    r = resolve(h)
                    if r and r != o["page"] and r not in GENERIC_PAGES and r not in OVERVIEW_ORGAN:
                        dx = r
                        break
                    if r and (r in GENERIC_PAGES or r in OVERVIEW_ORGAN):
                        dx = caption_text(h)  # heading redirects to a generic page (e.g. Trichomoniasis -> Microorganisms)
                        break
                    if not r and generic_page and o["page"] in OVERVIEW_ORGAN:
                        dx = caption_text(h)  # e.g. "Papillary carcinoma" under Thyroid cytopathology
                        break
                if not dx:
                    dx = desc_dx(info)
                if not dx:
                    for lk in o.get("links", []):
                        r = resolve(lk)
                        if r and r not in GENERIC_PAGES and r not in ("Pap stain", "Diff-Quik", "Field stain"):
                            dx = r
                            break
                if not dx and not generic_page:
                    dx = o["page"]
                rec.update(kind="overview" if generic_page else "article", dx=dx)
            else:
                rec.update(kind="article", dx=o["page"])
            if rec["dx"] and (rec["dx"] in GENERIC_PAGES or rec["dx"] in OVERVIEW_ORGAN):
                rec["dx"] = None
            if not rec["dx"]:
                dropped.append((o["page"], hp, o["file"], o["caption"]))
            if not rec["dx"]:
                continue
        prev = cands.get(o["file"])
        if prev is None or PRI[rec["kind"]] < PRI[prev["kind"]]:
            if prev:
                rec.setdefault("also", []).extend(prev.get("also", []) + [prev["page"]])
            cands[o["file"]] = rec
        else:
            if o["page"] != prev["page"]:
                prev.setdefault("also", []).append(o["page"])

    print("cytology images with diagnosis: %d" % len(cands), file=sys.stderr)
    json.dump(dropped, open(os.path.join(CACHE, "dropped_no_dx.json"), "w"), indent=0)

    # 6. build records + download
    old = {}
    cases_path = os.path.join(CACHE, "dry_cases.jsonl") if DRY else os.path.join(OUT_DIR, "cases.jsonl")
    ids_path = os.path.join(CACHE, "ids.json")
    IDS = json.load(open(ids_path)) if os.path.exists(ids_path) else {}
    nxt = max([int(v.split("-")[1]) for v in IDS.values()] + [0]) + 1
    if not DRY:
        left = prefetch([c["info"]["url"] for c in cands.values()])
        print("prefetch: %d originals still missing" % left, file=sys.stderr)
    records = []
    for f in sorted(cands, key=lambda k: (cands[k]["page"], k)):
        c = cands[f]
        if f not in IDS:
            IDS[f] = "lpath-%04d" % nxt
            nxt += 1
        rid = IDS[f]
        info = c["info"]
        url = info["url"].split("?")[0]
        ext = os.path.splitext(url)[1].lower() or ".jpg"
        fn = "images/%s_1%s" % (rid, ext)
        size = (0, 0) if DRY else place_image(url, os.path.join(OUT_DIR, fn))
        pending = False
        if not size:
            # download failed (e.g. upload.wikimedia.org rate limiting): keep metadata in cases_pending.jsonl
            pending = True
            size = (info.get("width"), info.get("height"))
        lic = strip_html(em(info, "LicenseShortName")) or (SITE_LICENSE if c.get("repo") == "local" else None)
        author = strip_html(em(info, "Artist"))
        page = c["page"]
        dx = c["dx"]
        blob = " ".join([f, c["caption"], c["desc"], c["cats"], page, " ".join(c["heads"])])
        organ = OVERVIEW_ORGAN.get(page) or organ_for(f, c["caption"], c["desc"], page, dx)
        hp = " / ".join(c["heads"])
        disc = None
        if c["kind"] in ("article", "overview"):
            sec = clean_wiki(c["body"]) if c["body"] else None
            lead = clean_wiki(P.get(dx, "").split("\n=", 1)[0]) if dx in P else None
            disc = " | ".join(x for x in [("Libre Pathology, %s%s: %s" % (page, (" > " + hp) if hp else "", sec[:1500]))
                                          if sec else None,
                                          ("%s: %s" % (dx, lead[:1000])) if lead and dx != page else None] if x) or None
        elif c["kind"] == "quiz":
            lead = clean_wiki(P.get(resolve(dx) or "", "").split("\n=", 1)[0]) if resolve(dx) else None
            disc = lead[:1200] if lead else None
        elif c["kind"] == "case":
            cs = c["case"]
            disc = " | ".join(x for x in [("Differential diagnosis: " + cs["dd"]) if cs.get("dd") else None,
                                          ("More history: " + cs["more"]) if cs.get("more") else None,
                                          ("Ask a colleague: " + cs["colleague"]) if cs.get("colleague") else None] if x) or None
        caption = c["caption"] or None
        if c["desc"]:
            caption = (caption + " | " if caption else "") + "Commons description: " + c["desc"][:600]
        rs, cat = "none", None
        if c["kind"] == "quiz" and organ == "Gynecologic":
            rs = "Bethesda (cervical)"
            key = dx.split()[0].upper()
            cat = BETHESDA_CERV.get(dx.upper()) or BETHESDA_CERV.get(key)
            if dx.upper().startswith("NILM"):
                cat = "NILM"
        rec = dict(
            id=rid, source="librepath",
            source_url=WIKI + urllib.parse.quote(page.replace(" ", "_"), safe=":/()_,-"),
            title=page, organ_system=organ, reporting_system=rs if cat else "none",
            specimen=(c["case"]["site"] if c["kind"] == "case" else None),
            preparation=None, stain=stain_for(blob),
            clinical_history=(" ".join(x for x in [c["case"]["hist"], ("Site: " + c["case"]["site"]) if c["case"]["site"] else None] if x)
                              if c["kind"] == "case" else None),
            question=c.get("question") if c["kind"] == "quiz" else None,
            choices=c.get("choices", []),
            answer_category=cat, answer_diagnosis=dx, discussion=disc,
            images=[dict(file=fn, original_url=url, width=size[0], height=size[1], caption=caption,
                         commons_page=info.get("descriptionurl"), license=lic, author=author)],
            credit="Libre Pathology (librepathology.org), page '%s'; image: %s, %s, via Wikimedia Commons" % (
                page, author or "unknown author", lic or "licence not stated"),
            license="Image: %s; Libre Pathology text: CC BY-NC-SA 4.0" % (lic or "unknown"),
            authors=author, record_kind=c["kind"], also_on_pages=sorted(set(c.get("also", []))) or None,
            retrieved=TODAY,
        )
        rec["_pending"] = pending
        records.append(rec)
    json.dump(IDS, open(ids_path, "w"))
    done = [r for r in records if not r["_pending"]]
    pend = [r for r in records if r["_pending"]]
    for r in records:
        r.pop("_pending")
    with open(cases_path, "w") as fo:
        for r in done:
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    # records whose image could not be downloaded yet (metadata only; rerun the script to complete)
    pend_path = os.path.join(os.path.dirname(cases_path), "cases_pending.jsonl")
    if pend:
        with open(pend_path, "w") as fo:
            for r in pend:
                r["note"] = "image not yet downloaded (upload.wikimedia.org rate-limited); rerun scraper"
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    elif os.path.exists(pend_path):
        os.remove(pend_path)
    print("complete records: %d; pending (image not downloaded): %d" % (len(done), len(pend)))
    print("wrote %d records (%d candidates)" % (len(records), len(cands)))
    if failures:
        print("FAILURES (%d):\n  %s" % (len(failures), "\n  ".join(failures[:50])), file=sys.stderr)


if __name__ == "__main__":
    main()
