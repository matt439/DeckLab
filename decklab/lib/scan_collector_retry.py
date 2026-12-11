"""Recover a literal edition from a localized collector panel on an unresolved burst."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (scan, scan_burst, scan_capture_printing, scan_collector_images, scan_collector_line,
               scan_focus, scan_printing_footer, scan_printing_review, scan_set_model, scan_trace)


def _unresolved(answer):
    read = answer["read"]
    if (answer.get("name_conflict") or answer.get("frame_conflict") or answer.get("collector_conflict")
            or not read["name_exact"] or read.get("foil_conflict") or read.get("language_conflict")
            or len(read["sets"]) > 1 or len(read["numbers"]) > 1):
        return False
    if any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"]):
        return False
    return not (read["sets"] and read["numbers"] and scan_burst._editions(answer))


def _peer_compatible(answer, name):
    read = answer["read"]
    if (answer.get("name_conflict") or answer.get("frame_conflict") or answer.get("collector_conflict")
            or read.get("foil_conflict") or read.get("language_conflict")
            or len(read["sets"]) > 1 or len(read["numbers"]) > 1):
        return False
    if any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"]):
        return False
    if read["sets"] and read["numbers"] and scan_burst._editions(answer):
        return False
    if read["name"] not in (None, name) or (scan_burst._names(answer) - {name}):
        return False
    return not any(p["canonical_name"] != name and p["how"] != "name" for p in answer["proposals"])


def _observe(image, codes):
    with TemporaryDirectory(prefix="decklab-collector-retry-") as tmp:
        path = Path(tmp) / "panel.png"
        image.save(path, "PNG", compress_level=1)
        lines = scan_printing_footer._lines(path)
    return scan.read_footer([line[:200] for line in lines[:60]], codes)


def _merge_optional(read, opt_lines, codes, registry):
    """Merge compatible optional PP-OCRv5 lines into the localized panel read, or return None on conflict."""
    if not opt_lines:
        return read
    opt = scan.read_footer([line[:200] for line in opt_lines[:60]], codes)
    if (len(opt["numbers"]) > 1 or len(opt["sets"]) > 1 or opt.get("language_conflict")
            or (opt["language"] and read["language"] and opt["language"] != read["language"])
            or (opt["numbers"] and read["numbers"] and opt["numbers"] != read["numbers"])):
        return None
    merged = dict(read)
    if not merged["numbers"] and opt["numbers"]:
        merged["numbers"] = list(opt["numbers"])
    if not merged["language"] and opt["language"]:
        merged["language"] = opt["language"]
    if opt["sets"]:
        if not merged["sets"]:
            merged["sets"] = list(opt["sets"])
        else:
            t_set, o_set = merged["sets"][0].lower(), opt["sets"][0].lower()
            if t_set != o_set:
                if (t_set.upper() in codes) != (o_set.upper() in codes) and o_set in scan._set_variants(t_set):
                    known, other = (t_set, o_set) if t_set.upper() in codes else (o_set, t_set)
                    if scan.known_set_code(other, registry):
                        return None
                    merged["sets"] = [known.upper()]
                else:
                    return None
    if len(merged["sets"]) == 1 and len(merged["numbers"]) == 1 and (
            read.get("set_near_number") or opt.get("set_near_number") or len(opt_lines) == 2):
        merged["set_near_number"] = True
    return merged


def recover(photos, primary, alternate, original, *, denoise=False):
    """Keep name and finish decisions on genuine frames. A derived crop is never a third witness."""
    lines, chosen = original
    answers = (primary[1], alternate[1])
    if not _unresolved(chosen):
        return original
    name = chosen["read"]["name"]
    if not name or not all(_peer_compatible(a, name) for a in answers):
        return original
    outlines = [a.get("collector_outline") or a.get("visual", {}).get("corners") or
                scan_focus.guide_corners(p, allow_clipped=True) for p, a in zip(photos, answers)]
    if not any(outlines):
        return original

    originals = {source: scan_capture_printing._literal(a["read"])
                 for source, a in zip(("primary", "alternate"), answers)}
    languages = {a["read"]["language"] for a in answers if a["read"]["language"]}
    complete = None
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return original
    registry = scan_set_model.catalogue()
    codes = scan_printing_footer._codes(paper.values(), registry)

    def possible(fields):
        if not fields:
            return set()
        found = {key for key in paper if scan_printing_review._matches_footer(key, fields, registry)}
        if not found and "set" in fields:
            code = fields["set"]
            if code.upper() not in codes and not scan.known_set_code(code, registry):
                variants = [v for v in scan._set_variants(code)[1:] if v.upper() in codes]
                if len(variants) == 1:
                    found = {key for key in paper if scan_printing_review._matches_footer(
                        key, {**fields, "set": variants[0]}, registry)}
        return found

    def corroborated():
        matches = possible(complete)
        # Each genuine exposure needs a literal detail distinguishing this edition (or its
        # shared-footer family) from every other printing. The composite is never a witness.
        return matches if matches and all(possible(f) == matches for f in originals.values()) else set()

    def accepted(matches):
        code = complete["set"]
        if code.upper() not in codes and not scan.known_set_code(code, registry):
            variants = [v for v in scan._set_variants(code)[1:] if v.upper() in codes]
            if len(variants) == 1:
                code = variants[0]
        updated = dict(chosen["read"], sets=[code.upper()], numbers=[complete["number"]],
                       language=next(iter(languages), ""), finish_confirmed=False, finish_mark_near_number=False)
        choices = [scan._proposal(p, name, "name and number", updated) for key, p in paper.items() if key in matches]
        answer = dict(chosen, read=updated, proposals=choices, message=scan._message(updated, name, choices))
        if any(scan_burst._rival_footer(answer, raw) for raw in (primary, alternate)):
            return dispute(complete_source)
        scan_trace.event("collector-retry", source=complete_source, outcome="corroborated-edition",
                         set=code, number=complete["number"])
        return lines, scan_capture_printing.check_reprints(answer)

    def dispute(source):
        scan_trace.event("collector-retry", source=source, outcome="conflicting-originals")
        review = scan_burst._disputed(*answers)
        if not review.get("agreed_name"):
            review["agreed_name"] = name
        return lines, dict(review, collector_conflict=True, selected_frame=chosen["selected_frame"])

    try:
        sampled = set()
        complete_source = None
        source_map = {"primary": (photos[0], outlines[0]), "alternate": (photos[1], outlines[1])}
        with closing(scan_collector_images.panels(photos, outlines, denoise=denoise)) as crops:
            for source, image in crops:
                with image as panel:
                    scan_trace.event("collector-retry", source=source, outcome="read-panel")
                    read = _observe(panel, codes)
                if source in source_map:
                    src_photo, src_outline = source_map[source]
                    opt_lines = scan_collector_line._optional_lines(src_photo, src_outline)
                    merged = _merge_optional(read, opt_lines, codes, registry)
                    if merged is None:
                        return dispute(source)
                    read = merged
                literal = scan_capture_printing._literal(read)
                # A different number, code or language on a raw panel may mean the
                # camera saw a new copy. A failed composite cannot displace a raw read.
                if (len(read["numbers"]) > 1 or len(read["sets"]) > 1 or read.get("language_conflict")
                        or (read["language"] and languages and read["language"] not in languages)
                        or any(fields[k] != v for fields in originals.values()
                               for k, v in literal.items() if k in fields)):
                    if source != "denoised":
                        return dispute(source)
                    scan_trace.event("collector-retry", source=source, outcome="disagrees-with-original")
                    break
                if source != "denoised":
                    sampled.add(source)
                    originals[source].update(literal)
                    if read["language"]:
                        languages.add(read["language"])
                if read.get("set_near_number"):
                    # Both adjacent rows, including a recognized language, were
                    # actually read together. Never complete one from the catalogue.
                    complete = literal
                    complete_source = source
                # Always inspect the other available genuine panel before accepting.
                # Its number can reveal a swap even when its whole-card OCR missed a digit.
                if len(sampled) == 2 and (matches := corroborated()):
                    return accepted(matches)
                scan_trace.event("collector-retry", source=source, outcome="unresolved")
                if len(sampled) == 2:
                    first, second = (possible(fields) for fields in originals.values())
                    if not first or first != second:
                        break  # No common distinguishing raw evidence a fused read could corroborate.
        if len(sampled) == 1 and (matches := corroborated()):
            return accepted(matches)
    except (OSError, scan.OcrUnavailable):
        scan_trace.event("collector-retry", outcome="unavailable")
    return original
