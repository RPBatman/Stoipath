#!/usr/bin/env python3
"""Build a standalone copy of the quiz: quiz.html, cases.js and only the pictures the quiz uses.

The folder opens offline (double-click quiz.html). It is for private educational use
under each source's terms; see README.md. The audit is applied as in the full build. Usage:
    python3 -I tools/package_bundle.py [OUT_DIR] [--sources a,b,c] [--max-px N] [--zip]
--max-px N makes a lighter copy for sharing on a team drive: every picture becomes a JPEG of at most N pixels on its long
side (a JPEG that already fits is copied as it is). Without it the pictures are the full-size originals.
"""
import argparse
import hashlib
import os
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _outdir  # noqa: E402
import build_quiz_data as B  # noqa: E402

NAMES = {"quiz.html", "cases.js", "SOURCES.md", "AUDIT.md", "README.txt"}  # the files this tool writes besides img/

README = """Cytopathology self-assessment
=============================

To start: open quiz.html in Microsoft Edge or Google Chrome on a computer (double-click it, or right-click > Open with).
Nothing is installed and no internet connection is needed.

Keep quiz.html, cases.js and the img folder together in one folder. If the collection came as several zip files, unpack
all of them into the same place: the pictures of every part belong in the one img folder. The first screen of the quiz
says so when pictures are missing.

Your results are kept by the browser on this computer, for this browser and this user account only. "Export attempts
(CSV)" on the results page saves a copy. A phone or tablet cannot run the quiz from a folder.

For private educational use within a training programme. Pictures and case texts remain the property of their sources,
which are listed in SOURCES.md; do not post this folder where the public can reach it.

AUDIT.md describes how the collection was checked and where the automatic marking of typed answers has limits. The
tools and files it names belong to the project the collection was built from; they are not part of this folder.
"""


def ours(zp, top):
    """True if the zip at `zp` is a plain file holding only what an earlier run wrote (top/<own name> and top/img/<picture>)."""
    if os.path.islink(zp):
        return False
    try:
        with zipfile.ZipFile(zp) as z:
            entries = z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False
    for e in entries:
        rest = e[len(top) + 1:] if e.startswith(top + "/") else None
        if not (rest in NAMES or (rest and rest.startswith("img/") and _outdir.PIC.match(rest[4:]))):
            return False
    return True


def pillow():
    """Pillow's modules, set up for the pictures of this collection."""
    from PIL import Image, ImageCms, ImageFile, PngImagePlugin
    PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024  # some Commons PNGs carry large metadata chunks
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    Image.MAX_IMAGE_PIXELS = None                     # whole-slide overviews are larger than Pillow's default limit
    return Image, ImageCms


SRGB_XY = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)   # white point and primaries of sRGB, as a PNG's cHRM lists them
TURNS = {2: 0, 3: 3, 4: 1, 5: 5, 6: 4, 7: 6, 8: 2}             # EXIF orientation -> Image.Transpose


def gamma_table(gamma):
    """Sample values of a PNG whose gAMA chunk says `gamma`, as sRGB values: what a browser shows for such a picture."""
    out = []
    for v in range(256):
        light = (v / 255) ** (1 / gamma)
        out.append(round(255 * (12.92 * light if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055)))
    return out


def lighter(out, max_px, warn=None):
    """A put() for build_quiz_data.finalize(): each picture as a JPEG of at most max_px on its long side. The name comes
    from the picture's contents, as in the full build, so a picture a source stores twice is still shown once."""
    import io
    Image, ImageCms = pillow()
    warn = warn or (lambda msg: print("warning: " + msg, file=sys.stderr))

    def name(src):
        h = hashlib.sha1()
        with open(src, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return "img/" + h.hexdigest()[:20] + ".jpg"

    def upright(pic):
        """Turned as its EXIF block says. Browsers follow that block in JPEG and PNG and nothing else (not XMP, not in WebP)."""
        raw = pic.info.get("exif") if pic.format in ("JPEG", "MPO", "PNG") else None
        if not raw:
            return pic
        try:
            exif = Image.Exif()
            exif.load(raw)
            turn = TURNS.get(exif.get(0x0112))
        except Exception:                              # a damaged block: browsers ignore it too
            turn = None
        if turn is None:
            return pic
        info = dict(pic.info)
        pic = pic.transpose(Image.Transpose(turn))
        pic.info.update({k: v for k, v in info.items() if k in ("icc_profile", "gamma", "chromaticity", "srgb", "transparency")})
        return pic

    def for_jpeg(pic, file):
        """The picture in a mode JPEG stores, and the colour profile that still describes it (or None)."""
        fmt, was, icc = pic.format, pic.mode, pic.info.get("icc_profile")
        gamma, xy = pic.info.get("gamma"), pic.info.get("chromaticity")
        pic = upright(pic)
        if was == "CMYK" and icc:                      # print colours: through the profile, as a browser shows the original
            try:
                return ImageCms.profileToProfile(pic, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB"), None
            except (ImageCms.PyCMSError, OSError, ValueError):
                icc = None                             # an unreadable profile: the plain conversion, as for a picture without one
        if was == "I" or was.startswith("I;16"):       # 16-bit grey: scaled to 8 bits (a plain convert() would clip to white)
            pic, grey = pic.convert("I").point(lambda v: v / 256).convert("L"), True
            pic.info.pop("transparency", None)         # a 16-bit colour key means nothing to the 8-bit picture
        else:
            grey = was in ("L", "LA", "1")
        clear = was in ("RGBA", "LA", "PA") or "transparency" in pic.info
        if clear or pic.mode not in ("L", "RGB"):
            pic = pic.convert("RGBA" if clear else "L" if grey else "RGB")
        if fmt == "PNG" and gamma and xy and "srgb" not in pic.info and not icc:
            # a PNG that states its gamma and primaries but not sRGB: browsers convert it; an untagged JPEG has to hold the result
            if all(abs(a - b) < 0.002 for a, b in zip(xy, SRGB_XY)):
                table = gamma_table(gamma)
                pic = pic.point(table * 3 + list(range(256)) if pic.mode == "RGBA" else table * len(pic.getbands()))
            else:
                warn(f"{file}: PNG with its own primaries and no colour profile; colours are kept as stored")
        if clear:                                      # what is drawn on transparency is dark lettering: it needs a white page
            page = Image.new("RGBA", pic.size, "white")
            page.alpha_composite(pic)
            pic = page.convert("L" if grey else "RGB")
        return pic, icc if (was in ("RGB", "RGBA", "P", "PA") and not grey) or (grey and was in ("L", "LA")) else None

    def put(file, made):
        if file not in made:
            src = os.path.join(B.HERE, file)
            rel = name(src)
            dst = os.path.join(out, rel)
            if not os.path.exists(dst):
                try:
                    with Image.open(src) as pic:
                        fits = pic.format == "JPEG" and max(pic.size) <= max_px
                        if not fits:
                            if getattr(pic, "is_animated", False):
                                warn(f"{file}: an animated picture; only its first frame is kept")
                            pic, icc = for_jpeg(pic, file)
                            pic.thumbnail((max_px, max_px), Image.LANCZOS)
                            data = io.BytesIO()
                            pic.save(data, "JPEG", quality=86, optimize=True, progressive=True, **({"icc_profile": icc} if icc else {}))
                except Exception as e:                 # name the picture: Pillow's own messages often do not
                    sys.exit(f"error: {file} could not be converted ({type(e).__name__}: {e}); the output folder is incomplete, run again after removing or replacing the picture")
                if fits:
                    shutil.copy2(src, dst)
                else:
                    with open(dst, "wb") as fh:        # an ordinary write: a full disk raises here instead of leaving a cut file
                        fh.write(data.getvalue())
            made[file] = rel
        return made[file]
    return put


def unreadable(cases):
    """The first picture of `cases` that Pillow cannot identify (or None): asked before anything is removed."""
    Image, _ = pillow()
    seen = set()
    for c in cases:
        for part in ("pre", "post"):
            for im in c[part]:
                if im["file"] not in seen:
                    seen.add(im["file"])
                    try:
                        with Image.open(os.path.join(B.HERE, im["file"])) as pic:
                            pic.size
                    except Exception as e:
                        return f"{im['file']} ({type(e).__name__})"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(B.HERE, "bundle"))
    ap.add_argument("--sources", help="comma-separated source keys to include (default: all)")
    ap.add_argument("--max-px", type=int, help="make every picture a JPEG of at most this many pixels on its long side")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    if a.max_px is not None and a.max_px < 400:
        _outdir.refuse("--max-px below 400 would make the pictures useless")
    if a.max_px:
        try:
            pillow()
        except ImportError:
            _outdir.refuse("--max-px needs Pillow (python3 -m pip install pillow)")
    only = set(a.sources.split(",")) if a.sources else None
    out = _outdir.claim(a.out, "package_bundle", NAMES, B.HERE)
    zp = out + ".zip"
    if a.zip and os.path.lexists(zp) and not (os.path.isfile(zp) and zipfile.is_zipfile(zp)):
        _outdir.refuse(f"{zp} exists and is not a zip file")
    if a.zip and os.path.lexists(zp) and not ours(zp, os.path.basename(out)):
        _outdir.refuse(f"{zp} is a zip this tool did not make")
    cases, links, _, _ = B.build(audit=True)
    links = B.public_links(cases, links)
    if only:
        cases = [c for c in cases if c["source"] in only]
        links = [l for l in links if l["source"] in only]
    bad = unreadable(cases) if a.max_px else None
    if bad:
        _outdir.refuse(f"{bad} is not a picture Pillow can read")
    _outdir.claim(out, "package_bundle", NAMES, B.HERE)
    _outdir.clear(out, "package_bundle", NAMES)
    pub, n_img = B.finalize(cases, put=lighter(out, a.max_px) if a.max_px else None, root=out)
    B.write_js(os.path.join(out, "cases.js"), pub, links, cases, n_img)
    shutil.copy2(os.path.join(B.HERE, "quiz.html"), os.path.join(out, "quiz.html"))
    shutil.copy2(os.path.join(B.HERE, "SOURCES.md"), os.path.join(out, "SOURCES.md"))
    if os.path.exists(os.path.join(B.AUDIT, "REPORT.md")):
        shutil.copy2(os.path.join(B.AUDIT, "REPORT.md"), os.path.join(out, "AUDIT.md"))
    with open(os.path.join(out, "README.txt"), "w", encoding="utf-8", newline="\r\n") as fh:   # Notepad-friendly line ends
        fh.write(README)
    # the files this run wrote (img/ was emptied above, so what is there now is what finalize linked)
    files = [n for n in ("README.txt", "quiz.html", "cases.js", "SOURCES.md", "AUDIT.md") if os.path.isfile(os.path.join(out, n))]
    files += ["img/" + f for f in sorted(os.listdir(os.path.join(out, "img")))]
    size = sum(os.path.getsize(os.path.join(out, f)) for f in files if f.startswith("img/"))
    print(f"{out}: {len(pub)} cases, {n_img} pictures, {size / 1e6:.0f} MB")
    if a.zip:
        top = os.path.basename(out)
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:  # pictures are already compressed
            for f in files:
                z.write(os.path.join(out, f), top + "/" + f)
        print(f"{zp}: {os.path.getsize(zp) / 1e6:.0f} MB, {len(files)} files")


if __name__ == "__main__":
    main()
