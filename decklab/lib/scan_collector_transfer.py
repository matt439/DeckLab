"""Recover an unresolved printing from a localized collector line and the pictured card."""
from . import (scan, scan_burst, scan_capture_printing, scan_collector_art, scan_collector_fraction,
               scan_collector_line, scan_collector_line_art, scan_collector_line_match, scan_printing_review,
               scan_printing_verifier, scan_set_model, scan_trace)


def _supported_editions(answer):
    """A literal pair can identify a family, and a reference can identify one edition."""
    editions = scan_burst._editions(answer)
    if len(answer["read"]["sets"]) == len(answer["read"]["numbers"]) == 1:
        return editions
    if len(editions) == 1 and any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"]):
        return editions
    return set()


def _disputed(answer):
    return any(answer.get(flag) for flag in ("frame_conflict", "name_conflict", "collector_conflict"))


def _withhold_partial(frame):
    """A conflicting localized read must also veto a count based on the earlier number alone."""
    lines, answer = frame
    if not scan_burst._editions(answer):
        return frame
    read = dict(answer["read"], sets=[], numbers=[], set_near_number=False, finish_confirmed=False)
    return lines, dict(answer, read=read, proposals=[dict(p, how="name") for p in answer["proposals"]],
                       collector_conflict=True, message="The collector details disagree. Check the printing on this copy.")


def _merge_language_conflicts(frame, observation):
    lines, answer = frame
    merged = scan.merge_language(answer, answer["read"], observation[1]["read"], compatible=False)
    return frame if merged is answer else (lines, merged)


def _recover_frame(photo, frame, illustration_choices):
    lines, answer = frame
    read = answer["read"]
    if (_disputed(answer) or len(_supported_editions(answer)) == 1
            or len(read["sets"]) > 1 or len(read["numbers"]) > 1):
        return frame
    shared = scan_collector_line_art.resolve(photo, answer, illustration_choices)
    if shared is not answer:
        return lines, shared
    if answer.get("stamp_check"):
        return frame
    visual = answer.get("collector_visual") or answer.get("visual", {})
    names = visual.get("names", [])
    corners = visual.get("corners")
    if not names or not corners:
        return frame
    name = scan_capture_printing._known_name(dict(answer, visual=visual))
    provisional = name is None
    if provisional:
        name = scan_collector_art.candidate(answer, visual)
    if not name or name not in names:
        return frame
    if any(p["how"] != "name" and p["canonical_name"] != name for p in answer["proposals"]):
        return frame
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return frame
    registry = scan_set_model.catalogue()
    # An unmapped set can display another set's literal footer (for example,
    # a promotional printing). Counting unchanged native answers remains possible.
    if registry and any(key[0] not in registry for key in paper):
        return frame
    options = {}
    original_code = read["sets"][0].lower() if read["sets"] else None
    if provisional:
        if native := scan_collector_art.native_fields(read, lines):
            options["native"] = native
    elif (visual.get("confidence") == "strong" and visual.get("front_illustration_id")
          and not read.get("language_conflict") and (not original_code or not scan.known_set_code(original_code, registry))):
        def check_fraction(views, paper, registry):
            return scan_collector_fraction.resolve(views, name, visual, paper, registry)
        options["on_unresolved"] = check_fraction
    fields = scan_collector_line.read(photo, corners, paper, registry, **options)
    if fields.get("conflict"):
        return _withhold_partial(frame)
    if not (code := fields.get("set")) or not (number := fields.get("number")):
        return frame
    if provisional and not scan_collector_art.matches(name, visual, fields, paper, registry):
        return frame
    inferred = fields.get("set_inferred_from_fraction")
    same_damaged_word = (inferred and "on_unresolved" in options and fields.get("damaged_set_words") == [original_code])
    if read.get("language") and fields.get("language") and read["language"] != fields["language"]:
        return _withhold_partial((lines, scan.merge_language(answer, read, fields)))
    if ((original_code and original_code != code and not same_damaged_word)
            or (read["numbers"] and read["numbers"] != [number]) or number in scan_collector_line_match.clipped_totals(lines)):
        return _withhold_partial(frame)
    matches = scan_printing_verifier._compatible({"set": code, "number": number}, paper, registry)
    if (code, number) not in matches or scan_printing_verifier._inherited((code, number), code, registry):
        return _withhold_partial(frame)
    # A missing catalogue row can leave a sibling as the only match. The
    # physical source code and number must exist, and the remaining edition
    # must positively match the front. Unknown artwork cannot corroborate it.
    artwork = visual.get("front_illustration_id")
    if not artwork and visual.get("top_name") == name:
        artwork = visual.get("top_illustration_id")
    if len(matches) == 1 and not artwork:
        return frame
    if artwork and not any(paper[key].get("illustration_id") == artwork for key in matches):
        return _withhold_partial(frame)
    updated = dict(read, sets=[code.upper()], numbers=[number], set_near_number=True,
                   finish_mark_near_number=False, finish_confirmed=False)
    if options.get("native", {}).get("foil_conflict"):
        updated.update(scan.merged_finish_marks({"foil_conflict": True}))
    if not read.get("language_conflict"):
        updated["language"] = read["language"] or fields.get("language", "")
    how = "name and number" if read["name_exact"] else "art and number"
    if inferred:
        how = scan.REFERENCE_MATCH
        # The set was resolved using the artwork, a damaged word and the
        # independently published set size. Only the numerator was read literally.
        updated.update(sets=[], set_near_number=False, set_inferred_from_fraction=True)
        if same_damaged_word:
            updated["damaged_set_word"] = original_code
    proposals = [scan._proposal(printing, name, how, updated) for key, printing in paper.items() if key in matches]
    recovered = scan_capture_printing.check_reprints(dict(answer, read=updated, proposals=proposals,
                                                          message=scan._message(updated, name, proposals)))
    if inferred:
        recovered["message"] = f"Matched {name}, {code.upper()} {number}, by its artwork and printed collector fraction."
    elif len(proposals) > 1:
        recovered = scan_collector_line_art.resolve(photo, recovered, illustration_choices)
    elif how == "art and number":
        recovered["message"] = f"Matched {name}, {code.upper()} {number}, by its artwork and collector line."
    outcome = "localized-edition" if len(_supported_editions(recovered)) == 1 else "shared-footer"
    scan_trace.event("collector-line", outcome="fraction-and-artwork" if inferred else outcome, set=code, number=number)
    return lines, recovered


def recover(photos, frames, original, illustration_choices):
    """A burst can add a printing or shared-footer family when both exposures identify it."""
    if _disputed(original[1]) or len(_supported_editions(original[1])) == 1:
        return original
    first = _recover_frame(photos[0], frames[0], illustration_choices)
    if len(frames) == 1:
        return first
    original = _merge_language_conflicts(original, first)
    if _disputed(first[1]):
        return _withhold_partial(original)
    earlier = scan_burst._editions(original[1])
    left = _supported_editions(first[1])
    if not left and not earlier:
        return original
    second = _recover_frame(photos[1], frames[1], illustration_choices)
    original = _merge_language_conflicts(original, second)
    if first is frames[0] and second is frames[1]:
        return original
    right = _supported_editions(second[1])
    if left and left == right and not _disputed(second[1]):
        return scan_burst.choose(first, second)
    if _disputed(second[1]) or any(editions and editions != earlier for editions in (left, right)):
        return _withhold_partial(original)
    return original
