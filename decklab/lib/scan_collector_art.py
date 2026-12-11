"""Corroborate the literal collector line with the leading front-art match."""

from . import scan, scan_collector_line_match, scan_printing_review


def candidate(answer, visual):
    """A review-grade visual hit can nominate a name for checking against the physical footer."""
    name = visual.get("top_name")
    read = answer["read"]
    if (visual.get("confidence") != "review" or not visual.get("corners")
            or not name or not visual.get("top_illustration_id")
            or (visual.get("names") or [])[:1] != [name]
            or read.get("name") not in (None, name)
            or any(answer.get(k) for k in ("name_conflict", "collector_conflict", "frame_conflict"))
            or read.get("language_conflict")
            or any(len(read.get(k, ())) > 1 for k in ("sets", "numbers"))):
        return None
    if any(p["how"] != "name" and p["canonical_name"] != name for p in answer["proposals"]):
        return None
    return name


def native_fields(read, lines):
    """Require adjacent collector rows in this exposure's text, before catalogue corrections."""
    raw = scan.read_lines(lines)
    if (not raw.get("set_near_number") or not raw.get("language")
            or raw.get("language_conflict") or read.get("language_conflict")
            or any(raw[k] != read.get(k) for k in ("sets", "numbers", "language"))):
        return {}
    code, number, language = raw["sets"][0].lower(), raw["numbers"][0], raw["language"]
    # Whole-card OCR tolerates common glyph confusions. An artwork candidate
    # needs both physical fields literally visible before it can earn a name.
    pairs, _, numbers, clipped = scan_collector_line_match._observations(
        lines, {code.upper()}, {}, max_gap=1)
    if pairs != {(code, language, number)} or numbers != {number} or number in clipped:
        return {}
    fields = {"set": code, "number": number, "language": language}
    # A star and dot can disagree even when both lines repeat the same code
    # and language. Keep that uncertainty when the pair corroborates the art.
    if raw.get("foil_conflict"):
        fields["foil_conflict"] = True
    return fields


def matches(name, visual, fields, paper, registry):
    """A direct catalogue row must show the actual printed pair and the observed illustration.

    'paper' contains all paper printings of the named card. This establishes the
    name only. The caller retains every compatible edition, including stamped copies.
    """
    key = fields.get("set"), fields.get("number")
    front = visual.get("top_illustration_id")
    printing = paper.get(key)
    return bool(front and visual.get("top_name") == name and printing
                and printing.get("illustration_id") == front
                and scan_printing_review._matches_footer(key, fields, registry))
