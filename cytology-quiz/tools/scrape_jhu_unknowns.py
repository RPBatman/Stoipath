#!/usr/bin/env python3
"""Johns Hopkins Cytopathology Unknown Conference (cyto.pathology.jhu.edu).

Each case is a WatuPRO quiz post. The answer + discussion are only shown after the
quiz is submitted (anonymous, public - the same POST the "View Results" button makes);
we submit once per case (first choice of every question) and cache the result page.

Usage:  python3 -I tools/scrape_jhu_unknowns.py [crawl|images|build|all]
Resumable: pages under data/jhu_unknowns/_raw/, images under data/jhu_unknowns/images/.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scrape_common import (ROOT, request, cached_get, download_image, image_size,
                            wp_original_candidates, clean, block_text)
from bs4 import BeautifulSoup

KEY, PREFIX = "jhu_unknowns", "jhu"
BASE = "https://cyto.pathology.jhu.edu"
OUT = os.path.join(ROOT, "data", KEY)
RAW = os.path.join(OUT, "_raw")
IMG = os.path.join(OUT, "images")
CREDIT = ("Johns Hopkins Cytopathology Unknown Conference, Division of Cytopathology, "
          "Johns Hopkins Hospital (cyto.pathology.jhu.edu)")

ORGAN = {
    "thyroid": "Thyroid", "lung": "Lung", "gyn": "Gynecologic", "pancreas": "Pancreas",
    "pancreatobiliary": "Pancreas/biliary", "head-neck": "Head and neck", "kidney": "Kidney",
    "soft-tissue": "Soft tissue", "liver": "Liver", "lymph-node": "Lymph node",
    "salivary-gland": "Salivary", "salivary": "Salivary", "urine": "Urine", "breast": "Breast",
    "body-fluid": "Serous effusion", "fluid": "Serous effusion", "testis": "Testis",
    "bone": "Bone", "adrenal": "Adrenal", "mediastinum": "Mediastinum", "cns": "CNS",
    "csf": "CSF", "gi": "Gastrointestinal", "genitourinary": "Genitourinary",
    "gastrointestinal-tract-git": "Gastrointestinal", "pleural-fluid": "Serous effusion",
    "pericardial-effusion": "Serous effusion", "anal": "Anal", "skin": "Skin",
    "adrenocortical-carcinoma": "Adrenal",
}


def case_urls():
    st, html = cached_get(BASE + "/all-cases/", RAW, name="all-cases.html")
    urls = sorted(set(re.findall(r'href="(https://cyto\.pathology\.jhu\.edu/case-\d+/)"', html)),
                  key=lambda u: int(re.search(r"case-(\d+)", u).group(1)))
    return urls


def parse_quiz_form(html):
    qz = {}
    m = re.search(r'name="quiz_id" type="hidden" value="(\d+)"|id="watuPROExamID" name="quiz_id" value="(\d+)"', html)
    m = re.search(r'id="watuPROExamID"[^>]*value="(\d+)"', html) or re.search(r'name="quiz_id"[^>]*value="(\d+)"', html)
    if not m:
        return None
    qz["quiz_id"] = m.group(1)
    qz["post_id"] = re.search(r"WatuPRO\.post_id = (\d+);", html).group(1)
    qz["question_ids"] = re.search(r'var question_ids = "([^"]*)"', html).group(1).split(",")
    qz["watupro_questions"] = re.search(r'name="watupro_questions"[^>]*value="([^"]*)"', html).group(1)
    m = re.search(r'id="startTime"[^>]*value="([^"]*)"', html)
    qz["start_time"] = m.group(1) if m else ""
    qz["choices"] = {}
    for qid in qz["question_ids"]:
        qz["choices"][qid] = re.findall(r'class="answer answerof-%s"[^>]*value="(\d+)"' % qid, html) or \
            re.findall(r'name="answer-%s\[\]"[^>]*value="(\d+)"' % qid, html)
    return qz


def crawl():
    urls = case_urls()
    print("cases listed:", len(urls))
    for u in urls:
        n = int(re.search(r"case-(\d+)", u).group(1))
        st, html = cached_get(u, RAW, name="case-%02d.html" % n)
        if st != 200:
            print("  FAIL", u, st)
            continue
        res_path = os.path.join(RAW, "case-%02d.result.html" % n)
        if os.path.exists(res_path):
            continue
        qz = parse_quiz_form(html)
        if not qz:
            print("  no quiz form", u)
            continue
        data = [("action", "watupro_submit"), ("quiz_id", qz["quiz_id"]),
                ("watupro_questions", qz["watupro_questions"]), ("post_id", qz["post_id"])]
        for qid in qz["question_ids"]:
            data.append(("question_id[]", qid))
        for qid in qz["question_ids"]:
            ch = qz["choices"].get(qid) or []
            if ch:
                data.append(("answer-%s[]" % qid, ch[0]))
            data.append(("question_%s_hints" % qid, ""))
        data += [("h_app_id", "_undefined"), ("start_time", qz["start_time"]), ("in_ajax", "1")]
        r = request(BASE + "/wp-admin/admin-ajax.php", method="POST", data=data,
                    headers={"Referer": u, "X-Requested-With": "XMLHttpRequest"})
        if r.status_code == 200 and "watupro" in r.text:
            with open(res_path, "w", encoding="utf-8") as f:
                f.write(r.text)
            print("  case %d ok (%d questions)" % (n, len(qz["question_ids"])))
        else:
            print("  case %d submit failed HTTP %s" % (n, r.status_code))


NAME_TOK = re.compile(r"^(?:[A-Z]\.|[A-Z][a-z]+(?:-[A-Z][a-z]+)?|[A-Z][a-z]*[A-Z][a-z]+),?$")
DEGREE = re.compile(r"^(?:M\.D\.|Ph\.D\.|MD|PhD|D\.O\.),?\.?$")


def split_presenter(txt):
    """'Presented by Dr. X and prepared by Dr. Y <history>' -> (credit line, history)."""
    t = txt.strip()
    if not t.lower().startswith("presented by"):
        return None, txt
    toks = t.split()
    # index just after the last "by" within the first 25 tokens
    last_by = None
    for i, tk in enumerate(toks[:25]):
        if tk.lower() == "by":
            last_by = i
    i = last_by + 1
    if i < len(toks) and toks[i] in ("Dr.", "Dr"):
        i += 1
    names = 0
    while i < len(toks):
        tk = toks[i]
        if DEGREE.match(tk):
            i += 1
            continue
        if tk in ("A", "An", "The") or not NAME_TOK.match(tk.rstrip(".")) and not NAME_TOK.match(tk):
            break
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if names >= 2 and nxt[:1].islower():
            break
        names += 1
        i += 1
        if tk.endswith(".") and len(tk) > 2 and names >= 2:
            break
    credit = " ".join(toks[:i]).rstrip(" ,")
    rest = " ".join(toks[i:])
    if rest.startswith("and "):  # "Presented by X, M.D. and Y, M.D. <history>"
        more, rest = split_presenter("Presented by " + rest[4:])
        credit += " and " + more[len("Presented by "):]
    return credit, rest


def parse_case(n):
    with open(os.path.join(RAW, "case-%02d.html" % n), encoding="utf-8") as f:
        page = BeautifulSoup(f.read(), "html.parser")
    art = page.find("article")
    cats = [a.get_text(strip=True) for a in art.select(".cat-links a")]
    cat_slugs = [a["href"].rstrip("/").split("/")[-1] for a in art.select(".cat-links a")]
    tags = [a.get_text(strip=True) for a in art.select(".tag-links a")]
    t = art.find("time")
    date = t["datetime"][:10] if t and t.get("datetime") else None
    author = art.select_one(".author a")
    res_path = os.path.join(RAW, "case-%02d.result.html" % n)
    if not os.path.exists(res_path):
        return None
    with open(res_path, encoding="utf-8") as f:
        res = BeautifulSoup(f.read(), "html.parser")

    contents = res.select(".show-question-content")
    choice_blocks = res.select(".show-question-choices")
    feedbacks = res.select(".watupro-main-feedback")
    questions = []
    images = []
    presenter = None
    for i, qc in enumerate(contents):
        for a in qc.find_all("a"):
            if a.find("img"):
                continue
        imgs = []
        for img in qc.find_all("img"):
            src = img.get("src")
            a = img.find_parent("a")
            href = a.get("href") if a else None
            if href and not re.search(r"\.(jpe?g|png|gif|tiff?)$", href, re.I):
                href = None
            srcset = img.get("srcset")
            best = href or src
            if srcset:
                cands = [(int(w), u) for u, w in re.findall(r"(\S+)\s+(\d+)w", srcset)]
                if cands:
                    bw, bu = max(cands)
                    if not href:
                        best = bu
            imgs.append({"url": best, "src": src, "alt": img.get("alt") or None})
            img.decompose()
        for num in qc.select(".watupro_num"):
            num.decompose()
        txt = block_text(qc) or ""
        pres, txt = split_presenter(txt)
        presenter = presenter or pres
        txt = clean(txt)
        ch_el = choice_blocks[i] if i < len(choice_blocks) else None
        choices, correct = [], []
        if ch_el:
            for li in ch_el.find_all("li"):
                sr = li.select_one(".watupro-screen-reader")
                if sr:
                    sr.decompose()
                c = clean(li.get_text(" ", strip=True))
                choices.append(c)
                if "correct-answer" in (li.get("class") or []):
                    correct.append(c)
        fb = feedbacks[i] if i < len(feedbacks) else None
        fb_correct = None
        disc = None
        if fb:
            st_el = fb.find("strong")
            if st_el and st_el.get_text().strip().lower().startswith("correct answer"):
                fb_correct = clean(re.sub(r"^\s*Correct Answer:\s*", "", st_el.get_text(" ", strip=True), flags=re.I))
                st_el.decompose()
            disc = block_text(fb)
        questions.append({"text": txt, "choices": choices, "correct": correct,
                          "correct_text": fb_correct, "discussion": disc, "images": imgs})
        images.extend(imgs)
    return {"n": n, "url": "%s/case-%d/" % (BASE, n), "cats": cats, "cat_slugs": cat_slugs,
            "tags": tags, "date": date, "author": author.get_text(strip=True) if author else None,
            "presenter": presenter, "questions": questions, "images": images}


def strip_choice_letter(c):
    return re.sub(r"^[A-H]\.\s+", "", c or "").strip() or None


def images():
    for f in sorted(os.listdir(RAW)):
        m = re.match(r"case-(\d+)\.result\.html$", f)
        if not m:
            continue
        n = int(m.group(1))
        c = parse_case(n)
        for k, im in enumerate(c["images"], 1):
            dest = os.path.join(IMG, "%s-%02d_%d" % (PREFIX, n, k))
            got = None
            for cand in wp_original_candidates(im["url"]):
                got = download_image(cand, dest, referer=c["url"])
                if got:
                    break
            if not got:
                print("  missing image", n, im["url"])


def find_image(dest_noext):
    for ext in (".jpg", ".jpeg", ".png", ".gif", ".tif", ".webp"):
        if os.path.exists(dest_noext + ext):
            return dest_noext + ext
    return None


def split_history(text):
    """Sentences ending in '?' -> question; the rest -> clinical history."""
    if not text:
        return None, None
    sents = re.split(r"(?<=[.?!])\s+", text.replace("\n", " "))
    q = [s for s in sents if s.strip().endswith("?")]
    h = [s for s in sents if not s.strip().endswith("?")]
    return clean(" ".join(h)), clean(" ".join(q))


def build():
    today = datetime.date.today().isoformat()
    recs = []
    for f in sorted(os.listdir(RAW), key=lambda x: (len(x), x)):
        m = re.match(r"case-(\d+)\.result\.html$", f)
        if not m:
            continue
        c = parse_case(int(m.group(1)))
        n = c["n"]
        qs = c["questions"]
        if not qs:
            continue
        q0 = qs[0]
        hist, question = split_history(q0["text"])
        corr = [strip_choice_letter(x) for x in (q0["correct"] or [])] or \
            ([strip_choice_letter(q0["correct_text"])] if q0["correct_text"] else [])
        corr = list(dict.fromkeys(x for x in corr if x))
        discussion_parts = []
        for i, q in enumerate(qs):
            if i > 0:
                discussion_parts.append("Question %d: %s" % (i + 1, q["text"] or ""))
                if q["choices"]:
                    discussion_parts.append("Choices: " + " | ".join(q["choices"]))
                if q["correct"] or q["correct_text"]:
                    discussion_parts.append("Correct answer: " + ("; ".join(q["correct"]) or q["correct_text"]))
            if q["discussion"]:
                discussion_parts.append(q["discussion"])
        if c["tags"]:
            discussion_parts.append("Tags: " + ", ".join(c["tags"]))
        imgs = []
        k = 0
        for qi, q in enumerate(qs):
            for im in q["images"]:
                k += 1
                p = find_image(os.path.join(IMG, "%s-%02d_%d" % (PREFIX, n, k)))
                if not p:
                    continue
                w, h = image_size(p)
                cap = im["alt"]
                if qi > 0:
                    cap = ("Question %d image" % (qi + 1)) + (": " + cap if cap else "")
                imgs.append({"file": os.path.relpath(p, OUT), "original_url": im["url"],
                             "width": w, "height": h, "caption": cap})
        organ = None
        for s, name in zip(c["cat_slugs"], c["cats"]):
            organ = ORGAN.get(s, name)
            break
        diag_q = question is None or bool(re.search(r"diagnos|what is (this|the)|interpretation|most likely", question or "", re.I))
        answer_dx = "; ".join(corr) if corr else None
        rec = {
            "id": "%s-%02d" % (PREFIX, n),
            "source": KEY,
            "source_url": c["url"],
            "title": "Case %d" % n,
            "case_date": c["date"],
            "organ_system": organ,
            "reporting_system": None,
            "specimen": None,
            "preparation": None,
            "stain": None,
            "clinical_history": hist,
            "question": question,
            "choices": q0["choices"],
            "correct_choice": "; ".join(dict.fromkeys(q0["correct"])) if q0["correct"] else q0["correct_text"],
            "answer_category": None,
            "answer_diagnosis": answer_dx if diag_q or not c["tags"] else
                "%s (correct answer to the question: %s)" % (", ".join(c["tags"]), answer_dx),
            "discussion": clean("\n".join(discussion_parts)),
            "images": imgs,
            "n_questions": len(qs),
            "tags": c["tags"],
            "authors": c["presenter"],
            "credit": CREDIT + ((". " + c["presenter"]) if c["presenter"] else ""),
            "retrieved": today,
        }
        # leak check: does a diagnosis tag occur verbatim in the history/question?
        stem = ((hist or "") + " " + (question or "")).lower()
        generic = {"carcinoma", "metastatic", "neoplasm", "tumor", "tumour", "cells", "malignant",
                   "lesion", "differentiated", "suspicious", "benign", "positive", "negative",
                   "thyroid", "pancreas", "pancreatic", "salivary", "parotid", "lymphoma"}
        ans_words = set(w for w in re.findall(r"[a-z]{7,}", (rec["answer_diagnosis"] or "").lower().split("(correct answer")[0])
                        if w not in generic)
        leak = sorted(w for w in ans_words if w in stem)
        if leak:
            rec["note"] = "question stem mentions answer term(s): " + ", ".join(leak)
        recs.append(rec)
    with open(os.path.join(OUT, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(recs), "cases,", sum(len(r["images"]) for r in recs), "images")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(IMG, exist_ok=True)
    if cmd in ("crawl", "all"):
        crawl()
    if cmd in ("images", "all"):
        images()
    if cmd in ("build", "all"):
        build()
