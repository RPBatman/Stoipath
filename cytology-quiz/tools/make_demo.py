#!/usr/bin/env python3
"""Build a small phone-friendly demo of the quiz from sources whose terms allow educational reuse.

Included: Papanicolaou Society thyroid atlas ("may be freely used for education", with credit),
CytoJournal quiz cases (CC BY / BY-NC-SA), Libre Pathology and Wikimedia Commons (open licences).
Images are resized to at most MAX_PX on the long side so the demo loads over a phone connection.
Usage: python3 -I tools/make_demo.py [OUT_DIR]   (default cytology-quiz/demo, git-ignored)
"""
import json
import os
import random
import shutil
import sys
from collections import defaultdict

from PIL import Image, ImageFile, PngImagePlugin

PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024  # some Commons PNGs carry large metadata chunks
ImageFile.LOAD_TRUNCATED_IMAGES = True

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_PX = 1600
PER_THYROID_CAT = 5
N_CYTOJOURNAL = 30


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "demo")
    with open(os.path.join(HERE, "cases.js"), encoding="utf-8") as fh:
        cases = json.loads(fh.read().split("\n")[0][len("window.CASES = "):-1])
    rnd = random.Random(7)
    by_cat = defaultdict(list)
    for c in cases:
        if c["source"] == "papsoc_atlas":
            by_cat[c["answer_category"]].append(c)
    pick = []
    for cat in sorted(by_cat):
        pick += rnd.sample(by_cat[cat], min(PER_THYROID_CAT, len(by_cat[cat])))
    cj = [c for c in cases if c["source"] == "cytojournal" and c.get("choices")]
    pick += rnd.sample(cj, min(N_CYTOJOURNAL, len(cj)))
    pick += [c for c in cases if c["source"] in ("librepath", "wikimedia")]

    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "img"))
    n = size = 0
    for c in pick:
        imgs = []
        for im in c["images"][:4]:
            n += 1
            dst = f"img/{n:04d}.jpg"
            with Image.open(os.path.join(HERE, im["file"])) as pic:
                pic = pic.convert("RGB")
                pic.thumbnail((MAX_PX, MAX_PX), Image.LANCZOS)
                pic.save(os.path.join(out, dst), "JPEG", quality=84, optimize=True, progressive=True)
                w, h = pic.size
            size += os.path.getsize(os.path.join(out, dst))
            imgs.append({**im, "file": dst, "width": w, "height": h})
        c["images"] = imgs
    with open(os.path.join(out, "cases.js"), "w", encoding="utf-8") as fh:
        fh.write("window.CASES = " + json.dumps(pick, ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.LINK_CASES = [];\n")
    shutil.copy2(os.path.join(HERE, "quiz.html"), os.path.join(out, "index.html"))
    print(f"{out}: {len(pick)} cases, {n} images, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
