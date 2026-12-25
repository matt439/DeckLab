"""Build the static Cloudflare Pages bundle for Deck Lab Scanner (offline mobile PWA).

Exports compact gzipped lookups (`printings-min.json.gz`, `arts-min.json.gz`), copies
and SHA-256-verifies the 6 ONNX models and metadata (including the exact PP-OCRv5
character dictionary extracted from the ONNX protobuf metadata), writes
`assets/manifest.json`, and copies `decklab/scanner_pwa/` static files into `--out`.

Usage:
    python scripts/build_scanner_pwa_assets.py [--out dist/scanner-pwa] [--data-dir decklab/data] [--skip-models]
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib.scan import bundle, models  # noqa: E402


PWA_SRC_DIR = ROOT / "decklab" / "scanner_pwa"
CAMERA_SRC_DIR = PWA_SRC_DIR / "camera"
# Shared brand PNG icons (single constant so shared asset relocation only updates one line).
BRAND_ICONS_DIR = ROOT / "decklab" / "assets" / "icons"
STATIC_FILES = (
    "_headers",
    "manifest.webmanifest",
    "index.html",
    "scanner.css",
    "audit.css",
    "sw.js",
    "geometry.js",
    "worker.js",
    "worker/ctc.js",
    "worker/footer.js",
    "worker/ranker.js",
    "live-feedback.js",
    "session-ui.js",
    "app.js",
    "batch-export.js",
    "batch-upload.js",
    "audit-engine.js",
    "audit-ui.js",
)
ICON_FILES = (
    "apple-touch-icon.png",
    "icon-192.png",
    "icon-512.png",
)
CAMERA_FILES = (
    "shim.js",
    "stream.js",
    "outline.js",
    "quality.js",
    "cues.js",
    "detector.js",
    "live.js",
    "camera.css",
    "cues.css",
)
DEFAULT_ORT_VERSION = "1.21.0"
# Exact pinned WASM 1T runtime assets loaded by ort.wasm.min.mjs (no JSEP/WebGPU).
ORT_FILES = {
    "ort.wasm.min.mjs": (46517, "5118f6b62b123b74a7af80dccd6dc96d3651a39d02b37edfc0d9831982f1f898"),
    "ort-wasm-simd-threaded.mjs": (26583, "e9ba2350c370278fc90108f1514fb9ce6a4051341ab977b5b0dca7eca9e78dfa"),
    "ort-wasm-simd-threaded.wasm": (12666427, "06b3f98e5aa2fffec1e3ac57a48bf1073828c6624e14d210750bc596c2e35d65"),
}

FINISH_BITS = {"nonfoil": 1, "foil": 2, "etched": 4}
PRINTING_COLUMNS = [
    "name",
    "set",
    "collector_number",
    "finishes",
    "scryfall_id",
    "illustration_id",
    "set_name",
    "rarity",
    "lang",
]
ART_COLUMNS = ["name", "illustration_id", "set", "collector_number", "face", "layout"]

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_GZIP_MTIME = 0


def fold_name(text):
    """Loose card-name lookup key matching decklab.lib.card_index.fold."""
    text = unicodedata.normalize("NFKD", str(text or "").translate(_QUOTES))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s*//\s*", " // ", text)
    return " ".join(text.split()).casefold()


def sha256_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_json_gz(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=out, compresslevel=9, mtime=_GZIP_MTIME) as gz:
                gz.write(raw)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return len(raw), path.stat().st_size, sha256_file(path)


def _write_json(path, payload, *, indent=2):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=indent, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path.stat().st_size, sha256_file(path)


def _read_varint(buf, pos):
    result = 0
    shift = 0
    end = len(buf)
    while pos < end:
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, pos
        shift += 7
        if shift > 63:
            raise ValueError("Malformed protobuf varint")
    raise ValueError("Truncated protobuf varint")


def _parse_string_string_entry(buf):
    pos = 0
    end = len(buf)
    key = None
    value = None
    while pos < end:
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 7
        if wire_type == 2:
            length, pos = _read_varint(buf, pos)
            chunk = buf[pos:pos + length]
            pos += length
            if field_num == 1:
                key = chunk.decode("utf-8", errors="strict")
            elif field_num == 2:
                value = chunk.decode("utf-8", errors="strict")
        elif wire_type == 0:
            _, pos = _read_varint(buf, pos)
        elif wire_type == 1:
            pos += 8
        elif wire_type == 5:
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type {wire_type}")
    return key, value


def extract_onnx_metadata_props(model_path):
    """Extract ONNX ModelProto.metadata_props (field 14) with stdlib-only protobuf decoding."""
    data = Path(model_path).read_bytes()
    props = {}
    pos = 0
    end = len(data)
    while pos < end:
        tag, pos = _read_varint(data, pos)
        field_num = tag >> 3
        wire_type = tag & 7
        if wire_type == 0:
            _, pos = _read_varint(data, pos)
        elif wire_type == 1:
            pos += 8
        elif wire_type == 2:
            length, pos = _read_varint(data, pos)
            if pos + length > end:
                raise ValueError("Truncated length-delimited field in ONNX model")
            if field_num == 14:
                key, value = _parse_string_string_entry(data[pos:pos + length])
                if key is not None and value is not None:
                    props[key] = value
            pos += length
        elif wire_type == 5:
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type {wire_type} in ONNX model")
    return props


def extract_ppocr_alphabet(model_path):
    """Return exact PP-OCRv5 CTC alphabet matching decklab.lib.scan.eval.field_reader.PaddleReader: ['', *lines, ' ']."""
    props = extract_onnx_metadata_props(model_path)
    raw = props.get("character")
    if raw is None:
        try:
            import onnxruntime as ort

            sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
            raw = sess.get_modelmeta().custom_metadata_map.get("character")
        except Exception as error:  # noqa: BLE001 - optional fallback when onnxruntime is present
            raise ValueError(f"PP-OCRv5 model lacks 'character' metadata: {model_path}") from error
    if not raw:
        raise ValueError(f"PP-OCRv5 model has empty 'character' metadata: {model_path}")
    labels = raw.splitlines()
    return ["", *labels, " "]


def _encode_finishes(finishes):
    mask = 0
    for item in finishes or ():
        bit = FINISH_BITS.get(str(item).strip().lower())
        if bit:
            mask |= bit
    return mask or FINISH_BITS["nonfoil"]


def _load_set_sizes(data_dir):
    path = Path(data_dir) / "mtgjson" / "SetList.json"
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    sizes = {}
    for row in raw.get("data", ()):
        if not isinstance(row, dict) or not isinstance(row.get("code"), str) or row.get("isOnlineOnly"):
            continue
        vals = set()
        for key in ("baseSetSize", "totalSetSize"):
            v = row.get(key)
            if type(v) is int and 0 < v <= 9999:
                vals.add(v)
        if vals:
            sizes[row["code"].lower()] = sorted(vals)
    return sizes


def export_printings_min(index_path, out_path, *, data_dir=None):
    """Build compact gzipped paper-printing lookup from Deck Lab's Scryfall index.json.gz."""
    with gzip.open(index_path, "rt", encoding="utf-8") as stream:
        index = json.load(stream)
    printings_by_set = index.get("printings") or {}
    if not isinstance(printings_by_set, dict):
        raise ValueError(f"Invalid printings map in {index_path}")

    sets = {}
    name_to_idx = {}
    names = []
    illus_to_idx = {}
    illustrations = []
    by_name = {}
    by_illustration = []
    rows = []

    def intern_name(value):
        idx = name_to_idx.get(value)
        if idx is None:
            idx = len(names)
            name_to_idx[value] = idx
            names.append(value)
        return idx

    def intern_illus(value):
        if not value:
            return -1
        idx = illus_to_idx.get(value)
        if idx is None:
            idx = len(illustrations)
            illus_to_idx[value] = idx
            illustrations.append(value)
            by_illustration.append([])
        return idx

    for set_code in sorted(printings_by_set):
        code = str(set_code).lower()
        by_num = printings_by_set[set_code]
        if not isinstance(by_num, dict):
            continue
        for number in sorted(by_num):
            entry = by_num[number]
            if not isinstance(entry, dict):
                continue
            if entry.get("digital", False):
                continue
            games = entry.get("games")
            if isinstance(games, list) and games and "paper" not in games:
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            set_name = str(entry.get("set_name") or "").strip()
            if set_name and code not in sets:
                sets[code] = set_name
            set_name_override = "" if (not set_name or sets.get(code) == set_name) else set_name
            finish_mask = _encode_finishes(entry.get("finishes"))
            scryfall_id = str(entry.get("id") or "").strip()
            illus = str(entry.get("illustration_id") or "").strip()
            rarity = str(entry.get("rarity") or "").strip().lower()
            lang = str(entry.get("lang") or "en").strip().lower() or "en"

            name_idx = intern_name(name)
            illus_idx = intern_illus(illus)
            row_idx = len(rows)
            rows.append([
                name_idx,
                code,
                str(number),
                finish_mask,
                scryfall_id,
                illus_idx,
                set_name_override,
                rarity,
                lang,
            ])
            folded = fold_name(name)
            by_name.setdefault(folded, []).append(row_idx)
            # Also index front face for split / DFC names ("Fire // Ice" -> "fire").
            if " // " in folded:
                front = folded.split(" // ", 1)[0].strip()
                if front:
                    by_name.setdefault(front, []).append(row_idx)
            if illus_idx >= 0:
                by_illustration[illus_idx].append(row_idx)
            for extra_key in ("illustration_id_back", "illustration_id_front_alt"):
                extra_illus = str(entry.get(extra_key) or "").strip()
                if extra_illus and extra_illus != illus:
                    extra_idx = intern_illus(extra_illus)
                    by_illustration[extra_idx].append(row_idx)

    payload = {
        "schema": 1,
        "built_at": index.get("built_at") or "",
        "columns": PRINTING_COLUMNS,
        "finish_bits": FINISH_BITS,
        "sets": sets,
        "set_sizes": _load_set_sizes(data_dir) if data_dir else {},
        "names": names,
        "illustrations": illustrations,
        "rows": rows,
        "by_name": by_name,
        "by_illustration": by_illustration,
    }
    raw_bytes, gz_bytes, digest = _write_json_gz(out_path, payload)
    return {
        "path": "assets/printings-min.json.gz",
        "bytes": gz_bytes,
        "raw_bytes": raw_bytes,
        "sha256": digest,
        "count": len(rows),
        "unique_names": len(names),
        "unique_illustrations": len(illustrations),
    }


def export_arts_min(arts_path, out_path):
    """Strip scan-model/arts.json to only the 6 fields needed by search.onnx, preserving row order."""
    gallery = json.loads(Path(arts_path).read_text(encoding="utf-8"))
    if not isinstance(gallery, list):
        raise ValueError(f"Expected JSON array in {arts_path}")
    rows = []
    for row in gallery:
        if not isinstance(row, dict):
            raise ValueError(f"Expected object rows in {arts_path}")
        rows.append([
            row.get("name") or "",
            row.get("illustration_id") or "",
            (row.get("set") or "").lower(),
            str(row.get("collector_number") or ""),
            int(row.get("face") or 0),
            row.get("layout") or "normal",
        ])
    payload = {
        "schema": 1,
        "count": len(rows),
        "columns": ART_COLUMNS,
        "rows": rows,
    }
    raw_bytes, gz_bytes, digest = _write_json_gz(out_path, payload)
    return {
        "path": "assets/arts-min.json.gz",
        "bytes": gz_bytes,
        "raw_bytes": raw_bytes,
        "sha256": digest,
        "count": len(rows),
    }


def _find_scan_model_dir(data_dir):
    root = Path(data_dir) / "scan-model"
    pinned = root / models.VERSION
    required = ("detector.onnx", "embed.onnx", "search.onnx", "arts.json")
    if all((pinned / name).is_file() for name in required):
        return pinned
    if all((root / name).is_file() for name in required):
        return root
    if root.is_dir():
        for child in sorted(root.iterdir(), reverse=True):
            if child.is_dir() and all((child / name).is_file() for name in required):
                return child
    return pinned


def _find_set_model_dir(data_dir, *, verify_bundle=True):
    root = Path(data_dir) / "set-model"
    if (root / "current").is_file():
        if verify_bundle:
            verified = bundle.installed_directory(root)
            if verified is not None and verified.is_dir():
                return verified
            raise ValueError(f"Installed set-model bundle at {root} failed integrity verification.")
        active = bundle.current_directory(root)
        if active is not None and active.is_dir():
            return active
    if (root / "code.onnx").is_file() and (root / "symbol.onnx").is_file():
        return root
    return root


def _copy_verified(src, dst, *, expected_sha=None, expected_size=None, label=None):
    src = Path(src)
    dst = Path(dst)
    if not src.is_file():
        raise FileNotFoundError(f"Missing required scanner asset: {src}")
    size = src.stat().st_size
    if expected_size is not None and size != expected_size:
        raise ValueError(f"{label or src.name}: expected {expected_size} bytes, got {size}")
    digest = sha256_file(src)
    if expected_sha is not None and digest != expected_sha:
        raise ValueError(f"{label or src.name}: SHA-256 mismatch ({digest} != {expected_sha})")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    return size, digest


def copy_static_files(out_dir, src_dir=PWA_SRC_DIR):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in STATIC_FILES:
        src = Path(src_dir) / name
        if not src.is_file():
            raise FileNotFoundError(f"Missing PWA static source file: {src}")
        dst = out_dir / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        copied.append(name)
    return copied


def copy_camera_files(out_dir, camera_src_dir=CAMERA_SRC_DIR):
    """Copy Deck Lab Scanner's live-camera modules into camera/."""
    camera_dir = Path(out_dir) / "camera"
    camera_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in CAMERA_FILES:
        src = Path(camera_src_dir) / name
        if not src.is_file():
            raise FileNotFoundError(f"Missing live camera source file: {src}")
        dst = camera_dir / name
        shutil.copyfile(src, dst)
        copied.append(f"camera/{name}")
    return copied


def copy_icon_files(out_dir, icons_src_dir=BRAND_ICONS_DIR):
    """Copy PWA Home Screen & manifest PNG icons into icons/."""
    icons_dir = Path(out_dir) / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in ICON_FILES:
        src = Path(icons_src_dir) / name
        if not src.is_file():
            raise FileNotFoundError(f"Missing PWA icon asset: {src}")
        dst = icons_dir / name
        shutil.copyfile(src, dst)
        copied.append(f"icons/{name}")
    return copied


def _download_ort_file(url, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    req = urllib.request.Request(url, headers={"User-Agent": "DeckLab-Scanner-Build/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out, length=256 * 1024)
    os.replace(tmp, dst)


def bundle_ort_files(
    out_dir,
    data_dir,
    *,
    ort_version=DEFAULT_ORT_VERSION,
    ort_cdn_base=None,
    verify_pins=True,
):
    """Copy pinned onnxruntime-web WASM files into assets/ort/ (caching under data_dir)."""
    cdn_base = (ort_cdn_base or f"https://cdn.jsdelivr.net/npm/onnxruntime-web@{ort_version}/dist/").rstrip("/") + "/"
    cache_dir = Path(data_dir) / "scanner-pwa-ort" / ort_version
    ort_out_dir = Path(out_dir) / "assets" / "ort"
    ort_out_dir.mkdir(parents=True, exist_ok=True)
    if verify_pins and ort_version != DEFAULT_ORT_VERSION:
        raise ValueError(f"No SHA-256 pins for onnxruntime-web {ort_version}; pass --no-verify-pins to override.")
    use_pins = verify_pins
    bundled = {}
    for filename, (pin_size, pin_sha) in ORT_FILES.items():
        cached = cache_dir / filename
        expected_size = pin_size if use_pins else None
        expected_sha = pin_sha if use_pins else None
        needs_fetch = not cached.is_file()
        if not needs_fetch and use_pins:
            if cached.stat().st_size != pin_size or sha256_file(cached) != pin_sha:
                needs_fetch = True
        if needs_fetch:
            _download_ort_file(f"{cdn_base}{filename}", cached)
        size, digest = _copy_verified(
            cached,
            ort_out_dir / filename,
            expected_size=expected_size,
            expected_sha=expected_sha,
            label=filename,
        )
        bundled[filename] = {
            "path": f"assets/ort/{filename}",
            "bytes": size,
            "sha256": digest,
        }
    return bundled


def _compute_build_id(out_dir, static_files, camera_files, manifest, icon_files=()):
    h = hashlib.sha256()
    for rel in sorted([*static_files, *camera_files, *icon_files]):
        h.update(rel.encode("utf-8"))
        h.update(b":")
        h.update(sha256_file(Path(out_dir) / rel).encode("ascii"))
        h.update(b"\n")
    for section in (manifest.get("data"), manifest.get("models"), manifest.get("ort", {}).get("files")):
        if not isinstance(section, dict):
            continue
        for key in sorted(section):
            entry = section[key]
            if not isinstance(entry, dict):
                continue
            for field in ("sha256", "meta_sha256"):
                if entry.get(field):
                    h.update(f"{key}.{field}:{entry[field]}\n".encode("ascii"))
    return h.hexdigest()[:12]


def build_bundle(
    out_dir,
    data_dir,
    *,
    skip_models=False,
    verify_pins=True,
    ort_version=DEFAULT_ORT_VERSION,
    ort_cdn_base=None,
    pwa_src_dir=PWA_SRC_DIR,
    camera_src_dir=CAMERA_SRC_DIR,
    icons_src_dir=BRAND_ICONS_DIR,
    log=print,
):
    """Build the complete static PWA bundle ready for Cloudflare Pages."""
    out_dir = Path(out_dir)
    data_dir = Path(data_dir)
    assets_dir = out_dir / "assets"
    models_dir = assets_dir / "models"
    assets_dir.mkdir(parents=True, exist_ok=True)

    static_files = copy_static_files(out_dir, pwa_src_dir)
    camera_files = copy_camera_files(out_dir, camera_src_dir)
    icon_files = copy_icon_files(out_dir, icons_src_dir)
    log(
        f"Copied {len(static_files)} static PWA files, {len(camera_files)} live camera modules, "
        f"and {len(icon_files)} icons to {out_dir}"
    )

    cdn_base = (ort_cdn_base or f"https://cdn.jsdelivr.net/npm/onnxruntime-web@{ort_version}/dist/").rstrip("/") + "/"
    manifest = {
        "schema": 1,
        "app": "Deck Lab Scanner",
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "models_skipped": bool(skip_models),
        "ort": {
            "version": ort_version,
            "self_hosted": False,
            "wasm_esm_url": f"{cdn_base}ort.wasm.min.mjs",
            "wasm_base": cdn_base,
            "files": {},
        },
        "data": {},
        "models": {},
    }

    index_path = data_dir / "scryfall" / "index.json.gz"
    if index_path.is_file():
        info = export_printings_min(index_path, assets_dir / "printings-min.json.gz", data_dir=data_dir)
        manifest["data"]["printings"] = info
        log(f"Exported printings-min.json.gz: {info['count']:,} paper printings "
            f"({info['bytes'] / (1024 * 1024):.2f} MiB gz)")
    elif not skip_models:
        raise FileNotFoundError(
            f"Missing Scryfall card index: {index_path}. Run `python -m decklab.lib.cards update` first."
        )

    if not skip_models:
        scan_dir = _find_scan_model_dir(data_dir)
        arts_src = scan_dir / "arts.json"
        if verify_pins:
            expected_size, expected_sha = models.ASSETS["arts.json"]
            if not arts_src.is_file():
                raise FileNotFoundError(f"Missing artwork catalogue: {arts_src}")
            if arts_src.stat().st_size != expected_size or sha256_file(arts_src) != expected_sha:
                raise ValueError(f"arts.json did not match pinned SHA-256 ({expected_sha})")
        arts_info = export_arts_min(arts_src, assets_dir / "arts-min.json.gz")
        manifest["data"]["arts"] = arts_info
        log(f"Exported arts-min.json.gz: {arts_info['count']:,} artworks "
            f"({arts_info['bytes'] / (1024 * 1024):.2f} MiB gz)")

        for key, filename in (("detector", "detector.onnx"), ("embed", "embed.onnx"), ("search", "search.onnx")):
            expected_size, expected_sha = models.ASSETS[filename] if verify_pins else (None, None)
            size, digest = _copy_verified(
                scan_dir / filename,
                models_dir / filename,
                expected_size=expected_size,
                expected_sha=expected_sha,
                label=filename,
            )
            manifest["models"][key] = {
                "path": f"assets/models/{filename}",
                "bytes": size,
                "sha256": digest,
            }

        collector_src = data_dir / "scan-model" / "collector" / "en_PP-OCRv5_rec_mobile.onnx"
        c_size, c_sha = _copy_verified(
            collector_src,
            models_dir / "en_PP-OCRv5_rec_mobile.onnx",
            expected_size=models.COLLECTOR_SIZE if verify_pins else None,
            expected_sha=models.COLLECTOR_SHA if verify_pins else None,
            label="en_PP-OCRv5_rec_mobile.onnx",
        )
        manifest["models"]["ppocr"] = {
            "path": "assets/models/en_PP-OCRv5_rec_mobile.onnx",
            "bytes": c_size,
            "sha256": c_sha,
        }
        alphabet = extract_ppocr_alphabet(models_dir / "en_PP-OCRv5_rec_mobile.onnx")
        dict_size, dict_sha = _write_json(
            models_dir / "ppocr-dict.json",
            {
                "schema": 1,
                "source": "en_PP-OCRv5_rec_mobile.onnx",
                "count": len(alphabet),
                "alphabet": alphabet,
            },
            indent=None,
        )
        manifest["data"]["ppocr_dict"] = {
            "path": "assets/models/ppocr-dict.json",
            "bytes": dict_size,
            "sha256": dict_sha,
            "count": len(alphabet),
        }
        log(f"Extracted PP-OCRv5 dictionary: {len(alphabet)} tokens")

        set_dir = _find_set_model_dir(data_dir, verify_bundle=verify_pins)
        cat_src = set_dir / "paper-set-catalogue.json"
        cat_size, cat_sha = _copy_verified(
            cat_src,
            models_dir / "paper-set-catalogue.json",
            label="paper-set-catalogue.json",
        )
        manifest["data"]["catalogue"] = {
            "path": "assets/models/paper-set-catalogue.json",
            "bytes": cat_size,
            "sha256": cat_sha,
        }
        for task in ("code", "symbol"):
            meta_src = set_dir / f"{task}.json"
            if not meta_src.is_file():
                raise FileNotFoundError(f"Missing set model metadata: {meta_src}")
            meta = json.loads(meta_src.read_text(encoding="utf-8"))
            if not meta.get("catalogue_sha256") or meta["catalogue_sha256"] != cat_sha:
                raise ValueError(f"{task}.json catalogue_sha256 missing or mismatched with paper-set-catalogue.json")
            m_size, m_sha = _copy_verified(
                set_dir / f"{task}.onnx", models_dir / f"{task}.onnx",
                expected_sha=meta.get("sha256") or None, label=f"{task}.onnx",
            )
            meta_size, meta_sha = _copy_verified(meta_src, models_dir / f"{task}.json", label=f"{task}.json")
            manifest["models"][task] = {
                "path": f"assets/models/{task}.onnx", "bytes": m_size, "sha256": m_sha,
                "meta_path": f"assets/models/{task}.json", "meta_bytes": meta_size, "meta_sha256": meta_sha,
            }
        total_model_bytes = sum(entry["bytes"] for entry in manifest["models"].values())
        log(f"Verified & copied 6 ONNX models ({total_model_bytes / (1024 * 1024):.2f} MiB raw)")

        if ort_cdn_base is None:
            ort_files = bundle_ort_files(out_dir, data_dir, ort_version=ort_version, verify_pins=verify_pins)
            manifest["ort"] = {
                "version": ort_version, "self_hosted": True, "files": ort_files,
                "wasm_esm_url": "./assets/ort/ort.wasm.min.mjs", "wasm_base": "./assets/ort/",
            }
            total_ort_bytes = sum(entry["bytes"] for entry in ort_files.values())
            log(f"Bundled self-hosted onnxruntime-web {ort_version} WASM ({total_ort_bytes / (1024 * 1024):.2f} MiB)")

    manifest["build_id"] = _compute_build_id(out_dir, static_files, camera_files, manifest, icon_files=icon_files)
    _write_json(assets_dir / "manifest.json", manifest)
    expected = {Path(p).as_posix() for p in (*static_files, *camera_files, *icon_files)} | {"assets/manifest.json"}
    for section in (manifest.get("data"), manifest.get("models"), manifest.get("ort", {}).get("files")):
        for entry in (section or {}).values():
            if isinstance(entry, dict):
                for k in ("path", "meta_path"):
                    if entry.get(k):
                        expected.add(Path(entry[k]).as_posix())
    for item in list(out_dir.rglob("*")):
        if item.is_file() and item.relative_to(out_dir).as_posix() not in expected:
            item.unlink(missing_ok=True)
    log(f"Wrote {assets_dir / 'manifest.json'} (build {manifest['build_id']})")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "scanner-pwa",
                        help="Output directory ready for Cloudflare Pages (default: dist/scanner-pwa)")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "decklab" / "data",
                        help="Deck Lab data directory with scryfall/, scan-model/, set-model/ (default: decklab/data)")
    parser.add_argument("--skip-models", action="store_true",
                        help="Copy static PWA files and write a manifest stub without requiring ONNX models")
    parser.add_argument("--no-verify-pins", action="store_true",
                        help="Skip upstream SHA-256 pin verification for artwork/PP-OCR models (for custom/test bundles)")
    parser.add_argument("--ort-version", default=DEFAULT_ORT_VERSION,
                        help=f"Pinned onnxruntime-web version (default: {DEFAULT_ORT_VERSION})")
    parser.add_argument("--ort-cdn-base", default=None,
                        help="Override onnxruntime-web CDN/local dist base URL (must serve COEP-compatible assets)")
    args = parser.parse_args(argv)
    try:
        build_bundle(
            args.out,
            args.data_dir,
            skip_models=args.skip_models,
            verify_pins=not args.no_verify_pins,
            ort_version=args.ort_version,
            ort_cdn_base=args.ort_cdn_base,
        )
    except (OSError, ValueError) as error:
        print(f"Scanner PWA asset build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
