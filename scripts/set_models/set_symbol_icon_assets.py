"""Cache Scryfall catalogue SVGs for admitted set symbols absent from Keyrune.

Run with python -m scripts.set_models.set_symbol_icon_assets URL [URL ...]. Initial mask
preparation requires Pillow and resvg-py==0.5.0. Reading prepared masks only
requires Pillow. Supply icon_svg_uri values from the Scryfall /sets response.
The caller decides which catalogue marks appear on paper cards.
"""
import argparse
from functools import lru_cache
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib import venv

venv.activate()
from PIL import Image, ImageChops, ImageOps


ICON_DIR = ROOT / "decklab/data/set-dataset-assets/scryfall-icons"
_LIMIT = 256 * 1024
_LABEL = re.compile(r"svg-[0-9a-f]{64}")
_SIZE = 192
_RECIPE = "resvg-0.5.0-luma-alpha-v1"


def icon_key(uri):
    """A single official catalogue icon, independent of its cache-busting query."""
    url = urlsplit(uri)
    match = re.fullmatch(r"/sets/([a-z0-9_-]+)\.svg", url.path)
    if (url.scheme != "https" or url.netloc != "svgs.scryfall.io" or not match
            or url.fragment or (url.query and not url.query.isdigit())):
        raise ValueError(f"Expected a Scryfall /sets SVG URL, got {uri!r}")
    return match[1]


class _IconRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if icon_key(req.full_url) != icon_key(newurl):
            raise ValueError("Redirect changed the source icon")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(uri, etag):
    headers = {"User-Agent": "DeckLab-set-symbols/1", "Accept": "image/svg+xml"}
    if etag:
        headers["If-None-Match"] = etag
    time.sleep(.1)
    try:
        with build_opener(_IconRedirect()).open(Request(uri, headers=headers), timeout=20) as rsp:
            data = rsp.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise ValueError(f"SVG exceeds {_LIMIT} bytes: {uri}")
            return data, rsp.headers.get("ETag")
    except HTTPError as exc:
        if exc.code == 304 and etag:
            exc.close()
            return None, etag
        raise


def _write(path, data):
    """Publish a complete file, including when two callers prepare the same mask."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _shape_label(mask):
    geometry = f"{mask.width}x{mask.height}/".encode("ascii") + mask.tobytes()
    return "svg-" + _digest(geometry)


def render_icon(svg):
    """Flatten the silhouette, including white cut-outs and transparent holes."""
    try:
        import resvg_py
    except ImportError as exc:
        raise ValueError("Preparing new SVG masks requires resvg-py==0.5.0") from exc
    if resvg_py.__version__ != "0.5.0":
        raise ValueError("Preparing new SVG masks requires resvg-py==0.5.0")
    if len(svg) > _LIMIT or b"<!ENTITY" in svg.upper():
        raise ValueError("Invalid catalogue SVG")
    root = ElementTree.fromstring(svg)
    box = [float(value) for value in re.split(r"[\s,]+", root.get("viewBox", "").strip()) if value]
    if (root.tag.rsplit("}", 1)[-1] != "svg" or len(box) != 4 or not all(map(math.isfinite, box))
            or min(box[2:]) <= 0 or min(box[2:]) / max(box[2:]) < .01):
        raise ValueError("Invalid catalogue SVG viewBox")
    # Catalogue icons are self-contained vector outlines. External images,
    # foreign objects and font-dependent text would make extraction ambiguous.
    for node in root.iter():
        if (node.tag.rsplit("}", 1)[-1] in {"image", "foreignObject", "text", "style", "script"}
                or any(key.rsplit("}", 1)[-1] == "href" and not value.startswith("#")
                       for key, value in node.attrib.items())):
            raise ValueError("Catalogue SVG requires external or unsupported content")
    w, h = [max(1, round(384 * extent / max(box[2:]))) for extent in box[2:]]
    png = resvg_py.svg_to_bytes(svg_string=svg.decode("utf-8-sig"), width=w, height=h, skip_system_fonts=True)
    with Image.open(BytesIO(png)) as image:
        rgba = image.convert("RGBA")
    mask = ImageChops.multiply(rgba.getchannel("A"), ImageOps.invert(rgba.convert("L")))
    bounds = mask.getbbox()
    if not bounds:
        raise ValueError("Catalogue SVG rendered an empty mark")
    return ImageOps.contain(mask.crop(bounds), (_SIZE, _SIZE), method=Image.Resampling.LANCZOS)


@lru_cache(maxsize=512)
def load_icon_mask(label, directory=ICON_DIR):
    """Load a tight L mask and verify that its pixels identify its class."""
    if not _LABEL.fullmatch(label):
        raise ValueError(f"Invalid Scryfall symbol label {label!r}")
    with Image.open(Path(directory) / "masks" / f"{label}.png") as src:
        if src.mode != "L" or max(src.size) != _SIZE:
            raise ValueError(f"Invalid Scryfall symbol mask {label}")
        mask = src.copy()
    if _shape_label(mask) != label:
        raise ValueError(f"Scryfall symbol mask differs from its class {label}")
    return mask


def _prepare(uri, directory, refresh):
    key = icon_key(uri)
    record_path = directory / "sources" / f"icon-{key}.json"
    missing_path = directory / "sources" / f"missing-{key}.json"
    if not refresh and missing_path.is_file():
        missing = json.loads(missing_path.read_text(encoding="utf-8"))
        if missing["uri"] == uri:
            return None
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else {}
    # A refreshed catalogue can change the SVG while keeping the same basename.
    # Its source bytes and ETag belong to the exact published URL.
    if record.get("uri") != uri:
        record = {}
    svg = None
    if record:
        digest = record["source_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or icon_key(record["uri"]) != key:
            raise ValueError(f"Invalid source record for {key}")
        raw = directory / "raw" / f"{digest}.svg"
        if raw.is_file() and raw.stat().st_size <= _LIMIT:
            data = raw.read_bytes()
            if _digest(data) == digest:
                svg = data
        if svg is not None and not refresh and record["recipe"] == _RECIPE:
            try:
                label = record["label"]
                if _LABEL.fullmatch(label):
                    mask = directory / "masks" / f"{label}.png"
                    if _digest(mask.read_bytes()) == record["mask_sha256"]:
                        return record
            except (OSError, ValueError):
                pass  # Rebuild a missing or corrupt mask from its verified SVG.
    etag = record.get("etag")
    if svg is None or refresh:
        try:
            fetched, etag = _download(uri, etag if svg is not None else None)
        except HTTPError as exc:
            if exc.code not in (404, 410):
                raise
            exc.close()
            if svg is None:
                reason = {"uri": uri, "http_status": exc.code}
                _write(missing_path, (json.dumps(reason, indent=2) + "\n").encode())
                return None
            fetched = None  # The catalogue's previously cached exact SVG remains available.
        if fetched is not None:
            if record and not refresh and record["source_sha256"] != _digest(fetched):
                raise ValueError(f"Upstream SVG changed for {key}; refresh to adopt the new icon")
            svg = fetched
    mask = render_icon(svg)
    label = _shape_label(mask)
    png = BytesIO()
    mask.save(png, format="PNG")
    mask_bytes = png.getvalue()
    digest = _digest(svg)
    record = {"uri": uri, "etag": etag, "source_sha256": digest, "mask_sha256": _digest(mask_bytes),
              "label": label, "recipe": _RECIPE}
    _write(directory / "raw" / f"{digest}.svg", svg)
    _write(directory / "masks" / f"{label}.png", mask_bytes)
    _write(record_path, (json.dumps(record, indent=2, sort_keys=True) + "\n").encode())
    missing_path.unlink(missing_ok=True)
    return record


def prepare_icons(uris, directory=ICON_DIR, *, refresh=False):
    """Return source records by basename, fetching each required outline at most once."""
    selected = {}
    for uri in sorted(set(uris)):
        key = icon_key(uri)
        revision = int(urlsplit(uri).query or 0)
        if key not in selected or revision > int(urlsplit(selected[key]).query or 0):
            selected[key] = uri
    directory = Path(directory)
    records = {}
    for key, uri in selected.items():
        record = _prepare(uri, directory, refresh)
        if record is not None:
            records[key] = record
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("uris", nargs="+")
    parser.add_argument("--out", type=Path, default=ICON_DIR)
    parser.add_argument("--refresh", action="store_true", help="Revalidate accepted icons with upstream ETags")
    args = parser.parse_args()
    print(json.dumps(prepare_icons(args.uris, args.out, refresh=args.refresh), indent=2))
