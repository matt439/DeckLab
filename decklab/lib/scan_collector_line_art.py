"""Distinguish printings with the same literal collector line and different front artwork."""
from . import scan, scan_printing_review, scan_printing_verifier, scan_set_model, scan_trace


def check_unmapped_promos(answer, photos, illustration_choices):
    """An undocumented promo footer does not rule out its same-number physical card."""
    read = answer["read"]
    if len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return answer
    code, number = read["sets"][0].lower(), read["numbers"][0]
    numbered = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    if len(numbered) != 1 or (numbered[0]["set"], numbered[0]["collector_number"]) != (code, number):
        return answer
    registry = scan_set_model.catalogue()
    # Some promo sets reproduce the parent or a different original release.
    # Per-card transcriptions take precedence. Other numbers remain unknown.
    possible = {other for other, row in registry.items()
                if row.get("set_type") == "promo" and row["footer"].get("status") in ("conditional", "uncertain")
                and (row.get("parent") == code or code in row["footer"]["families"])
                and not scan_set_model.footer_identity((other, number), registry)[0]}
    if not possible:
        return answer
    name = numbered[0]["canonical_name"]
    paper = scan_printing_review.paper_for(name)
    front = paper.get((code, number), {})
    art = front.get("illustration_id")
    if not front or front.get("illustration_id_back") or front.get("illustration_id_front_alt"):
        return answer
    rivals = [p for (other, n), p in paper.items() if other in possible and n == number]
    # If the promo row was removed, a strong different illustration still
    # contradicts the accepted front. Skip inference for single-illustration names.
    if not rivals and not any(p.get("illustration_id") not in (None, art) for p in paper.values()):
        return answer
    known_distinct = art and all(p.get("illustration_id") not in (None, art)
                                 and not p.get("illustration_id_back") and not p.get("illustration_id_front_alt")
                                 for p in rivals)
    for photo, selected in photos:
        visual = (answer.get("collector_visual") or answer.get("visual")) if selected else None
        observed = answer.get("front_illustration_id") if selected else None
        if not observed:
            visual = visual or illustration_choices(photo) or {}
            if visual.get("confidence") == "strong" and visual.get("names") == [name]:
                observed = visual.get("front_illustration_id")
        if (rivals and (not known_distinct or not observed)) or (observed and observed != art):
            scan_trace.event("collector-line", outcome="unmapped-promo-footer", set=code, number=number)
            return dict(answer, proposals=[dict(p, how="name") if p is numbered[0] else p for p in answer["proposals"]],
                        collector_conflict=True,
                        message=f"Check the artwork on this copy of {name}. The collector line alone cannot confirm the printing.")
    return answer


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
