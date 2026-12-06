#!/usr/bin/env python3
"""Scrape the European Federation of Cytology Societies "Case of the Month" (www.efcs.eu).

Usage (run with `python3 -I`; it parses downloaded HTML/PDF):
    python3 -I tools/scrape_efcs.py

Enumeration: WordPress REST API /wp-json/wp/v2/posts (all 73 posts, 1 page) and
/wp-json/wp/v2/pages (315 pages) were searched; the Young-EFCS "Case of the Month"
series (Jan 2025 - Oct 2025) plus one "Case Presentation" (Mar 2026) are the only
case-based teaching items. Older "Slide seminar 2015" / tutorial handouts point to
Google Drive / OneDrive (hosts not allowlisted) and are not captured.

Case formats:
  * HTML posts with inline images (Jan, Feb, Mar 2025): image originals are taken
    from /wp-json/wp/v2/media/<id> (source_url = full-size upload, or original_image
    when WordPress created a -scaled copy).
  * PDF posts (Apr 2025 onward): images are the embedded originals extracted with
    `pdfimages -all` (JPEG passed through byte-for-byte; JPEG2000 converted losslessly
    to PNG); text via `pdftotext`. original_url = the PDF URL, plus "pdf_page".

Case-level fields (history / answer / organ / captions) are curated in CURATION below
from the authors' own text. Resumable (raw cache in data/efcs/_raw), polite (<=2 req/s).
"""
import datetime
import glob
import html as htmlmod
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import requests
from bs4 import BeautifulSoup
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "efcs")
RAW = os.path.join(OUT, "_raw")
IMG = os.path.join(OUT, "images")
CASES = os.path.join(OUT, "cases.jsonl")
API = "https://www.efcs.eu/wp-json/wp/v2/"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MIN_INTERVAL = 0.5
_s = requests.Session()
_s.headers.update({"User-Agent": UA})
_last = [0.0]


def fetch(url, tries=6):
    delay = 2.0
    for attempt in range(tries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _s.get(url, timeout=120)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            print("  retry %d %s: %s" % (attempt + 1, url, e), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("giving up on " + url)


def cached(url, name, binary=False):
    path = os.path.join(RAW, name)
    if not os.path.exists(path):
        r = fetch(url)
        with open(path + ".part", "wb") as f:
            f.write(r.content)
        os.replace(path + ".part", path)
    return open(path, "rb").read() if binary else open(path, encoding="utf-8").read()


def clean(t):
    t = htmlmod.unescape(t or "")
    t = t.replace("​", "").replace("­", "")
    return re.sub(r"\s+", " ", t).strip() or None


# ---------------------------------------------------------------- curation
# history: verbatim clinical presentation (diagnosis-neutral); disc_start/disc_end:
# markers delimiting the teaching text in the post/PDF text; captions: one per image
# in document order (None -> take caption from the HTML).
CURATION = {
    6604: dict(
        case_date="2025-01", authors="Damjana Cimerman (YEFCS co-chair)",
        organ_system="Soft tissue", specimen="EUS-FNA of peri-rectal mass",
        preparation="cytospin (sample in cell medium)", stain="May-Grunwald-Giemsa; Papanicolaou; ICC",
        history="A 79-year-old male presented with a peri-rectal tumour measuring 20x16 mm without any additional clinical data. Endoscopic ultrasound-guided fine needle aspiration biopsy (EUS-FNA) of the tumour was performed. The sample was stored in the cell medium and cytospins were prepared.",
        question="Describe what you see. What does it represent? What is its significance?",
        answer_category=None,
        answer_diagnosis="Benign seminal vesicle epithelium (seminal vesicle sampled by EUS-FNA, mimicking a peri-rectal tumour)",
        disc_start="ANSWERS", disc_end=None,
        captions=[None] * 9),
    6660: dict(
        case_date="2025-02", authors="Allan Argueta Morales, MD (with M.D. Lozano)",
        organ_system="Lung", specimen="EBUS-guided FNA of hilar lymph node (lung mass)",
        preparation="aspirate smears + cell block (ROSE)", stain=None,
        history="An 82-year-old asymptomatic male undergoing MRI follow-up of a simple kidney cyst was found to have a tumour in the lower lobe of the left lung; thoracic CT and whole-body PET showed only the lung lesion and a hilar adenopathy. The patient denied any previous history of malignancy. EBUS-guided FNA of the hilar adenopathy was performed under the suspicion of a primary lung tumour; aspirate smears and a cell block were obtained with rapid on-site evaluation.",
        question=None, answer_category=None,
        answer_diagnosis="Metastatic melanoma (EBUS-FNA of hilar lymph node; TTF1, napsin A, CK7, AE1/AE3, p40 negative; SOX10 and HMB45 positive)",
        disc_start="A poorly differentiated tumor", disc_end="REFERENCES",
        captions=["Thoracic CT: tumour in the lower lobe of the left lung (radiology)",
                  "PET scan (radiology)"] + [None] * 12),
    6725: dict(
        case_date="2025-03", authors="Ena Holjević, MD (with Christophe Štemberger and Irena Seili-Bekafigo)",
        organ_system="Serous effusion", specimen="Pleural fluid",
        preparation="sediment smear + cell block", stain=None,
        reporting_system="International System (serous fluid)", answer_category="Malignant (MAL)",
        history="An 82-year-old male patient arrived at the emergency department with shortness of breath, a dry cough that improved with rest, and swelling of his left leg. CT pulmonary angiography showed no thrombosis but bilateral pleural effusions; CT of the abdomen and pelvis found no tumour mass. A therapeutic pleural puncture was performed and the pleural fluid was sent for cytological analysis.",
        question=None,
        answer_diagnosis="Primary effusion lymphoma (HHV-8 positive; CD20-/CD3-, CD30+, CD138+, MUM1+)",
        disc_start="A cytological smear was prepared", disc_end="Author of the case",
        captions=["Highly cellular pleural fluid sediment: large atypical lymphoid cells with prominent nucleoli and abundant cytoplasm",
                  "High magnification: plasmacytoid morphology and mitotic activity",
                  "Prominent nucleoli, abundant basophilic cytoplasm",
                  "Cytoplasmic vacuoles, multinucleation",
                  "Cell block prepared from the pleural fluid sediment",
                  "Cell block IHC: CD3 (200x)", "Cell block IHC: CD20 (200x)",
                  "Cell block IHC: CD30 (400x)", "Cell block IHC: CD138 (400x)",
                  "Cell block IHC: HHV-8 (400x)", "Cell block IHC: MUM1 (400x)"]),
    6771: dict(
        case_date="2025-04", authors="Justina Longo; Andrea Gersztein (Hospital Carlos G. Durand, Buenos Aires)",
        organ_system="Breast", specimen="Ultrasound-guided FNA of bilateral breast nodules",
        preparation="direct smears, alcohol-fixed", stain="Papanicolaou; ICC",
        reporting_system="IAC Yokohama (breast)", answer_category="Malignant",
        history="A 68-year-old female patient with a history of endometrioid adenocarcinoma consulted for a right breast nodule detected during self-examination. On physical examination, nodules were palpated in both breasts. Ultrasound revealed an 18x16 mm nodule in the right breast and a 10x9 mm nodule in the left breast. CT of head and neck, chest, abdomen and pelvis revealed a spiculated 21x17 mm nodule in the left apical lung lobe. Ultrasound-guided FNA was performed on both breast nodules (Papanicolaou-stained smears).",
        question=None,
        answer_diagnosis="Bilateral intramammary lymph node metastasis from small cell lung (neuroendocrine) carcinoma",
        disc_start="CYTOLOGICAL FINDINGS", disc_end="REFERENCES",
        captions=["PAP (200x): dual cell population of viable and apoptotic cells; macrophages with tingible bodies and chromatin stretching",
                  "PAP (400x): round nuclei, fine and coarse chromatin clumps, scant cytoplasm, nuclear molding, chromatin stretching, tingible-body macrophages, apoptotic cells and tumour necrosis",
                  "Synaptophysin (400x): intense diffuse cytoplasmic staining",
                  "TTF1 (400x): intense diffuse nuclear staining"]),
    6837: dict(
        case_date="2025-05", authors="Cisel Aydin Mericoz MD, Pinar Firat MD (Koç University Hospital, Istanbul)",
        organ_system="Lung", specimen="EBUS-TBNA (lung lesion / mediastinal lymphadenopathy)",
        preparation="smears + cell block", stain="Papanicolaou (other smear stain not stated); IHC on cell block",
        history="A 64-year-old male patient presented with a 2.5-month history of numbness and severe pain in the arms and legs, without improvement on physical therapy. Thoracic CT revealed a 2 cm well-circumscribed lesion in the left upper lobe and extensive mediastinal lymphadenopathy, including the left hilar region. EBUS-guided transbronchial needle aspiration (EBUS-TBNA) was performed.",
        question=None, answer_category=None,
        answer_diagnosis="Combined small cell carcinoma and adenocarcinoma of the lung (small cell component predominant)",
        disc_start="CYTOLOGICAL FINDINGS", disc_end="REFERENCES",
        captions=None),  # from per-page figure legends (see PAGE_LEGEND_OVERRIDE)
    6909: dict(
        case_date="2025-06", authors="Pietro Tralongo, MD, MIAC (University of Messina; with Guido Fadda and Anna Bonanno)",
        organ_system="Salivary", specimen="FNA of right parotid nodule",
        preparation="direct smear", stain="May-Grunwald-Giemsa",
        reporting_system="Milan", answer_category="Salivary gland neoplasm of uncertain malignant potential (SUMP)",
        history="An 80-year-old male patient presented with a hypoechoic, nodular lesion of approximately 21 mm in the right parotid gland. Clinical suspicion was of a pleomorphic adenoma. Fine needle aspiration (FNA) was performed.",
        question=None,
        answer_diagnosis="Oncocytoma with ischemic-infarctual changes (cytology reported as SUMP, Milan System)",
        disc_start="Cytological Report", disc_end="References",
        captions=["Oncocytic cells arranged in sheets with mild nuclear atypia in a lymphoplasmacytic background (direct smear, MGG, 200x)",
                  "Cluster of oncocytic/oncocytoid epithelial cells with granular eosinophilic cytoplasm and mild nuclear atypia (direct smear, MGG, 400x)",
                  "Cluster of oncocytic epithelial cells with granular eosinophilic cytoplasm and mild nuclear atypia (direct smear, MGG, 400x)",
                  "Epithelial aggregate with multinucleated, anisokaryotic cells and prominent nucleoli (direct smear, MGG, 400x)",
                  "Another epithelial strand with prominent anisokaryotic cells (direct smear, MGG, 400x)",
                  "Histology: solid neoplasm of oncocytic cells in trabecular and sheet-like patterns (H&E, 200x)",
                  "Histology: central necrosis, haemorrhage and metaplastic squamous epithelium (H&E, 200x)"]),
    7074: dict(
        case_date="2025-09", authors="Mario Urso (University of Milano-Bicocca, Monza)",
        organ_system="Thyroid", specimen="Ultrasound-guided FNA of thyroid isthmus mass",
        preparation="direct smears", stain="Papanicolaou",
        reporting_system="Bethesda (thyroid)", answer_category="VI. Malignant",
        history="A 49-year-old man was referred to the FNA clinic for evaluation of a large thyroid nodule. Neck ultrasound revealed a normally positioned thyroid gland with a 6 cm hypoechoic nodular mass at the isthmus. An ultrasound-guided FNA was performed; two smears were prepared and immediately fixed for Papanicolaou staining.",
        question=None,
        answer_diagnosis="Anaplastic thyroid carcinoma (BRAF V600 wild type; TP53, PTEN and subclonal SMARCA4 loss-of-function mutations, heterogeneous BRG1 loss)",
        disc_start="Cytological examination demonstrated", disc_end="Literature",
        captions=["Direct smear, Papanicolaou stain, 20x (Figures 1-2)",
                  "Contrast-enhanced CT of neck, chest and abdomen (radiology)",
                  "Histology: core needle biopsy, H&E, 10x",
                  "Histology: core needle biopsy, anti-BRG1 (SMARCA4) immunostain, 10x"]),
    7134: dict(
        case_date="2025-10", authors="Morgane Dubois (pathology resident); reviewer Voichita Suciu, MD (Gustave Roussy, Villejuif)",
        organ_system="Lymph node", specimen="Ultrasound-guided FNA of axillary lymph node",
        preparation="direct smears", stain="May-Grunwald-Giemsa",
        history="A 77-year-old woman with a 10-mm BI-RADS 4 mass in the upper inner quadrant of the left breast; core needle biopsy shows invasive carcinoma of no special type, Nottingham grade II, hormone receptors positive, HER2 1+, Ki-67 20%. Homolateral axillary lymph node ultrasound demonstrates cortical thickening to 4 mm. An ultrasound-guided FNA of the atypical lymph node was performed; two direct smears were stained with MGG.",
        question=None, answer_category=None,
        answer_diagnosis="Benign intranodal mammary epithelial inclusion (ectopic breast tissue) in a lymph node - no metastasis; histology: intraductal papilloma arising within the inclusion",
        disc_start="CYTOLOGICAL FINDINGS", disc_end=None, histo_pages=(4, 5, 6, 7, 8),
        captions=None),  # from per-page figure legends
    7375: dict(
        case_date="2026-03", authors="Gregoire Arnoux, MD-PhD (Geneva University Hospital)",
        organ_system="Urine", specimen="Bladder intradiverticular washing",
        preparation=None, stain="Papanicolaou",
        reporting_system="Paris", answer_category="Atypical urothelial cells (AUC)",
        history="A 59-year-old patient with a history of post-void dribbling was referred to the urology clinic after an episode of acute urinary retention requiring an indwelling urinary catheter. Medical history: active cigarette and cannabis smoking, aviremic HIV infection. Cystoscopy revealed a trabeculated bladder with numerous diverticula, one of which contained a centimetre-sized lesion that was difficult to characterise endoscopically. Cytology was obtained via intradiverticular lavage.",
        question=None,
        answer_diagnosis="Primary bladder enteric-type (intestinal-type) adenocarcinoma arising from adenoma on intestinal metaplasia (cytology: atypical urothelial cells, Paris System 2022)",
        disc_start="Cytological examination obtained", disc_end="References",
        captions=["Figure 1A: bladder intradiverticular washing - low magnification, low epithelial cell count in a background rich in bacteria",
                  "Figure 1B: rare population of non-atypical superficial urothelial (umbrella) cells",
                  "Figure 1C: scattered epithelial clusters with non-high-grade urothelial carcinoma type atypia",
                  "Histology - Figure 2A: fragmented bladder diverticular mucosa and submucosa (TURB)",
                  "Histology - Figure 2B: intestinal metaplasia colonising the bladder mucosa with high-grade dysplasia",
                  "Histology - Figure 2C: transformation into invasive enteric-type adenocarcinoma infiltrating the submucosa",
                  "Histology IHC - Figure 3A: GATA-3 negative in the malignant component",
                  "Histology IHC - Figure 3B: CK20 expression",
                  "Histology IHC - Figure 3C: CK7 expression"]),
}

# Aydin PDF page 9 has two images but only the legend of Figure 15 (Figure 14 = pan-cytokeratin, no legend).
PAGE_LEGEND_OVERRIDE = {
    (6837, 9): ["Figure 15 P40 immunostain shows no staining in either the small cell carcinoma or the glandular component.",
                "Figure 14 (legend missing in source): pan-cytokeratin immunostain - dot-like perinuclear in the small cell component, diffuse cytoplasmic in the glandular component (per IHC table)."],
}


def media_original(mid):
    try:
        d = json.loads(cached(API + "media/%d" % mid, "media_%d.json" % mid))
    except Exception as e:  # noqa
        print("  media %d: %s" % (mid, e), file=sys.stderr)
        return None
    url = d.get("source_url")
    orig = (d.get("media_details") or {}).get("original_image")
    if url and orig:
        url = url.rsplit("/", 1)[0] + "/" + orig
    return url


def html_images(post):
    """Ordered (original_url, caption) for inline images of an HTML post."""
    s = BeautifulSoup(post["content"]["rendered"], "html.parser")
    out = []
    for img in s.find_all("img"):
        m = re.search(r"wp-image-(\d+)", " ".join(img.get("class") or []))
        url = media_original(int(m.group(1))) if m else None
        if not url:
            url = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", img["src"])
        cap = None
        fig = img.find_parent("figure")
        if fig and fig.find("figcaption"):
            cap = clean(fig.find("figcaption").get_text(" "))
        if not cap:
            nxt = (fig or img).find_next(["p", "figure"])
            if nxt is not None and nxt.name == "p" and re.match(r"\s*Fig", nxt.get_text()):
                cap = clean(nxt.get_text(" "))
        out.append((url, cap))
    return out


def pdf_images(pdf_path, tmpdir):
    """Embedded images (type 'image', not smask, >200 px) in document order -> [(page, file)]."""
    lst = subprocess.run(["pdfimages", "-list", pdf_path], capture_output=True, text=True).stdout
    keep = []
    for line in lst.splitlines()[2:]:
        f = line.split()
        if len(f) < 5 or f[2] != "image":
            continue
        page, num, w, h = int(f[0]), int(f[1]), int(f[3]), int(f[4])
        if min(w, h) < 200:
            continue
        keep.append((page, num))
    subprocess.run(["pdfimages", "-all", "-p", pdf_path, os.path.join(tmpdir, "x")], check=True)
    out = []
    for page, num in keep:
        cand = glob.glob(os.path.join(tmpdir, "x-%03d-%03d.*" % (page, num)))
        if cand:
            out.append((page, cand[0]))
    return out


def page_legends(pdf_path, page):
    t = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), pdf_path, "-"],
                       capture_output=True, text=True).stdout
    t = re.sub(r"\s+", " ", t)
    parts = re.split(r"(?=\bFigure ?\d+)", t)
    legs = [p.strip() for p in parts if re.match(r"Figure ?\d+", p.strip())]
    # a legend can run into the following body text / heading: cut it there
    return [re.split(r"\s(?=Taken together\b|[A-Z][A-Z ]{8,}\b)", l)[0] for l in legs]


def text_between(text, start, end):
    i = text.find(start) if start else 0
    if i < 0:
        i = 0
    j = text.find(end, i + 1) if end else -1
    seg = text[i:j] if j > 0 else text[i:]
    return seg.strip()


def main():
    for p in (RAW, IMG):
        os.makedirs(p, exist_ok=True)
    today = datetime.date.today().isoformat()
    posts = json.loads(cached(API + "posts?per_page=100", "posts.json"))
    # enumerate every case-like post (sanity check against CURATION)
    found = [p for p in posts if re.search(r"case", clean(p["title"]["rendered"]) or "", re.I)]
    print("case-like posts:", [(p["id"], clean(p["title"]["rendered"])) for p in found])
    missing = [p["id"] for p in found if p["id"] not in CURATION]
    if missing:
        print("WARNING: uncurated case posts:", missing)
    byid = {p["id"]: p for p in posts}

    recs = []
    for pid, cur in sorted(CURATION.items(), key=lambda kv: kv[1]["case_date"]):
        post = byid[pid]
        rid = "efcs-%s" % cur["case_date"]
        title = clean(BeautifulSoup(post["title"]["rendered"], "html.parser").get_text(" "))
        soup = BeautifulSoup(post["content"]["rendered"], "html.parser")
        pdf_links = sorted({a["href"] for a in soup.find_all("a", href=True) if a["href"].lower().endswith(".pdf")})
        images = []
        if pdf_links:
            pdf_url = pdf_links[0]
            cached(pdf_url, "post_%d.pdf" % pid, binary=True)
            pdf_path = os.path.join(RAW, "post_%d.pdf" % pid)
            text = subprocess.run(["pdftotext", pdf_path, "-"], capture_output=True, text=True).stdout
            text = clean(text)
            tmp = tempfile.mkdtemp()
            try:
                extracted = pdf_images(pdf_path, tmp)
                # captions
                caps = cur["captions"]
                if caps is None:
                    caps = []
                    by_page = {}
                    for page, _ in extracted:
                        by_page[page] = by_page.get(page, 0) + 1
                    used = {}
                    for page, _ in extracted:
                        leg = PAGE_LEGEND_OVERRIDE.get((pid, page)) or page_legends(pdf_path, page)
                        k = used.get(page, 0)
                        used[page] = k + 1
                        if len(leg) == by_page[page]:
                            caps.append(leg[k])
                        else:
                            caps.append(" / ".join(leg) or None)
                if len(caps) != len(extracted):
                    raise SystemExit("caption count mismatch for %d: %d vs %d" % (pid, len(caps), len(extracted)))
                for k, ((page, f), cap) in enumerate(zip(extracted, caps), 1):
                    ext = os.path.splitext(f)[1].lower()
                    if ext in (".jpg", ".jpeg", ".png"):
                        fn = "images/%s_%d%s" % (rid, k, ".jpg" if ext == ".jpeg" else ext)
                        if not os.path.exists(os.path.join(OUT, fn)):
                            shutil.copy(f, os.path.join(OUT, fn))
                    else:  # jp2 / other -> lossless PNG
                        fn = "images/%s_%d.png" % (rid, k)
                        if not os.path.exists(os.path.join(OUT, fn)):
                            with Image.open(f) as im:
                                im.save(os.path.join(OUT, fn))
                    with Image.open(os.path.join(OUT, fn)) as im:
                        w, h = im.size
                    cap = clean(cap)
                    if cap and page in cur.get("histo_pages", ()) and not cap.startswith("Histology"):
                        cap = "Histology: " + cap
                    images.append({"file": fn, "original_url": pdf_url, "pdf_page": page,
                                   "width": w, "height": h, "caption": cap})
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            source_doc = pdf_url
        else:
            text = clean(soup.get_text(" "))
            for k, ((url, hcap), ccap) in enumerate(zip(html_images(post), cur["captions"]), 1):
                ext = os.path.splitext(url)[1].lower() or ".jpg"
                fn = "images/%s_%d%s" % (rid, k, ext)
                dest = os.path.join(OUT, fn)
                if not os.path.exists(dest):
                    r = fetch(url)
                    with open(dest + ".part", "wb") as f:
                        f.write(r.content)
                    os.replace(dest + ".part", dest)
                with Image.open(dest) as im:
                    w, h = im.size
                images.append({"file": fn, "original_url": url, "width": w, "height": h,
                               "caption": ccap or hcap})
            source_doc = None
        disc = text_between(text, cur["disc_start"], cur["disc_end"])
        rec = {
            "id": rid,
            "source": "efcs",
            "source_url": post["link"],
            "title": title,
            "organ_system": cur["organ_system"],
            "reporting_system": cur.get("reporting_system"),
            "specimen": cur["specimen"],
            "preparation": cur["preparation"],
            "stain": cur["stain"],
            "clinical_history": cur["history"],
            "question": cur["question"],
            "answer_category": cur.get("answer_category"),
            "answer_diagnosis": cur["answer_diagnosis"],
            "discussion": disc,
            "images": images,
            "credit": "EFCS / Young EFCS Case of the Month, European Federation of Cytology Societies (www.efcs.eu). Case by %s" % cur["authors"],
            "authors": cur["authors"],
            "case_date": cur["case_date"],
            "published": post["date"][:10],
            "source_document": source_doc,
            "retrieved": today,
        }
        recs.append(rec)
        print(rid, pid, len(images), "imgs", rec["answer_diagnosis"][:60])
    with open(CASES, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases")


if __name__ == "__main__":
    main()
