#!/usr/bin/env python3
"""The output-folder tools must never delete or overwrite what they did not make.

Refusals are tried in a stub copy of the tools (so a fault cannot touch the real project); normal runs use the real
tools and write only into a temporary folder. Prints one line per check, exits 1 on any failure.
Usage: python3 -I tests/tools_safety.py
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-I"]
fails = 0


def check(ok, what):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + what)


def listing(root):
    """Every path below root with its size (None for folders)."""
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != "__pycache__"]  # written by the interpreter, not by the tools
        for n in dirs:
            out[os.path.relpath(os.path.join(d, n), root)] = None
        for n in files:
            out[os.path.relpath(os.path.join(d, n), root)] = os.path.getsize(os.path.join(d, n))
    return out


def run(args, cwd):
    return subprocess.run(PY + args, cwd=cwd, capture_output=True, text=True)


def refused(tmp, name, tool_args, cwd, watch, setup=None):
    """Run a tool that must refuse: exit 2, one message line, `watch` folder identical afterwards."""
    if setup:
        setup()
    before = listing(watch)
    t = time.time()
    r = run(tool_args, cwd)
    same = listing(watch) == before
    msg = r.stderr.strip().splitlines()
    check(r.returncode == 2 and same and len(msg) == 1 and msg[0].endswith("nothing was changed") and time.time() - t < 20, f"refused: {name}" + ("" if same else " (CHANGED FILES)") + ("" if r.returncode == 2 else f" (exit {r.returncode}: {r.stderr.strip()[-120:]})"))


def put(path, data="x" * 100):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(data)


def stub_refusals(tmp):
    proj = os.path.join(tmp, "proj")
    os.makedirs(os.path.join(proj, "tools"))
    os.makedirs(os.path.join(proj, "tests"))
    for f in ("_outdir.py", "make_demo.py", "package_bundle.py", "build_quiz_data.py", "dxmatch.py"):
        if os.path.exists(os.path.join(HERE, "tools", f)):
            shutil.copy(os.path.join(HERE, "tools", f), os.path.join(proj, "tools", f))
    shutil.copy(os.path.join(HERE, "tests", "build_noaudit.py"), os.path.join(proj, "tests", "build_noaudit.py"))
    for d in ("data", "img", "audit"):
        put(os.path.join(proj, d, "keep.txt"))
    put(os.path.join(proj, "quiz.html"))
    put(os.path.join(proj, "cases.js"))
    put(os.path.join(proj, "SOURCES.md"))
    tools = {"make_demo": [os.path.join(proj, "tools", "make_demo.py")], "package_bundle": [os.path.join(proj, "tools", "package_bundle.py")],
             "build_noaudit": [os.path.join(proj, "tests", "build_noaudit.py")]}  # full paths: some checks run from another folder
    site = os.path.join(tmp, "site")
    for d, f in ((".git", "HEAD"), ("docs", "index.md"), ("img", "logo.png")):
        put(os.path.join(site, d, f))
    old = os.path.join(tmp, "oldbundle")      # an old layout: pictures under data/, and nothing of ours marked
    put(os.path.join(old, "data", "case1.jpg"), "p" * 500)
    put(os.path.join(old, "cases.js"))
    put(os.path.join(old, "quiz.html"))
    for tool, cmd in tools.items():
        for label, arg, cwd in (("a foreign folder with .git, docs, img", site, proj), ("the project folder (.)", ".", proj),
                                ("the project folder by full path", proj, tmp), ("a parent of the project", tmp, proj),
                                ("a parent given as ..", "..", proj), ("the project's data/", "data", proj), ("the project's img/", "img/", proj),
                                ("the project's tools/", "tools", proj), ("the project's audit/", "audit", proj),
                                ("the project's tests/", "tests", proj), ("an old-layout folder holding data/", old, proj)):
            refused(tmp, f"{tool} {label}", cmd + [arg], cwd, tmp)
    # a folder that carries the marker but also holds a stranger
    own = os.path.join(tmp, "mixed")
    put(os.path.join(own, "cases.js"))
    put(os.path.join(own, "notes.txt"))
    put(os.path.join(own, ".quiz_output"), "make_demo\n")
    refused(tmp, "make_demo folder with an unrelated file next to its own", tools["make_demo"] + [own], proj, tmp)
    # a folder that is a file
    put(os.path.join(tmp, "afile"))
    refused(tmp, "package_bundle output that is a file", tools["package_bundle"] + ["afile"], tmp, tmp)
    # --max-px: a value that would ruin the pictures, and a machine without Pillow, are refused before anything is built or cleared
    earlier = os.path.join(tmp, "earlier")
    for f in ("cases.js", "quiz.html", os.path.join("img", "0123456789ab.jpg")):
        put(os.path.join(earlier, f))
    put(os.path.join(earlier, ".quiz_output"), "package_bundle\n")
    refused(tmp, "package_bundle --max-px 399", tools["package_bundle"] + [earlier, "--max-px", "399"], proj, tmp)
    put(os.path.join(proj, "tools", "PIL", "__init__.py"), "raise ImportError('no Pillow here')\n")
    refused(tmp, "package_bundle --max-px without Pillow, over its own earlier output", tools["package_bundle"] + [earlier, "--max-px", "1600", "--zip"], proj, tmp)
    shutil.rmtree(os.path.join(proj, "tools", "PIL"))
    # the zip beside the folder must not be a foreign file
    put(os.path.join(tmp, "zz.zip"), "not a zip")
    refused(tmp, "package_bundle --zip over a file that is not a zip", tools["package_bundle"] + [os.path.join(tmp, "zz"), "--zip"], proj, tmp)
    # nor a zip someone else made, nor a link to one
    with zipfile.ZipFile(os.path.join(tmp, "yy.zip"), "w") as z:
        z.writestr("photos/a.jpg", "mine")
    refused(tmp, "package_bundle --zip over a zip it did not make", tools["package_bundle"] + [os.path.join(tmp, "yy"), "--zip"], proj, tmp)
    os.symlink(os.path.join(tmp, "yy.zip"), os.path.join(tmp, "xx.zip"))
    refused(tmp, "package_bundle --zip over a link to a zip", tools["package_bundle"] + [os.path.join(tmp, "xx"), "--zip"], proj, tmp)
    # a folder whose marker name is taken by a folder of someone else's
    put(os.path.join(tmp, "mk", "cases.js"))
    put(os.path.join(tmp, "mk", ".quiz_output", "notes.txt"))
    refused(tmp, "build_noaudit folder whose marker is a folder", tools["build_noaudit"] + [os.path.join(tmp, "mk")], proj, tmp)
    # one case per folder guard that no other guard refuses (each fails if its guard is removed)
    nb = os.path.join(tmp, "nb")      # package_bundle also writes cases.js and quiz.html: only the marker says whose folder this is
    for f in ("cases.js", "quiz.html", os.path.join("img", "0123456789ab.jpg")):
        put(os.path.join(nb, f))
    put(os.path.join(nb, ".quiz_output"), "build_noaudit\n")
    refused(tmp, "package_bundle into an output of build_noaudit", tools["package_bundle"] + [nb], proj, tmp)
    os.makedirs(os.path.join(proj, ".cache"))
    refused(tmp, "build_noaudit into the project's empty .cache/", tools["build_noaudit"] + [".cache"], proj, tmp)
    put(os.path.join(proj, "docs", "cases.js"))
    refused(tmp, "build_noaudit into the project's docs/ holding only a cases.js", tools["build_noaudit"] + ["docs"], proj, tmp)


def load_outdir(tmp):
    """The stub's copy of tools/_outdir.py, for checks that call it directly."""
    spec = importlib.util.spec_from_file_location("stub_outdir", os.path.join(tmp, "proj", "tools", "_outdir.py"))
    od = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(od)
    return od


def exit_code(fn):
    """None if fn() returns, else the code it exits with (refuse() prints its message to stderr: silenced here)."""
    err, sys.stderr = sys.stderr, open(os.devnull, "w")
    try:
        fn()
        return None
    except SystemExit as e:
        return e.code
    finally:
        sys.stderr.close()
        sys.stderr = err


def direct_checks(tmp):
    """Checks that no run of a tool can reach: a project inside the output folder, and a clear() stopped half-way."""
    od = load_outdir(tmp)
    names = {"quiz.html", "cases.js", "SOURCES.md", "AUDIT.md", "README.txt"}       # package_bundle's
    # a parent of the project that would pass every other check: the project is its img/ (its files named like pictures)
    par = os.path.join(tmp, "par")
    for f in ("cases.js", os.path.join("img", "0123456789ab.jpg")):
        put(os.path.join(par, f))
    put(os.path.join(par, ".quiz_output"), "build_noaudit\n")
    before = listing(par)
    check(exit_code(lambda: od.claim(par, "build_noaudit", {"cases.js", "quiz.html"}, os.path.join(par, "img"))) == 2 and listing(par) == before,
          "refused: a folder that holds the project")
    # clear() stopped after any number of removals leaves a folder the same tool accepts again
    bad = []
    for n in range(8):
        out = os.path.join(tmp, f"stop{n}")
        od.clear(out, "package_bundle", names)
        for f in names | {os.path.join("img", "0123456789ab.jpg")}:
            put(os.path.join(out, f))
        done, remove = [0], os.remove

        def stopping(path):
            if done[0] == n:
                raise KeyboardInterrupt
            done[0] += 1
            remove(path)
        os.remove = stopping
        try:
            od.clear(out, "package_bundle", names)
        except KeyboardInterrupt:
            pass
        finally:
            os.remove = remove
        if exit_code(lambda: od.claim(out, "package_bundle", names, os.path.join(tmp, "proj"))) is not None:
            bad.append(f"{n}: {sorted(os.listdir(out))}")
    check(not bad, "a clear() stopped half-way leaves a folder the tool accepts again" + (f" (refused after {'; '.join(bad)})" if bad else ""))


def real_runs(tmp):
    b = os.path.join(tmp, "b")
    args = ["tools/package_bundle.py", b + os.sep, "--sources", "wikimedia,librepath", "--zip"]
    r1 = run(args, HERE)
    check(r1.returncode == 0, "package_bundle first run" + ("" if r1.returncode == 0 else ": " + r1.stderr[-200:]))
    if r1.returncode:
        return
    put(os.path.join(tmp, "elsewhere.txt"))
    r2 = run(args, HERE)      # on its own earlier output
    check(r2.returncode == 0, "package_bundle second run on its own output" + ("" if r2.returncode == 0 else ": " + r2.stderr[-200:]))
    zp = b + ".zip"
    check(os.path.isfile(zp) and not os.path.exists(os.path.join(b, "b.zip")), "zip sits beside the folder")
    names = set(zipfile.ZipFile(zp).namelist())
    made = {"b/" + f.replace(os.sep, "/") for f, s in listing(b).items() if s is not None and f != ".quiz_output"}
    check(names == made and len(names) > 3, f"zip entries equal the files of the run ({len(names)})")
    check(all(n.startswith("b/") for n in names) and not any("logo" in n or "elsewhere" in n for n in names), "zip entries all start with b/, no stray file")
    check("b/quiz.html" in names and "b/cases.js" in names and any(n.startswith("b/img/") for n in names), "zip holds quiz.html, cases.js and pictures")
    # a stray file added later is refused, not zipped or deleted
    stray = os.path.join(b, "img", "logo.png")
    put(stray)
    r3 = run(args, HERE)
    check(r3.returncode == 2 and os.path.exists(stray), "package_bundle refuses its own folder once a stray file is in img/")
    os.remove(stray)
    lighter_run(tmp)
    n = os.path.join(tmp, "n")
    for i in (1, 2):
        r = run(["tests/build_noaudit.py", n], HERE)
        check(r.returncode == 0 and os.path.isfile(os.path.join(n, "cases.js")) and os.path.isfile(os.path.join(n, "quiz.html")), f"build_noaudit run {i}" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))


def lighter_run(tmp):
    """--max-px: every picture a JPEG no longer than asked, under the names of the full-size run, and the zip equal to the folder."""
    try:
        from PIL import Image
    except ImportError:
        print("skip package_bundle --max-px (Pillow is not installed)")
        return
    full = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(tmp, "b", "img"))}
    m = os.path.join(tmp, "m")
    args = ["tools/package_bundle.py", m, "--sources", "wikimedia,librepath", "--max-px", "500", "--zip"]
    for i in (1, 2):
        r = run(args, HERE)
        check(r.returncode == 0, f"package_bundle --max-px run {i}" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
        if r.returncode:
            return
    pics, odd = sorted(os.listdir(os.path.join(m, "img"))), []
    for f in pics:
        with Image.open(os.path.join(m, "img", f)) as pic:
            pic.load()
            if not (f.endswith(".jpg") and pic.format == "JPEG" and max(pic.size) <= 500 and pic.mode in ("RGB", "L", "CMYK")):
                odd.append(f"{f} {pic.format} {pic.size} {pic.mode}")
    check(pics and not odd, f"--max-px 500: {len(pics)} pictures, all JPEG of at most 500 pixels" + (f" (not: {'; '.join(odd[:3])})" if odd else ""))
    check({os.path.splitext(f)[0] for f in pics} == full, "--max-px keeps the picture names of the full-size run")
    with open(os.path.join(m, "cases.js"), encoding="utf-8") as fh:
        js = fh.read()
    named = set(re.findall(r"img/[0-9a-f]{8,40}\.[a-z0-9]{2,5}", js))      # the pictures shown before the answer are named in clear
    check(named and named <= {"img/" + f for f in pics}, f"cases.js of the lighter run names only pictures that are there ({len(named)})")
    names = set(zipfile.ZipFile(m + ".zip").namelist())
    made = {"m/" + f.replace(os.sep, "/") for f, s in listing(m).items() if s is not None and f != ".quiz_output"}
    check(names == made and "m/README.txt" in names, f"lighter zip equals the files of the run and holds README.txt ({len(names)})")


def demo_run(tmp):
    d = os.path.join(tmp, "d")
    t = time.time()
    r = run(["tools/make_demo.py", d], HERE)
    first = time.time() - t
    check(r.returncode == 0 and os.path.isfile(os.path.join(d, "index.html")), f"make_demo first run ({first:.0f} s)")
    if r.returncode or first > 600:
        return
    t = time.time()
    r = run(["tools/make_demo.py", d], HERE)
    check(r.returncode == 0 and os.path.isfile(os.path.join(d, "cases.js")), f"make_demo second run on its own output ({time.time() - t:.0f} s)")


def main():
    tmp = tempfile.mkdtemp(prefix="tools_safety_")
    try:
        stub_refusals(tmp)
        direct_checks(tmp)
        real_runs(tmp)
        demo_run(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED" if fails else "all checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
