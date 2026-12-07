#!/usr/bin/env python3
"""Copy quiz.html, cases.js and only the images the quiz uses into a standalone folder.

The folder opens offline (double-click quiz.html). It is for private educational use
under each source's terms; see README.md. Usage:
    python3 -I tools/package_bundle.py [OUT_DIR] [--sources a,b,c] [--zip]
"""
import argparse
import json
import os
import shutil
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(HERE, "bundle"))
    ap.add_argument("--sources", help="comma-separated source keys to include (default: all)")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    out, only = a.out, (set(a.sources.split(",")) if a.sources else None)
    with open(os.path.join(HERE, "cases.js"), encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    cases = json.loads(lines[0][len("window.CASES = "):-1])
    links = json.loads(lines[1][len("window.LINK_CASES = "):-1]) if len(lines) > 1 and lines[1] else []
    if only:
        cases = [c for c in cases if c["source"] in only]
        links = [l for l in links if l["source"] in only]
    os.makedirs(out, exist_ok=True)
    n = size = 0
    for c in cases:
        for im in c["images"]:
            src = os.path.join(HERE, im["file"])
            dst = os.path.join(out, im["file"])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.exists(dst):
                shutil.copy2(src, dst)
            n += 1
            size += os.path.getsize(dst)
    with open(os.path.join(out, "cases.js"), "w", encoding="utf-8") as fh:
        fh.write("window.CASES = " + json.dumps(cases, ensure_ascii=False, separators=(",", ":")) + ";\n")
        fh.write("window.LINK_CASES = " + json.dumps(links, ensure_ascii=False, separators=(",", ":")) + ";\n")
    shutil.copy2(os.path.join(HERE, "quiz.html"), os.path.join(out, "quiz.html"))
    shutil.copy2(os.path.join(HERE, "SOURCES.md"), os.path.join(out, "SOURCES.md"))
    print(f"{out}: {len(cases)} cases, {n} images, {size / 1e6:.0f} MB")
    if a.zip:
        zp = out.rstrip("/") + ".zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:  # images are already compressed
            for root, _, files in os.walk(out):
                for f in files:
                    p = os.path.join(root, f)
                    z.write(p, os.path.relpath(p, os.path.dirname(out)))
        print(f"{zp}: {os.path.getsize(zp) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
