"""Resolve an uncertain whole-card scan from the collector panel on that same frame."""

from . import cards, scan, scan_focus, scan_printing_footer, scan_printing_review, scan_set_model, scan_visual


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
    return (code in registry or cards.has_set(code)
            or any(code in row.get("footer", {}).get("families", ()) for row in registry.values())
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


def refine(photo, answer):
    """Keep title, footer and any reference confirmation tied to one physical copy."""
    read = answer["read"]
    name = _known_name(answer)
    if not name or len(read["sets"]) > 1 or len(read["numbers"]) > 1:
        return answer
    previous = _literal(read)
    if len(previous) == 2 and any(p["how"] in ("name and number", "art and number") for p in answer["proposals"]):
        return answer
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return answer
    corners = answer.get("visual", {}).get("corners") or scan_focus.guide_corners(photo)
    if not corners and not answer.get("visual") and scan_visual.available():
        detection = scan_visual.identify(photo)
        corners = (detection or {}).get("corners")
    if not corners:
        return answer
    registry = scan_set_model.catalogue()
    evidence = scan_printing_footer.evidence(photo, paper.values(), corners, registry=registry, include_marks=True)
    panel = {key: evidence[key] for key in ("set", "number") if key in evidence}
    fields = _merge(previous, panel, paper, registry)
    if fields is None:
        disputed = dict(read)
        for key, column in (("set", "sets"), ("number", "numbers")):
            if key in panel:
                value = panel[key].upper() if key == "set" else panel[key]
                disputed[column] = list(dict.fromkeys([*read[column], value]))
        return dict(answer, read=disputed, proposals=[dict(p, how="name") for p in answer["proposals"]],
                    message="Two reads of the collector panel disagree. Check the printing on this copy.")
    languages = {lang for lang in (read["language"], evidence.get("language") if panel else None) if lang}
    updated = dict(read, sets=[fields["set"].upper()] if "set" in fields else [],
                   numbers=[fields["number"]] if "number" in fields else [],
                   foil=read["foil"] or bool(panel and evidence.get("foil")),
                   language=languages.pop() if len(languages) == 1 else "")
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
    if fields != previous:
        # An additional observation can rule out an earlier number-only choice.
        return dict(answer, read=updated, proposals=[dict(p, how="name") for p in answer["proposals"]],
                    message=f"Check the printing of {name} against the collector details.")
    return answer


def check_reprints(answer):
    """Keep plausible stamped editions next to an otherwise unique footer match."""
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    if len(confirmed) != 1:
        return answer
    choice = confirmed[0]
    name, key = choice["canonical_name"], (choice["set"], choice["collector_number"])
    paper = scan_printing_review.paper_for(name)
    if key not in paper:
        return answer
    twins = list(scan_printing_review.reproduced_fronts(key, paper, scan_set_model.catalogue()))
    if not twins:
        return answer
    options = [choice, *(scan._proposal(paper[k], name, choice["how"], answer["read"]) for k in twins)]
    selected = {key, *twins}
    options.extend(p for p in answer["proposals"] if (p["set"], p["collector_number"]) not in selected)
    return dict(answer, proposals=options, message=f"A reprint of {name} can carry the same collector text. "
                                                   "Check for a reprint stamp before choosing the printing.")
