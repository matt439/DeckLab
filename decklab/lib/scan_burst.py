"""Choose one observation from two frames of the same live presentation."""

from itertools import zip_longest

from . import cards, scan, scan_printing_review, scan_set_model

EDITION_MATCHES = {"name and number", "art and number", scan.REFERENCE_MATCH}


def _editions(answer):
    return {(p["set"], p["collector_number"]) for p in answer["proposals"]
            if p["how"] in EDITION_MATCHES}


def _names(answer):
    read = answer["read"]
    names = {read["name"]} if read["name_exact"] else set()
    names.update(p["canonical_name"] for p in answer["proposals"]
                 if p["how"] in EDITION_MATCHES)
    visual = answer.get("visual", {})
    if visual.get("confidence") == "strong":
        names.update(visual["names"][:1])
    return names


def _settled_finish(code, number, read):
    finishes = (cards.printing(code, number) or {}).get("finishes", ())
    return len(finishes) == 1 or (read["foil"] and "foil" in finishes)


def complete(answer):
    """Use a second frame when a collector field or the physical finish can still be read."""
    read = answer["read"]
    editions = _editions(answer)
    if len(editions) != 1 or len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return False
    code, number = next(iter(editions))
    if code != read["sets"][0].lower() or number != read["numbers"][0]:
        return False
    return _settled_finish(code, number, read)


def _quality(result):
    _, answer = result
    read = answer["read"]
    editions = _editions(answer)
    visual = answer.get("visual", {})
    reference = len(editions) == 1 and any(p["how"] == scan.REFERENCE_MATCH for p in answer["proposals"])
    reference_finish = reference and _settled_finish(*next(iter(editions)), read)
    return (complete(answer), reference_finish, bool(len(editions) == 1 and read["sets"] and read["numbers"]),
            reference, bool(editions and read["sets"]), len(editions) == 1, bool(editions),
            bool(read["name_exact"]), visual.get("confidence") == "strong", bool(visual.get("names")),
            bool(read["name"]), bool(answer["proposals"]),
            len(read["sets"]) == 1, len(read["numbers"]) == 1, bool(read["foil"]))


def _literal_frame(primary, alternate):
    """Resolve a one-letter disagreement when title and number independently identify one printing."""
    reads = [result[1]["read"] for result in (primary, alternate)]
    if any(not r["name_exact"] or len(r["sets"]) != 1 or len(r["numbers"]) != 1 for r in reads):
        return None
    if any(reads[0][field] != reads[1][field] for field in ("name", "numbers", "foil", "language")):
        return None
    codes = [r["sets"][0].lower() for r in reads]
    if len(codes[0]) != len(codes[1]) or sum(a != b for a, b in zip(*codes)) != 1:
        return None
    name, number = reads[0]["name"], reads[0]["numbers"][0]
    if any(_names(answer) != {name} for _, answer in (primary, alternate)):
        return None
    for frame, other in ((primary, alternate), (alternate, primary)):
        answer, rival = frame[1], other[1]
        code, unknown = answer["read"]["sets"][0].lower(), rival["read"]["sets"][0].lower()
        choices = answer["proposals"]
        if len(choices) != 1 or choices[0]["how"] != "name and number":
            continue
        key = code, number
        if (choices[0]["set"], choices[0]["collector_number"]) != key:
            continue
        # The other frame must at least point to the same printing by its number.
        candidates = {(p["set"], p["collector_number"]): p["how"] for p in rival["proposals"]}
        if key not in candidates or any(k != key and how != "name" for k, how in candidates.items()):
            continue
        registry = scan_set_model.catalogue()
        if (cards.has_set(unknown) or unknown in registry
                or any(unknown in row.get("footer", {}).get("families", ()) for row in registry.values())):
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
        # A partial footer confirmed by a reference can leave a blank in OCR that
        # the other frame actually reads. Check that observation against the edition.
        for answer, other in ((primary, second_read), (alternate, first_read)):
            for p in answer["proposals"]:
                if p["how"] == scan.REFERENCE_MATCH:
                    key = p["set"], p["collector_number"]
                    words, number = scan_set_model.footer_identity(key, scan_set_model.catalogue())
                    printed_number = scan._number(number) or number.lower()
                    if (any(code.lower() not in words for code in other["sets"]) or
                            any(value != printed_number for value in other["numbers"])):
                        return True
    return False


def choose(primary, alternate):
    """Keep the chosen frame's OCR and geometry together. Conflicting frames require a human choice."""
    literal = _literal_frame(primary, alternate)
    better = literal or max((primary, alternate), key=_quality)
    selected = "primary" if better is primary else "alternate"
    lines, answer = better
    if literal is not None or not _conflict(primary[1], alternate[1]):
        return lines, dict(answer, selected_frame=selected)

    # Include both leading possibilities even for heavily reprinted cards.
    # Neither disputed footer can settle the edition automatically.
    other = alternate if better is primary else primary
    choices = {}
    for a, b in zip_longest(answer["proposals"], other[1]["proposals"]):
        for p in (a, b):
            if p:
                choices.setdefault((p["set"], p["collector_number"]), dict(p, how="name"))
    review = scan.propose([])
    review.update(proposals=list(choices.values()), frame_conflict=True, selected_frame=selected,
                  message="The two camera frames disagree. Check the pictured card before counting this copy.")
    name = answer["read"]["name"]
    if name and all(observation["read"]["name_exact"] and _names(observation) == {name}
                    for observation in (answer, other[1])):
        review["agreed_name"] = name
        review["message"] = f"Both frames read {name}. Check the printing and finish on this copy."
    names = list(dict.fromkeys(name for observation in (answer, other[1])
                               for name in observation.get("visual", {}).get("names", ())))
    if names:
        review["visual"] = {"confidence": "review", "names": names[:3]}
    return lines, review
