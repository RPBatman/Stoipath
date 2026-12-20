#!/usr/bin/env python3
"""Build a small phone-friendly demo of the quiz from sources whose terms allow educational reuse.

Included: Papanicolaou Society thyroid atlas ("may be freely used for education", with credit),
CytoJournal quiz cases (CC BY / BY-NC-SA), Libre Pathology and Wikimedia Commons (open licences).
Pictures are resized to at most MAX_PX on the long side so the demo loads over a phone connection.
The audit is applied exactly as in the full build (teaching pictures after the answer, answer keys, sealed answers).
Usage: python3 -I tools/make_demo.py [OUT_DIR]   (default cytology-quiz/demo, git-ignored)
"""
import hashlib
import os
import random
import shutil
import sys
from collections import defaultdict

from PIL import Image, ImageFile, PngImagePlugin

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _outdir  # noqa: E402
import build_quiz_data as B  # noqa: E402

PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024  # some Commons PNGs carry large metadata chunks
ImageFile.LOAD_TRUNCATED_IMAGES = True

MAX_PX = 1600
PER_THYROID_CAT = 5
N_CYTOJOURNAL = 34
MAX_PRE, MAX_POST = 4, 4
NAMES = {"cases.js", "index.html"}  # the files this tool writes besides img/


def main():
    out = _outdir.claim(sys.argv[1] if len(sys.argv) > 1 else os.path.join(B.HERE, "demo"), "make_demo", NAMES, B.HERE)
    cases, _, _, _ = B.build(audit=True)
    rnd = random.Random(7)
    by_cat = defaultdict(list)
    for c in cases:
        if c["source"] == "papsoc_atlas" and c.get("answer_category"):
            by_cat[c["answer_category"]].append(c)
    pick = []
    for cat in sorted(by_cat):
        pick += rnd.sample(by_cat[cat], min(PER_THYROID_CAT, len(by_cat[cat])))
    # journal quiz cases: first those that show every part of the flow (diagnosis question, follow-up questions, teaching pictures)
    cj = [c for c in cases if c["source"] == "cytojournal" and c.get("choices")]
    rnd.shuffle(cj)
    cj.sort(key=lambda c: -((c["dx_q"] >= 0) + (len(c["choices"]) > c["dx_q"] + 1 >= 1) + bool(c["post"])))
    pick += cj[:N_CYTOJOURNAL]
    pick += [c for c in cases if c["source"] in ("librepath", "wikimedia")]
    for c in pick:
        c["pre"], c["post"] = c["pre"][:MAX_PRE], c["post"][:MAX_POST]

    _outdir.claim(out, "make_demo", NAMES, B.HERE)
    _outdir.clear(out, "make_demo", NAMES)
    size = [0]

    def put(file, made):
        if file not in made:
            rel = "img/" + hashlib.sha1(file.encode("utf-8")).hexdigest()[:20] + ".jpg"
            with Image.open(os.path.join(B.HERE, file)) as pic:
                pic = pic.convert("RGB")
                pic.thumbnail((MAX_PX, MAX_PX), Image.LANCZOS)
                pic.save(os.path.join(out, rel), "JPEG", quality=84, optimize=True, progressive=True)
            size[0] += os.path.getsize(os.path.join(out, rel))
            made[file] = rel
        return made[file]

    pub, n_img = B.finalize(pick, put=put, root=out)
    B.write_js(os.path.join(out, "cases.js"), pub, [], pick, n_img)
    shutil.copy2(os.path.join(B.HERE, "quiz.html"), os.path.join(out, "index.html"))
    print(f"{out}: {len(pub)} cases, {n_img} pictures, {size[0] / 1e6:.1f} MB, cases.js {os.path.getsize(os.path.join(out, 'cases.js')) / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
