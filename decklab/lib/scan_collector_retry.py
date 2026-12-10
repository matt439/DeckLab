"""Recover a literal edition from a localized collector panel on an unresolved burst."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (scan, scan_burst, scan_capture_printing, scan_collector_images, scan_printing_footer,
               scan_printing_review, scan_set_model, scan_trace)


def _unresolved(answer):
    read = answer["read"]
    if (answer.get("name_conflict") or answer.get("frame_conflict") or answer.get("collector_conflict")
            or not read["name_exact"] or read.get("foil_conflict") or read.get("language_conflict")
            or len(read["sets"]) > 1 or len(read["numbers"]) > 1):
        return False
    if any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"]):
        return False
    return not (read["sets"] and read["numbers"] and scan_burst._editions(answer))


def _observe(image, codes):
    with TemporaryDirectory(prefix="decklab-collector-retry-") as tmp:
        path = Path(tmp) / "panel.png"
        image.save(path, "PNG", compress_level=1)
        lines = scan_printing_footer._lines(path)
    return scan.read_footer([line[:200] for line in lines[:60]], codes)


def recover(photos, primary, alternate, original, *, denoise=False):
    """Keep name and finish decisions on genuine frames. A derived crop is never a third witness."""
    lines, chosen = original
    answers = (primary[1], alternate[1])
    if not all(_unresolved(a) for a in (*answers, chosen)):
        return original
    name = chosen["read"]["name"]
    if not name or any(a["read"]["name"] != name or scan_burst._names(a) != {name}
                       or any(p["canonical_name"] != name and p["how"] != "name" for p in a["proposals"])
                       for a in answers):
        return original
    outlines = [a.get("collector_outline") or a.get("visual", {}).get("corners") for a in answers]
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
        return {key for key in paper if scan_printing_review._matches_footer(key, fields, registry)} if fields else set()

    def corroborated():
        matches = possible(complete)
        # Each genuine exposure needs a literal detail distinguishing this edition (or its
        # shared-footer family) from every other printing. The composite is never a witness.
        return matches if matches and all(possible(f) == matches for f in originals.values()) else set()

    def accepted(matches):
        updated = dict(chosen["read"], sets=[complete["set"].upper()], numbers=[complete["number"]],
                       language=next(iter(languages), ""), finish_confirmed=False, finish_mark_near_number=False)
        choices = [scan._proposal(p, name, "name and number", updated) for key, p in paper.items() if key in matches]
        answer = dict(chosen, read=updated, proposals=choices, message=scan._message(updated, name, choices))
        if any(scan_burst._rival_footer(answer, raw) for raw in (primary, alternate)):
            return dispute(complete_source)
        scan_trace.event("collector-retry", source=complete_source, outcome="corroborated-edition",
                         set=complete["set"], number=complete["number"])
        return lines, scan_capture_printing.check_reprints(answer)

    def dispute(source):
        scan_trace.event("collector-retry", source=source, outcome="conflicting-originals")
        review = scan_burst._disputed(*answers)
        return lines, dict(review, collector_conflict=True, selected_frame=chosen["selected_frame"])

    try:
        sampled = set()
        complete_source = None
        with closing(scan_collector_images.panels(photos, outlines, denoise=denoise)) as crops:
            for source, image in crops:
                with image as panel:
                    scan_trace.event("collector-retry", source=source, outcome="read-panel")
                    read = _observe(panel, codes)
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
