"""Small shared helpers for the jhu_unknowns / bccancer / usc_cotm / arup / ucsf scrapers.

Rate-limited (per host), browser UA, retries with exponential backoff, file cache.
"""
import hashlib
import os
import re
import struct
import sys
import time
import urllib.parse

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
_last = {}
BLOCKED_HOSTS = set()
MIN_INTERVAL = 0.5  # <= 2 req/s per host


def _wait(host):
    w = MIN_INTERVAL - (time.time() - _last.get(host, 0))
    if w > 0:
        time.sleep(w)
    _last[host] = time.time()


def request(url, method="GET", data=None, headers=None, tries=5, allow_redirects=True):
    host = urllib.parse.urlsplit(url).netloc
    delay = 2.0
    last_exc = None
    for attempt in range(tries):
        _wait(host)
        try:
            r = _session.request(method, url, data=data, headers=headers or {},
                                 timeout=60, allow_redirects=allow_redirects)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError("HTTP %d" % r.status_code)
            return r
        except requests.exceptions.ProxyError:
            raise
        except requests.RequestException as e:
            last_exc = e
            print("  retry %d %s: %s" % (attempt + 1, url, e), file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise last_exc


def cached_get(url, cache_dir, binary=False, name=None):
    """GET with on-disk cache. Returns (status, content) - status 200 from cache."""
    os.makedirs(cache_dir, exist_ok=True)
    fn = name or hashlib.sha1(url.encode()).hexdigest()[:16] + ".html"
    path = os.path.join(cache_dir, fn)
    if os.path.exists(path):
        with open(path, "rb") as f:
            c = f.read()
        return 200, (c if binary else c.decode("utf-8", "replace"))
    r = request(url)
    if r.status_code == 200:
        with open(path, "wb") as f:
            f.write(r.content)
    return r.status_code, (r.content if binary else r.content.decode("utf-8", "replace"))


def image_size(path):
    """(width, height) for JPEG/PNG/GIF without PIL (falls back to PIL if present)."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        pass
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", head[6:10])
        f.seek(0)
        data = f.read()
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        seg = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + seg
    return None, None


def download_image(url, dest_noext, referer=None):
    """Download url to dest_noext + proper extension unless it exists. Returns path or None."""
    for ext in (".jpg", ".jpeg", ".png", ".gif", ".tif", ".webp", ".bmp"):
        if os.path.exists(dest_noext + ext):
            return dest_noext + ext
    host = urllib.parse.urlsplit(url).netloc
    if host in BLOCKED_HOSTS:
        return None
    try:
        r = request(url, headers={"Referer": referer} if referer else None, tries=2)
    except requests.exceptions.ProxyError as e:  # proxy refuses the (redirect target) host
        m = re.search(r"host='([^']+)'", str(e))
        print("  image host blocked by proxy: %s (via %s)" % (m.group(1) if m else "?", url), file=sys.stderr)
        BLOCKED_HOSTS.add(host)
        if m:
            BLOCKED_HOSTS.add(m.group(1))
        return None
    except Exception as e:
        print("  image error %s: %s" % (url, str(e)[:200]), file=sys.stderr)
        return None
    if r.status_code != 200 or not r.content:
        print("  image failed %s: HTTP %s" % (url, r.status_code), file=sys.stderr)
        return None
    ctype = r.headers.get("Content-Type", "").lower()
    if "html" in ctype:
        print("  image returned html %s" % url, file=sys.stderr)
        return None
    c = r.content
    if c[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif c[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif c[:4] == b"GIF8":
        ext = ".gif"
    elif c[:4] in (b"II*\x00", b"MM\x00*"):
        ext = ".tif"
    elif c[:4] == b"RIFF":
        ext = ".webp"
    else:
        ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower() or ".bin"
    path = dest_noext + ext
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(c)
    return path


WP_SIZE_RE = re.compile(r"-(\d+)x(\d+)(?=\.[A-Za-z]{3,4}$)")
WP_SCALED_RE = re.compile(r"-scaled(?=\.[A-Za-z]{3,4}$)")


def wp_original_candidates(url):
    """WordPress: strip -WxH and -scaled suffixes; return candidates best-first."""
    out = []
    u = WP_SIZE_RE.sub("", url)
    u2 = WP_SCALED_RE.sub("", u)
    for c in (u2, u, url):
        if c not in out:
            out.append(c)
    return out


def clean(text):
    if text is None:
        return None
    t = re.sub(r"[ \t\r\f\v ]+", " ", text)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{2,}", "\n", t)
    t = t.strip()
    return t or None


def block_text(el):
    """Text of a BeautifulSoup element with paragraph breaks kept as newlines."""
    if el is None:
        return None
    from bs4 import NavigableString
    parts = []
    for d in el.descendants:
        if isinstance(d, NavigableString):
            if d.parent.name in ("script", "style"):
                continue
            parts.append(str(d))
        elif d.name in ("br",):
            parts.append("\n")
        elif d.name in ("p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "ul", "ol", "table"):
            parts.append("\n")
    return clean("".join(parts))
