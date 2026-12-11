"""Replay a proposed printing against the photographed footer and its paper siblings.

Inputs describe one presentation. The caller supplies a name already accepted by the
name reader. Only a complete localized collector pair on a genuine exposure can
add an edition. Original OCR, artwork and comparison of a localized stamp can
dispute it. All decisions concern edition only.
"""
import re

from . import scan, scan_printing_review, scan_set_model


def _editions(keys):
    return sorted("/".join(key) for key in keys)


def _compatible(fields, paper, registry):
    direct = {key for key in paper if scan_printing_review._matches_footer(key, fields, registry)}
    # This includes faces with no cached picture and facsimiles whose catalogue
    # number bears no relation to the printed one. Ranking references would drop them.
    siblings = set()
    for key in direct:
        siblings.update(scan_printing_review.reproduced_fronts(key, paper, registry))
    return direct | siblings


def _inherited(key, code, registry):
    if key[0] == "plst" or scan_set_model.may_reproduce_front(key):
        return True
    row = registry.get(key[0], {})
    return key[0] != code and (key[0] == "p" + code or
                               (row.get("set_type") == "promo" and row.get("parent") == code))


def _literal(field, value):
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    if field == "code":
        return value
    return re.sub(r"^0+(?=\d)", "", value)


def _readings(observations):
    fields = {"code": set(), "number": set()}
    native = {"code": set(), "number": set()}
    pairs = {}
    denominators = set()
    last_in_set = set()
    for obs in observations:
        reads = obs.get("fields", {})
        values = {}
        for cue, native_key in (("code", "sets"), ("number", "numbers")):
            reading = reads.get(cue, {})
            value = _literal(cue, reading.get("value"))
            if value:
                fields[cue].add(value)
                values[cue] = value
            if cue == "number":
                fraction = re.match(r"^\s*(?:[CURMSL]\s*)?(?:\d{1,4})?\s*/\s*(\d{1,4})\b",
                                    reading.get("text", ""), re.I)
                if fraction:
                    total = _literal(cue, fraction[1])
                    if not value:
                        denominators.add(total)
                    elif value == total:
                        last_in_set.add(total)  # A complete 302/302 establishes both positions.
            native[cue].update(_literal(cue, v) for v in obs.get("native", {}).get(native_key, ()) if v)
        seen = pairs.setdefault(obs["frame_sha256"], set())
        if len(values) == 2:
            seen.add((values["code"], values["number"]))
    return fields, native, pairs, denominators - last_in_set


def _stamp_evidence(observations):
    stamps = []
    unmatched = set()
    for obs in observations:
        stamp = obs.get("stamp") or {}
        if (stamp.get("field") != "planeswalker_stamp" or stamp.get("state") not in {"present", "absent"}
                or stamp.get("frame_sha256") != obs["frame_sha256"]):
            continue
        supports = set(stamp.get("supports", ()))
        excludes = set(stamp.get("excludes", ()))
        if stamp.get("kind") == "unmatched_planeswalker_stamp":
            # A physical crown that disagrees with an available plain
            # reference can reject it even when the marked row is missing.
            if stamp["state"] == "present" and not supports and len(excludes) == 1:
                unmatched.update(excludes)
            continue
        if supports and excludes and supports.isdisjoint(excludes):
            stamps.append((obs["frame_sha256"], stamp["state"], supports, excludes))
    return stamps, unmatched


def verify(name, observations, registry, *, paper=None, baseline=None):
    """Return the reader-only and checked decisions on identical evidence.

    observations are read_fields results. An explicit visible_card=False or an
    artwork_name_conflict vetoes the checked edition. Optional per-exposure 'native' holds
    original literal sets/numbers and a conflict flag. 'strong_illustrations'
    holds plausible illustration IDs for a strong match to this name. 'stamp'
    holds the localized comparison against marked and unmarked references.
    An optional 'paper' supplies the complete catalogue for this name in this
    replay, including entries without a reference image. 'baseline' is an
    independently accepted edition, in set/number form.
    """
    observations = list(observations)
    result = {"edition": None, "candidates": [], "reader_edition": None, "reader_candidates": [],
              "reasons": [], "exposures": sorted({obs["frame_sha256"] for obs in observations if obs.get("frame_sha256")})}
    reasons = result["reasons"]
    if not name:
        reasons.append("no-accepted-name")
        return result
    if not observations or any(not re.fullmatch(r"[0-9a-f]{64}", obs.get("frame_sha256") or "") for obs in observations):
        reasons.append("missing-source-exposure")
        return result
    if paper is None:
        paper = scan_printing_review.paper_for(name)
    fields, native, frames, denominators = _readings(observations)
    observed_pairs = set().union(*frames.values())
    candidates = set()
    for code, number in observed_pairs:
        candidates.update(_compatible({"set": code, "number": number}, paper, registry))
    result["reader_candidates"] = _editions(candidates)
    localized = (all(frames.values()) and len(observed_pairs) == 1
                 and all(len(values) == 1 for values in fields.values()))
    if localized and len(candidates) == 1:
        result["reader_edition"], = result["reader_candidates"]
    result["candidates"] = result["reader_candidates"]
    base_key = tuple(baseline.split("/", 1)) if baseline else None
    ignored = set()
    numbers = fields["number"] | native["number"]
    numbered_frames = {obs["frame_sha256"] for obs in observations if obs.get("fields", {}).get("number", {}).get("value")}
    if (base_key in paper and numbered_frames == frames.keys() and len(numbers) == 1
            and scan_printing_review._matches_footer(base_key, {"number": next(iter(numbers))}, registry)):
        # With a repeated physical number, an unattested OCR word adds no
        # affirmative evidence against a prior accept. A real set remains a
        # dispute even when this particular name has no such catalogue row.
        words = {word for key in paper for word in scan_set_model.footer_identity(key, registry)[0]}
        ignored = {code for code in fields["code"] | native["code"]
                   if code not in words and not scan.known_set_code(code, registry)}
        if ignored:
            fields["code"] -= ignored
            native["code"] -= ignored
            observed_pairs = {(code, number) for code, number in observed_pairs if code not in ignored}
    if any(obs.get("native", {}).get("conflict") for obs in observations):
        reasons.append("original-read-conflict")
    if any(obs.get("artwork_name_conflict") for obs in observations):
        reasons.append("artwork-name-conflict")
    if any(obs.get("visible_card") is False for obs in observations):
        reasons.append("unconfirmed-card")
    for cue in fields:
        if len(fields[cue] | native[cue]) > 1:
            reasons.append(cue + "-conflict")
    if reasons:
        return result
    if ignored:
        reasons.append("unrecognized-code-ignored")
    if base_key and base_key not in paper:
        reasons.append("baseline-outside-catalogue")
        return result
    # A surviving "/302" disputes a bare 302 on another view even if that
    # view also read the set code. The slash alone cannot establish an edition.
    if (numbers & denominators or
            (base_key and _literal("number", scan_set_model.footer_identity(base_key, registry)[1]) in denominators)):
        reasons.append("denominator-only")
        return result
    if not observed_pairs:
        # Partial observations can veto an old decision. They cannot create a
        # new printing by combining a number on one view with a code on another.
        partial = {}
        for cue, field in (("code", "set"), ("number", "number")):
            if values := fields[cue] | native[cue]:
                partial[field] = next(iter(values))
        if base_key:
            if partial and base_key not in _compatible(partial, paper, registry):
                reasons.append("baseline-footer-conflict")
                return result
            candidates = {base_key}

    art = [set(obs["strong_illustrations"]) for obs in observations if obs.get("strong_illustrations")]
    art_supported = set()
    if art:
        shared_art = set.intersection(*art)
        if not shared_art:
            reasons.append("artwork-conflict")
            return result
        art_supported = {key for key in candidates if shared_art.intersection(
            paper[key].get(face) for face in ("illustration_id", "illustration_id_back", "illustration_id_front_alt"))}
        matching = art_supported | {key for key in candidates if not paper[key].get("illustration_id")}
        if candidates and not matching:
            reasons.append("artwork-conflict")
            result["candidates"] = []
            return result
        if matching != candidates:
            reasons.append("artwork-eliminated-sibling")
        candidates = matching

    stamps, unmatched = _stamp_evidence(observations)
    if unmatched.intersection(_editions(candidates)):
        reasons.append("unmatched-planeswalker-stamp")
        result["candidates"] = sorted(set(_editions(candidates)) - unmatched)
        return result
    if len({state for _, state, _, _ in stamps}) > 1:
        reasons.append("stamp-conflict")
        return result
    supported = set().union(*(supports for _, _, supports, _ in stamps))
    excluded = set().union(*(excludes for _, _, _, excludes in stamps))
    before = set(_editions(candidates))
    candidates = {key for key in candidates if "/".join(key) not in excluded}
    result["candidates"] = _editions(candidates)
    if supported & excluded or (before & excluded and not before & supported):
        # An opposing mark is visible but its sibling is missing, or two
        # localized comparisons disagree. Keep the other possibilities for review.
        reasons.append("stamp-conflict")
        return result
    if before & excluded:
        reasons.append("stamp-eliminated-sibling")
    if base_key:
        if base_key in candidates:
            result["edition"] = baseline
            reasons.append("baseline-retained")
        else:
            reasons.append("baseline-footer-conflict")
    elif not localized:
        reasons.append("incomplete-collector-pair")
    elif len(candidates) != 1:
        reasons.append("shared-footer" if candidates else "no-catalogue-match")
    else:
        key, = candidates
        code, _ = next(iter(observed_pairs))
        by_stamp = {frame for frame, _, supports, _ in stamps if "/".join(key) in supports}
        by_art = {obs["frame_sha256"] for obs in observations if obs.get("strong_illustrations")}
        if _inherited(key, code, registry) and not by_stamp:
            reasons.append("unverified-reprint")
        elif ("stamp-eliminated-sibling" in reasons or _inherited(key, code, registry)) and by_stamp != frames.keys():
            reasons.append("incomplete-stamp-evidence")
        elif "artwork-eliminated-sibling" in reasons and by_art != frames.keys():
            reasons.append("incomplete-artwork-evidence")
        elif "artwork-eliminated-sibling" in reasons and key not in art_supported:
            reasons.append("unknown-illustration")
        else:
            result["edition"], = result["candidates"]
            reasons.append("localized-collector-pair")
    return result
