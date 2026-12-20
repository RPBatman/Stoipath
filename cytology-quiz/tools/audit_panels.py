#!/usr/bin/env python3
"""Recover cytology panels from multi-panel figures so they can be shown before the answer.

Many journal figures put cytology next to histology, immunostains or imaging, and some sources publish
slide screenshots with the caption printed under the picture. The audit holds such figures back until
the answer; this tool cuts out the cytology panels so the case keeps something to interpret.

  --prepare   write ruler previews and work lists (.cache/audit/shards/pan_NN.json) for the figures the
              image review marked as mixed or captioned
  --crop      read the reviewers' panel boxes (.cache/audit/results/pan_NN.json), snap them to the panel
              borders, write the crops to data/<source>/derived/ and contact sheets plus work lists
              (vis_atlas_cNN) so every crop is classified again before it is used

Usage: python3 -I tools/audit_panels.py --prepare | --crop     (run from cytology-quiz/)
"""
import glob
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFile, ImageFont, PngImagePlugin

PngImagePlugin.MAX_TEXT_CHUNK = 64 * 1024 * 1024
ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(HERE, ".cache", "audit")
RES, SH = os.path.join(A, "results"), os.path.join(A, "shards")
PREV, CROPSHEETS = os.path.join(A, "panel_preview"), os.path.join(A, "crop_sheets")
PER_SHARD, MARGIN, LONG = 10, 46, 1500


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def load_images():
    return {d["key"]: d for d in map(json.loads, open(os.path.join(A, "images.jsonl"), encoding="utf-8"))}


def candidates():
    """Keys of figures worth cropping: mixed composites, and cytology held back only for printed words."""
    out = []
    for f in sorted(glob.glob(os.path.join(RES, "vis_case_[0-9]*.json"))):
        for c in json.load(open(f, encoding="utf-8"))["cases"]:
            for i in c["images"]:
                if i["phase"] == "post" and (i["kind"] == "composite_mixed" or (i["kind"] in ("cytology", "cell_block") and i["overlay"] == "text_label")):
                    out.append(i["key"])
    for f in sorted(glob.glob(os.path.join(RES, "vis_atlas_[0-9]*.json"))):
        for i in json.load(open(f, encoding="utf-8"))["images"]:
            if i["kind"] == "composite_mixed" or (i["kind"] in ("cytology", "cell_block") and i["overlay"] == "text_label"):
                out.append(i["key"])
    return out


def prepare():
    os.makedirs(PREV, exist_ok=True)
    imgs, keys, items = load_images(), candidates(), []
    f = font(20)
    for k in keys:
        m = imgs[k]
        im = Image.open(os.path.join(HERE, m["file"])).convert("RGB")
        s = min(1.0, LONG / max(im.size))
        small = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS) if s < 1 else im
        cv = Image.new("RGB", (small.width + MARGIN, small.height + MARGIN), (255, 255, 0))
        cv.paste(small, (MARGIN, MARGIN))
        d = ImageDraw.Draw(cv)
        for t in range(0, 101, 5):
            x, y = MARGIN + round(small.width * t / 100), MARGIN + round(small.height * t / 100)
            big = t % 10 == 0
            d.line([(x, MARGIN - (14 if big else 7)), (x, MARGIN)], fill=(0, 0, 0), width=2)
            d.line([(MARGIN - (14 if big else 7), y), (MARGIN, y)], fill=(0, 0, 0), width=2)
            if big:
                d.text((min(x - 10, cv.width - 34), 4), str(t), fill=(0, 0, 0), font=f)
                d.text((2, min(y - 11, cv.height - 22)), str(t), fill=(0, 0, 0), font=f)
        p = os.path.join(PREV, k + ".jpg")
        cv.save(p, quality=88)
        items.append({"key": k, "preview": p, "full_size_file": os.path.join(HERE, m["file"]), "width": m["width"], "height": m["height"], "caption": (m.get("caption") or "")[:600]})
    for old in glob.glob(os.path.join(SH, "pan_*.json")):
        os.remove(old)
    names = []
    for n in range(0, len(items), PER_SHARD):
        name = f"pan_{n // PER_SHARD + 1:02d}"
        json.dump({"images": items[n:n + PER_SHARD]}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        names.append(name)
    print(f"{len(items)} figures in {len(names)} work lists: {names[0]} .. {names[-1]}")


# ---------- crop ----------
def uniform_rows(px, w, h, x0, x1, y0, y1, axis):
    """For each row (axis 'y') or column (axis 'x') of the box: True when it is a border or gutter line,
    i.e. nearly all of its pixels are the same very dark or very light grey."""
    out = []
    rng, other = (range(y0, y1), range(x0, x1)) if axis == "y" else (range(x0, x1), range(y0, y1))
    step = max(1, len(other) // 400)
    for a in rng:
        vals = [px[(b, a) if axis == "y" else (a, b)] for b in other[::step]]
        dark = sum(1 for v in vals if v < 40)
        light = sum(1 for v in vals if v > 232)
        out.append(max(dark, light) >= 0.94 * len(vals))
    return out


def snap(gray, box):
    """Move each edge of a reviewer's box to the nearest panel border within reach, then trim border lines."""
    w, h = gray.size
    px = gray.load()
    x0, y0, x1, y1 = box
    reach_x, reach_y = max(4, round(0.05 * w)), max(4, round(0.05 * h))

    def edge(pos, lo, hi, axis, span, inward):
        a0, a1 = max(lo, pos - (reach_x if axis == "x" else reach_y)), min(hi, pos + (reach_x if axis == "x" else reach_y))
        if a1 - a0 < 2:
            return pos
        flags = uniform_rows(px, w, h, a0 if axis == "x" else span[0], a1 if axis == "x" else span[1],
                             span[0] if axis == "x" else a0, span[1] if axis == "x" else a1, axis)
        hits = [a0 + i for i, f in enumerate(flags) if f]
        if not hits:
            return pos
        best = min(hits, key=lambda a: abs(a - pos))
        # walk through the whole border line towards the inside of the panel
        s = set(hits)
        while (best + inward) in s:
            best += inward
        return best + inward

    mx0, mx1 = x0 + (x1 - x0) // 5, x1 - (x1 - x0) // 5      # judge edges on the middle of the box, away from corners and insets
    my0, my1 = y0 + (y1 - y0) // 5, y1 - (y1 - y0) // 5
    nx0 = edge(x0, 0, w, "x", (my0, my1), +1)
    nx1 = edge(x1, 0, w, "x", (my0, my1), -1)
    ny0 = edge(y0, 0, h, "y", (mx0, mx1), +1)
    ny1 = edge(y1, 0, h, "y", (mx0, mx1), -1)
    nx0, ny0, nx1, ny1 = max(0, nx0), max(0, ny0), min(w, nx1 + 1), min(h, ny1 + 1)
    if nx1 - nx0 < 0.5 * (x1 - x0) or ny1 - ny0 < 0.5 * (y1 - y0):      # snapping went wrong: keep the reviewer's box, slightly inset
        dx, dy = round(0.01 * w), round(0.01 * h)
        return [x0 + dx, y0 + dy, x1 - dx, y1 - dy]
    return [nx0, ny0, nx1, ny1]


def crop():
    imgs = load_images()
    os.makedirs(CROPSHEETS, exist_ok=True)
    made, skipped = [], 0
    for f in sorted(glob.glob(os.path.join(RES, "pan_*.json"))):
        for it in json.load(open(f, encoding="utf-8"))["images"]:
            m = imgs[it["key"]]
            use = [p for p in it["panels"] if p.get("use") and p["kind"] in ("cytology", "cell_block")]
            if not use:
                continue
            im = Image.open(os.path.join(HERE, m["file"])).convert("RGB")
            gray = im.convert("L")
            w, h = im.size
            outdir = os.path.join(HERE, "data", m["source"], "derived")
            os.makedirs(outdir, exist_ok=True)
            for n, p in enumerate(use, 1):
                bx = [round(p["box"][0] / 100 * w), round(p["box"][1] / 100 * h), round(p["box"][2] / 100 * w), round(p["box"][3] / 100 * h)]
                bx = snap(gray, bx)
                cw, ch = bx[2] - bx[0], bx[3] - bx[1]
                if cw < 180 or ch < 180:
                    skipped += 1
                    continue
                key = f"{it['key']}_p{n}"
                rel = os.path.join("data", m["source"], "derived", key + ".jpg")
                im.crop(bx).save(os.path.join(HERE, rel), quality=93)
                made.append({"key": key, "parent": it["key"], "parent_file": m["file"], "file": rel, "box": bx, "label": p.get("label", ""), "kind": p["kind"],
                             "width": cw, "height": ch, "id": m["id"], "source": m["source"]})
    json.dump(made, open(os.path.join(A, "crops.json"), "w", encoding="utf-8"), indent=1)
    # contact sheets (3x3) and work lists in the vis_atlas format, so the image-review prompt and checker apply unchanged
    for old in glob.glob(os.path.join(SH, "vis_atlas_c*.json")) + glob.glob(os.path.join(CROPSHEETS, "*.jpg")):
        os.remove(old)
    TW, TH, LAB, f = 512, 400, 28, font(18)
    sheets = []
    for s in range(0, len(made), 9):
        tiles = made[s:s + 9]
        cv = Image.new("RGB", (3 * TW, 3 * (TH + LAB)), (20, 20, 20))
        d = ImageDraw.Draw(cv)
        for i, t in enumerate(tiles):
            im = Image.open(os.path.join(HERE, t["file"])).convert("RGB")
            im.thumbnail((TW - 6, TH - 6), Image.LANCZOS)
            x, y = (i % 3) * TW, (i // 3) * (TH + LAB)
            d.text((x + 6, y + 4), t["key"], fill=(255, 235, 0), font=f)
            cv.paste(im, (x + (TW - im.width) // 2, y + LAB + (TH - im.height) // 2))
        p = os.path.join(CROPSHEETS, f"crop_{s // 9 + 1:04d}.jpg")
        cv.save(p, quality=88)
        sheets.append({"sheet": p, "images": [{"key": t["key"], "full_size_file": os.path.join(HERE, t["file"])} for t in tiles]})
    names = []
    for n in range(0, len(sheets), 10):
        name = f"vis_atlas_c{n // 10 + 1:02d}"
        json.dump({"sheets": sheets[n:n + 10]}, open(os.path.join(SH, name + ".json"), "w", encoding="utf-8"), indent=1)
        names.append(name)
    print(f"{len(made)} crops from {len({c['parent'] for c in made})} figures ({skipped} too small); {len(sheets)} sheets; work lists {names}")


if __name__ == "__main__":
    if "--prepare" in sys.argv:
        prepare()
    elif "--crop" in sys.argv:
        crop()
    else:
        sys.exit(__doc__)
