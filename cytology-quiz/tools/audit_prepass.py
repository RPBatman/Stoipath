#!/usr/bin/env python3
"""Deterministic pre-pass for the content audit.

Reads cases.js and writes, under .cache/audit/ (git-ignored):
  images.jsonl      one row per image: key, case id, source, file, sha1, width, height, caption
  thumbs/           512x400 letterboxed tiles
  sheets/           3x3 contact sheets (tiles labelled with their key) for visual review
  shards/*.json     work lists for review agents (atlas sweep and per-case review)
  ocr.jsonl         words read by Tesseract in each image (run with --ocr; slow)
  hygiene.json      duplicates, tiny images, unreadable files, text-leak candidates

Usage: python3 -I tools/audit_prepass.py [--ocr] [--jobs N]
"""
import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageDraw, ImageFile, ImageFont, PngImagePlugin

PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024
ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, ".cache", "audit")
TW, TH, LAB = 512, 400, 28
CASE_SOURCES = {"basel", "bccancer", "cytojournal", "efcs", "iac", "iarc_breast", "jhu_unknowns", "papsoc_cotm", "peir", "usc_cotm"}
STOP = set("the and with for from that this are was were not has have cell cells type grade high low positive negative of in on to a an by or as at is be "
           "atypical cytology smear fine needle aspiration fluid specimen stain stained case image showing shows show".split())


def load_cases():
    with open(os.path.join(HERE, "cases.js"), encoding="utf-8") as fh:
        return json.loads(fh.read().split("\n")[0][len("window.CASES = "):-1])


def tile(job):
    key, path, dst = job
    info = {"key": key, "ok": True}
    try:
        with open(path, "rb") as fh:
            info["sha1"] = hashlib.sha1(fh.read()).hexdigest()
        with Image.open(path) as im:
            info["width"], info["height"] = im.size
            if not os.path.exists(dst):
                im = im.convert("RGB")
                im.thumbnail((TW, TH), Image.LANCZOS)
                canvas = Image.new("RGB", (TW, TH + LAB), (0, 0, 0))
                canvas.paste(im, ((TW - im.width) // 2, LAB + (TH - im.height) // 2))
                d = ImageDraw.Draw(canvas)
                d.text((6, 4), key, fill=(255, 255, 0), font=FONT)
                canvas.save(dst, "JPEG", quality=82)
    except Exception as e:  # unreadable or truncated file
        info["ok"], info["error"] = False, str(e)[:200]
    return info


def ocr(job):
    key, path = job
    tmp = os.path.join(OUT, "ocr_tmp", key + ".png")
    try:
        with Image.open(path) as im:
            im = im.convert("L")
            im.thumbnail((2200, 2200), Image.LANCZOS)
            if max(im.size) < 1100:  # upscale small images so small labels are readable
                im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
            im.save(tmp)
        txt = subprocess.run(["tesseract", tmp, "-", "--psm", "11", "-l", "eng"], capture_output=True, text=True, timeout=120).stdout
    except Exception as e:
        return {"key": key, "error": str(e)[:200], "words": []}
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    words = sorted({w.lower() for w in re.findall(r"[A-Za-z][A-Za-z&-]{2,}", txt)})
    return {"key": key, "words": words}


def sheet(job):
    dst, keys = job
    if os.path.exists(dst):
        return dst
    canvas = Image.new("RGB", (TW * 3, (TH + LAB) * 3), (40, 40, 40))
    for i, k in enumerate(keys):
        with Image.open(os.path.join(OUT, "thumbs", k + ".jpg")) as t:
            canvas.paste(t, ((i % 3) * TW, (i // 3) * (TH + LAB)))
    canvas.save(dst, "JPEG", quality=84)
    return dst


def toks(s):
    return {w for w in re.findall(r"[a-z]{4,}", (s or "").lower()) if w not in STOP}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    for d in ("thumbs", "sheets", "shards", "ocr_tmp"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    cases = load_cases()
    rows, jobs = [], []
    for c in cases:
        for k, im in enumerate(c["images"], 1):
            key = f"{c['id']}__{k}"
            key = re.sub(r"[^A-Za-z0-9_.-]", "_", key)
            rows.append({"key": key, "id": c["id"], "source": c["source"], "n": k, "file": im["file"], "caption": im.get("caption")})
            jobs.append((key, os.path.join(HERE, im["file"]), os.path.join(OUT, "thumbs", key + ".jpg")))
    with ProcessPoolExecutor(a.jobs) as ex:
        infos = {i["key"]: i for i in ex.map(tile, jobs, chunksize=16)}
    for r in rows:
        r.update(infos[r["key"]])
    with open(os.path.join(OUT, "images.jsonl"), "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    good = [r for r in rows if r["ok"]]
    print(f"images: {len(rows)} ({len(rows) - len(good)} unreadable)")

    # ---- hygiene ----
    by_sha = collections.defaultdict(list)
    for r in good:
        by_sha[r["sha1"]].append(r["key"])
    dups = [v for v in by_sha.values() if len({k.split('__')[0] for k in v}) > 1]
    tiny = [r["key"] for r in good if max(r["width"], r["height"]) < 400]
    leaks = []
    for c in cases:
        dx = toks(c.get("answer_diagnosis"))
        if not dx:
            continue
        for f in ("clinical_history", "question", "specimen", "preparation", "stain"):
            hit = dx & toks(c.get(f))
            if len(hit) >= max(1, min(2, len(dx))):
                leaks.append({"id": c["id"], "field": f, "shared_words": sorted(hit), "diagnosis": c["answer_diagnosis"]})
        names = " ".join(os.path.basename(im["file"]) + " " + os.path.basename((im.get("original_url") or "").split("?")[0]) for im in c["images"])
        hit = dx & toks(re.sub(r"[_\-.%0-9]+", " ", names))
        if hit:
            leaks.append({"id": c["id"], "field": "image filename", "shared_words": sorted(hit), "diagnosis": c["answer_diagnosis"]})
    with open(os.path.join(OUT, "hygiene.json"), "w", encoding="utf-8") as fh:
        json.dump({"unreadable": [r for r in rows if not r["ok"]], "duplicate_groups": dups, "tiny": tiny, "text_leak_candidates": leaks}, fh, ensure_ascii=False, indent=1)
    print(f"hygiene: {len(dups)} cross-case duplicate groups, {len(tiny)} tiny, {len(leaks)} text-leak candidates")

    # ---- contact sheets and shards ----
    by_case = collections.defaultdict(list)
    for r in good:
        by_case[r["id"]].append(r["key"])
    sheet_jobs, atlas_keys, case_items = [], [], []
    cmap = {c["id"]: c for c in cases}
    for cid, keys in by_case.items():
        c = cmap[cid]
        if c["source"] in CASE_SOURCES:
            sheets = []
            for j in range(0, len(keys), 9):
                dst = os.path.join(OUT, "sheets", f"case_{re.sub(r'[^A-Za-z0-9_.-]', '_', cid)}_{j // 9 + 1}.jpg")
                sheet_jobs.append((dst, keys[j:j + 9]))
                sheets.append(dst)
            case_items.append({"id": cid, "source": c["source"], "sheets": sheets, "n_images": len(keys)})
        else:
            atlas_keys += keys
    atlas_sheets = []
    for j in range(0, len(atlas_keys), 9):
        dst = os.path.join(OUT, "sheets", f"atlas_{j // 9 + 1:04d}.jpg")
        sheet_jobs.append((dst, atlas_keys[j:j + 9]))
        atlas_sheets.append({"sheet": dst, "keys": atlas_keys[j:j + 9]})
    with ProcessPoolExecutor(a.jobs) as ex:
        list(ex.map(sheet, sheet_jobs, chunksize=8))
    with open(os.path.join(OUT, "work.json"), "w", encoding="utf-8") as fh:
        json.dump({"atlas_sheets": atlas_sheets, "case_items": case_items}, fh)
    print(f"sheets: {len(atlas_sheets)} atlas sheets ({len(atlas_keys)} images), {len(case_items)} cases in case sources "
          f"({sum(i['n_images'] for i in case_items)} images, {sum(len(i['sheets']) for i in case_items)} sheets)")

    if a.ocr:
        done = {}
        op = os.path.join(OUT, "ocr.jsonl")
        if os.path.exists(op):
            for line in open(op, encoding="utf-8"):
                d = json.loads(line)
                done[d["key"]] = d
        todo = [(r["key"], os.path.join(HERE, r["file"])) for r in good if r["key"] not in done]
        with open(op, "a", encoding="utf-8") as fh, ProcessPoolExecutor(a.jobs) as ex:
            for n, d in enumerate(ex.map(ocr, todo, chunksize=4), 1):
                fh.write(json.dumps(d) + "\n")
                if n % 50 == 0:
                    fh.flush()
                    print(f"  ocr {n}/{len(todo)}", flush=True)
        print("ocr done")


try:
    FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 17)
except OSError:
    FONT = ImageFont.load_default()

if __name__ == "__main__":
    main()
