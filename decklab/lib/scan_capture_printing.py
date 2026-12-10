"""Resolve an uncertain whole-card scan from the collector panel on that same frame."""

from . import cards, scan, scan_focus, scan_printing_footer, scan_printing_review, scan_set_model, scan_trace, scan_visual


def _known_name(answer):
    read = answer["read"]
    visual = answer.get("visual", {})
    names = visual.get("names", [])
    if visual.get("confidence") == "strong" and len(names) == 1:
        return names[0] if read["name"] in (None, names[0]) else None
    if read["name_exact"]:
        return read["name"]
    return None


def _literal(read):
    fields = {}
    if read["sets"]:
        fields["set"] = read["sets"][0].lower()
    if read["numbers"]:
        fields["number"] = read["numbers"][0]
    return fields


def _known_code(code, paper, registry):
    return (scan.known_set_code(code, registry)
            or any(code in scan_set_model.footer_identity(key, registry)[0] for key in paper))


def _merge(previous, panel, paper, registry):
    """Return compatible observations, or None if the two reads genuinely disagree."""
    if "number" in previous and "number" in panel and previous["number"] != panel["number"]:
        return None
    merged = {**previous, **panel}
    old, new = previous.get("set"), panel.get("set")
    if not old or not new or old == new:
        return merged
    # Keep a literal printing when the other pass differs by a common glyph confusion.
    if not _known_code(new, paper, registry) and old in scan._set_variants(new) and "number" in merged:
        corrected = dict(merged, set=old)
        if any(scan_printing_review._matches_footer(key, corrected, registry) for key in paper):
            return corrected
    # A fresh, complete panel can correct a single bad letter when both
    # independently read the same number. A real alternative code stays disputed.
    if (len(panel) == 2 and previous.get("number") == panel["number"] and not _known_code(old, paper, registry)
            and len(old) == len(new) and sum(a != b for a, b in zip(old, new)) == 1
            and any(scan_printing_review._matches_footer(key, panel, registry) for key in paper)):
        return merged
    return None


def _numbered_matches(photo, name, read, paper, registry, fields, corners):
    matches = [p for key, p in paper.items() if scan_printing_review._matches_footer(key, fields, registry)]
    if matches or _known_code(fields["set"], paper, registry):
        return matches
    # A cropped O can look like D. Apply the normal whole-card OCR spelling
    # rules to the independently located panel, retaining every matching reprint.
    variants = set(scan._set_variants(fields["set"])[1:])
    possible = []
    for key, p in paper.items():
        words, _ = scan_set_model.footer_identity(key, registry)
        if variants.intersection(words) and scan_printing_review._matches_footer(key, {"number": fields["number"]}, registry):
            possible.append(p)
    if read["name_exact"] or not possible:
        return possible
    # If the illustration supplied the name, corroborate a misspelled code
    # against the actual printed marks before accepting a particular edition.
    winner = scan_printing_review.confirm_partial(photo, name, dict(read, sets=[]), corners)
    return [winner] if winner in possible else []


def _pending(answer, read, paper, *, require_choice, message):
    choices = []
    for p in answer["proposals"]:
        choice = dict(p, language=read["language"])
        if require_choice:
            choice["how"] = "name"
        key = p["set"], p["collector_number"]
        printing = paper.get(key) or cards.printing(*key)
        if printing:
            choice["finish"] = scan._finish(printing, read["foil"])
        choices.append(choice)
    return dict(answer, read=read, proposals=choices, message=message)


def refine(photo, answer):
    """Keep title, footer and any reference confirmation tied to one physical copy."""
    read = answer["read"]
    name = _known_name(answer)
    if not name or len(read["sets"]) > 1 or len(read["numbers"]) > 1:
        return answer
    previous = _literal(read)
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    finish_only = len(previous) == 2 and bool(confirmed)
    if finish_only:
        if len(confirmed) != 1 or any(read.get(k) for k in ("finish_confirmed", "foil_conflict", "language_conflict")):
            return answer
        printing = cards.printing(confirmed[0]["set"], confirmed[0]["collector_number"]) or {}
        if len(printing.get("finishes") or ()) < 2:
            return answer
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return answer
    registry = scan_set_model.catalogue()
    if finish_only:
        key = confirmed[0]["set"], confirmed[0]["collector_number"]
        if not scan_printing_review._matches_footer(key, previous, registry):
            return answer
    corners = answer.get("visual", {}).get("corners") or scan_focus.guide_corners(photo)
    if not corners and not finish_only and not answer.get("visual") and scan_visual.available():
        detection = scan_visual.identify(photo)
        corners = (detection or {}).get("corners")
    if not corners:
        scan_trace.event("printing-panel", outcome="no-outline")
        return answer
    evidence = scan_printing_footer.evidence(photo, paper.values(), corners, registry=registry, include_marks=True,
                                            first_pass_only=finish_only)
    scan_trace.event("printing-panel", outcome="conflict" if evidence.get("conflict") else "read" if evidence else "empty",
                     evidence={k: evidence[k] for k in ("set", "number", "language", "foil", "nonfoil",
                                                        "foil_conflict", "language_conflict", "finish_confirmed")
                               if k in evidence})
    panel = {key: evidence[key] for key in ("set", "number") if key in evidence}
    if finish_only:
        # An unsharpened matching panel can resolve or dispute the first OCR
        # observation. Re-reading weak punctuation on the same pixels supplies no confirmation.
        if len(panel) != 2 or not any(scan_printing_review._matches_footer(k, panel, registry) for k in paper):
            return answer
        if panel == previous:
            answer = scan.merge_language(answer, read, evidence)
            if answer["read"].get("language_conflict"):
                # An inconsistent panel cannot supply a treatment.
                if evidence.get("foil_conflict"):
                    return scan.apply_finish_marks(answer, scan.merged_finish_marks(read, evidence))
                return answer
            return scan.apply_finish_marks(answer, scan.merged_finish_marks(read, evidence))
        evidence = panel  # A different known printing can dispute the edition, but cannot supply its finish.
    fields = None if evidence.get("conflict") else _merge(previous, panel, paper, registry)
    languages = {lang for lang in (read["language"], evidence.get("language") if panel else None) if lang}
    language_conflict = read.get("language_conflict") or evidence.get("language_conflict") or len(languages) > 1
    marks = scan.merged_finish_marks(read, evidence if panel else {"foil_conflict": evidence.get("foil_conflict")})
    updated = dict(read, **marks,
                   language=next(iter(languages), "") if not language_conflict else "")
    if language_conflict:
        updated["language_conflict"] = True
    if fields is None:
        # If the panel itself yielded several incompatible values, none can seed
        # the next close-up or reference check. Keep the known card title.
        for key, column in (("set", "sets"), ("number", "numbers")):
            if evidence.get("conflict"):
                updated[column] = []
            elif key in panel:
                value = panel[key].upper() if key == "set" else panel[key]
                updated[column] = list(dict.fromkeys([*read[column], value]))
        review = _pending(answer, updated, paper, require_choice=True,
                          message="Two reads of the collector panel disagree. Check the printing on this copy.")
        return dict(review, collector_conflict=True)
    updated.update(sets=[fields["set"].upper()] if "set" in fields else [],
                   numbers=[fields["number"]] if "number" in fields else [])
    if len(fields) == 2:
        matches = _numbered_matches(photo, name, updated, paper, registry, fields, corners)
        if matches:
            how = "name and number" if read["name_exact"] else "art and number"
            choices = [scan._proposal(p, name, how, updated) for p in matches]
            message = (f"Matched {name}, {choices[0]['set'].upper()} {choices[0]['collector_number']}."
                       if len(matches) == 1 else f"Several printings of {name} share this footer. Check the printing.")
            return dict(answer, read=updated, proposals=choices, message=message)
    elif len(fields) == 1:
        printing = scan_printing_review.confirm_partial(photo, name, updated, corners)
        if printing:
            choice = scan._proposal(printing, name, scan.REFERENCE_MATCH, updated)
            return dict(answer, read=updated, proposals=[choice],
                        message=f"Matched {name}, {choice['set'].upper()} {choice['collector_number']}, "
                                "by its collector detail and printing reference.")
    if updated == read:
        return answer
    # An additional observation can rule out an earlier number-only choice.
    message = f"Check the printing of {name} against the collector details." if fields != previous else answer["message"]
    return _pending(answer, updated, paper, require_choice=fields != previous, message=message)


def check_reprints(answer):
    """Keep stamped editions alongside the matching collector text, including other reprints."""
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    if not confirmed:
        return answer
    name = confirmed[0]["canonical_name"]
    paper = scan_printing_review.paper_for(name)
    registry = scan_set_model.catalogue()
    matches = {(p["set"], p["collector_number"]): p for p in confirmed}
    for p in confirmed:
        key = p["set"], p["collector_number"]
        if key in paper:
            for twin in scan_printing_review.reproduced_fronts(key, paper, registry):
                if twin not in matches:
                    matches[twin] = scan._proposal(paper[twin], name, p["how"], answer["read"])
    if len(matches) == len(confirmed):
        return answer
    options = [*matches.values(), *(p for p in answer["proposals"] if (p["set"], p["collector_number"]) not in matches)]
    return dict(answer, proposals=options, message=f"A reprint of {name} can carry the same collector text. "
                                                   "Check for a reprint stamp before choosing the printing.")
