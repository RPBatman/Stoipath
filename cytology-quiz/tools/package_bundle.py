#!/usr/bin/env python3
"""Build a standalone copy of the quiz: quiz.html, cases.js and only the pictures the quiz uses.

The folder opens offline (double-click quiz.html). It is for private educational use
under each source's terms; see README.md. The audit is applied as in the full build. Usage:
    python3 -I tools/package_bundle.py [OUT_DIR] [--sources a,b,c] [--max-px N] [--zip]
--max-px N makes a lighter copy for sharing on a team drive: every picture becomes a JPEG of at most N pixels on its long
side (a JPEG that already fits is copied as it is). Without it the pictures are the full-size originals. With it every
picture is read in full before anything of an earlier output is removed: one that cannot be read stops the run, one that is
damaged or cut short is kept as far as it can be read, with a warning.
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import zipfile
import zlib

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
says so when a large part of the pictures is missing; otherwise the quiz says so, at the latest, when a missing picture
comes up.

Your results are kept by the browser on this computer, for this browser and this user account only. "Export attempts
(CSV)" under "My performance" at the top of the page saves a copy. A phone or tablet cannot run the quiz from a folder.

For private educational use within a training programme. Pictures and case texts remain the property of their sources,
which are listed in SOURCES.md; do not post this folder where the public can reach it.

AUDIT.md describes how the collection was checked and where the automatic marking of typed answers has limits. The
tools and files it names belong to the project the collection was built from; they are not part of this folder.
"""
# SHA-1 of the texts README held before (line ends as here): when README changes, the digest of the text it replaces joins them
OLD_READMES = ("582dba799bce814bd785f7c12c51c4bb08901af3", "223da5195485a1cd7b2f65a46d0ae1a11a7c624f")


def own_entry(name, top):
    """True if `name` is a zip entry this tool writes: top/<own name> or top/img/<picture>."""
    rest = name[len(top) + 1:] if name.startswith(top + "/") else None
    return rest in NAMES or bool(rest and rest.startswith("img/") and _outdir.PIC.match(rest[4:]))


def ours(zp, top):
    """True if the zip at `zp` is a plain file holding only what an earlier run wrote (top/<own name> and top/img/<picture>)."""
    if os.path.islink(zp):
        return False
    try:
        with zipfile.ZipFile(zp) as z:
            entries = z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False
    return all(own_entry(e, top) for e in entries)


def left_over(part, top):
    """True if the file at `part` is what a stopped run left of its zip: a plain file, empty or beginning with an entry of this tool."""
    if os.path.islink(part) or not os.path.isfile(part):
        return False
    try:
        with open(part, "rb") as fh:
            head = fh.read(30)                         # a zip begins with the header of its first entry; the name follows it
            name = fh.read(struct.unpack("<H", head[26:28])[0]) if len(head) == 30 and head[:4] == b"PK\x03\x04" else None
    except OSError:
        return False
    return not head or (name is not None and own_entry(name.decode("utf-8", "replace"), top))


def own_readme(path):
    """True if the README.txt at `path` is this tool's: all of it, whatever its line ends, is README or a text README held before
    (or the file holds nothing, after a stopped run). One line added by hand makes it someone else's."""
    with open(path, "rb") as fh:
        text = fh.read(1 << 16).replace(b"\r\n", b"\n").replace(b"\r", b"\n")   # README is far shorter than what is read here
    return not text or text == README.encode() or hashlib.sha1(text).hexdigest() in OLD_READMES


def locked(out, zipping):
    """The first place this run has to write to and may not (or None): the output folder or the nearest folder above it, its img/,
    and with --zip the folder beside it, the zip and the zip's part file."""
    top = out
    while not os.path.lexists(top):
        top = os.path.dirname(top)
    spots = [top, os.path.join(out, "img")] + ([os.path.dirname(out), out + ".zip", out + ".zip.part"] if zipping else [])
    for p in spots:
        if os.path.lexists(p) and not os.access(p, os.W_OK | (os.X_OK if os.path.isdir(p) else 0)):
            return p
    return None


def claim(arg, zipping):
    """The output folder for `arg`, checked as _outdir.claim() does and for what only this tool knows: its README.txt, the zip beside
    the folder, and that all of it can be written. Exits with code 2 and a one-line message when something is in the way."""
    out = _outdir.claim(arg, "package_bundle", NAMES, B.HERE)
    readme = os.path.join(out, "README.txt")
    if os.path.isfile(readme) and not own_readme(readme):
        _outdir.refuse(f"{out} holds files package_bundle did not make (README.txt)")
    zp, top = out + ".zip", os.path.basename(out)
    if zipping and os.path.lexists(zp) and not (os.path.isfile(zp) and zipfile.is_zipfile(zp)):
        _outdir.refuse(f"{zp} exists and is not a zip file")
    if zipping and os.path.lexists(zp) and not ours(zp, top):
        _outdir.refuse(f"{zp} is a zip this tool did not make")
    if zipping and os.path.lexists(zp + ".part") and not left_over(zp + ".part", top):
        _outdir.refuse(f"{zp}.part exists and is not what a stopped run of this tool left")
    shut = locked(out, zipping)
    if shut:
        _outdir.refuse(f"{shut} cannot be written")
    return out


def pillow():
    """Pillow's modules, set up for the pictures of this collection."""
    from PIL import Image, ImageCms, ImageFile, PngImagePlugin
    PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024  # some Commons PNGs carry large metadata chunks
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    Image.MAX_IMAGE_PIXELS = None                     # whole-slide overviews are larger than Pillow's default limit
    return Image, ImageCms


SRGB_XY = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)   # white point and primaries of sRGB, as a PNG's cHRM lists them
GAMMA_ALONE = (43182, 47727)                                   # a PNG's gAMA (x 100000) that browsers ignore when it comes without cHRM: within 5% of 1/2.2
SRGB_CICP = bytes((1, 13, 0, 1))                               # sRGB as a PNG's cICP chunk names it: primaries, curve, RGB, full range
TURNS = {2: 0, 3: 3, 4: 1, 5: 5, 6: 4, 7: 6, 8: 2}             # EXIF orientation -> Image.Transpose


def gamma_table(gamma):
    """Sample values of a PNG whose gAMA chunk says `gamma`, as sRGB values: what a browser shows for such a picture."""
    out = []
    for v in range(256):
        light = (v / 255) ** (1 / gamma)
        out.append(round(255 * (12.92 * light if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055)))
    return out


def png_chunks(src):
    """The header chunk and the cICP, gAMA and eXIf chunk a browser reads in a PNG file, as stored (Pillow does not report cICP,
    alters eXIf and also takes gAMA from chunks a browser drops). Of each kind it is the first one before the picture data whose
    checksum is right; cICP must also hold four bytes and stand before the palette, gAMA four bytes that are not all zero (as
    Chromium 158 does). A file whose cICP chunks all fail this has b"" for cICP."""
    found, palette, named = {}, False, False
    with open(src, "rb") as fh:
        if fh.read(8) == b"\x89PNG\r\n\x1a\n":
            while True:
                head = fh.read(8)
                size, kind = struct.unpack(">I4s", head) if len(head) == 8 else (0, b"IEND")
                if kind in (b"IDAT", b"IEND"):
                    break
                if kind in (b"IHDR", b"cICP", b"gAMA", b"eXIf") and kind not in found:
                    data, crc = fh.read(size), fh.read(4)
                    sound = len(crc) == 4 and zlib.crc32(kind + data) == struct.unpack(">I", crc)[0]
                    if kind == b"cICP":
                        named, sound = True, sound and len(data) == 4 and not palette
                    if kind == b"gAMA":
                        sound = sound and len(data) == 4 and any(data)
                    if sound:
                        found[kind] = data
                else:
                    palette = palette or kind == b"PLTE"
                    fh.seek(size + 4, 1)
    if named:
        found.setdefault(b"cICP", b"")
    return found


def orientation(raw):
    """The orientation (1 to 8) a browser reads from an EXIF block, or None. It takes the first entry that holds such a value as one
    SHORT, in the first directory or in the Exif directory this points to, and nothing stored in another way (as Chromium 158 does)."""
    if len(raw) < 8 or raw[:4] not in (b"II*\0", b"MM\0*"):
        return None
    order = "<" if raw[:2] == b"II" else ">"

    def first(at, root):
        count = min(struct.unpack_from(order + "H", raw, at)[0], (len(raw) - at - 2) // 12) if at + 2 <= len(raw) else 0
        for entry in range(at + 2, at + 2 + 12 * count, 12):   # a directory cut short counts as far as its entries are whole
            tag, kind, n = struct.unpack_from(order + "HHI", raw, entry)
            if tag == 0x0112 and kind == 3 and n == 1:
                value = struct.unpack_from(order + "H", raw, entry + 8)[0]
            elif tag == 0x8769 and kind == 4 and n == 1 and root:
                value = first(struct.unpack_from(order + "I", raw, entry + 8)[0], False)
            else:
                continue
            if value and 1 <= value <= 8:
                return value
        return None
    return first(struct.unpack_from(order + "I", raw, 4)[0], True)


def several(Image, src):
    """True if the picture at `src` holds several frames to show one after the other, None if the file fails while they are looked for
    (a GIF cut short behind its first frame does). Asked on a handle of its own, so the handle that is converted stays where it is."""
    try:
        with Image.open(src) as probe:                 # an MPO is a JPEG with further pictures behind it, not an animation
            return probe.format != "MPO" and bool(getattr(probe, "is_animated", False))
    except Exception:
        return None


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

    def upright(pic, chunks):
        """Turned as a browser shows it: a JPEG or PNG by the orientation in its EXIF block, an AVIF by its own turn. Nothing else
        counts (not XMP, not EXIF in WebP)."""
        turn = None
        if pic.format in ("JPEG", "MPO"):              # the first segment that begins "Exif", a zero byte and one more byte, and goes on after them
            turn = orientation(next((s[6:] for app, s in getattr(pic, "applist", ()) if app == "APP1" and s[:5] == b"Exif\0" and len(s) > 6), b""))
        elif pic.format == "PNG":
            turn = orientation(chunks.get(b"eXIf", b""))
        elif pic.format == "AVIF" and pic.info.get("exif"):
            try:                                       # Pillow reports the turn the file itself asks for as an EXIF orientation
                exif = Image.Exif()
                exif.load(pic.info["exif"])
                turn = exif.get(0x0112)
            except Exception:
                turn = None
        turn = TURNS.get(turn)
        if turn is None:
            return pic
        info = dict(pic.info)
        pic = pic.transpose(Image.Transpose(turn))
        pic.info.update({k: v for k, v in info.items() if k in ("icc_profile", "gamma", "chromaticity", "srgb", "transparency")})
        return pic

    def for_jpeg(pic, file, src):
        """The picture in a mode JPEG stores, and the colour profile that still describes it (or None)."""
        fmt, was, icc = pic.format, pic.mode, pic.info.get("icc_profile")
        chunks = png_chunks(src) if fmt == "PNG" else {}
        gamma, xy = struct.unpack(">I", chunks.get(b"gAMA", b"\0\0\0\0"))[0] / 100000, pic.info.get("chromaticity")
        pic = upright(pic, chunks)
        if was == "CMYK" and icc:                      # print colours: through the profile, as a browser shows the original
            try:
                return ImageCms.profileToProfile(pic, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB"), None
            except (ImageCms.PyCMSError, OSError, ValueError):
                icc = None                             # an unreadable profile: the plain conversion, as for a picture without one
        deep = was == "I" or was.startswith("I;16")
        if deep:                                       # 16-bit grey: scaled to 8 bits (a plain convert() would clip to white)
            wide, key = pic.convert("I"), pic.info.get("transparency")
            pic = wide.point(lambda v: v / 256).convert("L")
            pic.info.pop("transparency", None)
            if isinstance(key, int):                   # its colour key, compared at full depth: those pixels become transparent
                pic.putalpha(wide.point([0 if v == key else 255 for v in range(65536)], "L"))
        grey = deep or was in ("L", "LA", "1") or chunks.get(b"IHDR", b"")[9:10] in (b"\0", b"\4")   # the file's own word: Pillow opens 16-bit grey with alpha as RGBA
        clear = was in ("RGBA", "LA", "PA") or pic.mode == "LA" or "transparency" in pic.info
        if clear or pic.mode not in ("L", "RGB"):
            pic = pic.convert("RGBA" if clear else "L" if grey else "RGB")
        named = chunks.get(b"cICP")                    # the colour space a PNG names by number: browsers follow that before anything else in the file
        if named not in (None, SRGB_CICP):             # another one than sRGB, or a chunk browsers drop: converted as if it were not there
            warn(f"{file}: PNG that names its colour space by number (cICP); it may look different in a browser that follows the number")
        if named == SRGB_CICP:                         # sRGB: the stored values are right as they are, whatever else the file says
            icc = None
        elif fmt == "PNG" and gamma and "srgb" not in pic.info and not icc:
            # a PNG that states its gamma but not sRGB: browsers convert it; an untagged JPEG has to hold the result
            if xy is None:                             # gamma alone: converted unless it is close to that of sRGB
                known = not GAMMA_ALONE[0] <= round(gamma * 100000) <= GAMMA_ALONE[1]
            else:                                      # with primaries: converted when they are those of sRGB; grey has no use for them
                known = grey or all(abs(a - b) < 0.002 for a, b in zip(xy, SRGB_XY))
                if not known:
                    warn(f"{file}: PNG with its own primaries and no colour profile; colours are kept as stored")
            if known:
                table = gamma_table(gamma)
                pic = pic.point(table * 3 + list(range(256)) if pic.mode == "RGBA" else table * len(pic.getbands()))
        if clear:                                      # what is drawn on transparency is dark lettering: it needs a white page
            page = Image.new("RGBA", pic.size, "white")
            page.alpha_composite(pic)
            pic = page.convert("L" if grey else "RGB")
        return pic, icc if was in ("RGB", "RGBA", "P", "PA", "L", "LA") or deep else None

    def encoded(pic, icc):
        pic.thumbnail((max_px, max_px), Image.LANCZOS)
        data = io.BytesIO()
        pic.save(data, "JPEG", quality=86, optimize=True, progressive=True, **({"icc_profile": icc} if icc else {}))
        return data.getvalue()

    def put(file, made):
        if file not in made:
            src = os.path.join(B.HERE, file)
            rel = name(src)
            dst = os.path.join(out, rel)
            if not os.path.exists(dst):
                try:
                    with Image.open(src) as pic:
                        fits = pic.format in ("JPEG", "MPO") and max(pic.size) <= max_px   # an MPO is a JPEG with further pictures behind it
                        if not fits:
                            if several(Image, src):    # a file that fails here is a damaged one: main() named it, its first frame is kept
                                warn(f"{file}: an animated picture; only its first frame is kept")
                            try:
                                data = encoded(*for_jpeg(pic, file, src))
                            except Exception as e:     # main() read every picture in full before: no picture stops the run here
                                warn(f"{file}: converted without turning or colour correction ({type(e).__name__}: {e})")
                                data = encoded(pic.convert("RGB"), None)
                except Exception as e:                 # name the picture: Pillow's own messages often do not
                    sys.exit(f"error: {file} could not be converted ({type(e).__name__}: {e}); the output folder is incomplete, run again after removing or replacing the picture")
                if fits:
                    shutil.copy2(src, dst)
                else:
                    with open(dst, "wb") as fh:        # an ordinary write: a full disk raises here instead of leaving a cut file
                        fh.write(data)
            made[file] = rel
        return made[file]
    return put


def damaged(cases):
    """Every picture of `cases` decoded in full, before anything is removed. Returns the first one Pillow cannot read at all (or
    None) and the list of those it can read only in part, because the file is damaged or cut short (also behind the first frame)."""
    Image, _ = pillow()
    from PIL import ImageFile

    def fails(src, strict):
        ImageFile.LOAD_TRUNCATED_IMAGES = not strict   # pillow() set it for the whole process
        try:
            with Image.open(src) as pic:
                pic.load()
        except Exception as e:
            return type(e).__name__
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = True
        return None

    seen, partly = set(), []
    for c in cases:
        for part in ("pre", "post"):
            for im in c[part]:
                if im["file"] not in seen:
                    seen.add(im["file"])
                    src = os.path.join(B.HERE, im["file"])
                    if fails(src, True) or several(Image, src) is None:
                        why = fails(src, False)
                        if why:
                            return f"{im['file']} ({why})", partly
                        partly.append(im["file"])
    return None, partly


def package(a):
    """Write the folder (and the zip) that the arguments `a` ask for."""
    only = {s.strip() for s in a.sources.split(",")} - {""} if a.sources is not None else None   # an empty value selects nothing: refused below
    out = claim(a.out, a.zip)
    zp = out + ".zip"
    cases, links, _, _ = B.build(audit=True)
    known = {c["source"] for c in cases} | {l["source"] for l in links}     # some sources have link-only cases and no others
    links = B.public_links(cases, links)
    if only is not None:
        if only - known:
            _outdir.refuse(f"--sources: no case comes from {', '.join(sorted(only - known))} (the sources are {', '.join(sorted(known))})")
        cases = [c for c in cases if c["source"] in only]
        links = [l for l in links if l["source"] in only]
        if not cases and not links:
            _outdir.refuse("--sources leaves no case")
    bad, partly = damaged(cases) if a.max_px else (None, [])
    if bad:
        _outdir.refuse(f"{bad} is not a picture Pillow can read")
    for f in partly:
        print(f"warning: {f}: the file is damaged or cut short; only the part that can be read is kept", file=sys.stderr)
    claim(out, a.zip)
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
        top, part = os.path.basename(out), zp + ".part"
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:  # pictures are already compressed
                for f in files:
                    z.write(os.path.join(out, f), top + "/" + f)
        except BaseException:                          # stopped or failed: no half-written zip is left behind
            if os.path.isfile(part):
                os.remove(part)
            raise
        os.replace(part, zp)                           # the zip takes its name only when it is complete
        print(f"{zp}: {os.path.getsize(zp) / 1e6:.0f} MB, {len(files)} files")
    if partly:
        sys.stdout.flush()                             # the count is the last line also when both streams go to one file
        print(f"warning: {len(partly)} damaged or cut-short picture{'s' if len(partly) > 1 else ''} (named above)", file=sys.stderr)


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
    try:
        package(a)
    except OSError as e:                               # a full disk, a file in use: said in one line, and no word on what was changed
        sys.exit(f"error: {e}; the run stopped and its output is not complete")


if __name__ == "__main__":
    main()
