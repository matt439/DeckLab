"""Distinguish printings with the same literal collector line and different front artwork."""
from . import scan, scan_printing_review, scan_printing_verifier, scan_set_model, scan_trace


def resolve(photo, answer, illustration_choices):
    """Only a positive front match on this exposure can separate the footer's siblings."""
    read = answer["read"]
    name = read.get("name")
    if (not name or not read.get("name_exact") or not read.get("set_near_number")
            or not read.get("language") or read.get("language_conflict")
            or len(read["sets"]) != 1 or len(read["numbers"]) != 1
            or any(answer.get(flag) for flag in ("name_conflict", "collector_conflict", "frame_conflict"))):
        return answer
    # Only compare an unresolved exact pair. Other confirmed names, references or
    # collector numbers must survive for the collector to review.
    numbered = [p for p in answer["proposals"] if p["how"] != "name"]
    if len(numbered) < 2 or any(p["how"] != "name and number" or p["canonical_name"] != name for p in numbered):
        return answer
    paper = scan_printing_review.paper_for(name)
    registry = scan_set_model.catalogue()
    code, number = read["sets"][0].lower(), read["numbers"][0]
    source = code, number
    candidates = scan_printing_verifier._compatible({"set": code, "number": number}, paper, registry)
    if (source not in candidates or candidates != {(p["set"], p["collector_number"]) for p in numbered}
            or any(not paper[key].get("illustration_id") or paper[key].get("illustration_id_back")
                   or paper[key].get("illustration_id_front_alt") for key in candidates)):
        return answer
    illustrations = {key: paper[key]["illustration_id"] for key in candidates}
    if len(set(illustrations.values())) < 2:
        return answer
    art = answer.get("front_illustration_id")
    if not art:
        visual = answer.get("collector_visual") or answer.get("visual") or illustration_choices(photo)
        if not visual or visual.get("confidence") != "strong" or visual.get("names") != [name]:
            return answer
        art = visual.get("front_illustration_id")
    matching = [key for key, illustration in illustrations.items() if illustration == art]
    if len(matching) != 1:
        return answer
    key, = matching
    # A facsimile can be catalogued under the source illustration or a new ID.
    # Keep its stamp question open even when the gallery favours one side.
    if any(scan_printing_review.may_share_marks(k, paper, registry) for k in candidates):
        return answer
    printing = next(p for p in numbered if (p["set"], p["collector_number"]) == key)
    proposals = [printing, *(p for p in answer["proposals"] if p["how"] == "name")]
    scan_trace.event("collector-line", outcome="footer-sibling-artwork", set=key[0], number=key[1])
    return dict(answer, proposals=proposals, front_illustration_id=art,
                message=scan._message(read, name, proposals))
