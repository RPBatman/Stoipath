#!/usr/bin/env python3
"""A small build WITHOUT the audit (no answer keys, no picture rulings) in a folder of its own, for tests/noaudit.js.

The page has to stay usable on such a build: self-marked typed diagnoses, category-only cases, no weekly challenge.
Usage: python3 -I tests/build_noaudit.py OUT_DIR
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import build_quiz_data as B  # noqa: E402

PER_KIND = 25


def kind(c):
    has_cat, qs = bool(c.get("answer_category")), c.get("choices") or []
    dx_mcq = c["dx_q"] >= 0 or (has_cat and c["cat_is_dx"])
    typed = not (has_cat or dx_mcq or not c.get("answer_diagnosis"))
    return typed, has_cat, bool(qs)


def main():
    out = sys.argv[1]
    cases = B.build(audit=False)[0]
    by = {}
    for c in cases:
        by.setdefault(kind(c), []).append(c)
    pick = [c for group in by.values() for c in group[:PER_KIND]]
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "img"))
    pub, n_img = B.finalize(pick, root=out)
    B.write_js(os.path.join(out, "cases.js"), pub, [], pick, n_img)
    shutil.copy2(os.path.join(B.HERE, "quiz.html"), os.path.join(out, "quiz.html"))
    print(f"{out}: {len(pub)} cases without the audit, {n_img} pictures")


if __name__ == "__main__":
    main()
