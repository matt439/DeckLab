"""Resolve an uncertain whole-card scan from the collector panel on that same frame."""

from . import (cards, scan, scan_collector_rows, scan_focus, scan_printing_footer, scan_printing_review,
               scan_set_model, scan_trace, scan_visual)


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


def _complete_number(photo, corners, evidence, paper, registry):
    rows = scan_collector_rows.recover(photo, corners, paper, registry)
    if not rows:
        return evidence
    old = evidence.get("set")
    if old and old != rows["set"] and (_known_code(old, paper, registry) or rows["set"] not in scan._set_variants(old)):
        return {"conflict": True}
    same_footer = old == rows["set"] and evidence.get("language") == rows["language"]
    if evidence.get("language") not in (None, rows["language"]):
        rows["language_conflict"] = True
    if not same_footer or evidence.get("language_conflict"):
        evidence = {key: value for key, value in evidence.items() if key not in (
            "foil", "nonfoil", "finish_confirmed", "finish_mark_near_number", "pixel_dot")}
    elif evidence.get("pixel_dot") and evidence.get("nonfoil") and not evidence.get("foil_conflict"):
        # The unsharpened panel already measured this dot. Its exact set and
        # language also appeared directly beneath the independently read number.
        rows["finish_mark_near_number"] = True
    return {**evidence, **rows}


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
    if len(read["sets"]) > 1 or len(read["numbers"]) > 1:
        return answer
    previous = _literal(read)
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    finish_only = len(previous) == 2 and bool(confirmed)
    name = _known_name(answer)
    if finish_only:
        if any(read.get(k) for k in ("finish_confirmed", "foil_conflict", "language_conflict")):
            return answer
        # A base printing and its stamped sibling can already be in the OCR
        # choices. A finish observation stays tied to the actual printed footer.
        names = {p["canonical_name"] for p in confirmed}
        if (len(names) != 1 or (read.get("name_direct") and read["name"] not in names)
                or (answer.get("visual", {}).get("confidence") == "strong" and name not in names)):
            return answer
        name = names.pop()
        if len(confirmed) == 1:
            printing = cards.printing(confirmed[0]["set"], confirmed[0]["collector_number"]) or {}
            if len(printing.get("finishes") or ()) < 2:
                return answer
    if not name:
        return answer
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return answer
    registry = scan_set_model.catalogue()
    if finish_only:
        if not any(scan_printing_review._matches_footer((p["set"], p["collector_number"]), previous, registry)
                   for p in confirmed):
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
    if not (previous.get("number") or evidence.get("number") or evidence.get("conflict")):
        evidence = _complete_number(photo, corners, evidence, paper, registry)
    scan_trace.event("printing-panel", outcome="conflict" if evidence.get("conflict") else "read" if evidence else "empty",
                     evidence={k: evidence[k] for k in ("set", "number", "language", "foil", "nonfoil",
                                                        "foil_conflict", "language_conflict", "finish_confirmed")
                               if k in evidence})
    panel = {key: evidence[key] for key in ("set", "number") if key in evidence}
    # Tesseract often renders the centered dot as an ASCII asterisk. Once the
    # same frame's pixels resolve it, retain conflicts with actual star glyphs.
    mark_read = read
    if (evidence.get("pixel_dot") and read.get("foil_asterisk")
            and all(panel.get(key) == value for key, value in previous.items())
            and (not read.get("language") or read["language"] == evidence.get("language"))):
        mark_read = dict(read, foil=False, foil_asterisk=False)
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
            return scan.apply_finish_marks(answer, scan.merged_finish_marks(mark_read, evidence))
        evidence = panel  # A different known printing can dispute the edition, but cannot supply its finish.
    fields = None if evidence.get("conflict") else _merge(previous, panel, paper, registry)
    languages = {lang for lang in (read["language"], evidence.get("language") if panel else None) if lang}
    language_conflict = read.get("language_conflict") or evidence.get("language_conflict") or len(languages) > 1
    marks = scan.merged_finish_marks(mark_read, evidence if panel else {"foil_conflict": evidence.get("foil_conflict")})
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
    if "stamp_check" in answer or "stamp_source" in answer:
        answer = {k: v for k, v in answer.items() if k not in ("stamp_check", "stamp_source")}
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    if not confirmed:
        return answer
    name = confirmed[0]["canonical_name"]
    paper = scan_printing_review.paper_for(name)
    registry = scan_set_model.catalogue()
    matches = {(p["set"], p["collector_number"]): p for p in confirmed}
    read = answer["read"]
    source = (read["sets"][0].lower(), read["numbers"][0]) if len(read["sets"]) == len(read["numbers"]) == 1 else None
    source_family = set()
    stamped = False
    for p in confirmed:
        key = p["set"], p["collector_number"]
        if key in paper:
            for twin in scan_printing_review.reproduced_fronts(key, paper, registry):
                stamped = True
                if key == source:
                    source_family.update((key, twin))
                if twin not in matches:
                    matches[twin] = scan._proposal(paper[twin], name, p["how"], answer["read"])
    if not stamped:
        return answer
    options = [*matches.values(), *(p for p in answer["proposals"] if (p["set"], p["collector_number"]) not in matches)]
    same_footer = matches.keys() <= source_family and all(p["canonical_name"] == name for p in confirmed)
    hint = "Check the card for a reprint stamp."
    verified_pair = False
    if same_footer:
        code, number = source
        prerelease = "p" + code, number + "s"
        if (number.isdecimal() and matches.keys() == {source, prerelease}
                and paper[prerelease].get("datestamped_prerelease")):
            hint = "Check the artwork for a prerelease date stamp."
            verified_pair = True
        elif len(matches) == 2 and any(key[0] == "plst" for key in matches):
            hint = "Check the lower-left corner for The List's planeswalker stamp."
    return dict(answer, proposals=options, stamp_check=hint, stamp_source=source if verified_pair else None,
                message=f"A reprint of {name} can carry the same collector text. {hint}")


def check_stamped_finish(answer):
    """Resolve a shared printed footer only after all available physical finish evidence is reconciled."""
    read = answer["read"]
    if (not answer.get("stamp_source") or not read.get("finish_confirmed") or read.get("foil_conflict")
            or bool(read.get("foil")) == bool(read.get("nonfoil"))
            or not read.get("language") or read.get("language_conflict")
            or answer.get("frame_conflict") or answer.get("collector_conflict")):
        return answer
    source = answer["stamp_source"]
    if read["sets"] != [source[0].upper()] or read["numbers"] != [source[1]]:
        return answer
    # Promo-pack and facsimile reprints can retain the original's printed dot on
    # foil stock. Only check the regular / verified date-stamped prerelease pair.
    treatments = {"foil", "etched"} if read.get("foil") else {"nonfoil"}
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    eligible = []
    for p in confirmed:
        finishes = (cards.printing(p["set"], p["collector_number"]) or {}).get("finishes")
        if not finishes or not set(finishes) <= {"nonfoil", "foil", "etched"}:
            return answer
        if treatments.intersection(finishes):
            eligible.append(p)
    if len(eligible) != 1 or len(confirmed) != 2:
        return answer
    winner, = eligible
    # A stamped winner can retain the photographed parent's code and number even
    # when the optional registry has no aliases for the catalogue's promo ID.
    winner = dict(winner)
    if source[0] != winner["set"]:
        winner["footer_codes"] = [source[0]]
    if source[1] != winner["collector_number"]:
        winner["footer_number"] = source[1]
    remaining = [winner, *(p for p in answer["proposals"] if p not in confirmed)]
    result = dict(answer, proposals=remaining,
                  message=f"Matched {winner['canonical_name']}, {winner['set'].upper()} {winner['collector_number']}, "
                          "by its collector details and finish.")
    result.pop("stamp_check")
    return result
