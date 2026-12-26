"""Render synthetic type-line symbols from a local Keyrune CSS/font pair.

The catalog codes identify visual families for training. The mark on a reprint
can belong to an earlier edition, and some card treatments omit the symbol.
"""
from collections import defaultdict
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


SET_TYPES = {"core", "expansion", "masters", "commander", "draft_innovation", "duel_deck",
             "planechase", "archenemy", "premium_deck", "from_the_vault", "spellbook"}
# Early core-set catalog icons do not appear on the corresponding English cards.
# The other products reproduce earlier printings or have no dependable single mark.
EXCLUDED = {"lea", "leb", "2ed", "3ed", "4ed", "4bb", "fbb", "sum", "5ed", "ced", "cei",
            "chr", "bchr", "ren", "rin", "mb1", "mb2", "mbc", "plst", "dbl", "h1r", "h2r",
            "slx", "tsb"}
BLACK_MARKS = {"arn", "atq", "leg", "drk", "fem", "hml", "ice", "all", "mir",
               "vis", "wth", "tmp", "sth"}
_BASE_SELECTOR = re.compile(r"\.ss-([a-z0-9]+)::?before", re.IGNORECASE)
_CONTENT = re.compile(r"""\bcontent\s*:\s*["']\\([\da-fA-F]{1,6})\s*["']""")


def symbol_codes(bulk_path):
    """Catalog candidates from Deck Lab's default_cards JSONL, optionally gzip-compressed."""
    source = Path(bulk_path)
    reader = gzip.open if source.suffix == ".gz" else open
    codes = set()
    with reader(source, "rt", encoding="utf-8") as rows:
        for line in rows:
            if not line.strip():
                continue
            row = json.loads(line)
            code = row.get("set", "").lower()
            if (code and code not in EXCLUDED and row.get("set_type") in SET_TYPES
                    and "paper" in row.get("games", ()) and not row.get("digital")
                    and row.get("lang") == "en" and not row.get("oversized")):
                codes.add(code)
    return codes


def _base_glyphs(css):
    """Read base selectors only. Keyrune's optional border and duo layers reuse the code."""
    clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    glyphs = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]+)\}", clean):
        content = _CONTENT.search(body)
        if not content:
            continue
        point = int(content[1], 16)
        if point > 0x10FFFF or 0xD800 <= point <= 0xDFFF:
            continue
        for selector in selectors.split(","):
            match = _BASE_SELECTOR.fullmatch(selector.strip())
            if match:
                glyphs[match[1].lower()] = point
    return glyphs


@lru_cache(maxsize=2)
def _font(path):
    return ImageFont.truetype(str(path), 128)


@lru_cache(maxsize=1024)
def _mark(font_path, point):
    mask = _font(font_path).getmask(chr(point), mode="L")
    if not mask.getbbox():
        return None
    return Image.frombytes("L", mask.size, bytes(mask)).crop(mask.getbbox())


def load_symbols(css_path, font_path, codes, *, admitted=False):
    """Map each printable shape to its sorted code aliases; omit blank and missing glyphs."""
    font_path = Path(font_path)
    if not font_path.is_file():
        raise ValueError(f"Symbol font is missing: {font_path}")
    wanted = {code.lower() for code in codes}
    if not admitted:
        wanted -= EXCLUDED
    groups = defaultdict(list)
    missing = _mark(font_path, 0x10FFFF)
    missing_shape = (missing.size, missing.tobytes()) if missing is not None else None
    for code, point in _base_glyphs(Path(css_path).read_text(encoding="utf-8-sig")).items():
        if code in wanted:
            glyph = _mark(font_path, point)
            if glyph is not None:
                shape = glyph.size, glyph.tobytes()
                if shape != missing_shape:
                    groups[shape].append((point, code))
    return {f"{min(entries)[0]:04x}": tuple(sorted(code for _, code in entries))
            for entries in sorted(groups.values(), key=min)}


def attach_symbol_assets(registry, css_path, font_path, icon_dir=None, *, fetch=False):
    """Resolve visible families and catalogue-only silhouettes without granting the latter votes."""
    from scripts.set_models.set_symbol_icon_assets import ICON_DIR, icon_key, prepare_icons
    directory = Path(icon_dir or ICON_DIR)
    entries = registry["sets"]
    families = {family for row in entries.values() for family in row["symbol"]["families"]}
    css_codes = _base_glyphs(Path(css_path).read_text(encoding="utf-8-sig"))
    by_name = {name: label for label, names in load_symbols(css_path, font_path, css_codes, admitted=True).items()
               for name in names}
    # Some official set IDs differ from Keyrune's spelling for the very same
    # catalog icon (e.g. Duel Decks Anthology and its original Duel Decks).
    grouped = defaultdict(list)
    for code, row in entries.items():
        if row.get("icon_svg_uri"):
            grouped[icon_key(row["icon_svg_uri"])].append(code)
    drawings, pending = {}, {}
    for key, affiliates in sorted(grouped.items()):
        affiliates.sort()
        uri = entries[affiliates[0]]["icon_svg_uri"]
        physical = sorted(families.intersection(affiliates))
        if key == "default" or (key in {"star", "planeswalker"} and not physical):
            drawings[key] = {"kind": "generic", "label": None}
            continue
        if not physical and all(entries[code]["symbol"]["status"] == "unmarked" for code in affiliates):
            drawings[key] = {"kind": "unprinted", "label": None}
            continue
        # Prefer the exact icon stem. Where there is no exact match, editions
        # pointing to this same official SVG may supply an established glyph.
        names = [name for name in physical if name in by_name]
        if not names and key not in {"star", "planeswalker"}:
            names = [name for name in affiliates if name in by_name]
        name = key if key in by_name else (names[0] if len({by_name[n] for n in names}) == 1 else None)
        if name:
            drawings[key] = {"kind": "keyrune", "label": by_name[name], "source_code": name}
        else:
            pending[key] = uri
    if fetch:
        records = prepare_icons(pending.values(), directory)
    else:
        records = {}
        for uri in set(pending.values()):
            key = icon_key(uri)
            record_path = directory / "sources" / f"icon-{key}.json"
            if record_path.is_file():
                rec = json.loads(record_path.read_text(encoding="utf8"))
                if rec.get("label") and rec["uri"] == uri:
                    records[key] = rec
    for key, uri in pending.items():
        record = records.get(key)
        if record:
            drawings[key] = {"kind": "scryfall-svg", "label": record["label"], "uri": uri,
                             "source_sha256": record["source_sha256"], "mask_sha256": record["mask_sha256"]}
        else:
            drawings[key] = {"kind": "unavailable", "label": None, "uri": uri}
    registry["catalogue_icons"] = {key: {**record, "sets": grouped[key]} for key, record in sorted(drawings.items())}
    resolved = {}
    for family in sorted(families):
        uri = entries.get(family, {}).get("icon_svg_uri")
        # Some paper marks are visually established despite sharing a generic
        # product icon (e.g. SLX explicitly prints the Secret Lair star).
        if uri and drawings[icon_key(uri)].get("label"):
            resolved[family] = drawings[icon_key(uri)].copy()
        elif family in by_name:
            resolved[family] = {"kind": "keyrune", "label": by_name[family], "source_code": family}
        else:
            resolved[family] = {"kind": "unavailable", "label": None}
    registry["symbol_assets"] = dict(sorted(resolved.items()))


def load_registry_symbols(registry, css_path, font_path, icon_dir=None):
    """Return each visible model label with all catalog editions compatible with that mark."""
    if "symbol_assets" not in registry:
        registry = registry.copy()
        attach_symbol_assets(registry, css_path, font_path, icon_dir)
    groups = defaultdict(set)
    for record in registry.get("catalogue_icons", {}).values():
        if record.get("label"):
            groups[record["label"]]  # A recognizable catalogue-only shape has no physical aliases.
    for code, row in registry["sets"].items():
        for family in row["symbol"]["families"]:
            label = registry["symbol_assets"].get(family, {}).get("label")
            if label:
                groups[label].add(code)
    return {label: tuple(sorted(codes)) for label, codes in sorted(groups.items())}


def symbol_mask(label, font_path, icon_dir=None):
    if label.startswith("svg-"):
        from scripts.set_models.set_symbol_icon_assets import ICON_DIR, load_icon_mask
        return load_icon_mask(label, Path(icon_dir or ICON_DIR))
    return _mark(Path(font_path), int(label, 16))


_BACKGROUNDS = {
    "train": ((228, 221, 200), (193, 207, 209), (198, 211, 183), (221, 193, 170), (188, 186, 183)),
    "validation": ((207, 208, 196), (198, 198, 211), (212, 201, 166), (180, 197, 186)),
}
_INKS = (
    ((24, 23, 22), (42, 41, 40)),      # common
    ((92, 100, 104), (217, 225, 225)),  # uncommon
    ((143, 106, 45), (243, 217, 140)),  # rare
    ((150, 60, 30), (240, 157, 77)),    # mythic
)
_GRADIENT = Image.linear_gradient("L")


def render_symbol(glyph_id, font_path, rng, split, *, codes=(), icon_dir=None):
    """Create a 160 x 96 RGB patch. The caller owns the RNG and applies camera damage."""
    background = rng.choice(_BACKGROUNDS[split])
    patch = Image.new("RGB", (160, 96), background)
    draw = ImageDraw.Draw(patch)
    rim = tuple(max(0, channel - rng.randint(20, 45)) for channel in background)
    # Keep rim lines strictly outside _ink()'s (0, 8, 160, 88) interior crop.
    for base_y, y_lo, y_hi in ((rng.randint(0, 3), 0, 5), (rng.randint(92, 95), 90, 95)):
        end_y = max(y_lo, min(y_hi, base_y + rng.randint(-2, 2)))
        draw.line((0, base_y, 159, end_y), fill=rim, width=rng.randint(1, 2))
    if glyph_id is None:
        return patch

    mark = symbol_mask(glyph_id, font_path, icon_dir)
    if mark is None:
        raise ValueError(f"Empty symbol glyph U+{glyph_id}")
    width, height = rng.randint(74, 97), rng.randint(41, 65)
    mask = ImageOps.contain(mark, (width, height), method=Image.Resampling.LANCZOS)
    x = (160 - mask.width) // 2 + rng.randint(-6, 6)
    y = (96 - mask.height) // 2 + rng.randint(-5, 5)
    alpha = Image.new("L", patch.size)
    alpha.paste(mask, (x, y))
    dark, light = _INKS[0] if codes and set(codes) <= BLACK_MARKS else rng.choice(_INKS)
    outline = (224, 219, 205) if dark == _INKS[0][0] else (38, 34, 29)
    patch.paste(outline, mask=alpha.filter(ImageFilter.MaxFilter(3)))

    # Hold out both paper tints and gradient angles across the two synthetic splits.
    angle = rng.uniform(-32, 10) if split == "train" else rng.uniform(15, 45)
    band = _GRADIENT.rotate(angle, resample=Image.Resampling.BILINEAR)
    band = band.crop((40, 40, 216, 216)).resize(mask.size, Image.Resampling.BILINEAR)
    ink = ImageOps.colorize(band, dark, light)
    patch.paste(ink, (x, y), mask)
    return patch
