"""Multi-format MTG decklist exporter (ManaBox, Moxfield, Archidekt, Arena, Forge).

Zero-DB module: operates directly on parsed section dicts of DeckLine or dict rows.
"""
import re

from decklab.lib import decks


EXPORT_FORMATS = ("manabox", "moxfield", "archidekt", "arena", "forge")

_SECTION_MAP = {
    "commander": "Commander",
    "companion": "Companion",
    "deck": "Deck",
    "main": "Deck",
    "mainboard": "Deck",
    "sideboard": "Sideboard",
    "considering": "Considering",
    "maybeboard": "Considering",
}
_FINISH_MARKER = {"foil": " *F*", "etched": " *E*"}
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(title):
    cleaned = _SLUG_RE.sub("-", str(title or "").strip().lower()).strip("-")
    return cleaned[:64] or "deck"


def _clean_title(title):
    cleaned = " ".join(_CONTROL_RE.sub(" ", str(title or "")).split())
    return cleaned[:120] or "Deck"


def _norm_finish(value):
    if isinstance(value, bool):
        return "foil" if value else "nonfoil"
    word = str(value or "").strip().lower().replace("_", " ").replace("-", " ")
    if word in ("foil", "true", "f"):
        return "foil"
    if word in ("etched", "etched foil", "foil etched", "e"):
        return "etched"
    return "nonfoil"


def _clean_field(value):
    return " ".join(_CONTROL_RE.sub(" ", str(value or "")).split())


def _norm_line(item):
    if isinstance(item, dict):
        qty = int(item.get("quantity") if item.get("quantity") is not None else item.get("qty", 1))
        name = _clean_field(item.get("name"))
        set_code = item.get("set") or item.get("set_code") or None
        number = item.get("number") or item.get("collector_number") or None
        finish = _norm_finish(item.get("finish") if item.get("finish") is not None else item.get("foil"))
        category = item.get("category") or None
    else:
        qty = int(getattr(item, "quantity", 1))
        name = _clean_field(getattr(item, "name", ""))
        set_code = getattr(item, "set", None) or getattr(item, "set_code", None) or None
        number = getattr(item, "number", None) or getattr(item, "collector_number", None) or None
        finish = _norm_finish(getattr(item, "finish", "nonfoil"))
        category = getattr(item, "category", None) or None
    if qty < 1 or not name:
        return None
    set_code = _clean_field(set_code).lower() or None if set_code else None
    number = _clean_field(number) or None if number else None
    category = _clean_field(category) or None if category else None
    return decks.DeckLine(qty, name, set_code, number, finish, category)


def _norm_sections(sections):
    out = {name: [] for name in ("Commander", "Companion", "Deck", "Sideboard", "Considering")}
    for raw_key, lines in (sections or {}).items():
        canon = _SECTION_MAP.get(str(raw_key).strip().lower())
        if not canon or not lines:
            continue
        for item in lines:
            line = _norm_line(item)
            if line is not None:
                out[canon].append(line)
    return out


def _printing_suffix(line, *, upper=True):
    if not line.set:
        return ""
    code = line.set.upper() if upper else line.set.lower()
    if line.number:
        return f" ({code}) {line.number}"
    return f" ({code})"


def _export_manabox(sections):
    headers = (
        ("Commander", "// COMMANDER"),
        ("Companion", "// COMPANION"),
        ("Deck", "// MAINBOARD"),
        ("Sideboard", "// SIDEBOARD"),
        ("Considering", "// MAYBEBOARD"),
    )
    blocks = []
    for key, label in headers:
        lines = sections[key]
        if not lines:
            continue
        formatted = [
            f"{line.quantity} {line.name}{_printing_suffix(line, upper=True)}{_FINISH_MARKER.get(line.finish, '')}"
            for line in lines
        ]
        blocks.append("\n".join([label, *formatted]))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _export_moxfield(sections):
    def fmt_line(line):
        text = f"{line.quantity} {line.name}{_printing_suffix(line, upper=True)}{_FINISH_MARKER.get(line.finish, '')}"
        if line.category:
            try:
                tag = decks.clean_category(line.category)
            except ValueError:
                tag = None
            if tag:
                text += f" #{tag}"
        return text

    blocks = []
    has_lead = bool(sections["Commander"] or sections["Companion"])
    if sections["Commander"]:
        blocks.append("\n".join(["COMMANDER:", *(fmt_line(l) for l in sections["Commander"])]))
    if sections["Companion"]:
        blocks.append("\n".join(["COMPANION:", *(fmt_line(l) for l in sections["Companion"])]))
    if sections["Deck"]:
        deck_lines = [fmt_line(l) for l in sections["Deck"]]
        if has_lead:
            blocks.append("\n".join(["Deck", *deck_lines]))
        else:
            blocks.append("\n".join(deck_lines))
    if sections["Sideboard"]:
        blocks.append("\n".join(["SIDEBOARD:", *(fmt_line(l) for l in sections["Sideboard"])]))
    if sections["Considering"]:
        blocks.append("\n".join(["MAYBEBOARD:", *(fmt_line(l) for l in sections["Considering"])]))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _export_archidekt(sections):
    zone_prefix = {
        "Commander": "Commander{top}",
        "Companion": "Companion",
        "Deck": None,
        "Sideboard": "Sideboard",
        "Considering": "Maybeboard",
    }
    rows = []
    for key in ("Commander", "Companion", "Deck", "Sideboard", "Considering"):
        prefix = zone_prefix[key]
        for line in sections[key]:
            cats = []
            if prefix:
                cats.append(prefix)
            if line.category:
                cleaned = re.sub(r"[\[\]{},]+", " ", line.category).strip()
                cleaned = " ".join(cleaned.split())
                if cleaned and cleaned.lower() not in {"commander", "companion", "sideboard", "maybeboard"}:
                    cats.append(cleaned)
            cat_part = f" [{','.join(cats)}]" if cats else ""
            finish_part = _FINISH_MARKER.get(line.finish, "")
            # Archidekt uses lowercase set codes when paired with collector numbers.
            set_part = _printing_suffix(line, upper=not bool(line.number))
            rows.append(f"{line.quantity}x {line.name}{set_part}{cat_part}{finish_part}")
    return "\n".join(rows) + ("\n" if rows else "")


def _export_arena(sections):
    blocks = []
    for key in ("Commander", "Companion", "Deck", "Sideboard"):
        lines = sections[key]
        if not lines:
            continue
        formatted = [f"{line.quantity} {line.name}{_printing_suffix(line, upper=True)}" for line in lines]
        blocks.append("\n".join([key, *formatted]))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _forge_name(name):
    return name.split(" // ", 1)[0].strip()


def _merge_forge(lines):
    counts = {}
    for line in lines:
        name = _forge_name(line.name)
        counts[name] = counts.get(name, 0) + line.quantity
    return [f"{qty} {name}" for name, qty in counts.items()]


def _export_forge(sections, title=None):
    parts = [f"[metadata]\nName={_clean_title(title)}"]
    if sections["Commander"]:
        parts.append("\n".join(["[Commander]", *_merge_forge(sections["Commander"])]))
    if sections["Deck"] or not (sections["Commander"] or sections["Sideboard"] or sections["Companion"]):
        main_lines = _merge_forge(sections["Deck"])
        parts.append("\n".join(["[Main]", *main_lines]))
    side_lines = [*sections["Sideboard"], *sections["Companion"]]
    if side_lines:
        parts.append("\n".join(["[Sideboard]", *_merge_forge(side_lines)]))
    return "\n".join(parts) + "\n"


def export_deck(sections, fmt, title=None):
    """Export deck sections to manabox, moxfield, archidekt, arena, or forge (.dck).

    Returns {"filename": str, "mime": "text/plain; charset=utf-8", "content": str}.
    """
    fmt_key = str(fmt or "").strip().lower()
    if fmt_key not in EXPORT_FORMATS:
        raise ValueError(f"Unsupported export format {fmt!r}; expected one of {EXPORT_FORMATS}")
    normalized = _norm_sections(sections)
    slug = _slug(title)
    if fmt_key == "manabox":
        content = _export_manabox(normalized)
        filename = f"{slug}-manabox.txt"
    elif fmt_key == "moxfield":
        content = _export_moxfield(normalized)
        filename = f"{slug}-moxfield.txt"
    elif fmt_key == "archidekt":
        content = _export_archidekt(normalized)
        filename = f"{slug}-archidekt.txt"
    elif fmt_key == "arena":
        content = _export_arena(normalized)
        filename = f"{slug}-arena.txt"
    else:
        content = _export_forge(normalized, title=title)
        filename = f"{slug}.dck"
    return {
        "filename": filename,
        "mime": "text/plain; charset=utf-8",
        "content": content,
    }
