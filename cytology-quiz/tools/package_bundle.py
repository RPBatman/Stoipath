#!/usr/bin/env python3
"""Build a standalone copy of the quiz: quiz.html, cases.js and only the pictures the quiz uses.

The folder opens offline (double-click quiz.html). It is for private educational use
under each source's terms; see README.md. The audit is applied as in the full build. Usage:
    python3 -I tools/package_bundle.py [OUT_DIR] [--sources a,b,c] [--zip]
"""
import argparse
import os
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_quiz_data as B  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(B.HERE, "bundle"))
    ap.add_argument("--sources", help="comma-separated source keys to include (default: all)")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    out, only = a.out, (set(a.sources.split(",")) if a.sources else None)
    cases, links, _, _ = B.build(audit=True)
    links = B.public_links(cases, links)
    if only:
        cases = [c for c in cases if c["source"] in only]
        links = [l for l in links if l["source"] in only]
    if os.path.isdir(os.path.join(out, "img")):
        shutil.rmtree(os.path.join(out, "img"))
    os.makedirs(out, exist_ok=True)
    pub, n_img = B.finalize(cases, root=out)
    B.write_js(os.path.join(out, "cases.js"), pub, links, cases, n_img)
    shutil.copy2(os.path.join(B.HERE, "quiz.html"), os.path.join(out, "quiz.html"))
    shutil.copy2(os.path.join(B.HERE, "SOURCES.md"), os.path.join(out, "SOURCES.md"))
    if os.path.exists(os.path.join(B.AUDIT, "REPORT.md")):
        shutil.copy2(os.path.join(B.AUDIT, "REPORT.md"), os.path.join(out, "AUDIT.md"))
    size = sum(os.path.getsize(os.path.join(out, "img", f)) for f in os.listdir(os.path.join(out, "img")))
    print(f"{out}: {len(pub)} cases, {n_img} pictures, {size / 1e6:.0f} MB")
    if a.zip:
        zp = out.rstrip("/") + ".zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:  # pictures are already compressed
            for root, _, files in os.walk(out):
                for f in files:
                    p = os.path.join(root, f)
                    z.write(p, os.path.relpath(p, os.path.dirname(out)))
        print(f"{zp}: {os.path.getsize(zp) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
