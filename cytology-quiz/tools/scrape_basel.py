#!/usr/bin/env python3
"""Scrape the University of Basel (Pathorama) urinary and lung cytology & FISH quizzes.

  Urine: https://kathrin.unibas.ch/urinzyto/loesung/solution-final.html (52 cases, 2005)
  Lung:  https://kathrin.unibas.ch/lungenzyto/loesung/ca4eb.html        (30 cases, 2004)

Usage (run with `python3 -I`, it parses downloaded HTML):
    python3 -I tools/scrape_basel.py

Resumable: pages are cached in data/basel/raw/, images in data/basel/images/
(existing files are skipped). Polite: <=2 req/s, browser UA, retry with backoff.
"""
import datetime
import html as htmlmod
import json
import os
import re
import struct
import sys
import time
import urllib.parse

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "basel")
RAW = os.path.join(OUT, "raw")
IMG = os.path.join(OUT, "images")
CASES = os.path.join(OUT, "cases.jsonl")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MIN_INTERVAL = 0.5
TODAY = datetime.date.today().isoformat()

QUIZZES = [
    {
        "key": "urine",
        "solution": "https://kathrin.unibas.ch/urinzyto/loesung/solution-final.html",
        "quiz": "https://kathrin.unibas.ch/urinzyto/loesung/index.html",
        "intro": "https://kathrin.unibas.ch/urinzyto/index.html",
        "organ": "Urine",
        "idp": "basel-urine-",
        "title": "Urinary Cytology & FISH quiz (Basel, April 2005; 246 expert participants)",
        "case_date": "2005-04",
        "credit": ("Urinary Cytology & FISH quiz, Institut für Pathologie, Universität Basel "
                   "(Pathorama, kathrin.unibas.ch) — Prof. Dr. med. Lukas Bubendorf & "
                   "Dr. med. Katharina Glatz-Krieger"),
        "scheme": "Basel 5-tier urinary cytology quiz scale (pre-Paris System)",
    },
    {
        "key": "lung",
        "solution": "https://kathrin.unibas.ch/lungenzyto/loesung/ca4eb.html",
        "quiz": "https://kathrin.unibas.ch/lungenzyto/loesung/index.html",
        "intro": "https://kathrin.unibas.ch/lungenzyto/index.html",
        "organ": "Lung",
        "idp": "basel-lung-",
        "title": "Lung Cytology & FISH quiz (Basel, May 2004; 137 expert participants)",
        "case_date": "2004-05",
        "credit": ("Lung Cytology & FISH quiz, Institut für Pathologie, Universität Basel "
                   "(Pathorama, kathrin.unibas.ch) — Prof. Dr. med. Lukas Bubendorf & "
                   "Dr. med. Katharina Glatz-Krieger"),
        "scheme": "Basel 6-option respiratory cytology quiz scale (not WHO/PSC)",
    },
]

_s = requests.Session()
_s.headers.update({"User-Agent": UA})
_last = [0.0]


def fetch(url, tries=6):
    if urllib.parse.urlsplit(url).netloc != "kathrin.unibas.ch":
        raise ValueError("host not allowed: " + url)
    delay = 2.0
    for i in range(tries):
        w = MIN_INTERVAL - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
        try:
            r = _s.get(url, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            print("  retry %d %s: %s" % (i + 1, url, e), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("failed: " + url)


def cached(url):
    os.makedirs(RAW, exist_ok=True)
    fn = os.path.join(RAW, re.sub(r"[^A-Za-z0-9._-]", "_", url.split("://", 1)[1]))
    if not os.path.exists(fn):
        data = fetch(url)
        with open(fn, "wb") as f:
            f.write(data)
    with open(fn, "rb") as f:
        return f.read().decode("latin-1")


def jpeg_size(path):
    with open(path, "rb") as f:
        d = f.read()
    i = 2
    while i < len(d):
        if d[i] != 0xFF:
            i += 1
            continue
        m = d[i + 1]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None, None


def text(s):
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmlmod.unescape(s)
    lines = [re.sub(r"\s+", " ", l).strip() for l in s.split("\n")]
    return "\n".join(l for l in lines if l)


def parse_choices(block):
    out = []
    for m in re.finditer(r"<td([^>]*)>\s*<input[^>]*>(.*?)</td>", block, re.S | re.I):
        cls = re.search(r'class="?(\w+)', m.group(1))
        t = text(m.group(2)).replace("\n", " ")
        pm = re.match(r"(\d+)\s+(.*?)\s*—\s*([\d.]+)%", t)
        if not pm:
            continue
        out.append({"value": int(pm.group(1)), "label": pm.group(2).strip(),
                    "expert_pct": float(pm.group(3)),
                    "mark": cls.group(1).lower() if cls else None})
    return out


def quiz_histories(h):
    """Pre-answer case text from the unanswered quiz page (case number -> text)."""
    out = {}
    parts = re.split(r"<h4>Case (\d+)</h4>", h, flags=re.I)
    for i in range(1, len(parts), 2):
        b = re.split(r"What is your diagnosis", parts[i + 1], flags=re.I)[0]
        b = re.split(r"<a\s", b, maxsplit=1, flags=re.I)[0]
        t = re.sub(r"\s+", " ", text(b))
        out[int(parts[i])] = re.sub(r"\(Click on the small thumbnail.*?viewing the image!\)", "", t).strip()
    return out


def main():
    os.makedirs(IMG, exist_ok=True)
    records = []
    for q in QUIZZES:
        cached(q["intro"])
        qhist = quiz_histories(cached(q["quiz"]))
        h = cached(q["solution"])
        parts = re.split(r"<h4>Case (\d+)</h4>", h, flags=re.I)
        for i in range(1, len(parts), 2):
            n = int(parts[i])
            body = parts[i + 1]
            tables = re.split(r"What is your diagnosis for case", body, flags=re.I)
            hist_html, ans_html = tables[0], tables[1]
            # history cell = first <td> after the header
            hm = re.search(r"<tr>\s*<td>(.*)", hist_html, re.S | re.I)
            hist_raw = hm.group(1)
            hist_raw = re.split(r"<a\s", hist_raw, maxsplit=1, flags=re.I)[0]
            final_dx = None
            fm = re.search(r"<b>Final diagnosis:</b>(.*?)(<br\s*/?>|$)", hist_raw, re.S | re.I)
            if fm:
                final_dx = text(fm.group(1)).replace("\n", " ").strip()
                hist_raw = hist_raw[:fm.start()] + hist_raw[fm.end():]
            hist = text(hist_raw)
            hist = re.sub(r"\(Click on the small thumbnail.*?viewing the image!\)", "", hist, flags=re.S)
            hist = re.sub(r"\s+", " ", hist).strip()
            hist_solution = hist
            hist = qhist.get(n) or hist  # prefer the pre-answer wording of the quiz page
            # follow-up (urine): text after "(required)</font>"
            follow = None
            vslide = None
            if q["key"] == "urine":
                fm2 = re.search(r"\(required\)</font>(.*?)</td>", ans_html, re.S | re.I)
                vs = re.search(r'href="([^"]+)"[^>]*>\s*<strong>virtual slide', ans_html, re.I)
                if vs:
                    vslide = vs.group(1)
                follow = text(fm2.group(1)) if fm2 else None
            choices = parse_choices(ans_html)
            marked = [c for c in choices if c["mark"] in ("correct", "control")]
            control = any(c["mark"] == "control" for c in choices)
            answer_cat = " / ".join("%d %s" % (c["value"], c["label"]) for c in marked) or None
            # images: gross (full) versions
            imgs = []
            hrefs = re.findall(r'href="([^"]+/gross/[^"]+\.jpg)"', body, re.I)
            seen = set()
            for k, href in enumerate([x for x in hrefs if not (x in seen or seen.add(x))], 1):
                url = urllib.parse.urljoin(q["solution"], href)
                cid = "%s%02d" % (q["idp"], n)
                fn = "images/%s_%d.jpg" % (cid, k)
                path = os.path.join(OUT, fn)
                if not os.path.exists(path):
                    data = fetch(url)
                    with open(path, "wb") as f:
                        f.write(data)
                w, hh = jpeg_size(path)
                imgs.append({"file": fn, "original_url": url, "width": w, "height": hh,
                             "caption": "Papanicolaou-stained cell group (%s), case %d image %d"
                                        % (os.path.basename(href), n, k)})
            disc = []
            if follow:
                disc.append("FISH and follow-up: " + follow.replace("\n", "; ")
                            .replace("See the corresponding; virtual slide; of this biopsy",
                                     "See the corresponding virtual slide of this biopsy"))
            if final_dx:
                disc.append("Final diagnosis: " + final_dx)
            disc.append("Correct answer%s (per the quiz authors): %s." %
                        ("s" if len(marked) > 1 else "", answer_cat))
            if control:
                disc.append("This is a control case (regarded by the authors as allowing a clear-cut diagnosis).")
            disc.append("Answers of the expert participants: " + "; ".join(
                "%d %s %.1f%%" % (c["value"], c["label"], c["expert_pct"]) for c in choices) + ".")
            if q["key"] == "urine":
                disc.append("All shown cell groups were analysed by multi-target FISH (UroVysion) after "
                            "Pap image capture; diagnoses confirmed by clinical follow-up and/or biopsy.")
            else:
                disc.append("All shown cell groups were analysed by multi-target FISH (LA Vysion) after "
                            "Pap image capture; positive FISH was restricted to carcinoma patients and all "
                            "benign cases were FISH negative. Diagnoses confirmed by clinical follow-up and/or biopsy.")
            if q["key"] == "urine":
                dx = follow.split("\n")[1:] if follow else []
                answer_dx = "; ".join(dx) if dx else None
                if vslide:
                    answer_dx = re.sub(r";?\s*See the corresponding.*", "", answer_dx or "")
            else:
                answer_dx = final_dx
            spec = re.match(r"([^.]+)\.", hist)
            rec = {
                "id": "%s%02d" % (q["idp"], n),
                "source": "basel",
                "source_url": q["solution"],
                "quiz_url": q["quiz"],
                "title": "%s — Case %d" % (q["title"], n),
                "case_date": q["case_date"],
                "organ_system": q["organ"],
                "reporting_system": "none",
                "category_scheme": q["scheme"],
                "specimen": spec.group(1).strip() if spec else None,
                "preparation": None,
                "stain": "Papanicolaou",
                "clinical_history": hist or None,
                "question": "What is your diagnosis for case %d?" % n,
                "choices": ["%d %s" % (c["value"], c["label"]) for c in choices],
                "answer_category": answer_cat,
                "answer_diagnosis": answer_dx,
                "discussion": "\n".join(disc),
                "images": imgs,
                "credit": q["credit"],
                "authors": ["Lukas Bubendorf", "Katharina Glatz-Krieger"],
                "control_case": control,
                "expert_answers": [{"choice": "%d %s" % (c["value"], c["label"]),
                                    "pct": c["expert_pct"]} for c in choices],
                "license": "© Institut für Pathologie Basel; no explicit licence stated",
                "retrieved": TODAY,
            }
            if hist_solution != hist:
                disc.insert(0, "Course: " + hist_solution[len(hist):].strip()
                            if hist_solution.startswith(hist) else hist_solution)
                rec["discussion"] = "\n".join(disc)
            if vslide:
                rec["related_virtual_slide_url"] = vslide
                rec["note"] = "Virtual slide is of the follow-up biopsy (histology), hosted on alf3.urz.unibas.ch; not captured."
            records.append(rec)
    with open(CASES, "w") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote %d cases, %d images" % (len(records), sum(len(r["images"]) for r in records)))


if __name__ == "__main__":
    main()
