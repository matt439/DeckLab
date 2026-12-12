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


def _recover_panel_code(photo, corners, evidence, paper, registry):
    """An exact title and repeated physical number can constrain a noisy set/language row."""
    number, old = evidence.get("number"), evidence.get("set")
    if (not number or any(evidence.get(k) for k in ("conflict", "language_conflict", "foil", "nonfoil", "foil_conflict"))
            or (old and _known_code(old, paper, registry))):
        return evidence
    numbered = [key for key in paper if scan_printing_review._matches_footer(key, {"number": number}, registry)]
    if not numbered:
        return evidence
    row = scan_collector_rows.rectified_code(photo, corners, number)
    if not row:
        row = scan_collector_rows.compact_code(photo, corners, number)
        if not row or not any(scan_printing_review._matches_footer(key, {"set": row["set"]}, registry)
                              for key in numbered):
            return evidence
    code = row["set"]
    spellings = {code} if _known_code(code, paper, registry) else set(scan._set_variants(code))
    if not any(scan_printing_review._matches_footer(key, {"set": s}, registry) for key in numbered for s in spellings):
        return evidence
    # The wide pass can join a bad punctuation read onto the code. Competing
    # literal codes, unrelated words and language disagreements stay in review.
    if old and not any(old.startswith(s) for s in scan._set_variants(code)):
        return evidence
    if evidence.get("language") and row.get("language") != evidence["language"]:
        return dict(evidence, language_conflict=True)
    return {"number": number, **row}


def _merge(previous, panel, paper, registry):
    """Return compatible observations, or None if the two reads genuinely disagree."""
    if "number" in previous and "number" in panel and previous["number"] != panel["number"]:
        if (not previous.get("set") and len(panel) == 2
                and not any(scan_printing_review._matches_footer(key, {"number": previous["number"]}, registry)
                            for key in paper)
                and any(scan_printing_review._matches_footer(key, panel, registry) for key in paper)):
            return dict(panel)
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


def _pending(answer, read, paper, *, require_choice, message, populate=False):
    known_name = _known_name(answer) or next(
        (p.get("canonical_name") or p.get("name") for p in paper.values()), None)
    proposals = answer["proposals"]
    if populate:
        proposals = [p for p in proposals
                     if (p["set"], p["collector_number"]) in paper
                     or (known_name and p.get("canonical_name") == known_name)]
        if not proposals and paper:
            choices = [scan._proposal(p, known_name or p["name"], "name", read)
                       for p in list(paper.values())[:scan.MAX_NAME_ONLY]]
            return dict(answer, read=read, proposals=choices, message=message)
    choices = []
    for p in proposals:
        choice = dict(p, language=read["language"])
        if require_choice:
            choice["how"] = "name"
        key = p["set"], p["collector_number"]
        printing = paper.get(key) or cards.printing(*key)
        if printing:
            choice["finish"] = scan._finish(printing, read["foil"])
        choices.append(choice)
    return dict(answer, read=read, proposals=choices, message=message)


def _clean_read(read, paper, registry):
    """Drop impossible OCR echoes and unattested set variants when known printings disambiguate them."""
    updated = read
    if len(read["numbers"]) > 1:
        valid_numbers = [
            n for n in read["numbers"]
            if any(scan_printing_review._matches_footer(key, {"number": n}, registry) for key in paper)]
        if valid_numbers and len(valid_numbers) < len(read["numbers"]):
            updated = dict(updated, numbers=valid_numbers)
    if len(read["sets"]) > 1:
        valid_sets = [s for s in read["sets"] if _known_code(s.lower(), paper, registry)]
        dropped = [s for s in read["sets"] if s not in valid_sets]
        if len(valid_sets) == 1 and dropped and all(scan._single_char_ocr_noise(valid_sets[0], d) for d in dropped):
            updated = dict(updated, sets=valid_sets)
    return updated


def _panel_evidence(photo, corners, paper, registry, read, previous, finish_only):
    evidence = scan_printing_footer.evidence(
        photo, paper.values(), corners, registry=registry, include_marks=True,
        first_pass_only=finish_only, expected_code=previous.get("set") if finish_only else None)
    # OCR can read the number on the whole card but mix another line into the
    # panel's rarity/number row. Locate that row independently before associating
    # the measured dot with the edition. The other frame must still corroborate it.
    locate_dot = (evidence.get("pixel_dot") and evidence.get("set") == previous.get("set")
                  and not (evidence.get("foil_conflict") or evidence.get("language_conflict")))
    if not (evidence.get("number") or evidence.get("conflict")) and (not previous.get("number") or locate_dot):
        evidence = _complete_number(photo, corners, evidence, paper, registry)
    if read["name_exact"] and not finish_only:
        evidence = _recover_panel_code(photo, corners, evidence, paper, registry)
    return evidence


def _panel_matches(evidence, paper, registry):
    if not (evidence.get("set") and evidence.get("number") and not evidence.get("conflict")):
        return False
    code = evidence["set"]
    codes = [code] if _known_code(code, paper, registry) else scan._set_variants(code)
    return any(scan_printing_review._matches_footer(key, {"set": c, "number": evidence["number"]}, registry)
               for key in paper for c in codes)


def _merge_panel_reads(first, retry, paper, registry):
    """Return compatible panel evidence and whether its fields came from the new outline."""
    if retry.get("conflict"):
        return retry, False
    code, next_code = first.get("set"), retry.get("set")
    if ((first.get("number") and retry.get("number") and first["number"] != retry["number"])
            or (code and next_code and code != next_code and
                not ((not _known_code(code, paper, registry) and next_code in scan._set_variants(code)) or
                     (not _known_code(next_code, paper, registry) and code in scan._set_variants(next_code))))):
        return {"conflict": True}, False
    use_retry = bool(_panel_matches(retry, paper, registry) or
                     (not (first.get("set") or first.get("number")) and (next_code or retry.get("number"))))
    winner = retry if use_retry else first
    language_conflict = (retry.get("language_conflict") or first.get("language_conflict") or
                         (first.get("language") and retry.get("language") and first["language"] != retry["language"]))
    marks = scan.merged_finish_marks(first, retry)
    if language_conflict or marks["foil_conflict"]:
        # The number and set still agree. The inconsistent observations cannot
        # establish a treatment or supply a language for this copy.
        winner = {**winner, **scan.merged_finish_marks({"foil_conflict": marks["foil_conflict"]})}
        if language_conflict:
            winner.update(language="", language_conflict=True)
    elif winner is retry and _panel_matches(first, paper, registry):
        # Both passes saw the same literal edition. Keep any existing mark,
        # without promoting repeated OCR on this one photo into confirmation.
        winner = {**retry, **marks}
    if not language_conflict and not winner.get("language") and first.get("language"):
        winner = dict(winner, language=first["language"])
    return winner, use_retry


def refine(photo, answer):
    """Keep title, footer and any reference confirmation tied to one physical copy."""
    original_read = read = answer["read"]
    name = _known_name(answer)
    paper = scan_printing_review.paper_for(name) if name else {}
    registry = scan_set_model.catalogue() if paper else {}
    if paper and (len(read["sets"]) > 1 or len(read["numbers"]) > 1):
        cleaned = _clean_read(read, paper, registry)
        if cleaned is not read:
            read = cleaned
            answer = dict(answer, read=read)
    if len(read["sets"]) > 1 or len(read["numbers"]) > 1:
        return answer
    previous = _literal(read)
    confirmed = [p for p in answer["proposals"] if p["how"] in ("name and number", "art and number")]
    # A guessed set spelling is still worth rereading, even for a single-finish
    # edition. A second frame can otherwise appear to contradict the first.
    correction = None
    if (name and len(previous) == 2 and len(confirmed) == 1 and confirmed[0]["canonical_name"] == name
            and confirmed[0]["collector_number"] == previous["number"]
            and confirmed[0]["set"] in scan._set_variants(previous["set"])[1:]
            and not scan.known_set_code(previous["set"])):
        correction = {"set": confirmed[0]["set"], "number": previous["number"]}
    finish_only = len(previous) == 2 and bool(confirmed) and not correction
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
    if not paper:
        return answer
    if finish_only:
        if not any(scan_printing_review._matches_footer((p["set"], p["collector_number"]), previous, registry)
                   for p in confirmed):
            return answer
    corners = answer.get("visual", {}).get("corners") or answer.get("collector_visual", {}).get("corners")
    if correction and not corners and scan_visual.available():
        detection = scan_visual.identify(photo)
        corners = (detection or {}).get("corners")
    corners = corners or scan_focus.guide_corners(photo)
    if not corners and not correction and not finish_only and not answer.get("visual") and scan_visual.available():
        detection = scan_visual.identify(photo)
        corners = (detection or {}).get("corners")
    if not corners:
        corners = scan_focus.guide_corners(photo, allow_clipped=True)
    if not corners:
        scan_trace.event("printing-panel", outcome="no-outline")
        return answer
    evidence = _panel_evidence(photo, corners, paper, registry, read, previous, finish_only)
    # The outer rim can cross the edge of the phone's crop. Keep a successful
    # in-frame read. Try the projected rim when the first panel was inconclusive.
    has_marks = evidence.get("finish_confirmed") or evidence.get("finish_mark_near_number")
    collector_visual = answer.get("collector_visual")
    review_partial = (not correction and bool(collector_visual) and not answer.get("visual")
                      and collector_visual.get("confidence") != "strong" and not finish_only
                      and not any(evidence.get(k) for k in ("conflict", "foil_conflict", "language_conflict"))
                      and not _panel_matches(evidence, paper, registry)
                      and bool(evidence.get("number")))
    if (not correction and not (answer.get("visual") or collector_visual)
            and not any(evidence.get(k) for k in ("conflict", "foil_conflict", "language_conflict"))
            and (not _panel_matches(evidence, paper, registry) or (finish_only and not has_marks))):
        new_outline = scan_focus.guide_corners(photo, allow_clipped=True)
        if new_outline and new_outline != corners:
            retry = _panel_evidence(photo, new_outline, paper, registry, read, previous, finish_only)
            evidence, use_retry = _merge_panel_reads(evidence, retry, paper, registry)
            if use_retry:
                corners = new_outline
            if evidence.get("conflict"):
                finish_only = False  # conflicting literal panels must reach printing review
        has_marks = evidence.get("finish_confirmed") or evidence.get("finish_mark_near_number")
        if (finish_only and not has_marks and len(confirmed) > 1
                and not any(evidence.get(k) for k in ("conflict", "foil_conflict", "language_conflict"))
                and (read["name_exact"] or read["name"] == name)
                and check_reprints(answer).get("stamp_source") and scan_visual.available()):
            # With a verified date-stamped sibling, this glyph can settle the
            # printing as well as the finish. Try the pictured card's own outline.
            detection = scan_visual.identify(photo)
            if (detection and detection["confidence"] == "strong" and detection["candidates"]
                    and scan_visual.card_name(detection["candidates"][0]) == name
                    and detection["corners"] != corners):
                retry = _panel_evidence(photo, detection["corners"], paper, registry, read, previous, finish_only)
                evidence, use_retry = _merge_panel_reads(evidence, retry, paper, registry)
                if use_retry:
                    corners = detection["corners"]
                if evidence.get("conflict"):
                    finish_only = False
    base_answer = answer
    use_retry = False
    for attempt in (0, 1):
        answer = base_answer
        scan_trace.event("printing-panel", outcome="conflict" if evidence.get("conflict") else "read" if evidence else "empty",
                         evidence={k: evidence[k] for k in ("set", "number", "language", "foil", "nonfoil",
                                                            "foil_conflict", "language_conflict", "finish_confirmed")
                                   if k in evidence})
        if read["name_exact"] and not finish_only and not correction:
            # Keep the located outline for a possible burst retry without detecting it twice.
            # This internal geometry stays with its original frame.
            answer = dict(answer, collector_outline=corners)
        panel = {key: evidence[key] for key in ("set", "number") if key in evidence}
        if correction and panel != correction and not evidence.get("conflict"):
            # An incomplete or equally noisy panel cannot validate the spelling.
            # A third set or a different number is positive evidence of a dispute.
            if all(value in (previous[key], correction[key]) for key, value in panel.items()):
                return answer
            evidence = dict(evidence, conflict=True)
        # Keep a measured dot with the two printed rows on this exposure. Another
        # exposure can corroborate it even if wider OCR misread a set-code letter.
        if (read["name_exact"] and evidence.get("pixel_dot") and evidence.get("finish_mark_near_number")
                and evidence.get("nonfoil") and len(panel) == 2 and evidence.get("language")
                and read["language"] in ("", evidence["language"]) and not evidence.get("conflict")
                and not any(r.get(k) for r in (read, evidence) for k in ("foil", "foil_conflict", "language_conflict"))):
            answer = dict(answer, nonfoil_panel=(name, panel["set"], panel["number"], evidence["language"]))
        # Tesseract often renders the centered dot as an ASCII asterisk. Once the
        # same frame's pixels resolve it, retain conflicts with actual star glyphs.
        mark_read = read
        if (evidence.get("pixel_dot") and read.get("foil_asterisk")
                and (panel == correction or all(panel.get(key) == value for key, value in previous.items()))
                and (not read.get("language") or read["language"] == evidence.get("language"))):
            mark_read = dict(read, foil=False, foil_asterisk=False)
        if correction and panel == correction:
            # A mark beside the guessed spelling cannot confirm the treatment of
            # the corrected edition. Keep a genuine conflict with the physical panel.
            mark_read = {"foil_conflict": scan.merged_finish_marks(mark_read, evidence)["foil_conflict"]}
        if finish_only:
            # An unsharpened matching panel can resolve or dispute the first OCR
            # observation. Re-reading weak punctuation on the same pixels supplies no confirmation.
            if len(panel) != 2 or not any(scan_printing_review._matches_footer(k, panel, registry) for k in paper):
                if (read.get("foil_asterisk") and evidence.get("pixel_dot") and evidence.get("nonfoil")
                        and not evidence.get("conflict") and not evidence.get("foil_conflict")
                        and not evidence.get("language_conflict")
                        and not ("number" in panel and panel["number"] != previous["number"])
                        and panel.get("set") in (previous.get("set"), (correction or {}).get("set"))
                        and (not read.get("language") or evidence.get("language") == read["language"])):
                    answer = scan.merge_language(answer, read, evidence)
                    if answer["read"].get("language_conflict"):
                        return answer
                    cleared = scan.merged_finish_marks(dict(read, foil=False, foil_asterisk=False), evidence)
                    cleared["finish_mark_near_number"] = False
                    cleared["finish_confirmed"] = False
                    return scan.apply_finish_marks(answer, cleared)
                return answer
            if panel == previous:
                answer = scan.merge_language(answer, read, evidence)
                if answer["read"].get("language_conflict"):
                    # An inconsistent panel cannot supply a treatment.
                    if evidence.get("foil_conflict"):
                        return scan.apply_finish_marks(answer, scan.merged_finish_marks(read, evidence))
                    return answer
                marks = scan.merged_finish_marks(mark_read, evidence)
                if (read.get("foil_asterisk") and evidence.get("foil") and not evidence.get("nonfoil")
                        and not evidence.get("foil_conflict") and not evidence.get("finish_confirmed")):
                    marks["foil_asterisk"] = True
                return scan.apply_finish_marks(answer, marks)
            evidence = panel  # A different known printing can dispute the edition, but cannot supply its finish.
        fields = None if evidence.get("conflict") else _merge(previous, panel, paper, registry)
        languages = {lang for lang in (read["language"], evidence.get("language") if panel else None) if lang}
        language_conflict = read.get("language_conflict") or evidence.get("language_conflict") or len(languages) > 1
        marks = scan.merged_finish_marks(mark_read, evidence if panel else {"foil_conflict": evidence.get("foil_conflict")})
        if correction and language_conflict:
            marks = scan.merged_finish_marks({"foil_conflict": marks["foil_conflict"]})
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
            review = _pending(answer, updated, paper, require_choice=True, populate=True,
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
        elif len(fields) == 1 and (attempt == 0 or use_retry):
            printing = scan_printing_review.confirm_partial(photo, name, updated, corners)
            if printing:
                choice = scan._proposal(printing, name, scan.REFERENCE_MATCH, updated)
                return dict(answer, read=updated, proposals=[choice],
                            message=f"Matched {name}, {choice['set'].upper()} {choice['collector_number']}, "
                                    "by its collector detail and printing reference.")
        if attempt == 0 and review_partial:
            new_outline = scan_focus.guide_corners(photo, allow_clipped=True)
            if new_outline and new_outline != corners:
                retry = _panel_evidence(photo, new_outline, paper, registry, read, previous, finish_only)
                evidence, use_retry = _merge_panel_reads(evidence, retry, paper, registry)
                if use_retry:
                    corners = new_outline
                continue
        break
    same_marks = all(bool(updated.get(k)) == bool(original_read.get(k)) for k in (
        "foil", "nonfoil", "foil_conflict", "foil_asterisk", "finish_mark_near_number", "finish_confirmed",
        "language_conflict"))
    if (fields == previous and same_marks and updated["sets"] == original_read["sets"]
            and updated["numbers"] == original_read["numbers"]
            and updated["language"] == original_read["language"]):
        return answer
    # An additional observation can rule out an earlier number-only choice.
    message = f"Check the printing of {name} against the collector details." if fields != previous else answer["message"]
    return _pending(answer, updated, paper, require_choice=fields != previous, message=message,
                    populate=fields != previous)


def _needs_finish_recheck(answer):
    read = answer["read"]
    if answer.get("collector_conflict") or read.get("foil_conflict") or read.get("language_conflict"):
        return False
    if answer.get("nonfoil_panel") or (read.get("nonfoil") and read.get("finish_mark_near_number")):
        return False
    if read.get("foil") and not read.get("foil_asterisk") and read.get("finish_mark_near_number"):
        return False
    return True


def recheck_burst_finish(photos, first, second, chosen, *, corners_for_photo):
    """Recheck unconfirmed finish exposures independently on their own physical pixels."""
    from . import scan_burst

    _, answer = chosen
    if (not isinstance(photos, (tuple, list)) or len(photos) != 2 or photos[0] == photos[1]
            or any(answer.get(k) for k in ("frame_conflict", "name_conflict", "collector_conflict"))
            or scan_burst.confirmed_finish(answer)):
        return chosen
    read = answer["read"]
    editions = scan_burst._editions(answer)
    if (len(read["sets"]) != 1 or len(read["numbers"]) != 1 or read.get("language_conflict")
            or not (len(editions) == 1 or (answer.get("stamp_source") and len(editions) == 2))):
        return chosen
    if read.get("foil_conflict") and not any(frame[1]["read"].get("foil_asterisk") for frame in (first, second)):
        return chosen
    name = _known_name(answer) or next(
        (p["canonical_name"] for p in answer["proposals"] if p.get("canonical_name")), None)
    if not name:
        return chosen
    paper = scan_printing_review.paper_for(name)
    if not paper:
        return chosen
    target_code, target_number = read["sets"][0].lower(), read["numbers"][0]
    if not answer.get("stamp_source"):
        key = next(iter(editions))
        printing = cards.printing(*key) or paper.get(key) or {}
        if len(printing.get("finishes") or ()) < 2 and not read.get("foil_asterisk") and not read.get("foil_conflict"):
            return chosen
    registry = scan_set_model.catalogue()

    def recheck_frame(photo, frame):
        f_lines, f_ans = frame
        if not _needs_finish_recheck(f_ans):
            return frame, False
        corners = corners_for_photo(photo) if corners_for_photo else None
        if not corners:
            return frame, False
        f_read = f_ans["read"]
        f_prev = _literal(f_read)
        expected = f_prev.get("set") or target_code
        if (expected != target_code and not scan.known_set_code(expected, registry)
                and target_code in scan._set_variants(expected)):
            expected = target_code
        already = (f_ans.get("collector_outline") or f_ans.get("visual", {}).get("corners")
                   or f_ans.get("collector_visual", {}).get("corners"))
        if already == corners and f_prev.get("set") == target_code:
            return frame, False
        evidence = _panel_evidence(photo, corners, paper, registry, f_read, dict(f_prev, set=expected), True)
        if not evidence:
            return frame, False
        if evidence.get("conflict"):
            return (f_lines, dict(f_ans, collector_conflict=True)), True
        panel = {k: evidence[k] for k in ("set", "number") if k in evidence}
        if (("number" in panel and panel["number"] != target_number)
                or ("set" in panel and panel["set"] != target_code
                    and (scan.known_set_code(panel["set"], registry)
                         or target_code not in scan._set_variants(panel["set"])))):
            return (f_lines, dict(f_ans, collector_conflict=True)), True
        mark_read = f_read
        if (evidence.get("pixel_dot") and f_read.get("foil_asterisk")
                and panel.get("set") in (None, target_code)
                and (not f_read.get("language") or f_read["language"] == evidence.get("language"))):
            mark_read = dict(f_read, foil=False, foil_asterisk=False)
        if len(panel) == 2 and any(scan_printing_review._matches_footer(k, panel, registry) for k in paper):
            updated = scan.merge_language(f_ans, f_read, evidence)
            marks = scan.merged_finish_marks(mark_read, evidence)
            updated = scan.apply_finish_marks(updated, marks)
            if (updated["read"].get("nonfoil") and updated["read"].get("finish_mark_near_number")
                    and evidence.get("pixel_dot") and not updated["read"].get("foil_conflict")
                    and not updated["read"].get("language_conflict") and evidence.get("language")):
                updated = dict(updated, nonfoil_panel=(name, panel["set"], panel["number"], evidence["language"]))
            return (f_lines, updated), updated != f_ans
        if (f_read.get("foil_asterisk") and evidence.get("pixel_dot") and evidence.get("nonfoil")
                and not evidence.get("foil_conflict") and not evidence.get("language_conflict")
                and panel.get("set") == target_code
                and (not f_read.get("language") or evidence.get("language") == f_read["language"])):
            updated = scan.merge_language(f_ans, f_read, evidence)
            cleared = scan.merged_finish_marks(mark_read, evidence)
            cleared["finish_mark_near_number"] = False
            cleared["finish_confirmed"] = False
            updated = scan.apply_finish_marks(updated, cleared)
            return (f_lines, updated), updated != f_ans
        if (evidence.get("foil") or evidence.get("foil_conflict")) and panel.get("set") in (None, target_code):
            updated = scan.merge_language(f_ans, f_read, evidence)
            marks = scan.merged_finish_marks(f_read, evidence)
            marks["finish_mark_near_number"] = False
            marks["finish_confirmed"] = False
            updated = scan.apply_finish_marks(updated, marks)
            return (f_lines, updated), updated != f_ans
        return frame, False

    new_first, changed_first = recheck_frame(photos[0], first)
    new_second, changed_second = recheck_frame(photos[1], second)
    if not (changed_first or changed_second):
        return chosen
    return scan_burst.choose(new_first, new_second)


def contradicted_number(answer, observation):
    """Return the weak edition that disagrees with a known illustration of that name."""
    visual = observation.get("visual", {})
    art = observation.get("front_illustration_id") or visual.get("front_illustration_id")
    read = answer["read"]
    if not art or read["sets"] or len(read["numbers"]) != 1 or not read["name_exact"]:
        return None
    other_name = observation["read"]["name"]
    if other_name not in (None, read["name"]) or (not other_name and visual.get("names") != [read["name"]]):
        return None
    numbered = [p for p in answer["proposals"] if p["how"] == "name and number"]
    if len(numbered) != 1:
        return None
    p, = numbered
    key = p["set"], p["collector_number"]
    printing = cards.printing(*key) or {}
    other_art = printing.get("illustration_id")
    if not other_art or other_art == art or any(printing.get(k) for k in ("illustration_id_back", "illustration_id_front_alt")):
        return None
    return key


def check_number_art(answer):
    """A strong, different illustration can veto a number-only edition of the same card."""
    key = contradicted_number(answer, answer)
    if not key:
        return answer
    read = answer["read"]
    scan_trace.event("printing-artwork", outcome="number-only-edition-conflicts", set=key[0], number=key[1])
    return dict(answer, read=dict(read, numbers=[]), proposals=[dict(row, how="name") for row in answer["proposals"]],
                collector_conflict=True, rejected_edition=key,
                message=f"The artwork disagrees with the printing suggested by the number. Check this copy of {read['name']}.")


def check_missing_source(answer):
    """Reprints cannot settle a photographed edition while their printed source is missing."""
    read = answer["read"]
    if len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return answer
    code, number = read["sets"][0].lower(), read["numbers"][0]
    numbered = {(p["set"], p["collector_number"]) for p in answer["proposals"]
                if p["how"] in ("name and number", "art and number")}
    if not numbered or (code, number) in numbered:
        return answer
    registry = scan_set_model.catalogue()
    fields = {"set": code, "number": number}
    # A List number encodes its source even without the optional registry.
    # Printed-only aliases and noisy OCR spellings do not identify a missing row.
    reproduced = any((code in registry or key[0] == "plst") and
                     scan_printing_review._matches_footer(key, fields, registry) for key in numbered)
    if not reproduced or scan._paper(cards.printing(code, number)):
        return answer
    scan_trace.event("collector-line", outcome="missing-printed-source", set=code, number=number)
    return dict(answer, proposals=[dict(p, how="name") for p in answer["proposals"]],
                collector_conflict=True,
                message=f"The card shows {code.upper()} {number}, but that printing is missing from the catalogue. "
                        "Check this copy before choosing a reprint.")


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
