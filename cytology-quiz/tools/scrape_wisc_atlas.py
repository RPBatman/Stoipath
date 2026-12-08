#!/usr/bin/env python3
"""Scrape the University of Wisconsin-hosted ASC reporting-system online atlases (same ASP.NET platform as
https://bethesda.soc.wisc.edu/, see tools/scrape_bethesda_cervical.py) into data/<source_key>/.

Supported hosts (one source_key each):
  paris.soc.wisc.edu            -> wisc_paris   (prefix wparis)  Paris System for Reporting Urinary Cytology
  milan.soc.wisc.edu            -> wisc_milan   (prefix wmilan)  Milan System for Reporting Salivary Gland Cytopathology
  thyroid.soc.wisc.edu          -> wisc_thyroid (prefix wthyr)   Bethesda thyroid (placeholder page only, Dec 2026)
  wwwtest.thyroid.soc.wisc.edu  -> wisc_thyroid                  (blocked by the UW campus firewall, Dec 2026)

Steps (all resumable; every HTTP response is cached under data/<source_key>/_raw/):
  0. Check the host serves the atlas (search.aspx + Search/GetInterpretations); otherwise stop with a message
  1. Search/GetInterpretations (POST JSON) -> item list; Search/GetKeywords -> keyword vocabulary
  2. ViewItem.aspx?id=N for every listed item
  3. Probe unlisted ids inside [min id, max id] and above max until 50 consecutive empty pages
  4. Walk selftest.aspx (ASP.NET postbacks): question, submit (first option), answer page, next ... until the end
  5. Download images (fancybox "large" link == the only size the site serves) and the PIRST/MIRST histograms
  6. Build cases.jsonl

Politeness: one request at a time per host, minimum interval = robots.txt Crawl-delay (10 s at time of writing)
unless --delay is given (never below 0.34 s, i.e. <= 3 req/s); retries with exponential backoff.

Run:  python3 -I tools/scrape_wisc_atlas.py paris.soc.wisc.edu [--delay S] [--build-only] [--skip-selftest]
"""
import argparse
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

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "data"))
MISS_RUN = 50
SKIPPED = []

# ----------------------------------------------------------------------------- per-site configuration
SITES = {
    "paris.soc.wisc.edu": {
        "key": "wisc_paris", "prefix": "wparis", "organ": "Urine", "system": "Paris",
        "title": "The Paris System for Reporting Urinary Cytology online atlas",
        "stats": "PIRST",
        "chapters": {  # The Paris System, 1st ed. (2016) chapter titles
            "1": "Pathogenesis", "2": "Adequacy of Urine Specimens",
            "3": "Negative for High-Grade Urothelial Carcinoma (NHGUC)",
            "4": "Atypical Urothelial Cells (AUC)",
            "5": "Suspicious for High-Grade Urothelial Carcinoma (SHGUC)",
            "6": "High-Grade Urothelial Carcinoma (HGUC)",
            "7": "Low-Grade Urothelial Neoplasm (LGUN)",
            "8": "Other Primary and Secondary Malignancies",
            "9": "Ancillary Studies",
        },
    },
    "milan.soc.wisc.edu": {
        "key": "wisc_milan", "prefix": "wmilan", "organ": "Salivary", "system": "Milan",
        "title": "The Milan System for Reporting Salivary Gland Cytopathology online atlas",
        "stats": "MIRST",
        "chapters": {  # The Milan System, 1st ed. (2018) chapter titles
            "1": "Overview of Salivary Gland Cytopathology", "2": "Non-Diagnostic", "3": "Non-Neoplastic",
            "4": "Atypia of Undetermined Significance (AUS)",
            "5": "Neoplasm: Benign Neoplasm and Salivary Gland Neoplasm of Uncertain Malignant Potential (SUMP)",
            "6": "Suspicious for Malignancy", "7": "Malignant", "8": "Ancillary Studies",
            "9": "Clinical Management",
        },
    },
    "thyroid.soc.wisc.edu": {
        "key": "wisc_thyroid", "prefix": "wthyr", "organ": "Thyroid", "system": "Bethesda (thyroid)",
        "title": "The Bethesda System for Reporting Thyroid Cytopathology online atlas", "stats": "TIRST",
        "chapters": {},
    },
}
SITES["wwwtest.thyroid.soc.wisc.edu"] = SITES["thyroid.soc.wisc.edu"]

PREP = {
    "ThinPrep: Washing": ("ThinPrep", "Bladder washing"),
    "SurePath: Washing": ("SurePath", "Bladder washing"),
    "CytoSpin: Washing": ("cytospin", "Bladder washing"),
    "ThinPrep": ("ThinPrep", None), "Surepath": ("SurePath", None), "SurePath": ("SurePath", None),
    "Cell Block": ("cell block", None), "Cell Block, H&E": ("cell block", None), "Direct Smear": ("direct smear", None),
    "Liquid Based Preparation (LBP)": ("liquid-based preparation (type not stated)", None),
    "Histology": ("histology section", None),
}
EMPTY_TXT = {"n/a", "na", "-", "none", "None", "N/A", "--", "."}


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


def robots_delay(base):
    try:
        r = requests.get(base + "robots.txt", headers={"User-Agent": UA}, timeout=30)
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
    if re.search("[\u00c2\u00c3\u00e2][\u0080-\u00bf\u20ac\u201a-\u203a\u2122\u0152\u0153\u0160\u0161\u017d\u017e\u0178]", s):
        try:  # UTF-8 text that the site stored as cp1252 ("â€“" -> "–")
            s = s.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def nonempty(s):
    s = clean(s)
    return None if (s is None or s.strip(" .") in EMPTY_TXT or s.strip(" .").lower() in EMPTY_TXT) else s


def view_divs(page, prefix):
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


def hidden_fields(page):
    return {m.group(1): html.unescape(m.group(2)) for m in
            re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', page)}


def ext_of(url):
    return os.path.splitext(urllib.parse.unquote(urllib.parse.urlparse(url).path))[1].lower() or ".jpg"


def final_name(dest_noext, ext):
    return dest_noext + (".png" if ext in (".tif", ".tiff") else ext)


# ----------------------------------------------------------------------------- scraper
class Atlas:
    def __init__(self, host, delay):
        self.host = host
        self.cfg = SITES[host]
        self.base = f"https://{host}/"
        self.out = os.path.join(DATA, self.cfg["key"])
        self.img = os.path.join(self.out, "images")
        self.raw = os.path.join(self.out, "_raw", host)
        self.cases = os.path.join(self.out, "cases.jsonl")
        self.F = Fetcher(delay) if delay is not None else None

    def abs_url(self, href):
        p = urllib.parse.unquote(href.replace("\\", "/"))
        # some Paris hrefs lack the folder separator ("AtlasImagesFigure 7.2u4dn_.jpg" -> 404); the file is
        # served at "AtlasImages/Figure 7.2u4dn_.jpg"
        p = re.sub(r"(?i)^(atlasimages|selftestimages|pirstimages|mirstimages)(?=[^/])", r"\1/", p)
        return urllib.parse.urljoin(self.base, urllib.parse.quote(p, safe="/:"))

    def check(self):
        """Is this host serving the atlas application? Returns (ok, reason)."""
        try:
            r = self.F.req("GET", self.base + "search.aspx", tries=2)
        except Exception as e:
            return False, f"search.aspx not reachable: {e}"
        if r.status_code != 200 or "Search/GetInterpretations" not in r.text:
            return False, f"search.aspx HTTP {r.status_code}: {clean(r.text)[:200] if r.text else ''}"
        return True, "ok"

    def get_lists(self):
        p = os.path.join(self.raw, "interpretations.json")
        if not os.path.exists(p):
            r = self.F.req("POST", self.base + "Search/GetInterpretations", data=json.dumps({"ShowBirstOnly": False}),
                           headers={"Content-Type": "application/json; charset=utf-8",
                                    "X-Requested-With": "XMLHttpRequest"})
            r.raise_for_status()
            wjson(p, r.json())
        k = os.path.join(self.raw, "keywords.json")
        if not os.path.exists(k) and self.F:
            r = self.F.req("GET", self.base + "Search/GetKeywords", headers={"X-Requested-With": "XMLHttpRequest"})
            if r.ok:
                try:
                    wjson(k, r.json())
                except ValueError:
                    pass
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def item_path(self, i):
        return os.path.join(self.raw, "items", f"{i:05d}.html")

    @staticmethod
    def is_item(page):
        # Unknown ids return an empty template (hlkLargeImage without href, no ViewDivs)
        return ("AtlasInterpretation_divInterpretation" in page
                or re.search(r'AtlasInterpretation_hlkLargeImage"[^>]*href="[^"]+"', page) is not None)

    def get_item(self, i):
        p = self.item_path(i)
        if os.path.exists(p):
            return rtext(p)
        r = self.F.req("GET", self.base + f"ViewItem.aspx?id={i}")
        r.raise_for_status()
        wtext(p, r.text)
        return r.text

    def probe(self, known):
        pp = os.path.join(self.raw, "probe.json")
        res = {}  # always re-evaluated from the cached pages (cheap), so detection fixes apply retroactively
        for f in os.listdir(os.path.join(self.raw, "items")):
            if f.endswith(".html"):
                res[str(int(f[:-5]))] = self.is_item(rtext(os.path.join(self.raw, "items", f)))
        lo, hi = min(known), max(known)
        for i in [i for i in range(lo, hi) if i not in known]:
            if str(i) not in res:
                res[str(i)] = self.is_item(self.get_item(i))
                wjson(pp, res)
        i, misses = hi + 1, 0
        while misses < MISS_RUN:
            if str(i) not in res:
                res[str(i)] = self.is_item(self.get_item(i))
                wjson(pp, res)
            misses = 0 if res[str(i)] else misses + 1
            i += 1
        wjson(pp, res)
        return res

    def download(self, url, dest_noext):
        ext = ext_of(url)
        final = final_name(dest_noext, ext)
        if os.path.exists(final) and os.path.getsize(final) > 0:
            return final
        r = self.F.req("GET", url)
        r.raise_for_status()
        ctype = r.headers.get("Content-Type", "")
        if not ctype.startswith("image/"):
            raise RuntimeError(f"not an image: {url} ({ctype}, HTTP {r.status_code})")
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

    def selftest(self):
        d = os.path.join(self.raw, "selftest")
        done = os.path.join(d, "results.html")
        if os.path.exists(done):
            return
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
        self.F.s.cookies.clear()
        page = self.F.req("GET", self.base + "selftest.aspx").text
        seen = 0
        while True:
            m = re.search(r"Image (\d+) of (\d+)", page)
            if not m or "rblUserInterpretation" not in page:
                break
            n = int(m.group(1))
            if n <= seen:  # safety: the walk is not advancing
                print("  selftest not advancing; stopping", flush=True)
                break
            seen = n
            wtext(os.path.join(d, f"q{n:02d}.html"), page)
            f = hidden_fields(page)
            opts = re.findall(r'name="ctl00\$ContentPlaceHolder1\$rblUserInterpretation" value="([^"]+)"', page)
            # The site reveals the reference interpretation only after an answer is submitted;
            # submit the first option so as to add exactly one vote per image.
            f["ctl00$ContentPlaceHolder1$rblUserInterpretation"] = opts[0] if opts else "1"
            f["ctl00$ContentPlaceHolder1$btnSubmitAnswer"] = "Submit"
            page = self.F.req("POST", self.base + "selftest.aspx", data=f).text
            wtext(os.path.join(d, f"a{n:02d}.html"), page)
            f = hidden_fields(page)
            nxt = re.search(r'<input type="submit" name="(ctl00\$ContentPlaceHolder1\$btnNext\w*)" value="([^"]*)"',
                            page)
            if not nxt:
                break
            f[nxt.group(1)] = nxt.group(2)
            page = self.F.req("POST", self.base + "selftest.aspx", data=f).text
            print(f"  [{self.cfg['key']}] selftest image {n} done", flush=True)
        wtext(done, page)

    def selftest_files(self):
        d = os.path.join(self.raw, "selftest")
        if not os.path.exists(os.path.join(d, "results.html")):
            return []
        return sorted(f for f in os.listdir(d) if re.match(r"q\d+\.html$", f))

    # ------------------------------------------------------------------ crawl
    def crawl(self, skip_selftest):
        items = self.get_lists()
        known = {x["Id"] for x in items}
        failures = []
        pre = "ContentPlaceHolder1_AtlasInterpretation"
        P = self.cfg["prefix"]
        if not skip_selftest:
            self.selftest()
            for qf in self.selftest_files():
                q = rtext(os.path.join(self.raw, "selftest", qf))
                href = href_of(q, "ContentPlaceHolder1_SelfTestInformationControl_hlkLargeImage")
                if not href:
                    continue
                try:
                    self.download(self.abs_url(href), os.path.join(self.img, f"{P}-st{int(qf[1:3]):02d}_1"))
                except Exception as e:
                    failures.append((qf, str(e)))
        for n, sid in enumerate(sorted(known), 1):
            try:
                page = self.get_item(sid)
                href = href_of(page, pre + "_hlkLargeImage")
                if href and not href.lower().endswith("no_image.jpg"):
                    self.download(self.abs_url(href), os.path.join(self.img, f"{P}-{sid:05d}_1"))
                bh = href_of(page, pre + "_hlkLargeBirstImage")
                if bh:
                    self.download(self.abs_url(bh), os.path.join(self.img, f"{P}-{sid:05d}_stats"))
            except Exception as e:
                failures.append((sid, str(e)))
                print(f"  FAIL {sid}: {e}", flush=True)
            if n % 20 == 0:
                print(f"  [{self.cfg['key']}] items {n}/{len(known)} (requests so far {self.F.count})", flush=True)
        pr = self.probe(known)
        extra = sorted(int(k) for k, v in pr.items() if v and int(k) not in known)
        print(f"  [{self.cfg['key']}] probe: unlisted live ids: {extra}", flush=True)
        for sid in extra:  # unlisted but live: fetch their images too
            try:
                page = self.get_item(sid)
                href = href_of(page, pre + "_hlkLargeImage")
                if href and not href.lower().endswith("no_image.jpg"):
                    self.download(self.abs_url(href), os.path.join(self.img, f"{P}-{sid:05d}_1"))
                bh = href_of(page, pre + "_hlkLargeBirstImage")
                if bh:
                    self.download(self.abs_url(bh), os.path.join(self.img, f"{P}-{sid:05d}_stats"))
            except Exception as e:
                failures.append((sid, str(e)))
        wjson(os.path.join(self.raw, "failures.json"), failures)
        return failures


# ----------------------------------------------------------------------------- answer mapping
FIG_RE = (r"^\s*(?:fig(?:ure)?\.?\s*)?\d+(?:\.\d+)*(?:\.?[a-z](?:\s*-\s*[a-z])?)?(?:\.\d+)?"
          r"(?:\s+[a-z](?:\s*-\s*[a-z])?(?=\s))?\b\.?\s*")


def strip_fig(s):
    return re.sub(FIG_RE, "", s or "", flags=re.I).strip(" .;:,") or None


PARIS_NEG = (r"superficial|intermediate|umbrella|reactive|endometrial|benign|glandular|renal tubular|rtec|"
             r"polyoma|granulomatous|seminal|enteric cells|melamed|calcific|squamous metaplasia|schistosoma|"
             r"urothelial cells in sheets|sheets of benign")
PARIS_OTHER = (r"squamous cell? +carcinoma|adenocarcinoma|signet|small cell|sarcoma|lymphoma|melanoma|"
               r"metastatic|carcinoma of (the )?breast")


def cat_paris(name, chapter, prep):
    t = (strip_fig(name) or "").lower()
    if prep == "Histology":
        return None
    if re.search(r"\bnhguc\b|negative for high[- ]grade", t):
        return None if re.search(r"\blgun\b|low[- ]grade urothelial neoplas", t) else "NHGUC"
    if re.search(r"\bshguc\b|suspi\w* for high[- ]grade", t):
        return "SHGUC"
    if re.search(r"\bhguc\b|high[- ]grade urothelial carcinoma", t):
        return "HGUC"
    if re.search(r"\bauc\b|atypical urothelial", t):
        return "AUC"
    if re.search(r"\blgun\b|low[- ]grade urothelial neoplas", t):
        return "LGUN"
    if re.search(r"unsatisfactory|non-?diagnostic", t):
        return "Non-diagnostic/unsatisfactory"
    if re.search(PARIS_OTHER, t):
        return "Other malignancies (primary and secondary)"
    if re.search(r"atypical|need higher magnification|r/o |rule out", t):
        return None
    if re.search(PARIS_NEG, t):
        return "NHGUC"
    return None


def cat_milan(name, chapter, prep):
    t = (strip_fig(name) or "").lower()
    if prep == "Histology" or chapter in ("1", "9"):
        return None
    if re.search(r"non-?diagnostic", t):
        return "Non-diagnostic"
    if re.search(r"non-?neoplastic", t):
        return "Non-neoplastic"
    if re.search(r"atypia of un(der|cer)", t) or re.search(r"\baus\b", t):
        return "AUS"
    if re.search(r"\bsump\b|uncertain malignant potential", t):
        return "Neoplasm: SUMP"
    if re.search(r"neoplasm:? benign|benign neoplasm", t):
        return "Neoplasm: Benign"
    if re.search(r"suspicious for malignancy", t):
        return "Suspicious for malignancy"
    if re.search(r"^malignant", t):
        return "Malignant"
    return None


def categorize(cfg, name, chapter, prep):
    if cfg["system"] == "Paris":
        return cat_paris(name, chapter, prep)
    if cfg["system"] == "Milan":
        return cat_milan(name, chapter, prep)
    return None


def selftest_category(cfg, interp, options):
    """Self-test answers are worded as one of the answer options (the reporting category) or a diagnosis."""
    if not interp:
        return None
    t = interp.lower()
    if cfg["system"] == "Paris":
        return cat_paris(interp, "", None)
    if cfg["system"] == "Milan":
        c = cat_milan(interp, "", None)
        if c:
            return c
        if "neoplastic: benign" in t:
            return "Neoplasm: Benign"
        return None
    return None


STAIN_HINTS = [(r"\bdq\b|diff[- ]?quik|romanowsky", "Diff-Quik"), (r"giemsa|\bmgg\b", "Giemsa"),
               (r"\bpap\b|papanicolaou", "Papanicolaou"), (r"\bh&?e\b|\bhe\b|hematoxylin", "H&E")]


def stain_hint(*texts):
    found = []
    for t in texts:
        tl = (t or "").lower()
        for pat, st in STAIN_HINTS:
            if re.search(pat, tl) and st not in found:
                found.append(st)
    return found[0] if len(found) == 1 else None


# history text that describes the findings / ancillary results rather than the clinical setting
HIST_LEAK_RE = r"\bpositiv\w*\b|without an epithelial component|\bimmuno(stain|histo|cyto)|\bstain(s|ed|ing)?\b"


def leaks(text, answer_bits):
    tl = (text or "").lower()
    for b in answer_bits:
        if b and len(b) >= 4 and b.lower() in tl:
            return True
    return False


# ----------------------------------------------------------------------------- build
def ahash(path, n=16):
    with Image.open(path) as im:
        g = im.convert("L").resize((n, n), Image.LANCZOS)
        px = list(g.tobytes())
    avg = sum(px) / len(px)
    return int("".join("1" if p > avg else "0" for p in px), 2)


def find_img(img_dir, stem):
    for e in (".jpg", ".jpeg", ".png", ".gif", ".bmp"):
        p = os.path.join(img_dir, stem + e)
        if os.path.exists(p):
            return p
    return None


def build(A):
    cfg, P = A.cfg, A.cfg["prefix"]
    today = date.today().isoformat()
    items = A.get_lists() if os.path.exists(os.path.join(A.raw, "interpretations.json")) else []
    by_id = {x["Id"]: x for x in items}
    pp = os.path.join(A.raw, "probe.json")
    if os.path.exists(pp):
        for k, v in json.load(open(pp, encoding="utf-8")).items():
            if v and int(k) not in by_id:
                by_id[int(k)] = {"Id": int(k), "Name": None, "Keywords": None, "PrepType": None,
                                 "ChapterFigure": None, "_unlisted": True}
    credit = (f"Image from {cfg['title']} ({A.host}), American Society of Cytopathology / "
              f"University of Wisconsin")
    pre = "ContentPlaceHolder1_AtlasInterpretation"
    records, excluded, hashes = [], [], {}
    for sid in sorted(by_id):
        x = by_id[sid]
        if not os.path.exists(A.item_path(sid)):
            SKIPPED.append((sid, "item page not downloaded"))
            continue
        page = rtext(A.item_path(sid))
        divs = view_divs(page, pre)
        g = lambda k: (divs.get(k) or (None, None))[1]
        cf = x.get("ChapterFigure") or ""
        chap, _, fig = cf.partition(" - ")
        chap, fig = chap.strip(), fig.strip()
        crumb = re.findall(r'<span class="current">(.*?)</span>', page)
        title = clean(x.get("Name")) or (clean(crumb[-1]) if crumb else None) or g("Interpretation")
        if not chap:
            m = re.match(r"\s*fig(?:ure)?\.?\s*(\d+)\.", title or "", re.I)
            chap = m.group(1) if m else ""
        interp = g("Interpretation") or title
        criteria, notes = nonempty(g("CytoCriteria")), nonempty(g("Notes"))
        follow, hist = nonempty(g("FollowUp")), nonempty(g("ClinicHistory"))
        mag = nonempty(g("Magnification"))
        prep_raw = nonempty(g("TypeOfPrep")) or x.get("PrepType")
        known_divs = ("Interpretation", "CytoCriteria", "Notes", "Magnification", "TypeOfPrep", "FollowUp",
                      "ClinicHistory")
        other_divs = {lab: txt for k, (lab, txt) in divs.items() if k not in known_divs and nonempty(txt)}
        href = href_of(page, pre + "_hlkLargeImage") or x.get("Image")
        url = A.abs_url(href) if href else None
        no_image = (not url) or url.lower().endswith("no_image.jpg")
        fpath = None if no_image else find_img(A.img, f"{P}-{sid:05d}_1")
        if not no_image and not fpath:
            SKIPPED.append((sid, "image not downloaded"))
            continue
        w = h = None
        if fpath:
            with Image.open(fpath) as im:
                w, h = im.size
            hashes[sid] = ahash(fpath)
        stats = None
        bhref = href_of(page, pre + "_hlkLargeBirstImage")
        if bhref:
            bpath = find_img(A.img, f"{P}-{sid:05d}_stats")
            if not bpath:
                SKIPPED.append((sid, "stats histogram not downloaded"))
                continue
            with Image.open(bpath) as im:
                bw, bh = im.size
            stats = {"file": os.path.relpath(bpath, A.out), "original_url": A.abs_url(bhref), "width": bw,
                     "height": bh, "caption": f"{cfg['stats']} participant interpretation histogram (reveals the answer)"}
        diag = strip_fig(interp)
        cat = categorize(cfg, title, chap, prep_raw)
        prep, specimen = PREP.get(prep_raw, (prep_raw, None)) if prep_raw else (None, None)
        histo = prep_raw == "Histology"
        small = re.search(r'<img id="%s_imgSmall" src="([^"]*)"' % pre, page)
        tl = (title or "").lower()
        # Exclusions: not cytology (anatomy diagrams, instruments, imaging, histology-only, tables)
        why = None
        if histo:
            why = "histology figure (not a cytology case)"
        elif cfg["system"] == "Milan" and (chap in ("1", "9") or re.search(r"\btable\b|genetic testing", tl)):
            why = "non-cytology figure (anatomy/instrument/imaging/table)"
        if why:
            excluded.append({"site_item_id": sid, "title": title, "reason": why,
                             "source_url": A.base + f"ViewItem.aspx?id={sid}"})
            continue
        # clinical history: shown before answering, so it must not give the answer away
        hist_ok = hist
        bits = [cat or "", diag or ""] + re.findall(r"[A-Za-z][A-Za-z-]{4,}", diag or "")
        bits = [b for b in bits if b.lower() not in ("cells", "with", "carcinoma", "malignant", "neoplasm",
                                                     "benign", "features", "grade", "metastatic", "urothelial")]
        if hist and (leaks(hist, bits) or re.search(HIST_LEAK_RE, hist, re.I)):
            hist_ok = None
        disc = []
        if criteria:
            disc.append("Cytomorphologic criteria: " + criteria)
        if notes:
            disc.append("Explanatory notes: " + notes)
        if follow:
            disc.append("Follow-up: " + follow)
        if hist and not hist_ok:
            disc.append("Clinical history (withheld before answering: reveals the answer): " + hist)
        for lab, txt in other_divs.items():
            disc.append(f"{lab}: {txt}")
        caption = title if (interp is None or interp == title) else interp
        kws = [k.strip(" .") for k in (x.get("Keywords") or "").split(",") if k.strip(" .")]
        stain = None if histo else (stain_hint(title, href, prep_raw) or stain_hint(" ; ".join(kws)))
        if stain is None and not histo and cfg["system"] == "Paris" and prep in ("ThinPrep", "SurePath", "cytospin"):
            stain = "Papanicolaou"
        rec = {
            "id": f"{P}-{sid:05d}",
            "source": cfg["key"],
            "source_url": A.base + f"ViewItem.aspx?id={sid}",
            "organ_system": cfg["organ"],
            "reporting_system": cfg["system"],
            "specimen": specimen or ("Urine" if cfg["organ"] == "Urine" else
                                     "Salivary gland FNA" if cfg["organ"] == "Salivary" else None),
            "preparation": prep,
            "stain": stain,
            "clinical_history": hist_ok,
            "question": None,
            "answer_category": cat,
            "answer_diagnosis": diag,
            "discussion": " ".join(disc) or None,
            "images": [] if no_image else [{"file": os.path.relpath(fpath, A.out), "original_url": url,
                                            "width": w, "height": h, "caption": caption}],
            "credit": credit,
            "retrieved": today,
            "extra": {
                "site_item_id": sid,
                "listed_in_search": not x.get("_unlisted", False),
                "chapter": chap or None,
                "chapter_title": cfg["chapters"].get(chap),
                "figure_label": fig or None,
                "title": title,
                "keywords": kws,
                "magnification": mag,
                "preparation_as_listed": prep_raw,
                "thumbnail_url": A.abs_url(small.group(1)) if small else None,
                "image_href_on_site": href,
                "stats_histogram": stats,
                "converted_from_tiff": bool(url) and ext_of(url) in (".tif", ".tiff"),
            },
        }
        if no_image:
            rec["extra"]["image_missing_on_site"] = True
        records.append(rec)

    # ---- self test
    st_dir = os.path.join(A.raw, "selftest")
    st_records = []
    prev_hist = None
    for qf in A.selftest_files():
        n = int(qf[1:3])
        q = rtext(os.path.join(st_dir, qf))
        ap = os.path.join(st_dir, f"a{n:02d}.html")
        a = rtext(ap) if os.path.exists(ap) else ""
        spre = "ContentPlaceHolder1_SelfTestInformationControl"
        qd, ad = view_divs(q, spre), view_divs(a, spre)
        options = [clean(o) for o in
                   re.findall(r'<label for="ContentPlaceHolder1_rblUserInterpretation_\d+">(.*?)</label>', q)]
        stats = []
        tb = re.search(r'<table[^>]*id="ContentPlaceHolder1_grdInterpretations".*?</table>', a, re.S)
        if tb:
            for row in re.findall(r"<tr>(.*?)</tr>", tb.group(0), re.S):
                cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
                if len(cells) == 3:
                    try:
                        stats.append({"interpretation": cells[0], "count": int(cells[1].replace(",", "")),
                                      "percent": float(cells[2].rstrip("%"))})
                    except ValueError:
                        pass
        tot = re.search(r"([\d,]+) interpretations were submitted", a)
        href = href_of(q, spre + "_hlkLargeImage")
        if not href:
            continue
        url = A.abs_url(href)
        fpath = find_img(A.img, f"{P}-st{n:02d}_1")
        if not fpath:
            SKIPPED.append((f"st{n:02d}", "self-test image not downloaded"))
            continue
        with Image.open(fpath) as im:
            w, h = im.size
        hsh = ahash(fpath)
        best = sorted(((bin(hsh ^ v).count("1"), k) for k, v in hashes.items()))[:1]
        related = [f"{P}-{best[0][1]:05d}"] if best and best[0][0] <= 12 else []
        interp = (ad.get("Interpretation") or (None, None))[1]
        notes = nonempty((ad.get("Notes") or (None, None))[1])
        crit = nonempty((ad.get("CytoCriteria") or (None, None))[1])
        follow = nonempty((ad.get("FollowUp") or (None, None))[1])
        hist = nonempty((qd.get("ClinicHistory") or (None, None))[1])
        hist_shown = hist
        # The self-test control keeps the previous image's history when an image has none (ASP.NET state):
        # a history identical to the previous image's is treated as stale and replaced by the history of the
        # matching atlas figure (if any).
        if hist and hist == prev_hist:
            rel = next((r for r in records if related and r["id"] == related[0]), None)
            hist = rel["clinical_history"] if rel else None
        prev_hist = hist_shown
        prep_raw = nonempty((qd.get("TypeOfPrep") or (None, None))[1])
        prep, specimen = PREP.get(prep_raw, (prep_raw, None)) if prep_raw else (None, None)
        prep_note = None
        if prep_raw == "Histology" and related:
            rel = next((r for r in records if r["id"] == related[0]), None)
            if rel and rel["preparation"] != "histology section":
                prep = rel["preparation"]
                prep_note = (f"site lists the preparation as 'Histology', but the image is the same as atlas "
                             f"figure {rel['extra'].get('figure_label')} ({rel['extra'].get('preparation_as_listed')})")
        other = {lab: nonempty(txt) for k, (lab, txt) in ad.items()
                 if k not in ("Interpretation", "Notes", "CytoCriteria", "FollowUp", "ClinicHistory", "TypeOfPrep",
                              "Magnification")
                 and nonempty(txt)}
        disc = []
        if crit:
            disc.append("Cytomorphologic criteria: " + crit)
        if notes:
            disc.append("Explanatory notes: " + notes)
        if follow:
            disc.append("Follow-up: " + follow)
        for lab, txt in other.items():
            disc.append(f"{lab}: {txt}")
        stain = stain_hint(href)
        if stain is None and cfg["system"] == "Paris" and prep in ("ThinPrep", "SurePath", "cytospin"):
            stain = "Papanicolaou"
        st_records.append({
            "id": f"{P}-st{n:02d}",
            "source": cfg["key"],
            "source_url": A.base + "selftest.aspx",
            "organ_system": cfg["organ"],
            "reporting_system": cfg["system"],
            "specimen": specimen or ("Urine" if cfg["organ"] == "Urine" else
                                     "Salivary gland FNA" if cfg["organ"] == "Salivary" else None),
            "preparation": prep,
            "stain": stain,
            "clinical_history": hist,
            "question": "Select Your Interpretation:",
            "answer_category": selftest_category(cfg, interp, options),
            "answer_diagnosis": interp,
            "discussion": " ".join(disc) or None,
            "images": [{"file": os.path.relpath(fpath, A.out), "original_url": url, "width": w, "height": h,
                        "caption": None}],
            "credit": credit.replace("online atlas", "online atlas self-test"),
            "retrieved": today,
            "choices": options,
            "extra": {
                "self_test_number": n,
                "preparation_as_listed": prep_raw,
                "preparation_note": prep_note,
                "clinical_history_as_shown": hist_shown if hist_shown != hist else None,
                "magnification": nonempty((ad.get("Magnification") or qd.get("Magnification") or (None, None))[1]),
                "answer_options": options,
                "participant_interpretations": stats,
                "participant_total": int(tot.group(1).replace(",", "")) if tot else None,
                "related_atlas_ids": related,
                "related_match_distance": best[0][0] if best else None,
            },
        })
    tmp = A.cases + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records + st_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, A.cases)
    wjson(os.path.join(A.out, "_raw", "excluded.json"), excluded)
    return records, st_records, excluded


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host", choices=sorted(SITES))
    ap.add_argument("--delay", type=float, default=None, help="seconds between requests (default: robots Crawl-delay)")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--skip-selftest", action="store_true")
    a = ap.parse_args()
    base = f"https://{a.host}/"
    delay = a.delay
    if delay is None and not a.build_only:
        delay = robots_delay(base) or 1.0
    delay = max(delay or 1.0, 0.34)
    A = Atlas(a.host, delay)
    for d in (A.img, A.raw, os.path.join(A.raw, "items")):
        os.makedirs(d, exist_ok=True)
    print(f"[{A.cfg['key']}] {a.host} delay {delay}s", flush=True)
    failures = []
    if not a.build_only:
        ok, why = A.check()
        if not ok:
            print(f"[{A.cfg['key']}] {a.host} does not serve the atlas: {why}", flush=True)
            wjson(os.path.join(A.raw, "unavailable.json"), {"host": a.host, "checked": date.today().isoformat(),
                                                            "reason": why})
            sys.exit(2)
        failures = A.crawl(a.skip_selftest)
    recs, st, exc = build(A)
    print(f"[{A.cfg['key']}] built {len(recs)} atlas records + {len(st)} self-test records "
          f"({len(exc)} non-cytology figures excluded); failures {failures}", flush=True)
    if SKIPPED:
        print(f"skipped {len(SKIPPED)} items (incomplete downloads; rerun without --build-only to resume): "
              f"{SKIPPED}", flush=True)


if __name__ == "__main__":
    main()
