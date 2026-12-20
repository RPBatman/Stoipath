#!/usr/bin/env python3
"""The output-folder tools must never delete or overwrite what they did not make.

Refusals are tried in a stub copy of the tools (so a fault cannot touch the real project); normal runs use the real
tools and write only into a temporary folder. What package_bundle --max-px makes of pictures is tried on pictures made
here with Pillow (skipped without it). Prints one line per check, exits 1 on any failure.
Usage: python3 -I tests/tools_safety.py
"""
import importlib.util
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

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


def refused(tmp, name, tool_args, cwd, watch, setup=None, says=""):
    """Run a tool that must refuse: exit 2, one message line (holding `says`), `watch` folder identical afterwards."""
    if setup:
        setup()
    before = listing(watch)
    t = time.time()
    r = run(tool_args, cwd)
    same = listing(watch) == before
    msg = r.stderr.strip().splitlines()
    check(r.returncode == 2 and same and len(msg) == 1 and msg[0].endswith("nothing was changed") and says in msg[0] and time.time() - t < 20, f"refused: {name}" + ("" if same else " (CHANGED FILES)") + ("" if r.returncode == 2 else f" (exit {r.returncode}: {r.stderr.strip()[-120:]})"))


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
    shutil.copy(os.path.join(HERE, "audit", "category_steps.json"), os.path.join(proj, "audit", "category_steps.json"))   # every build reads it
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
    # a README.txt someone wrote into an earlier output, and a file of theirs under the name of the unfinished zip
    mine = os.path.join(tmp, "mine")
    for f in ("cases.js", "quiz.html", os.path.join("img", "0123456789ab.jpg")):
        put(os.path.join(mine, f))
    put(os.path.join(mine, ".quiz_output"), "package_bundle\n")
    put(os.path.join(mine, "README.txt"), "Notes of the training lead\n")
    refused(tmp, "package_bundle over an earlier output with a README.txt it did not write", tools["package_bundle"] + [mine], proj, tmp, says="README.txt")
    put(earlier + ".zip.part", "notes of my own")
    refused(tmp, "package_bundle --zip beside a file of someone else's named like its unfinished zip", tools["package_bundle"] + [earlier, "--zip"], proj, tmp, says="earlier.zip.part")
    if os.path.exists(earlier + ".zip.part"):
        os.remove(earlier + ".zip.part")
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


def build_args(tmp):
    """build_quiz_data.py: --help and -h print the usage and stop; an argument it does not know stops it with a message. Neither reads the
    table of category steps nor writes anything (tried in a stub project whose data/, img/ and cases.js a build would read or change)."""
    proj = os.path.join(tmp, "argsproj")
    for f in ("build_quiz_data.py", "dxmatch.py"):
        put(os.path.join(proj, "tools", f), open(os.path.join(HERE, "tools", f), encoding="utf-8").read())
    for d in ("data", "img"):
        put(os.path.join(proj, d, "keep.txt"))
    put(os.path.join(proj, "cases.js"))
    table = os.path.join(proj, "audit", "category_steps.json")
    put(table, open(os.path.join(HERE, "audit", "category_steps.json"), encoding="utf-8").read())
    tool = os.path.join(proj, "tools", "build_quiz_data.py")
    for args, with_table in ((["--help"], True), (["-h"], True), (["--no-audit", "--help"], True), (["--help"], False)):
        if not with_table and os.path.exists(table):
            os.remove(table)
        before = listing(proj)
        r = run([tool] + args, proj)
        said = [w for w in ("--plain", "--no-audit", "--selftest", "--help", "-h", "audit/category_steps.json") if w not in r.stdout]
        check(r.returncode == 0 and not said and r.stdout.lstrip().startswith("Merge data/") and not r.stderr.strip() and listing(proj) == before,
              f"build_quiz_data.py {' '.join(args)}{'' if with_table else ' (no table of category steps)'}: prints the usage and stops, nothing changed"
              + (f" (exit {r.returncode}, missing {said}, out {r.stdout.strip()[:80]!r}, err {r.stderr.strip()[-120:]!r})" if r.returncode or said or r.stderr.strip() else ""))
    for args in (["--bogus"], ["--no-audit", "--plian"], ["help"], ["--help=1"], ["--selftest", "out"]):
        before = listing(proj)       # still without the table: an unknown argument must stop before it is read
        r = run([tool] + args, proj)
        msg = r.stderr.strip().splitlines()
        bad = [a for a in args if a not in ("--no-audit", "--selftest")]
        check(r.returncode != 0 and len(msg) == 1 and "unknown argument" in msg[0] and all(a in msg[0] for a in bad) and not r.stdout.strip() and listing(proj) == before,
              f"build_quiz_data.py {' '.join(args)}: stops with one line naming the unknown argument, nothing read or changed"
              + ("" if r.returncode and len(msg) == 1 else f" (exit {r.returncode}, out {r.stdout.strip()[-80:]!r}, err {r.stderr.strip()[-160:]!r})"))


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


STUBBED = '''import os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "tools"))
import package_bundle as P
pictures = sys.argv[2].split(",")
def build(audit=True):
    P.B.MARK.update(vocab=[], rows={}, sys={}, labels={})
    if os.environ.get("STUBBED_LATE_NOTE"):        # stands for someone who writes this file while the cases are built
        with open(os.environ["STUBBED_LATE_NOTE"], "w") as fh:
            fh.write("Notes of the training lead\\n")
    cases = [{"id": f"made-{i}", "source": "made", "pre": [{"file": "src/" + f}], "post": [], "dx_q": -1, "cat_is_dx": False,
              "answer_diagnosis": "something", "organ_system": "Other"} for i, f in enumerate(pictures)]
    return cases, [{"source": "linked", "source_url": "https://example.org/case"}], {}, {}
P.B.build = build
if os.environ.get("STUBBED_ZIP_FAILS"):            # stands for a disk that fills up while the zip is written
    def write(self, *args, **kw):
        raise OSError(28, "No space left on device")
    P.zipfile.ZipFile.write = write
if os.environ.get("STUBBED_LOCKED"):               # stands for a place that may not be written (root may write whatever chmod says)
    access = os.access
    os.access = lambda path, *args, **kw: os.path.realpath(path) != os.path.realpath(os.environ["STUBBED_LOCKED"]) and access(path, *args, **kw)
sys.argv = sys.argv[:1] + sys.argv[3:]
P.main()
'''


def stubbed(tmp, pictures, *args):
    """The arguments for run(): the stub's package_bundle with its real main(), over cases made up of the named pictures of proj/src."""
    return [os.path.join(tmp, "stubbed.py"), os.path.join(tmp, "proj"), ",".join(pictures)] + list(args)


def chunk(kind, data, crc=None):
    """A PNG chunk; `crc` takes the place of its checksum, to make a chunk that is damaged."""
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) if crc is None else crc)


def png_with(pic, *chunks, mid=(), last=()):
    """The picture as the bytes of a PNG file, with the given chunks (type, data) put in right after its header chunk, those of
    `mid` right before its picture data (behind the palette) and those of `last` behind its picture data."""
    data = io.BytesIO()
    pic.save(data, "PNG")
    data = data.getvalue()
    at = data.index(b"IDAT") - 4
    return data[:33] + b"".join(chunk(*c) for c in chunks) + data[33:at] + b"".join(chunk(*c) for c in mid) + data[at:-12] + b"".join(chunk(*c) for c in last) + data[-12:]


def grey16(values, alpha=None, key=None, chunks=()):
    """A 16-bit grey PNG written by hand (Pillow writes none with alpha): one 32-pixel patch per value, with the given chunks,
    and with one alpha value for every pixel or a colour key."""
    row = b"\0" + b"".join((struct.pack(">H", v) + (b"" if alpha is None else struct.pack(">H", alpha))) * 32 for v in values)
    parts = [(b"IHDR", struct.pack(">IIBBBBB", 32 * len(values), 32, 16, 0 if alpha is None else 4, 0, 0, 0)), *chunks]
    parts += [] if key is None else [(b"tRNS", struct.pack(">H", key))]
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunk(*c) for c in parts + [(b"IDAT", zlib.compress(row * 32)), (b"IEND", b"")])


def grey_profile():
    """A colour profile for grey pictures that says gamma 1.0 (Pillow makes none)."""
    fixed = lambda *v: b"".join(struct.pack(">i", round(x * 65536)) for x in v)
    tags = ((b"desc", b"desc\0\0\0\0" + struct.pack(">I", 7) + b"linear\0" + b"\0" * 81), (b"cprt", b"text\0\0\0\0none\0\0\0\0"),
            (b"wtpt", b"XYZ \0\0\0\0" + fixed(0.9642, 1.0, 0.8249)), (b"kTRC", b"curv\0\0\0\0" + struct.pack(">IH", 1, 256) + b"\0\0"))
    at, table, body = 132 + 12 * len(tags), b"", b""
    for name, data in tags:
        table += name + struct.pack(">II", at + len(body), len(data))
        body += data
    head = struct.pack(">I4sI4s4s4s", at + len(body), b"lcms", 0x02100000, b"mntr", b"GRAY", b"XYZ ") + b"\0" * 12 + b"acsp" + b"\0" * 28 + fixed(0.9642, 1.0, 0.8249)
    return head.ljust(128, b"\0") + struct.pack(">I", len(tags)) + table + body


def cut_behind_first_frame(gif):
    """The bytes of an animated GIF cut where Pillow shows the first frame and fails when it looks for the next (None: no such cut)."""
    from PIL import Image
    for cut in range(len(gif) - 1, 0, -1):
        try:
            with Image.open(io.BytesIO(gif[:cut])) as pic:
                pic.load()
        except Exception:                          # from here on the first frame is cut as well
            return None
        try:
            with Image.open(io.BytesIO(gif[:cut])) as pic:
                pic.is_animated
        except Exception:
            return gif[:cut]
    return None


def stubbed_runs(tmp):
    """What package_bundle must settle before it clears an earlier output, and what --max-px makes of pictures made up here."""
    proj, src = os.path.join(tmp, "proj"), os.path.join(tmp, "proj", "src")
    with open(os.path.join(tmp, "stubbed.py"), "w", encoding="utf-8") as fh:
        fh.write(STUBBED)
    put(os.path.join(src, "a.jpg"))                # without --max-px a picture is copied unread
    pk = os.path.join(tmp, "pk")
    r = run(stubbed(tmp, ["a.jpg"], pk, "--zip"), proj)
    check(r.returncode == 0 and os.path.isfile(pk + ".zip") and not os.path.exists(pk + ".zip.part"),
          "package_bundle over made-up cases: the zip is there and no part file is left" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
    refused(tmp, "package_bundle --sources with a key no case carries, over its earlier output", stubbed(tmp, ["a.jpg"], pk, "--sources", "made,nosuch", "--zip"), proj, tmp, says="nosuch")
    refused(tmp, "package_bundle --sources that leaves nothing", stubbed(tmp, ["a.jpg"], pk, "--sources", ","), proj, tmp, says="--sources")
    refused(tmp, "package_bundle --sources with an empty value", stubbed(tmp, ["a.jpg"], pk, "--sources", ""), proj, tmp, says="--sources")
    r = run(stubbed(tmp, ["a.jpg"], pk, "--sources", "made,linked"), proj)
    check(r.returncode == 0, "package_bundle --sources takes a key that only link-only cases carry" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
    r = run(stubbed(tmp, ["a.jpg"], pk, "--sources", "made,, linked,"), proj)
    check(r.returncode == 0, "package_bundle --sources passes over empty parts and blanks" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
    # its README.txt: plain enough for Notepad; someone else's once a line is added; its own again when a stopped run left it empty
    readme = os.path.join(pk, "README.txt")
    with open(readme, "rb") as fh:
        text = fh.read()
    check(text.isascii() and b"\n" not in text.replace(b"\r\n", b"") and max(len(x) for x in text.split(b"\r\n")) <= 120,
          "package_bundle writes README.txt in ASCII, with Windows line ends and no line over 120 characters")
    with open(readme, "ab") as fh:
        fh.write(b"Session dates: 12 and 19 January\r\n")
    refused(tmp, "package_bundle over its earlier output after a line was added to its README.txt", stubbed(tmp, ["a.jpg"], pk, "--zip"), proj, tmp, says="README.txt")
    open(readme, "w").close()
    r = run(stubbed(tmp, ["a.jpg"], pk, "--zip"), proj)
    with open(readme, "rb") as fh:
        check(r.returncode == 0 and fh.read() == text, "package_bundle takes an empty README.txt in its earlier output as its own" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
    # a README.txt that is put there while the cases are built is found by the second look, before anything is cleared
    os.environ["STUBBED_LATE_NOTE"] = readme
    r = run(stubbed(tmp, ["a.jpg"], pk, "--zip"), proj)
    del os.environ["STUBBED_LATE_NOTE"]
    with open(readme, "rb") as fh:
        kept = fh.read() == b"Notes of the training lead\n" and os.path.isfile(os.path.join(pk, "cases.js")) and len(os.listdir(os.path.join(pk, "img"))) == 1
    check(r.returncode == 2 and "README.txt" in r.stderr and r.stderr.strip().endswith("nothing was changed") and kept,
          "refused: package_bundle over an earlier output that got a README.txt of someone else's while the cases were built" + ("" if kept else " (CHANGED FILES)"))
    with open(readme, "wb") as fh:
        fh.write(text)
    # places that may not be written are found before anything is cleared
    for what, spot in (("folder", pk), ("img folder", os.path.join(pk, "img")), ("zip", pk + ".zip")):
        os.environ["STUBBED_LOCKED"] = spot
        refused(tmp, f"package_bundle --zip over its earlier output when its {what} may not be written", stubbed(tmp, ["a.jpg"], pk, "--zip"), proj, tmp, says="cannot be written")
    del os.environ["STUBBED_LOCKED"]
    # a run that fails while it writes the zip: one line, and the zip of the earlier run is still whole
    with open(pk + ".zip", "rb") as fh:
        earlier = fh.read()
    os.environ["STUBBED_ZIP_FAILS"] = "1"
    r = run(stubbed(tmp, ["a.jpg"], pk, "--zip"), proj)
    del os.environ["STUBBED_ZIP_FAILS"]
    said = r.stderr.strip().splitlines()
    whole = os.path.isfile(pk + ".zip") and not os.path.exists(pk + ".zip.part")
    if whole:
        with open(pk + ".zip", "rb") as fh:
            whole = fh.read() == earlier
    check(r.returncode == 1 and len(said) == 1 and said[0].startswith("error: ") and "nothing was changed" not in said[0] and whole,
          "package_bundle failing while it writes the zip says so in one line and leaves the earlier zip whole, with no part file"
          + ("" if whole else " (ZIP CHANGED)") + ("" if r.returncode == 1 and len(said) == 1 else f" (exit {r.returncode}: {r.stderr.strip()[-200:]})"))
    try:
        from PIL import Image
    except ImportError:
        print("skip package_bundle --max-px over made-up pictures (Pillow is not installed)")
        return
    # damaged pictures: one that cannot be read stops the run before anything is cleared, one that is cut short is kept with a warning
    sound = Image.linear_gradient("L").resize((640, 480)).convert("RGB")
    sound.save(os.path.join(src, "whole.png"))
    sound.save(os.path.join(src, "whole.jpg"), quality=90)
    with open(os.path.join(src, "whole.jpg"), "rb") as fh:
        jpeg = fh.read()
    for name, data in (("headers.jpg", jpeg[:jpeg.rindex(b"\xff\xda")]), ("half.jpg", jpeg[:len(jpeg) // 2]), ("text.jpg", b"not a picture\n")):
        with open(os.path.join(src, name), "wb") as fh:
            fh.write(data)
    lt = os.path.join(tmp, "lt")
    r = run(stubbed(tmp, ["whole.png", "whole.jpg"], lt, "--max-px", "400", "--zip"), proj)
    check(r.returncode == 0 and len(os.listdir(os.path.join(lt, "img"))) == 2, "package_bundle --max-px over made-up pictures" + ("" if r.returncode == 0 else ": " + r.stderr[-200:]))
    for name, what in (("headers.jpg", "a JPEG cut before its picture data"), ("text.jpg", "a text file named .jpg")):
        refused(tmp, f"package_bundle --max-px with {what}, over its earlier output", stubbed(tmp, ["whole.png", name], lt, "--max-px", "400", "--zip"), proj, tmp, says="src/" + name)
    r = run(stubbed(tmp, ["whole.png", "half.jpg"], lt, "--max-px", "400"), proj)
    said = r.stderr.strip().splitlines()
    check(r.returncode == 0 and len(os.listdir(os.path.join(lt, "img"))) == 2 and len(said) == 2 and all(x.startswith("warning: ") for x in said)
          and "src/half.jpg" in said[0] and " 1 " in said[1], "package_bundle --max-px keeps a picture that is cut short and says so"
          + ("" if r.returncode == 0 and len(said) == 2 else f" (exit {r.returncode}: {r.stderr.strip()[-200:]})"))
    # an animated GIF cut short behind its first frame is such a picture too: it must not stop the run after the clearing
    moving, second = io.BytesIO(), Image.new("RGB", (120, 90), (200, 30, 30))
    second.paste((30, 30, 200), (0, 0, 60, 90))
    sound.resize((120, 90)).save(moving, "GIF", save_all=True, append_images=[second], duration=100)
    cut = cut_behind_first_frame(moving.getvalue())
    if cut is None:
        print("skip package_bundle --max-px with an animated GIF cut short behind its first frame (this Pillow reads every such cut)")
    else:
        with open(os.path.join(src, "cut.gif"), "wb") as fh:
            fh.write(cut)
        r = run(stubbed(tmp, ["whole.png", "cut.gif"], lt, "--max-px", "400"), proj)
        said = r.stderr.strip().splitlines()
        check(r.returncode == 0 and len(os.listdir(os.path.join(lt, "img"))) == 2 and len(said) == 2 and "src/cut.gif" in said[0] and "damaged" in said[0] and " 1 " in said[1],
              "package_bundle --max-px keeps an animated GIF that is cut short behind its first frame and says so" + ("" if r.returncode == 0 and len(said) == 2 else f" (exit {r.returncode}: {r.stderr.strip()[-200:]})"))
    # lighter() itself: colours and turning as a browser shows the original
    spec = importlib.util.spec_from_file_location("stub_package_bundle", os.path.join(proj, "tools", "package_bundle.py"))
    pb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pb)
    out, notes = os.path.join(tmp, "direct"), []
    os.makedirs(os.path.join(out, "img"))
    convert = pb.lighter(out, 400, warn=notes.append)

    def made(name, data):
        """The picture `data` after lighter(): its size, the grey value in the middle of each 32-pixel patch of its top row, its bytes,
        its mode and its colour profile."""
        with open(os.path.join(src, name), "wb") as fh:
            fh.write(data)
        try:
            path = os.path.join(out, convert("src/" + name, {}))
        except SystemExit:                         # lighter() gave the picture up: every check on it fails
            return None, [], b"", None, None
        with open(path, "rb") as fh:
            stored = fh.read()
        with Image.open(path) as pic:
            return pic.size, [pic.convert("L").getpixel((x, 16)) for x in range(16, min(pic.width, 96), 32)], stored, pic.mode, pic.info.get("icc_profile")

    def differing(want, warnings=0):
        """Those of `want` (what, the bytes of a PNG file, values) whose patches come out with other values, and the warnings
        unless there are as many as expected and each is about cICP: as text for a check, empty when all is as it should be."""
        del notes[:]
        odd = []
        for n, (what, data, values) in enumerate(want):
            got = made(f"colour{n}.png", data)[1]
            if len(got) != 3 or max(abs(a - b) for a, b in zip(got, values)) > 2:
                odd.append(f"{what}: {got}, not {values}")
        if len(notes) != warnings or not all("cICP" in x for x in notes):
            odd.append(f"{len(notes)} warnings, not {warnings}: {notes}")
        return f" ({'; '.join(odd)})" if odd else ""

    steps = Image.new("RGB", (96, 32))
    for i, v in enumerate((16, 64, 160)):
        steps.paste((v, v, v), (32 * i, 0, 32 * i + 32, 32))
    grey, kept, lit = steps.convert("L"), [16, 64, 160], [71, 137, 208]     # lit: what a browser shows for these values at gamma 1.0
    gama = lambda g: (b"gAMA", struct.pack(">I", g))
    chrm = (b"cHRM", struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000))     # the primaries of sRGB
    wide = (b"cHRM", struct.pack(">8I", 31270, 32900, 64000, 33000, 21000, 71000, 15000, 6000))     # those of Adobe RGB
    srgb, other = (b"cICP", bytes([1, 13, 0, 1])), (b"cICP", bytes([1, 8, 0, 1]))                   # sRGB by number, and sRGB with a straight curve
    with_ = lambda *chunks, pic=steps, **kw: png_with(pic, *chunks, **kw)
    odd = differing((("gAMA 1.0 with cHRM", with_(gama(100000), chrm), lit), ("gAMA 1.0 alone", with_(gama(100000)), lit),
                     ("gAMA 0.43181 alone", with_(gama(43181)), [5, 57, 158]), ("gAMA 0.43182 alone", with_(gama(43182)), kept),
                     ("gAMA 0.47727 alone", with_(gama(47727)), kept), ("gAMA 0.47728 alone", with_(gama(47728)), [10, 66, 165]),
                     ("grey, gAMA 1.0 with the primaries of Adobe RGB", with_(gama(100000), wide, pic=grey), lit)))
    check(not odd, "lighter(): a PNG with gAMA is converted as a browser shows it (with cHRM, alone inside and outside 0.43182 to 0.47727, grey whatever its primaries)" + odd)
    odd = differing((("gAMA 1.0 with a wrong checksum", with_(gama(100000) + (1,)), kept), ("gAMA 0.45455 before gAMA 1.0", with_(gama(45455), gama(100000)), kept),
                     ("gAMA 0.45455 with a wrong checksum before gAMA 1.0", with_(gama(45455) + (1,), gama(100000)), lit),
                     ("gAMA of five bytes before gAMA 1.0", with_((b"gAMA", struct.pack(">IB", 45455, 0)), gama(100000)), lit),
                     ("gAMA 0 before gAMA 1.0", with_(gama(0), gama(100000)), lit)))
    check(not odd, "lighter(): the gAMA that counts is the first one a browser reads (four bytes, not zero, the checksum right)" + odd)
    rest = (gama(100000), chrm)
    odd = differing((("cICP naming sRGB, with gAMA 1.0 and cHRM", with_(srgb, *rest), kept), ("cICP naming sRGB before one naming another space", with_(srgb, other, *rest), kept),
                     ("cICP of three bytes before one naming sRGB", with_((b"cICP", bytes(3)), srgb, *rest), kept),
                     ("cICP with a wrong checksum before one naming sRGB", with_(other + (1,), srgb, *rest), kept)))
    check(not odd, "lighter(): a PNG that names sRGB by number (cICP) is kept as stored, without a warning" + odd)
    odd = differing((("cICP naming another space, with gAMA 1.0 and cHRM", with_(other, *rest), lit), ("cICP with a wrong checksum, with gAMA 1.0 and cHRM", with_(srgb + (1,), *rest), lit),
                     ("cICP naming sRGB behind the palette, with gAMA 1.0 and cHRM", with_(*rest, pic=steps.quantize(4), mid=[srgb]), lit)), warnings=3)
    check(not odd, "lighter(): a PNG that names another colour space by number, or sRGB in a chunk a browser drops, is converted by what else it says, with a warning" + odd)
    profile = grey_profile()
    iccp = (b"iCCP", b"grey\0\0" + zlib.compress(profile))
    check(made("named1.png", png_with(grey, srgb, iccp))[4] is None and made("named2.png", png_with(grey, other, iccp))[4] == profile,
          "lighter(): the colour profile of a PNG is dropped when it names sRGB by number, and kept when it names another colour space")
    levels = [16 * 257, 64 * 257, 160 * 257]
    deep = {"16-bit grey with a profile": made("deep1.png", grey16(levels, chunks=[iccp]))[3:],
            "16-bit grey with alpha and a profile": made("deep2.png", grey16(levels, alpha=65535, chunks=[iccp]))[3:]}
    odd = [f"{k}: mode {got[0]}, profile {'kept' if got[1] == profile else 'lost'}" for k, got in deep.items() if got != ("L", profile)]
    check(not odd, "lighter(): a 16-bit grey PNG, also one with alpha, stays grey and keeps its colour profile" + (f" ({'; '.join(odd)})" if odd else ""))
    odd = differing([("16-bit grey with a colour key", grey16(levels, key=levels[1]), [16, 255, 160])])
    check(not odd, "lighter(): the colour key of a 16-bit grey PNG is shown white" + odd)
    data = io.BytesIO()
    Image.new("RGBA", (96, 32), (200, 30, 30, 255)).save(data, "PNG")
    got = made("tint.png", data.getvalue())
    red = Image.open(io.BytesIO(got[2])).convert("RGB").getpixel((16, 16)) if got[2] else None
    check(got[3] == "RGB" and red is not None and red[0] > 170 and max(red[1:]) < 70, f"lighter(): a colour PNG with transparency stays a colour picture (mode {got[3]}, {red})")

    def exif(*entries):
        """An EXIF block with one directory of the given entries (tag, kind, count, value)."""
        return b"II*\0" + struct.pack("<IH", 8, len(entries)) + b"".join(struct.pack("<HHI", *e[:3]) + e[3] for e in entries) + b"\0\0\0\0"

    def jpeg_with(*blocks):
        """A JPEG of 600 x 300 with one Exif segment for each of the blocks."""
        data = io.BytesIO()
        Image.linear_gradient("L").resize((600, 300)).convert("RGB").save(data, "JPEG")
        data = data.getvalue()
        at = 4 + struct.unpack(">H", data[4:6])[0]     # behind the JFIF segment
        return data[:at] + b"".join(b"\xff\xe1" + struct.pack(">H", len(b) + 8) + b"Exif\0\0" + b for b in blocks) + data[at:]
    small = Image.linear_gradient("L").resize((80, 40)).convert("RGB")
    six, three, long6 = (0x0112, 3, 1, b"\6\0\0\0"), (0x0112, 3, 1, b"\3\0\0\0"), (0x0112, 4, 1, b"\6\0\0\0")     # the orientation as one SHORT, and as one LONG
    sizes = {"JPEG, orientation 6 as SHORT": (made("turn1.jpg", jpeg_with(exif(six)))[0], (200, 400)),
             "JPEG, orientation 6 as LONG": (made("turn2.jpg", jpeg_with(exif(long6)))[0], (400, 200)),
             "JPEG, orientation 6 as two SHORTs": (made("turn3.jpg", jpeg_with(exif((0x0112, 3, 2, b"\6\0\6\0"))))[0], (400, 200)),
             "PNG, orientation 6 as SHORT": (made("turn1.png", png_with(small, (b"eXIf", exif(six))))[0], (40, 80)),
             "PNG, orientation 6 as LONG": (made("turn2.png", png_with(small, (b"eXIf", exif(long6))))[0], (80, 40)),
             "PNG, eXIf chunk beginning with Exif": (made("turn3.png", png_with(small, (b"eXIf", b"Exif\0\0" + exif(six))))[0], (80, 40))}
    odd = [f"{k}: {got}, not {size}" for k, (got, size) in sizes.items() if got != size]
    check(not odd, "lighter(): a JPEG or PNG is turned by an orientation stored as one SHORT, and not otherwise" + (f" ({'; '.join(odd)})" if odd else ""))
    inner = exif((0x8769, 4, 1, struct.pack("<I", 26))) + exif(six)[8:]     # the orientation in the Exif directory that the first one points to
    sizes = {"JPEG, orientation 9 before orientation 6": (made("turn4.jpg", jpeg_with(exif((0x0112, 3, 1, b"\x09\0\0\0"), six)))[0], (200, 400)),
             "JPEG, orientation 6 in the Exif directory": (made("turn5.jpg", jpeg_with(inner))[0], (200, 400)),
             "JPEG, an empty Exif segment before the one with orientation 6": (made("turn6.jpg", jpeg_with(b"", exif(six)))[0], (200, 400)),
             "JPEG, an Exif segment without orientation before the one with orientation 6": (made("turn7.jpg", jpeg_with(exif(), exif(six)))[0], (400, 200)),
             "PNG, eXIf chunk behind the picture data": (made("turn4.png", png_with(small, last=[(b"eXIf", exif(six))]))[0], (80, 40)),
             "PNG, eXIf chunk with a wrong checksum": (made("turn5.png", png_with(small, (b"eXIf", exif(six), 1)))[0], (80, 40)),
             "PNG, eXIf chunk with a wrong checksum before a sound one": (made("turn6.png", png_with(small, (b"eXIf", exif(three), 1), (b"eXIf", exif(six))))[0], (40, 80))}
    odd = [f"{k}: {got}, not {size}" for k, (got, size) in sizes.items() if got != size]
    check(not odd, "lighter(): the orientation is looked for where a browser looks (the first valid entry, also in the Exif directory; the first Exif segment that "
          "is not empty; the first PNG chunk before the picture data whose checksum is right)" + (f" ({'; '.join(odd)})" if odd else ""))
    data, turned = io.BytesIO(), Image.Exif()
    turned[0x0112] = 6
    try:
        small.save(data, "AVIF", exif=turned)
    except Exception:
        print("skip lighter(): an AVIF is turned as the file asks (this Pillow writes no AVIF)")
    else:
        check(made("turn.avif", data.getvalue())[0] == (40, 80), "lighter(): an AVIF is turned as the file asks")
    del notes[:]
    data, large = io.BytesIO(), Image.linear_gradient("L").resize((600, 300)).convert("RGB")
    small.save(data, "MPO", save_all=True, append_images=[small])
    check(made("two.jpg", data.getvalue())[2] == data.getvalue() and not notes, "lighter(): an MPO that fits is copied as a JPEG is, without a warning")
    data = io.BytesIO()
    large.save(data, "MPO", save_all=True, append_images=[large])
    del notes[:]
    check(made("large.jpg", data.getvalue())[0] == (400, 200) and not notes, "lighter(): an MPO that is too large is made smaller as a JPEG is, without a warning" + (f" ({notes})" if notes else ""))
    del notes[:]
    size = made("moving.gif", moving.getvalue())[0]
    check(size == (120, 90) and len(notes) == 1 and "animated" in notes[0], "lighter(): an animated picture is kept as its first frame, with a warning" + (f" ({notes})" if len(notes) != 1 else ""))
    del notes[:]
    if cut:                                        # the warning for this one comes from the look at all pictures before anything is cleared
        check(made("cut.gif", cut)[0] == (120, 90) and not notes, "lighter(): an animated GIF cut short behind its first frame is kept as its first frame" + (f" ({notes})" if notes else ""))
    chunks, pb.png_chunks = pb.png_chunks, None    # a fault in the careful conversion must not stop a run that has cleared the earlier output
    size = made("plain.png", png_with(small))[0]
    pb.png_chunks = chunks
    check(size == (80, 40) and len(notes) == 1 and "src/plain.png" in notes[0], "lighter(): a picture whose careful conversion fails is still converted, with a warning")


def real_runs(tmp):
    b = os.path.join(tmp, "b")
    args = ["tools/package_bundle.py", b + os.sep, "--sources", "wikimedia,librepath", "--zip"]
    r1 = run(args, HERE)
    check(r1.returncode == 0, "package_bundle first run" + ("" if r1.returncode == 0 else ": " + r1.stderr[-200:]))
    if r1.returncode:
        return
    put(os.path.join(tmp, "elsewhere.txt"))
    zp = b + ".zip"
    with open(zp, "rb") as fh, open(zp + ".part", "wb") as part:      # what a run killed while writing its zip leaves behind
        part.write(fh.read(5000))
    r2 = run(args, HERE)      # on its own earlier output
    check(r2.returncode == 0, "package_bundle second run on its own output" + ("" if r2.returncode == 0 else ": " + r2.stderr[-200:]))
    check(os.path.isfile(zp) and not os.path.exists(os.path.join(b, "b.zip")), "zip sits beside the folder")
    check(zipfile.ZipFile(zp).testzip() is None and not os.path.exists(zp + ".part"), "the part file of a stopped run is replaced, and none is left after the run")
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
    refused(tmp, "package_bundle --sources with a misspelt key, over its earlier output", ["tools/package_bundle.py", b, "--sources", "wikimedia,librepth", "--zip"], HERE, tmp, says="librepth")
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
            if not (f.endswith(".jpg") and pic.format in ("JPEG", "MPO") and max(pic.size) <= 500 and pic.mode in ("RGB", "L", "CMYK")):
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
        build_args(tmp)
        direct_checks(tmp)
        stubbed_runs(tmp)
        real_runs(tmp)
        demo_run(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED" if fails else "all checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
