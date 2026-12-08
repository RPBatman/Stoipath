#!/usr/bin/env python3
"""The output-folder tools must never delete or overwrite what they did not make.

Refusals are tried in a stub copy of the tools (so a fault cannot touch the real project); normal runs use the real
tools and write only into a temporary folder. Prints one line per check, exits 1 on any failure.
Usage: python3 -I tests/tools_safety.py
"""
import os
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
    n = os.path.join(tmp, "n")
    for i in (1, 2):
        r = run(["tests/build_noaudit.py", n], HERE)
        check(r.returncode == 0 and os.path.isfile(os.path.join(n, "cases.js")) and os.path.isfile(os.path.join(n, "quiz.html")), f"build_noaudit run {i}" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))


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
        real_runs(tmp)
        demo_run(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED" if fails else "all checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
