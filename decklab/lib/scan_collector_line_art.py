"""Distinguish printings with the same literal collector line and different front artwork."""
from . import scan, scan_printing_review, scan_printing_verifier, scan_set_model, scan_trace


def _single_front(printing):
    if printing.get("illustration_id_back") or printing.get("illustration_id_front_alt"):
        return None
    return printing.get("illustration_id") or None


def check_unmapped_promos(answer, photos, illustration_choices):
    """An undocumented promo footer does not rule out its same-number physical card."""
    read = answer["read"]
    if len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return answer
    code, number = read["sets"][0].lower(), read["numbers"][0]
    numbered = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    if not numbered or len({p["canonical_name"] for p in numbered}) != 1:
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
    keys = {(p["set"], p["collector_number"]) for p in numbered}
    fields = {"set": code, "number": number}
    if (code, number) not in keys and not any(
            scan_printing_review._matches_footer(key, fields, registry) for key in keys):
        return answer
    name = numbered[0]["canonical_name"]
    paper = scan_printing_review.paper_for(name)
    rivals = {key: p for key, p in paper.items() if key[0] in possible and key[1] == number and key not in keys}
    arts = {_single_front(paper.get(key, {})) for key in keys}
    # If the promo row was removed, a strong different illustration still
    # contradicts the accepted front. Skip inference for single-illustration names.
    if not rivals and (None in arts or not any(
            p.get("illustration_id") and p["illustration_id"] not in arts for p in paper.values())):
        return answer
    rival_arts = {_single_front(p) for p in rivals.values()}
    known_distinct = None not in arts and None not in rival_arts and arts.isdisjoint(rival_arts)
    for photo, selected in photos:
        visual = (answer.get("collector_visual") or answer.get("visual")) if selected else None
        observed = answer.get("front_illustration_id") if selected else None
        if not observed:
            visual = visual or illustration_choices(photo) or {}
            if visual.get("confidence") == "strong" and visual.get("names") == [name]:
                observed = visual.get("front_illustration_id")
        if (rivals and (not known_distinct or not observed)) or (observed and observed not in arts):
            scan_trace.event("collector-line", outcome="unmapped-promo-footer", set=code, number=number)
            choices = [dict(p, how="name") if p in numbered else p for p in answer["proposals"]]
            present = {(p["set"], p["collector_number"]) for p in choices}
            choices.extend(scan._proposal(p, name, "name", read) for key, p in rivals.items() if key not in present)
            return dict(answer, proposals=choices, collector_conflict=True,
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
    if any(key[0] not in registry for key in paper):
        return answer
    code, number = read["sets"][0].lower(), read["numbers"][0]
    source = code, number
    candidates = scan_printing_verifier._compatible({"set": code, "number": number}, paper, registry)
    if source not in candidates or candidates != {(p["set"], p["collector_number"]) for p in numbered}:
        return answer
    illustrations = {key: _single_front(paper[key]) for key in candidates}
    if None in illustrations.values() or len(set(illustrations.values())) < 2:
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
