"""Catalogue-verified VLM escalation resolver for unsettled whole-card scans."""
import re
from difflib import SequenceMatcher

from . import (
    card_index,
    cards,
    scan,
    scan_burst,
    scan_capture_printing,
    scan_printing_review,
    scan_set_model,
    scan_trace,
    scan_vlm,
)

_FINISHES = frozenset(("nonfoil", "foil", "etched"))
_VALID_LANGUAGES = frozenset(scan.LANGUAGES.values())
_LEADING_ZEROS = re.compile(r"^0+(?=\d)")
_CLOSE_TITLE_CUTOFF = 0.88
_DEFOCUS_TITLE_BOX = (0.045, 0.036, 0.940, 0.118)
_DEFOCUS_TITLE_SIZE = (895, 115)
_DEFOCUS_FOOTER_BOX = (0.015, 0.907, 0.400, 0.993)
_DEFOCUS_FOOTER_SIZE = (385, 120)
_DEFOCUS_TITLE_LAP = 60.0
_DEFOCUS_FOOTER_LAP = 70.0


def _strip_zeros(value):
    return _LEADING_ZEROS.sub("", value)


def _normalize_num(value):
    return scan_vlm._normalize_collector_number(value) or ""


def _normalize_lang(value):
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text:
        return ""
    upper = text.upper()
    if upper in scan.LANGUAGES:
        return scan.LANGUAGES[upper]
    lower = text.lower()
    return lower if lower in _VALID_LANGUAGES else ""


def _paper_finishes(printing):
    return [f for f in (printing or {}).get("finishes") or () if f in _FINISHES]


def _edition_matches_read(edition_key, read, registry, answer=None):
    sets = read.get("sets") or []
    numbers = read.get("numbers") or []
    if len(sets) != 1 or len(numbers) != 1:
        return False
    code, number = sets[0].lower(), numbers[0]
    if answer is not None and answer.get("stamp_source") == (code, number):
        return True
    return edition_key == (code, number) or scan_printing_review._matches_footer(
        edition_key, {"set": code, "number": number}, registry
    )


def needs_escalation(answer, *, footer=None):
    """Return True when a whole-card capture is unsettled and eligible for VLM escalation."""
    if footer or not isinstance(answer, dict):
        return False
    read = answer.get("read")
    if not isinstance(read, dict):
        return True
    if any(answer.get(k) for k in ("frame_conflict", "name_conflict", "collector_conflict", "stamp_check")):
        return True
    if any(read.get(k) for k in ("language_conflict", "foil_conflict")):
        return True
    proposals = answer.get("proposals") or []
    edition_props = [p for p in proposals if p.get("how") in scan_burst.EDITION_MATCHES]
    editions = {(p.get("set"), p.get("collector_number")) for p in edition_props}
    if len(editions) != 1:
        return True
    key = next(iter(editions))
    if not (key[0] and key[1]):
        return True
    edition_names = {p.get("canonical_name") or p.get("name") for p in edition_props if p.get("canonical_name") or p.get("name")}
    visual = answer.get("visual") or answer.get("collector_visual") or {}
    strong_art_settled = (
        all(p.get("how") in ("art and number", "name and number") for p in edition_props)
        and len(edition_names) == 1
        and visual.get("confidence") == "strong"
        and visual.get("names") == [next(iter(edition_names))]
        and read.get("name") in (None, next(iter(edition_names)))
    )
    if not strong_art_settled:
        if read.get("name_exact") is not True or not read.get("name"):
            return True
        if any(p.get("canonical_name") and p["canonical_name"] != read["name"] for p in edition_props):
            return True
    registry = scan_set_model.catalogue()
    if not _edition_matches_read(key, read, registry, answer):
        return True
    finishes = _paper_finishes(cards.printing(*key))
    if not finishes:
        return True
    if len(finishes) == 1:
        sole = finishes[0]
        if sole == "nonfoil" and read.get("foil"):
            if (
                read.get("foil_asterisk") is True
                and not read.get("finish_mark_near_number")
                and not read.get("finish_confirmed")
            ):
                return False
            return True
        return bool(sole in ("foil", "etched") and read.get("nonfoil"))
    if not scan_burst.confirmed_finish(answer):
        return True
    if read.get("foil") and len({"foil", "etched"}.intersection(finishes)) != 1:
        return True
    return bool(read.get("nonfoil") and "nonfoil" not in finishes)


def _photo_bytes(frame):
    return frame[0] if isinstance(frame, (tuple, list)) else frame


def _answer_corners(answer):
    for key in ("visual", "collector_visual"):
        corners = (answer.get(key) or {}).get("corners")
        if corners:
            return corners
    return answer.get("collector_outline")


def _corners_pair(primary, alternate, answer, corners_fn):
    pri_bytes = _photo_bytes(primary)
    alt_bytes = _photo_bytes(alternate) if alternate is not None else None
    if alt_bytes == pri_bytes:
        alt_bytes = None
    burst_corners = answer.get("_burst_corners")
    if isinstance(burst_corners, (tuple, list)) and len(burst_corners) == 2:
        pri_corners = burst_corners[0] or None
        alt_corners = (burst_corners[1] or None) if alt_bytes is not None else None
    else:
        pri_corners = None
        alt_corners = None
    existing = _answer_corners(answer)
    selected = answer.get("selected_frame")
    if pri_corners is None and existing and (alt_bytes is None or selected != "alternate"):
        pri_corners = existing
    if alt_corners is None and existing and alt_bytes is not None and selected == "alternate":
        alt_corners = existing
    if pri_corners is None and corners_fn is not None:
        pri_corners = corners_fn(pri_bytes)
    if alt_bytes is not None and alt_corners is None and corners_fn is not None:
        alt_corners = corners_fn(alt_bytes)
    return pri_bytes, pri_corners, alt_bytes, alt_corners


def _has_valid_ocr(answer):
    read = answer.get("read") or {}
    if read.get("name") or read.get("sets") or read.get("numbers"):
        return True
    return any(p.get("how") in scan_burst.EDITION_MATCHES for p in (answer.get("proposals") or ()))


def _defocus_metrics(pri_bytes, pri_corners, alt_bytes, alt_corners, answer):
    """Return ((max_title_lap, max_footer_lap)|None, (decoded_pri, decoded_alt)|None) while reusing decoded BGR."""
    if not (pri_bytes and pri_corners) or _has_valid_ocr(answer):
        return None, None
    frames = [(0, pri_bytes, pri_corners)]
    if alt_bytes is not None:
        if not alt_corners:
            return None, None
        frames.append((1, alt_bytes, alt_corners))
    title_laps = []
    footer_laps = []
    decoded_pair = [None, None]
    for slot, photo, corners in frames:
        decoded = scan_vlm._decode_bgr(photo)
        if decoded is None:
            return None, (tuple(decoded_pair) if any(decoded_pair) else None)
        decoded_pair[slot] = decoded
        cv2, np, bgr = decoded
        matrix = scan_vlm._norm_transform(cv2, np, corners, (bgr.shape[1], bgr.shape[0]))
        if matrix is None:
            return None, tuple(decoded_pair)
        title = scan_vlm._warp_panel(cv2, np, bgr, matrix, _DEFOCUS_TITLE_BOX, _DEFOCUS_TITLE_SIZE)
        footer = scan_vlm._warp_panel(cv2, np, bgr, matrix, _DEFOCUS_FOOTER_BOX, _DEFOCUS_FOOTER_SIZE)
        title_laps.append(float(cv2.Laplacian(cv2.cvtColor(title, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
        footer_laps.append(float(cv2.Laplacian(cv2.cvtColor(footer, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
    max_title = max(title_laps)
    max_footer = max(footer_laps)
    if max_title < _DEFOCUS_TITLE_LAP and max_footer < _DEFOCUS_FOOTER_LAP:
        return (round(max_title, 1), round(max_footer, 1)), tuple(decoded_pair)
    return None, tuple(decoded_pair)


def _candidate_names(answer):
    read = answer.get("read") or {}
    visual_names = []
    strong_visual = set()
    for key in ("visual", "collector_visual"):
        vis = answer.get(key) or {}
        names = [n for n in (vis.get("names") or ()) if isinstance(n, str) and n]
        for name in names:
            if name not in visual_names:
                visual_names.append(name)
        if vis.get("confidence") == "strong" and len(names) == 1:
            strong_visual.add(names[0])
    ocr_names = []
    for cand in (
        read.get("name"),
        answer.get("agreed_name"),
        *(p.get("canonical_name") or p.get("name") for p in answer.get("proposals") or ()),
    ):
        if isinstance(cand, str) and cand and cand not in ocr_names:
            ocr_names.append(cand)
    return visual_names, strong_visual, ocr_names


def _close_title_match(observed, canonical):
    folded_obs = cards.fold(observed)
    if not folded_obs:
        return False
    return any(
        SequenceMatcher(None, folded_obs, face).ratio() >= _CLOSE_TITLE_CUTOFF
        for face in cards.fold(canonical).split(" // ")
        if face
    )


def _lookup_printing(set_code, collector_number):
    if not (set_code and collector_number):
        return None
    for cand in dict.fromkeys((collector_number, _strip_zeros(collector_number))):
        if not cand:
            continue
        printing = cards.printing(set_code, cand)
        if scan._paper(printing) and printing.get("layout") not in card_index.NON_GAME_LAYOUTS:
            return printing
    return None


def _resolve_card_name(raw_name, vlm_set, vlm_num, visual_names, ocr_names):
    if not isinstance(raw_name, str):
        return None
    text = " ".join(raw_name.split()).strip()
    if not text:
        return None
    direct = cards.resolve(text)
    if direct:
        return direct
    if printing := _lookup_printing(vlm_set, vlm_num):
        p_name = cards.resolve(printing["name"])
        if p_name and _close_title_match(text, p_name):
            return p_name
    for cand in (*visual_names, *ocr_names):
        resolved_cand = cards.resolve(cand)
        if resolved_cand and _close_title_match(text, resolved_cand):
            return resolved_cand
    return None


def _paper_map(resolved_name, fallback_printing=None):
    paper = scan_printing_review.paper_for(resolved_name)
    if fallback_printing is not None:
        key = (fallback_printing["set"], fallback_printing["collector_number"])
        if key not in paper:
            paper = {key: fallback_printing, **paper}
    return paper


def _observed_art_id(answer):
    return (
        answer.get("front_illustration_id")
        or (answer.get("visual") or {}).get("front_illustration_id")
        or (answer.get("collector_visual") or {}).get("front_illustration_id")
    )


def _lookup_unknown_set_variant(vlm_set, vlm_num, resolved_name, answer):
    """Recover a single-char OCR set-code typo only when set is unknown, number is exact, hit is unique, and art agrees."""
    if not (vlm_set and vlm_num) or scan.known_set_code(vlm_set):
        return None
    norm_num = _strip_zeros(vlm_num.lower())
    hits = {}
    for variant in scan._set_variants(vlm_set)[1:]:
        cand = _lookup_printing(variant, vlm_num)
        if cand is None or cards.resolve(cand["name"]) != resolved_name:
            continue
        cand_num = (cand.get("collector_number") or "").lower()
        if cand_num not in (vlm_num.lower(), norm_num):
            continue
        hits[(cand["set"], cand["collector_number"])] = cand
    if len(hits) != 1:
        return None
    printing = next(iter(hits.values()))
    art = _observed_art_id(answer)
    if art and scan_capture_printing._art_contradicts(printing, art):
        return None
    return printing


def _name_only_answer(answer, resolved_name, vlm_lang, vlm_set, vlm_num):
    """Keep confirmed card name while holding unresolved or missing printings in review."""
    read = answer.get("read") or {}
    editions = [p for p in (answer.get("proposals") or ()) if p.get("how") in scan_burst.EDITION_MATCHES]
    existing_valid = bool(editions) and all(
        cards.printing(p.get("set"), p.get("collector_number")) is not None
        and (p.get("canonical_name") or p.get("name")) == resolved_name
        for p in editions
    )
    unattested_vlm = not vlm_set or not scan.known_set_code(vlm_set)
    if existing_valid and unattested_vlm and not answer.get("name_conflict"):
        if read.get("name_exact") is True and read.get("name") == resolved_name:
            return answer
        return {**answer, "read": {**read, "name": resolved_name, "name_exact": True}}
    if not answer.get("frame_conflict") and not answer.get("name_conflict") and (not editions or existing_valid):
        if read.get("name_exact") is True and read.get("name") == resolved_name:
            return answer
        if existing_valid:
            return {**answer, "read": {**read, "name": resolved_name, "name_exact": True}}
    lang = vlm_lang or ("" if read.get("language_conflict") or answer.get("frame_conflict") else read.get("language", ""))
    updated_read = {
        k: v for k, v in read.items()
        if k not in (
            "foil", "nonfoil", "foil_conflict", "foil_asterisk",
            "finish_mark_near_number", "finish_confirmed", "pixel_dot",
            "set_inferred_from_fraction", "damaged_set_word",
        )
    }
    updated_read.update(name=resolved_name, name_exact=True, sets=[], numbers=[], foil=False, language=lang)
    if vlm_lang:
        updated_read.pop("language_conflict", None)
    existing = [
        dict(p, how="name", language=lang)
        for p in (answer.get("proposals") or ())
        if (p.get("canonical_name") or p.get("name")) == resolved_name
        and cards.printing(p.get("set"), p.get("collector_number")) is not None
    ]
    if not existing:
        paper = _paper_map(resolved_name)
        existing = [scan._proposal(p, resolved_name, "name", updated_read) for p in list(paper.values())[:scan.MAX_NAME_ONLY]]
    if vlm_set and vlm_num and scan.known_set_code(vlm_set):
        message = f"Read {resolved_name}, but {vlm_set.upper()} {vlm_num} is not in the catalogue: choose the printing."
    else:
        message = f"Read {resolved_name}; its printing wasn't read, so choose the printing."
    result = {
        k: v for k, v in answer.items()
        if k not in ("frame_conflict", "name_conflict", "agreed_name", "rejected_edition", "title_observations",
                     "stamp_check", "stamp_source", "nonfoil_panel", "_burst_corners")
    }
    if "visual" in result and result["visual"].get("names") != [resolved_name]:
        vis = dict(result["visual"])
        vis["names"] = [resolved_name]
        vis["confidence"] = "review"
        result["visual"] = vis
    result.update(read=updated_read, proposals=existing, message=message)
    return result


def _matched_message(name, code, number, visual_corroborated):
    if visual_corroborated:
        return f"Matched {name}, {code.upper()} {number}, by its collector details and illustration."
    return f"Matched {name}, {code.upper()} {number}, by VLM."


def _resolved_proposals(printing, resolved_name, how, updated_read, paper, registry):
    code, number = printing["set"], printing["collector_number"]
    seen = set()
    rows = []
    candidates = [
        ((code, number), printing),
        *(
            (k, p_row)
            for k, p_row in paper.items()
            if scan_printing_review._matches_footer(k, {"set": code, "number": number}, registry)
        ),
    ]
    for key, p_row in candidates:
        if key in seen:
            continue
        seen.add(key)
        rows.append(scan._proposal(p_row, resolved_name, "name and number", updated_read))
    reprinted = scan._list_reprints(rows, updated_read, resolved_name)
    if how != "name and number":
        return [dict(p, how=how) if p.get("how") == "name and number" else p for p in reprinted]
    return reprinted


def _apply_twins_and_finish(answer, read, updated_read, printing, paper, reprinted, resolved_name, vlm, visual_corroborated):
    code, number = printing["set"], printing["collector_number"]
    lang = updated_read["language"]
    vlm_mark = vlm.get("finish_mark")
    vlm_foil_vis = vlm.get("foil_visual")
    vlm_stamp = vlm.get("prerelease_date_stamp") is True
    vlm_legibility = vlm.get("legibility")
    has_pixel_dot = bool(answer.get("nonfoil_panel") or read.get("pixel_dot") or read.get("nonfoil"))
    has_ocr_foil = bool(read.get("foil"))
    has_ocr_foil_conflict = bool(read.get("foil_conflict"))

    confirmed_twins = [p for p in reprinted["proposals"] if p.get("how") in scan_burst.EDITION_MATCHES]
    datestamped_twins = [
        p for p in confirmed_twins
        if (paper.get((p["set"], p["collector_number"])) or cards.printing(p["set"], p["collector_number"]) or {}).get("datestamped_prerelease")
    ]

    base_out = {
        k: v for k, v in answer.items()
        if k not in (
            "frame_conflict", "name_conflict", "collector_conflict", "agreed_name",
            "rejected_edition", "title_observations", "nonfoil_panel", "stamp_check", "stamp_source",
            "_burst_corners",
        )
    }
    if "visual" in base_out and resolved_name not in (base_out["visual"].get("names") or ()):
        base_out["visual"] = {**base_out["visual"], "confidence": "review", "names": [resolved_name]}

    if vlm_stamp:
        if len(datestamped_twins) == 1:
            twin = dict(datestamped_twins[0])
            t_key = (twin["set"], twin["collector_number"])
            if t_key != (code, number):
                twin["footer_codes"] = [code]
                twin["footer_number"] = number
            twin_finishes = _paper_finishes(paper.get(t_key) or cards.printing(*t_key))
            if (
                twin_finishes == ["foil"]
                and vlm_mark == "star"
                and vlm_legibility == "clear"
                and vlm_foil_vis != "nonfoil"
                and bool(lang)
                and not updated_read.get("language_conflict")
                and not has_pixel_dot
                and not has_ocr_foil_conflict
                and not read.get("nonfoil")
            ):
                twin["finish"] = "foil"
                updated_read.update(foil=True, nonfoil=False, finish_confirmed=True, finish_mark_near_number=True)
                base_out.update(
                    read=updated_read,
                    proposals=[twin],
                    stamp_source=(code, number),
                    message=f"Matched {resolved_name}, {twin['set'].upper()} {twin['collector_number']}, "
                            "by its collector details and prerelease stamp.",
                )
                return base_out
            if vlm_mark != "dot":
                twin["finish"] = scan._finish(paper.get(t_key) or cards.printing(*t_key) or {}, True)
            others = [p for p in reprinted["proposals"] if (p["set"], p["collector_number"]) != t_key]
            base_out.update(
                read=updated_read,
                proposals=[twin, *others],
                stamp_check=reprinted.get("stamp_check") or "Check the artwork for a prerelease date stamp.",
                stamp_source=reprinted.get("stamp_source") or (code, number),
                message=f"Detected a prerelease date stamp on {resolved_name}. Check the stamped printing and finish.",
            )
            return base_out
        held = [dict(p, how="name") for p in reprinted["proposals"]]
        base_out.update(
            read=updated_read,
            proposals=held,
            collector_conflict=True,
            stamp_check="Check the artwork for a prerelease date stamp.",
            message=f"Detected a prerelease date stamp on {resolved_name}, but no matching stamped twin is in the catalogue.",
        )
        return base_out

    finishes = _paper_finishes(printing)
    has_twins = len(confirmed_twins) > 1 or bool(reprinted.get("stamp_check"))

    if not has_twins and len(finishes) == 1:
        sole = finishes[0]
        if sole == "nonfoil" and vlm_mark == "dot" and vlm_legibility == "clear" and not has_ocr_foil and not has_ocr_foil_conflict:
            updated_read.update(nonfoil=True, foil=False)
            if lang and not updated_read.get("language_conflict"):
                updated_read.update(finish_confirmed=True, finish_mark_near_number=True)
        elif (
            sole == "foil"
            and vlm_mark == "star"
            and vlm_legibility == "clear"
            and vlm_foil_vis != "nonfoil"
            and not has_pixel_dot
            and not has_ocr_foil_conflict
            and not read.get("nonfoil")
        ):
            updated_read.update(foil=True, nonfoil=False)
            if lang and not updated_read.get("language_conflict"):
                updated_read.update(finish_confirmed=True, finish_mark_near_number=True)
        proposals = [dict(p, finish=sole, language=lang) for p in reprinted["proposals"]]
        base_out.update(
            read=updated_read,
            proposals=proposals,
            message=_matched_message(resolved_name, code, number, visual_corroborated),
        )
        return base_out

    pixel_dot_same_printing = (
        answer.get("nonfoil_panel") == (resolved_name, code, number, lang)
        or (
            bool(read.get("pixel_dot") or read.get("nonfoil"))
            and not answer.get("collector_conflict")
            and not answer.get("frame_conflict")
            and not read.get("language_conflict")
            and read.get("sets") == [code.upper()]
            and read.get("numbers") == [number]
            and read.get("language") == lang
        )
    )
    can_confirm_nonfoil = (
        vlm_mark == "dot"
        and (vlm_legibility == "clear" or (vlm_legibility == "partial" and pixel_dot_same_printing))
        and vlm.get("prerelease_date_stamp") is False
        and bool(lang)
        and not updated_read.get("language_conflict")
        and "nonfoil" in finishes
        and not has_ocr_foil
        and not has_ocr_foil_conflict
    )
    can_confirm_foil = (
        vlm_mark == "star"
        and vlm_legibility == "clear"
        and vlm_foil_vis != "nonfoil"
        and bool(lang)
        and not updated_read.get("language_conflict")
        and "foil" in finishes
        and "etched" not in finishes
        and not has_pixel_dot
        and not has_ocr_foil_conflict
        and not read.get("nonfoil")
    )
    if can_confirm_nonfoil:
        updated_read.update(foil=False, nonfoil=True, finish_confirmed=True, finish_mark_near_number=True)
    elif can_confirm_foil:
        updated_read.update(foil=True, nonfoil=False, finish_confirmed=True, finish_mark_near_number=True)
    else:
        star_vs_dot = vlm_mark == "star" and (has_pixel_dot or read.get("nonfoil")) and vlm_foil_vis != "nonfoil"
        if has_ocr_foil_conflict or (vlm_mark == "dot" and has_ocr_foil) or star_vs_dot:
            updated_read["foil_conflict"] = True
        elif (vlm_mark == "dot" or (read.get("nonfoil") and vlm_mark != "star")) and not has_ocr_foil and "nonfoil" in finishes:
            updated_read["nonfoil"] = True
        elif read.get("foil") and not has_pixel_dot and vlm_mark != "dot" and "foil" in finishes:
            updated_read["foil"] = True

    proposals = [
        dict(
            p,
            finish=scan._finish(paper.get((p["set"], p["collector_number"])) or cards.printing(p["set"], p["collector_number"]) or {}, updated_read["foil"]),
            language=lang,
        )
        for p in reprinted["proposals"]
    ]
    if reprinted.get("stamp_check"):
        base_out["stamp_check"] = reprinted["stamp_check"]
    if reprinted.get("stamp_source"):
        base_out["stamp_source"] = reprinted["stamp_source"]
    if len(proposals) == 1 and proposals[0].get("how") in scan_burst.EDITION_MATCHES:
        msg = (_matched_message(resolved_name, code, number, visual_corroborated)
               if updated_read.get("finish_confirmed")
               else f"Read {resolved_name}, {code.upper()} {number}. Choose its finish.")
    else:
        msg = reprinted.get("message") or _matched_message(resolved_name, code, number, visual_corroborated)
    base_out.update(read=updated_read, proposals=proposals, message=msg)
    return scan_capture_printing.check_stamped_finish(base_out)


def escalate(primary, alternate, answer, *, corners_fn=None):
    """Escalate an unsettled whole-card capture to the local VLM with strict catalogue verification."""
    if not needs_escalation(answer):
        return answer
    pri_bytes, pri_corners, alt_bytes, alt_corners = _corners_pair(primary, alternate, answer, corners_fn)
    defocused, decoded = _defocus_metrics(pri_bytes, pri_corners, alt_bytes, alt_corners, answer)
    if defocused is not None:
        max_title, max_footer = defocused
        scan_trace.event("vlm", skipped="defocused", max_title_lap=max_title, max_footer_lap=max_footer)
        return answer
    vlm = (
        scan_vlm.read_card(pri_bytes, pri_corners, alt_bytes, alt_corners, decoded=decoded)
        if decoded is not None
        else scan_vlm.read_card(pri_bytes, pri_corners, alt_bytes, alt_corners)
    )
    if vlm is None or vlm.get("is_mtg_card") is not True:
        return answer

    visual_names, strong_visual, ocr_names = _candidate_names(answer)
    vlm_set = (vlm.get("set_code") or "").strip().lower()
    vlm_num = _normalize_num(vlm.get("collector_number"))
    resolved_name = _resolve_card_name(vlm.get("name"), vlm_set, vlm_num, visual_names, ocr_names)
    if not resolved_name:
        scan_trace.event("vlm-resolve", outcome="unknown-card-name", raw=vlm.get("name"))
        return answer
    card = cards.card(resolved_name)
    if card is not None and not card.get("paper"):
        scan_trace.event("vlm-resolve", outcome="non-paper-card", name=resolved_name)
        return answer

    direct_printing = _lookup_printing(vlm_set, vlm_num)
    if direct_printing is None:
        direct_printing = _lookup_unknown_set_variant(vlm_set, vlm_num, resolved_name, answer)
    printing_corroborated = (
        direct_printing is not None and cards.resolve(direct_printing["name"]) == resolved_name
    )
    if strong_visual and resolved_name not in strong_visual and not printing_corroborated:
        scan_trace.event("vlm-resolve", outcome="strong-visual-conflict", vlm=resolved_name, visual=sorted(strong_visual))
        return answer
    visual_corroborated = resolved_name in visual_names
    ocr_corroborated = any(
        cards.resolve(cand) == resolved_name or _close_title_match(cand, resolved_name)
        for cand in ocr_names
    )
    if not (visual_corroborated or ocr_corroborated or printing_corroborated):
        scan_trace.event("vlm-resolve", outcome="uncorroborated", vlm=resolved_name)
        return answer

    vlm_lang = _normalize_lang(vlm.get("language"))
    if not printing_corroborated:
        scan_trace.event("vlm-resolve", outcome="name-only-missing-printing", name=resolved_name, set=vlm_set, number=vlm_num)
        return _name_only_answer(answer, resolved_name, vlm_lang, vlm_set, vlm_num)

    read = answer.get("read") or {}
    lang_fallback = (
        ""
        if read.get("language_conflict") or answer.get("frame_conflict") or answer.get("collector_conflict")
        else read.get("language", "")
    )
    lang = vlm_lang or lang_fallback
    updated_read = {
        k: v for k, v in read.items()
        if k not in (
            "foil", "nonfoil", "foil_conflict", "foil_asterisk",
            "finish_mark_near_number", "finish_confirmed", "pixel_dot",
            "language_conflict", "set_inferred_from_fraction", "damaged_set_word",
        )
    }
    if not lang and read.get("language_conflict"):
        updated_read["language_conflict"] = True
    code, number = direct_printing["set"], direct_printing["collector_number"]
    updated_read.update(
        name=resolved_name,
        name_exact=True,
        sets=[code.upper()],
        numbers=[number],
        foil=False,
        language=lang,
        set_near_number=True,
    )

    paper = _paper_map(resolved_name, direct_printing)
    registry = scan_set_model.catalogue()
    how = "art and number" if visual_corroborated else "name and number"
    proposals = _resolved_proposals(direct_printing, resolved_name, how, updated_read, paper, registry)
    reprinted = scan_capture_printing.check_reprints({"read": updated_read, "proposals": proposals, "message": ""})
    resolved = _apply_twins_and_finish(
        answer, read, updated_read, direct_printing, paper, reprinted, resolved_name, vlm, visual_corroborated
    )
    resolved = scan_capture_printing.check_missing_source(resolved)
    scan_trace.event(
        "vlm-resolve",
        outcome="resolved",
        name=resolved_name,
        set=code,
        number=number,
        finish_confirmed=bool(resolved["read"].get("finish_confirmed")),
        stamp_check=bool(resolved.get("stamp_check")),
    )
    return resolved
