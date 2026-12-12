"""Choose one observation from two frames of the same live presentation."""

import re
from itertools import zip_longest

from . import cards, scan, scan_art, scan_capture_printing, scan_printing_review, scan_set_model, scan_trace

EDITION_MATCHES = {"name and number", "art and number", scan.REFERENCE_MATCH}
_FOOTER_FRACTION = re.compile(rf"(\d{{1,4}}[a-z]?)\s*[-/]\s*\d{{3,4}}(?:\s+[{scan.RARITIES}])?['’.,]?", re.I)


def _editions(answer):
    return {(p["set"], p["collector_number"]) for p in answer["proposals"]
            if p["how"] in EDITION_MATCHES}


def _names(answer):
    read = answer["read"]
    names = {read["name"]} if read["name_exact"] else set()
    names.update(p["canonical_name"] for p in answer["proposals"]
                 if p["how"] in EDITION_MATCHES)
    if footer := scan_art.unique_footer(answer["proposals"], read):
        names.add(footer["canonical_name"])
    visual = answer.get("visual", {})
    if visual.get("confidence") == "strong":
        names.update(visual["names"][:1])
    return names


def _settled_finish(code, number, read):
    finishes = (cards.printing(code, number) or {}).get("finishes", ())
    if read.get("foil_conflict") or (read["foil"] and read.get("nonfoil")):
        return False
    if read["foil"]:
        return len({"foil", "etched"}.intersection(finishes)) == 1
    if read.get("nonfoil"):
        return "nonfoil" in finishes
    return len(finishes) == 1


def _fully_identified(answer):
    read = answer["read"]
    editions = _editions(answer)
    if len(editions) != 1 or len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return False
    code, number = next(iter(editions))
    if code != read["sets"][0].lower() or number != read["numbers"][0]:
        return False
    return _settled_finish(code, number, read)


def _matches_observed_footer(answer, *, allow_stamped=False):
    """Bind a mark to a literal footer; two views may still share stamped alternatives."""
    read = answer["read"]
    editions = _editions(answer)
    if (len(read["sets"]) != 1 or len(read["numbers"]) != 1 or
            not read.get("language") or read.get("language_conflict") or answer.get("collector_conflict")):
        return False
    code, number = read["sets"][0].lower(), read["numbers"][0]
    if (allow_stamped or len(editions) == 1) and answer.get("stamp_source") == (code, number):
        return True
    if len(editions) != 1:
        return False
    key, = editions
    return key == (code, number) or scan_printing_review._matches_footer(
        key, {"set": code, "number": number}, scan_set_model.catalogue())


def confirmed_finish(answer):
    read = answer["read"]
    return (read.get("finish_confirmed") is True and not read.get("foil_conflict") and
            bool(read.get("foil")) != bool(read.get("nonfoil")) and _matches_observed_footer(answer))


def _quality(result):
    _, answer = result
    read = answer["read"]
    editions = _editions(answer)
    visual = answer.get("visual", {})
    reference = len(editions) == 1 and any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"])
    reference_finish = reference and _settled_finish(*next(iter(editions)), read)
    return (_fully_identified(answer), reference_finish, bool(len(editions) == 1 and read["sets"] and read["numbers"]),
            reference, bool(editions and read["sets"]), len(editions) == 1, bool(editions),
            bool(read["name_exact"]), visual.get("confidence") == "strong", bool(visual.get("names")),
            bool(read["name"]), bool(answer["proposals"]),
            len(read["sets"]) == 1, len(read["numbers"]) == 1, bool(read["foil"]))


def _literal_frame(primary, alternate):
    """Resolve a one-letter set typo when both frames independently identify the card and number."""
    observations = (primary[1], alternate[1])
    reads = [answer["read"] for answer in observations]
    if any(len(r["sets"]) != 1 or len(r["numbers"]) != 1 for r in reads):
        return None
    if any(reads[0][field] != reads[1][field] for field in ("numbers", "foil", "language")):
        return None
    codes = [r["sets"][0].lower() for r in reads]
    if len(codes[0]) != len(codes[1]) or sum(a != b for a, b in zip(*codes)) != 1:
        return None
    names = _names(observations[0])
    if len(names) != 1 or names != _names(observations[1]):
        return None
    name, = names
    for answer, read in zip(observations, reads):
        if answer.get("collector_conflict") or read.get("language_conflict") or read.get("foil_conflict"):
            return None
        if read["name_exact"]:
            continue
        # Artwork can stand in for an unread title. Require a strong, unopposed
        # name and its independently numbered printing in this very frame.
        visual = answer.get("visual", {})
        if (read["name"] not in (None, name) or visual.get("confidence") != "strong" or
                visual.get("names") != [name] or len(answer["proposals"]) != 1 or
                answer["proposals"][0]["how"] != "art and number"):
            return None
    number = reads[0]["numbers"][0]
    for frame, other in ((primary, alternate), (alternate, primary)):
        answer, rival = frame[1], other[1]
        code, unknown = answer["read"]["sets"][0].lower(), rival["read"]["sets"][0].lower()
        choices = answer["proposals"]
        if len(choices) != 1 or choices[0]["how"] not in ("name and number", "art and number"):
            continue
        key = code, number
        if (choices[0]["set"], choices[0]["collector_number"]) != key:
            continue
        # The other frame must at least point to the same printing by its number.
        candidates = {(p["set"], p["collector_number"]): p["how"] for p in rival["proposals"]}
        if key not in candidates or any(k != key and how != "name" for k, how in candidates.items()):
            continue
        registry = scan_set_model.catalogue()
        if scan.known_set_code(unknown, registry):
            continue
        paper = scan_printing_review.paper_for(name)
        matches = {k for k in paper if scan_printing_review._matches_footer(k, {"number": number}, registry)}
        if matches == {key} and not scan_printing_review.may_share_marks(key, paper, registry):
            return frame
    return None


def _conflict(primary, alternate):
    # An illustration can resemble the other frame's card. It must not overrule
    # the fact that OCR read two different, known titles in the same presentation.
    first_read, second_read = primary["read"], alternate["read"]
    if first_read["name_exact"] and second_read["name_exact"] and first_read["name"] != second_read["name"]:
        return True
    for evidence in (_names, _editions):
        left, right = evidence(primary), evidence(alternate)
        if left and right and left.isdisjoint(right):
            return True
    # Two reads of an identified card can still disagree about its edition even
    # if an older catalogue could resolve only one of the observed set/number pairs.
    if _names(primary) & _names(alternate):
        for field in ("sets", "numbers"):
            left, right = primary["read"][field], alternate["read"][field]
            if left and right and set(left).isdisjoint(right):
                return True
    # The alternate may read only the footer. Its literal fields still have to
    # agree with an edition confirmed against the other frame's reference.
    for answer, other in ((primary, second_read), (alternate, first_read)):
        for p in answer["proposals"]:
            if p["how"] == scan.REFERENCE_MATCH:
                key = p["set"], p["collector_number"]
                registry = scan_set_model.catalogue()
                if any(not scan_printing_review._matches_footer(key, {"set": code.lower()}, registry)
                       for code in other["sets"]):
                    return True
                if any(not scan_printing_review._matches_footer(key, {"number": number}, registry)
                       for number in other["numbers"]):
                    return True
    return False


def _rival_footer(winner, other):
    """A partially read collector row can rule out borrowing the other copy's edition."""
    lines, weaker = other
    editions = _editions(winner)
    if len(editions) != 1 or _editions(weaker):
        return False
    key, = editions
    if weaker.get("rejected_edition") == key or scan_capture_printing.contradicted_number(winner, weaker) == key:
        return True
    if not winner["read"]["sets"] and winner["read"]["numbers"] == [key[1]]:
        fractions = scan.fraction_rows(lines).get(key[1], ())
        if fractions and not any(scan._collector_prefix(scan._clean(line))[0] == key[1] for line in fractions):
            return True
    # Read only complete short lines near the end of OCR. The ordinary reader
    # needs a set/rarity beside a bare number; beside a copyright credit it can
    # dispute an edition, but must never identify a card or printing.
    tail = list(scan._footer_lines(lines[-5:]))
    numbers = set()
    for i, line in enumerate(tail):
        if scan._unlocated_short_number(tail, i):
            continue
        number, extra = scan._collector_prefix(line)
        if number and not extra:
            numbers.add(number)
        elif fraction := _FOOTER_FRACTION.fullmatch(line):
            numbers.add(scan._number(fraction[1]))
        elif (scan._BARE_NUMBER.fullmatch(line) and not scan._PRINT_YEAR.fullmatch(line)
              and any(scan._COPYRIGHT.search(neighbour) for neighbour in tail[max(0, i-1):i] + tail[i+1:i+2])):
            numbers.add(scan._number(line))
    if len(numbers) != 1:
        return False
    number, = numbers
    if winner["read"]["numbers"] == [number]:
        return False
    fields = {"number": number}
    registry = scan_set_model.catalogue()
    if scan_printing_review._matches_footer(key, fields, registry):
        return False
    name = next(p["canonical_name"] for p in winner["proposals"] if p["how"] in EDITION_MATCHES)
    return any(scan_printing_review._matches_footer(rival, fields, registry)
               for rival in scan_printing_review.paper_for(name))


def _strong_art_name(answer):
    for key in ("visual", "collector_visual"):
        visual = answer.get(key) or {}
        if visual.get("confidence") == "strong" and len(visual.get("names") or ()) == 1:
            return visual["names"][0]
    return None


def _confirmed_name(answer, name):
    read = answer["read"]
    if answer.get("name_conflict"):
        return False
    if read["name_exact"] and read["name"] == name:
        return True
    return _strong_art_name(answer) == name and read["name"] in (None, name)


def _art_overrides_name_conflict(conflict_frame, clean_frame):
    """Let a clean [art and number] frame resolve when the other frame's name_conflict is uncorroborated."""
    c_lines, conflict = conflict_frame
    clean = clean_frame[1]
    c_clean_read = clean["read"]
    if (conflict.get("visual") or any(clean.get(k) for k in ("name_conflict", "collector_conflict", "frame_conflict"))
            or c_clean_read.get("language_conflict") or c_clean_read.get("foil_conflict")):
        return False
    art_props = [p for p in clean["proposals"] if p["how"] == "art and number"]
    if not art_props or len(c_clean_read["sets"]) != 1 or len(c_clean_read["numbers"]) != 1:
        return False
    art_names = {p["canonical_name"] for p in art_props if p.get("canonical_name")}
    if len(art_names) != 1:
        return False
    target_name, = art_names
    collector_visual = conflict.get("collector_visual")
    if collector_visual and collector_visual.get("names") != [target_name]:
        return False
    art_editions = {(p["set"], p["collector_number"]) for p in art_props}
    if not any((p["set"], p["collector_number"]) in art_editions and p.get("canonical_name") == target_name
               for p in conflict["proposals"]):
        return False
    raw = scan.read_lines(c_lines)
    clean_set, clean_num = c_clean_read["sets"][0].lower(), c_clean_read["numbers"][0]
    raw_sets = {s.lower() for s in raw["sets"]}
    raw_nums = set(raw["numbers"])
    if ((raw_sets and raw_sets != {clean_set}) or (raw_nums and raw_nums != {clean_num})
            or raw.get("language_conflict") or raw.get("foil_conflict")
            or (raw["language"] and c_clean_read["language"] and raw["language"] != c_clean_read["language"])
            or (raw["foil"] and c_clean_read.get("nonfoil")) or (raw.get("nonfoil") and c_clean_read["foil"])):
        return False
    rival_names = {p["canonical_name"] for p in conflict["proposals"]
                   if p.get("canonical_name") and p["canonical_name"] != target_name}
    same_footer = raw_sets == {clean_set} and raw_nums == {clean_num}
    return same_footer or (bool(rival_names) and all(len(n) <= 2 for n in rival_names))


def _agreed_panel_frame(primary, alternate):
    """Resolve when both frames agree on card + artwork and their collector panels share the same edition."""
    for winner_frame, other_frame in ((primary, alternate), (alternate, primary)):
        winner, other = winner_frame[1], other_frame[1]
        w_read, o_read = winner["read"], other["read"]
        if (winner.get("collector_conflict") or w_read.get("foil_conflict") or w_read.get("language_conflict")
                or o_read.get("foil_conflict") or o_read.get("language_conflict")):
            continue
        editions = _editions(winner)
        if len(editions) != 1 or len(w_read["sets"]) != 1 or len(w_read["numbers"]) != 1:
            continue
        key = (code, number) = next(iter(editions))
        if w_read["numbers"] != [number]:
            continue
        names = _names(winner)
        if len(names) != 1 or names != _names(other):
            continue
        name, = names
        if w_read["name"] not in (None, name) or o_read["name"] not in (None, name):
            continue
        if not (_confirmed_name(winner, name) and _confirmed_name(other, name)):
            continue
        if _strong_art_name(winner) != name and _strong_art_name(other) != name:
            continue
        if w_read["language"] and o_read["language"] and w_read["language"] != o_read["language"]:
            continue
        if (w_read["foil"] and o_read.get("nonfoil")) or (w_read.get("nonfoil") and o_read["foil"]):
            continue
        o_sets = [s.lower() for s in o_read["sets"]]
        w_set = w_read["sets"][0].lower()
        if not o_sets or number not in o_read["numbers"]:
            continue
        if code not in o_sets and not (w_set == code and other.get("collector_conflict")):
            continue
        registry = scan_set_model.catalogue()
        if w_set != code and (scan.known_set_code(w_set, registry) or not scan._single_char_ocr_noise(code, w_set)
                              or w_read["foil"] != o_read["foil"]):
            continue
        if any(s != code and (scan.known_set_code(s, registry) or not scan._single_char_ocr_noise(code, s))
               for s in o_sets):
            continue
        paper = scan_printing_review.paper_for(name)
        if not paper or scan_printing_review.may_share_marks(key, paper, registry):
            continue
        scope = {"set": code, "number": number} if w_set == code and code in o_sets else {"number": number}
        matches = {k for k in paper if scan_printing_review._matches_footer(k, scope, registry)}
        if matches != {key}:
            continue
        if any(n != number and any(scan_printing_review._matches_footer(k, {"set": code, "number": n}, registry)
                                   for k in paper)
               for n in o_read["numbers"]):
            continue
        return winner_frame, code.upper()
    return None


def _nonexistent_blurry_footer(exact, weak):
    """Ignore a non-existent (set, number) read on a blurry non-exact frame against a valid exact match."""
    e_read, w_read = exact["read"], weak["read"]
    if (not e_read["name_exact"] or exact.get("collector_conflict") or len(_editions(exact)) != 1
            or len(e_read["sets"]) != 1 or len(e_read["numbers"]) != 1):
        return False
    if (w_read["name_exact"] or _editions(weak) or not (w_read["sets"] or w_read["numbers"])
            or w_read.get("foil_conflict") or w_read.get("language_conflict")):
        return False
    name = e_read["name"]
    if not name or _names(weak) != {name} or w_read["name"] not in (None, name):
        return False
    if w_read["language"] and e_read["language"] and w_read["language"] != e_read["language"]:
        return False
    if (w_read["foil"] and e_read.get("nonfoil")) or (w_read.get("nonfoil") and e_read["foil"]):
        return False
    registry = scan_set_model.catalogue()
    paper = scan_printing_review.paper_for(name)
    if any(scan.known_set_code(s.lower(), registry)
           or any(scan_printing_review._matches_footer(k, {"set": s.lower()}, registry) for k in paper)
           for s in w_read["sets"]):
        return False
    if any(scan_printing_review._matches_footer(k, {"number": n}, registry) for n in w_read["numbers"] for k in paper):
        return False
    return not any(scan._paper(cards.printing(s.lower(), n)) for s in w_read["sets"] for n in w_read["numbers"])


def _disputed(answer, other):
    # Include both leading possibilities even for heavily reprinted cards.
    # Neither disputed footer can settle the edition automatically.
    choices = {}
    for a, b in zip_longest(answer["proposals"], other["proposals"]):
        for p in (a, b):
            if p:
                choices.setdefault((p["set"], p["collector_number"]), dict(p, how="name"))
    review = scan.propose([])
    review.update(proposals=list(choices.values()), frame_conflict=True,
                  message="The two camera frames disagree. Check the pictured card before counting this copy.")
    observations = (answer, other)
    shared = _names(answer) & _names(other)
    name = answer["read"]["name"] or other["read"]["name"] or (next(iter(shared)) if len(shared) == 1 else None)
    confirmed_names = bool(name) and all(_confirmed_name(a, name) and _names(a) == {name} for a in observations)
    # Even with noisy letters, both titles can independently resolve to the same
    # name using their collector number. Conflicting set text still needs review.
    same_numbered_card = (
        bool(name) and len(_editions(answer)) == 1 and _editions(answer) == _editions(other)
        and len(answer["read"]["numbers"]) == 1 and answer["read"]["numbers"] == other["read"]["numbers"]
        and all(a["read"]["name"] == name and _names(a) == {name}
                and any(p["how"] == "name and number" and p["canonical_name"] == name for p in a["proposals"])
                for a in observations))
    if name and (confirmed_names or same_numbered_card):
        review["agreed_name"] = name
        review["message"] = f"Both frames read {name}. Check the printing and finish on this copy."
    names = list(dict.fromkeys(name for observation in (answer, other)
                               for name in observation.get("visual", {}).get("names", ())))
    if names:
        review["visual"] = {"confidence": "review", "names": names[:3]}
    return review


def _combine_footer(answer, other):
    """Use complementary literal fields only when both observations identify the same card."""
    observations = (answer, other)
    reads = [a["read"] for a in observations]
    if not reads[0]["name_exact"] or any(a.get("collector_conflict") for a in observations):
        return None
    name = reads[0]["name"]
    for a, r in zip(observations, reads):
        if r["name"] not in (None, name) or _names(a) - {name}:
            return None
        if r["sets"] and r["numbers"] and _editions(a):
            return None  # this observation already read its own title and collector details
        if not r["name_exact"]:
            # A footer with no title must independently identify the same name.
            # A lone number (or a weak illustration) could belong to the next card.
            literal_names = {p["canonical_name"] for p in a["proposals"] if p["how"] == "number"}
            if not r["sets"] or not r["numbers"] or literal_names != {name}:
                return None
    sets = {code.lower() for r in reads for code in r["sets"]}
    numbers = {number for r in reads for number in r["numbers"]}
    if len(sets) != 1 or len(numbers) != 1:
        return None
    code, number = sets.pop(), numbers.pop()
    fields = {"set": code, "number": number}
    registry = scan_set_model.catalogue()
    paper = scan_printing_review.paper_for(name)
    read = dict(answer["read"], sets=[code.upper()], numbers=[number])
    choices = [scan._proposal(p, name, "name and number", read) for key, p in paper.items()
               if scan_printing_review._matches_footer(key, fields, registry)]
    if not choices:
        return None
    combined = dict(answer, read=read, proposals=choices, message=scan._message(read, name, choices))
    return scan_capture_printing.check_reprints(combined)


def _matching_panel_dots(answer, other):
    """Confirm only the finish when wider OCR added one impossible spelling to a measured panel."""
    panel = answer.get("nonfoil_panel")
    if not panel or panel != other.get("nonfoil_panel") or not other.get("collector_conflict"):
        return False
    name, code, number, language = panel
    a, b = answer["read"], other["read"]
    if (answer.get("frame_conflict") or answer.get("collector_conflict") or answer.get("stamp_check")
            or _editions(answer) != {(code, number)} or a["sets"] != [code.upper()]
            or any(r["numbers"] != [number] or r["language"] != language or r.get("language_conflict")
                   or not r["name_exact"] or r["name"] != name for r in (a, b))):
        return False
    if len(b["sets"]) != 2 or code.upper() not in b["sets"]:
        return False
    rival = next((s.lower() for s in b["sets"] if s != code.upper()), None)
    return rival in scan._set_variants(code)[1:] and not scan.known_set_code(rival)


def frame_corners(answer):
    """Return already-detected 4-point corners from one frame's recognition dict, or None."""
    if not isinstance(answer, dict):
        return None
    for key in ("visual", "collector_visual"):
        corners = (answer.get(key) or {}).get("corners")
        if corners:
            return corners
    return answer.get("collector_outline")


def choose(primary, alternate):
    """Keep the chosen frame's OCR and geometry together. Conflicting frames require a human choice."""
    burst_corners = (frame_corners(primary[1]), frame_corners(alternate[1]))
    if any(answer.get("name_conflict") for _, answer in (primary, alternate)):
        frame, other = (primary, alternate) if primary[1].get("name_conflict") else (alternate, primary)
        if not other[1].get("name_conflict") and _art_overrides_name_conflict(frame, other):
            selected = "primary" if other is primary else "alternate"
            scan_trace.event("burst", outcome="art-overrides-name-conflict", selected_frame=selected)
            return other[0], dict(other[1], selected_frame=selected, _burst_corners=burst_corners)
        selected = "primary" if frame is primary else "alternate"
        review = _disputed(frame[1], other[1])
        scan_trace.event("burst", outcome="text-art-conflict", selected_frame=selected)
        return frame[0], dict(review, selected_frame=selected, message=frame[1]["message"], _burst_corners=burst_corners)
    literal = _literal_frame(primary, alternate)
    agreed = None if literal else _agreed_panel_frame(primary, alternate)
    better = literal or (agreed[0] if agreed else max((primary, alternate), key=_quality))
    outcome = "literal-footer" if literal else "panel-agreement" if agreed else "stronger-read"
    lines, answer = better
    if agreed and answer["read"]["sets"] != [agreed[1]]:
        answer = dict(answer, read=dict(answer["read"], sets=[agreed[1]]))
    other_frame = alternate if better is primary else primary
    other = other_frame[1]
    reads = answer["read"], other["read"]
    names = _names(answer)
    resolved = literal is not None or agreed is not None
    blurry_noise = not resolved and _nonexistent_blurry_footer(answer, other)
    compatible = (not blurry_noise and len(names) == 1 and names == _names(other)
                  and not any(a.get("collector_conflict") for a in (answer, other))
                  and all((not r["name"] or r["name"] in names) and len(r["sets"]) <= 1 and len(r["numbers"]) <= 1
                          for r in reads))
    if not resolved and ((not blurry_noise and _conflict(answer, other)) or _rival_footer(answer, other_frame)):
        answer = _disputed(answer, other)
        compatible = False
        outcome = "frames-conflict"
    elif not resolved and not blurry_noise and (combined := _combine_footer(answer, other)):
        answer = combined
        compatible = True
        outcome = "complementary-footer"
    answer = dict(answer, selected_frame="primary" if better is primary else "alternate",
                  _burst_corners=burst_corners)
    scan_trace.event("burst", outcome=outcome, selected_frame=answer["selected_frame"])

    # A stronger edition match cannot settle marks that the camera read inconsistently.
    marks = scan.merged_finish_marks(*reads)
    if marks["foil_conflict"] or compatible:
        # The caller has excluded identical JPEGs. Two readings of a crop
        # from the same JPEG never count as a second observation here.
        # Both observations need the mark beside their collector details.
        # Tesseract can read a dot as an ASCII asterisk on two distinct photos.
        repeated_mark = (marks["foil"] or marks["nonfoil"]) and all(r.get("finish_mark_near_number") for r in reads)
        shared_panel_dot = (marks["nonfoil"] and primary[1].get("nonfoil_panel")
                            and primary[1].get("nonfoil_panel") == alternate[1].get("nonfoil_panel"))
        if (compatible and repeated_mark
                and (all(_matches_observed_footer(a, allow_stamped=True) for a in (primary[1], alternate[1]))
                     or shared_panel_dot)
                and _editions(primary[1]) == _editions(alternate[1])
                and reads[0]["language"] == reads[1]["language"]):
            marks["finish_confirmed"] = True
        answer = scan.apply_finish_marks(answer, marks)
    elif marks["nonfoil"] and _matching_panel_dots(answer, other):
        answer = scan.apply_finish_marks(answer, dict(marks, finish_confirmed=True))
    return lines, scan.merge_language(answer, *reads, compatible=compatible)
