"""Safe output folders for the tools that write a copy of the quiz (make_demo.py, package_bundle.py, tests/build_noaudit.py).

A tool may only clear a folder it made itself: the folder is absent, empty, or holds nothing but
this tool's own file names (plus a one-line marker file). Anything else is refused, nothing is touched.
"""
import os
import re
import sys

MARKER = ".quiz_output"
RESERVED = {"data", "img", "tools", "audit", "tests", "docs", "node_modules", "__pycache__"}
PIC = re.compile(r"^[0-9a-f]{8,40}\.[a-z0-9]{2,5}$")      # img/<hash>.<extension of the source picture>


def refuse(msg):
    print(f"error: {msg}; nothing was changed", file=sys.stderr)
    sys.exit(2)


def _inside(path, parent):
    return path == parent or path.startswith(parent.rstrip(os.sep) + os.sep)


def _strangers(path, names):
    """Entries of `path` that this tool does not own (empty list: the folder is ours to clear)."""
    odd = []
    for e in sorted(os.listdir(path)):
        p = os.path.join(path, e)
        if (e == MARKER or e in names) and os.path.isfile(p) and not os.path.islink(p):
            continue
        if e == "img" and os.path.isdir(p) and not os.path.islink(p):
            odd += ["img/" + f for f in sorted(os.listdir(p)) if not (PIC.match(f) and os.path.isfile(os.path.join(p, f)) and not os.path.islink(os.path.join(p, f)))]
            continue
        odd.append(e)
    return odd


def claim(arg, tool, names, here):
    """Check the output folder `arg` for `tool` (which writes the top-level files `names` and img/). Returns its real absolute path.
    Exits with code 2 and a one-line message when the folder is not safe to write into."""
    out = os.path.realpath(os.path.abspath(arg))
    here = os.path.realpath(here)
    if _inside(here, out):
        refuse(f"{out} is the project folder or one of its parents")
    if _inside(out, here):
        top = os.path.relpath(out, here).split(os.sep)[0]
        if top in RESERVED or top.startswith("."):
            refuse(f"{out} is the project's {top}/ folder, not an output folder")
    if os.path.lexists(out) and not os.path.isdir(out):
        refuse(f"{out} exists and is not a folder")
    if os.path.isdir(out) and os.listdir(out):
        marker = os.path.join(out, MARKER)
        if os.path.isfile(marker):
            with open(marker, encoding="utf-8", errors="replace") as fh:
                if fh.read().strip() != tool:
                    refuse(f"{out} was made by another tool")
        elif "cases.js" not in os.listdir(out):
            refuse(f"{out} is not empty and is not an earlier output of {tool}")
        odd = _strangers(out, names)
        if odd:
            refuse(f"{out} holds files {tool} did not make ({', '.join(odd[:3])}{', ...' if len(odd) > 3 else ''})")
    return out


def clear(out, tool, names):
    """Remove what an earlier run of `tool` left in `out` (re-checked first), keeping or first writing its marker: a run stopped
    half-way leaves a folder that claim() accepts again (without the marker, a left-over SOURCES.md alone would be refused)."""
    if os.path.isdir(out) and os.listdir(out):
        odd = _strangers(out, names)
        if odd:
            refuse(f"{out} holds files {tool} did not make ({', '.join(odd[:3])})")
    os.makedirs(out, exist_ok=True)
    marker = os.path.join(out, MARKER)
    if not os.path.isfile(marker):            # an existing marker names this tool: claim() checked it
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write(tool + "\n")
    img = os.path.join(out, "img")
    if os.path.isdir(img):
        for f in os.listdir(img):
            os.remove(os.path.join(img, f))
        os.rmdir(img)
    for e in os.listdir(out):
        if e != MARKER:
            os.remove(os.path.join(out, e))
    os.makedirs(img, exist_ok=True)
