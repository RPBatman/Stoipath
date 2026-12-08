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

NAMES = {"quiz.html", "cases.js", "SOURCES.md", "AUDIT.md"}  # the files this tool writes besides img/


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


def lighter(out, max_px):
    """A put() for build_quiz_data.finalize(): each picture as a JPEG of at most max_px on its long side. The name comes
    from the picture's contents, as in the full build, so a picture a source stores twice is still shown once."""
    import io
    from PIL import Image, ImageCms, ImageFile, ImageOps, PngImagePlugin
    PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024  # some Commons PNGs carry large metadata chunks
    ImageFile.LOAD_TRUNCATED_IMAGES = True

    def name(src):
        h = hashlib.sha1()
        with open(src, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return "img/" + h.hexdigest()[:20] + ".jpg"

    def for_jpeg(pic):
        """The picture in a mode JPEG stores, and the colour profile that still describes it (or None)."""
        was, icc = pic.mode, pic.info.get("icc_profile")
        if was == "CMYK" and icc:                      # print colours: through the profile, as a browser shows the original
            try:
                return ImageCms.profileToProfile(pic, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB"), None
            except ImageCms.PyCMSError:
                pass
        if was in ("RGBA", "LA", "PA") or "transparency" in pic.info:
            pic = pic.convert("RGBA")                  # what is drawn on transparency is dark lettering: it needs a white page
            page = Image.new("RGBA", pic.size, "white")
            page.alpha_composite(pic)
            pic = page
        pic = pic if pic.mode == "L" else pic.convert("RGB")
        return pic, icc if was in ("RGB", "RGBA", "P", "PA") or was == pic.mode == "L" else None

    def put(file, made):
        if file not in made:
            src = os.path.join(B.HERE, file)
            rel = name(src)
            dst = os.path.join(out, rel)
            if not os.path.exists(dst):
                with Image.open(src) as pic:
                    fits = pic.format == "JPEG" and max(pic.size) <= max_px
                    if not fits:
                        pic, icc = for_jpeg(ImageOps.exif_transpose(pic))
                        pic.thumbnail((max_px, max_px), Image.LANCZOS)
                        pic.save(dst, "JPEG", quality=86, optimize=True, progressive=True, **({"icc_profile": icc} if icc else {}))
                if fits:
                    shutil.copy2(src, dst)
            made[file] = rel
        return made[file]
    return put


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(B.HERE, "bundle"))
    ap.add_argument("--sources", help="comma-separated source keys to include (default: all)")
    ap.add_argument("--max-px", type=int, help="make every picture a JPEG of at most this many pixels on its long side")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args()
    if a.max_px is not None and a.max_px < 400:
        _outdir.refuse("--max-px below 400 would make the pictures useless")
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
    _outdir.claim(out, "package_bundle", NAMES, B.HERE)
    _outdir.clear(out, "package_bundle", NAMES)
    pub, n_img = B.finalize(cases, put=lighter(out, a.max_px) if a.max_px else None, root=out)
    B.write_js(os.path.join(out, "cases.js"), pub, links, cases, n_img)
    shutil.copy2(os.path.join(B.HERE, "quiz.html"), os.path.join(out, "quiz.html"))
    shutil.copy2(os.path.join(B.HERE, "SOURCES.md"), os.path.join(out, "SOURCES.md"))
    if os.path.exists(os.path.join(B.AUDIT, "REPORT.md")):
        shutil.copy2(os.path.join(B.AUDIT, "REPORT.md"), os.path.join(out, "AUDIT.md"))
    # the files this run wrote (img/ was emptied above, so what is there now is what finalize linked)
    files = [n for n in ("quiz.html", "cases.js", "SOURCES.md", "AUDIT.md") if os.path.isfile(os.path.join(out, n))]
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
