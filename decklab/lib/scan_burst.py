"""Choose one observation from two frames of the same live presentation."""

from itertools import zip_longest

from . import cards, scan, scan_set_model


def _editions(answer):
    return {(p["set"], p["collector_number"]) for p in answer["proposals"]
            if p["how"] in ("name and number", "art and number")}


def _names(answer):
    read = answer["read"]
    names = {read["name"]} if read["name_exact"] else set()
    names.update(p["canonical_name"] for p in answer["proposals"]
                 if p["how"] in ("name and number", "art and number"))
    visual = answer.get("visual", {})
    if visual.get("confidence") == "strong":
        names.update(visual["names"][:1])
    return names


def complete(answer):
    """An edition with observed collector details and a settled finish needs only one read."""
    read = answer["read"]
    editions = _editions(answer)
    if len(editions) != 1 or len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return False
    code, number = next(iter(editions))
    if code != read["sets"][0].lower() or number != read["numbers"][0]:
        return False
    finishes = (cards.printing(code, number) or {}).get("finishes", ())
    return len(finishes) == 1 or (read["foil"] and "foil" in finishes)


def _quality(result):
    _, answer = result
    read = answer["read"]
    editions = _editions(answer)
    visual = answer.get("visual", {})
    return (complete(answer), bool(editions and read["sets"]), len(editions) == 1, bool(editions),
            bool(read["name_exact"]), visual.get("confidence") == "strong", bool(visual.get("names")),
            bool(read["name"]), bool(answer["proposals"]),
            len(read["sets"]) == 1, len(read["numbers"]) == 1, bool(read["foil"]))


def _literal_frame(primary, alternate):
    """Prefer the literal set when both frames independently identify the same single printing."""
    reads = [result[1]["read"] for result in (primary, alternate)]
    if any(not r["name_exact"] or len(r["sets"]) != 1 or len(r["numbers"]) != 1 for r in reads):
        return None
    if any(reads[0][field] != reads[1][field] for field in ("name", "numbers", "foil", "language")):
        return None
    codes = [r["sets"][0].lower() for r in reads]
    if codes[0] == codes[1]:
        return None
    editions = []
    for _, answer in (primary, alternate):
        choices = answer["proposals"]
        if len(choices) != 1 or choices[0]["how"] != "name and number":
            return None
        editions.append((choices[0]["set"], choices[0]["collector_number"]))
    code, number = editions[0]
    if editions[1] != (code, number) or number != reads[0]["numbers"][0] or code not in codes:
        return None
    other = codes[1] if code == codes[0] else codes[0]
    # A different real set is conflicting evidence, even when this catalogue
    # lacks its copy. Only forgive a known OCR substitution into an unknown code.
    if code not in scan._set_variants(other) or cards.has_set(other) or other in scan_set_model.catalogue():
        return None
    return primary if code == codes[0] else alternate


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
