"""ONNX protobuf metadata parser and compact lookup exporters for Deck Lab Scanner PWA."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata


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
            if not isinstance(entry, dict) or entry.get("digital", False):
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
