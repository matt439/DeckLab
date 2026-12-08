"""Compare a single scan against public printing references when the collector asks."""
import re
import time
from collections import OrderedDict
from urllib.error import HTTPError

from decklab.lib import cards, scan, scan_printing_footer, scan_printing_match, scan_set_model, scan_visual

MAX_REFERENCES = 160
MAX_DOWNLOADS = 12
DOWNLOAD_SECONDS = 5
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_CHOICES = 8
_missing_until = OrderedDict()  # transient 404/410 entries for public reference images only


def available():
    return scan_printing_match.available() or scan_set_model.available()


def _sample(rows, count):
    """Keep some older editions when a heavily reprinted card exceeds the comparison budget."""
    if len(rows) <= count:
        return rows
    if count < 2:
        return rows[:count]
    return [rows[i * (len(rows) - 1) // (count - 1)] for i in range(count)]


def _face_hint(name, detection):
    """Face and illustration of the model's candidate, only for the collector's chosen name."""
    for art in (detection or {}).get("candidates", ()):
        if scan_visual.card_name(art) == name:
            return art
    return {}


def _skip_for_now(code, number, size):
    key = code, number, size
    _missing_until[key] = time.monotonic() + 3600
    _missing_until.move_to_end(key)
    if len(_missing_until) > 512:
        _missing_until.popitem(last=False)


def _matches_footer(key, fields, registry=None):
    """The List reprints carry the source edition's set code and collector number."""
    words, number = scan_set_model.footer_identity(key, registry or {})
    number = re.sub(r"^0+(?=\d)", "", number.lower())
    return ("set" not in fields or fields["set"] in words) and fields.get("number", number) == number


def _references(printings, art, footer=()):
    # Split, flip and adventure cards can have two catalogue faces on one printed side.
    second = art.get("face") == 1
    exemplar = next((p for p in printings if (p["set"], p["collector_number"]) ==
                     (art.get("set"), art.get("collector_number"))), None)
    possible = [exemplar] if exemplar else printings
    has_back = second and any(cards.image_source(p, "normal-back") for p in possible)
    suffix = "-back" if has_back else ""
    normal = "normal" + suffix
    pictures = [p for p in printings if cards.image_source(p, normal)]
    # Prefer siblings of this illustration and its representative. An old local index
    # may lack illustration IDs, and the remaining editions can still be compared.
    illustration_key = "illustration_id"
    if second:
        illustration_key = "illustration_id_back" if has_back else "illustration_id_front_alt"
    corroborated, numbered, matched, others = [], [], [], []
    for p in pictures:
        key = p["set"], p["collector_number"]
        is_art = art.get("illustration_id") and p.get(illustration_key) == art["illustration_id"]
        representative = key == (art.get("set"), art.get("collector_number"))
        if key in footer:
            (corroborated if is_art or representative else numbered).append(p)
        else:
            (matched if is_art or representative else others).append(p)
    selected = []
    for group in (corroborated, numbered, matched, others):
        selected += _sample(group, MAX_REFERENCES - len(selected))

    references, missing = [], []
    for p in selected:
        code, number = p["set"], p["collector_number"]
        normal_exists = False
        for size in (normal, "large" + suffix):
            path = cards.image_cache_path(code, number, size)
            try:
                usable = 0 < path.stat().st_size <= MAX_IMAGE_BYTES
            except OSError:
                continue
            if size == normal:
                normal_exists = True
            if usable:
                references.append((code, number, path))
                break
        else:
            if not normal_exists and _missing_until.get((code, number, normal), 0) <= time.monotonic():
                missing.append((code, number))
    # Only public catalogue images are fetched, via the ordinary rate-limited
    # image cache. A second explicit review can fill another batch on a cold server.
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    attempted = 0
    offline = False
    for code, number in missing[:MAX_DOWNLOADS]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        attempted += 1
        try:
            path = cards.image_path(code, number, normal, timeout=min(2.5, remaining), max_bytes=MAX_IMAGE_BYTES)
            if path and 0 < path.stat().st_size <= MAX_IMAGE_BYTES:
                references.append((code, number, path))
        except HTTPError as error:
            error.close()
            if error.code in (404, 410):
                _skip_for_now(code, number, normal)
                continue
            offline = True
            break
        except cards.DownloadTooLarge:
            _skip_for_now(code, number, normal)
        except (OSError, ValueError):
            offline = True
            break
    return references, len(missing) > attempted and not offline, offline


def _candidate_order(ranked, footer, partial, supported):
    """Keep collector text and conflicting evidence visible in the bounded review list."""
    agreed = [k for k in ranked if k in footer]
    leaders = (agreed or footer)[:1]
    if partial:
        leaders.extend(ranked[:1])
    if not supported:
        return list(dict.fromkeys([*leaders, *agreed, *footer, *ranked]))

    learned = list(supported)
    direct = [key for key in learned if supported[key] != ("reprint",)]
    twins = [key for key, cues in supported.items() if cues == ("reprint",)][:1]
    if footer:
        compatible = [k for k in learned if k in footer]
        return list(dict.fromkeys([*leaders, *compatible, *agreed, *footer, *ranked[:1], *twins, *learned, *ranked]))
    # One learned crop alone can suggest a missing printing or break a tie below
    # the first aligned reference. Only corroborated crops can lead on their own.
    if len(supported[direct[0]]) == 1 or (ranked and ranked[0] in twins):
        leaders.extend(ranked[:1])
    return list(dict.fromkeys([*leaders, *direct[:1], *ranked[:1], *twins, *learned, *ranked]))


def paper_for(name):
    return {(code, number): p for code, number in cards.named_printing_keys(name)
            if scan._paper(p := cards.printing(code, number))}


def confirm_partial(photo, name, read, corners=None):
    """Corroborate one literal collector field with both printed marks on a known card.

    Every compatible paper printing needs a readable reference. Marks shared by named
    variants, The List and stamped reprints cannot distinguish those physical copies.
    """
    sets, numbers = read.get("sets", []), read.get("numbers", [])
    if (len(sets), len(numbers)) not in ((1, 0), (0, 1)) or not scan_printing_match.available():
        return None
    fields = {"set": sets[0].lower()} if sets else {"number": numbers[0].lower()}
    by_key = paper_for(name)
    registry = scan_set_model.catalogue()
    possible = {key: p for key, p in by_key.items() if _matches_footer(key, fields, registry)}
    if not 0 < len(possible) <= MAX_DOWNLOADS:
        return None
    sources = [scan_set_model.printed_identity(key)[0] for key in possible]
    if len(set(sources)) != len(sources):
        return None
    refs, _, _ = _references(list(possible.values()), {})
    if {r[:2] for r in refs} != possible.keys():
        return None
    winner = scan_printing_match.confirm_marks(photo, refs, corners)
    if winner is None or may_share_marks(winner, by_key, registry):
        return None
    return possible[winner]


def may_share_marks(winner, by_key, registry):
    """A reproduced front can need a stamp check even with an aligned symbol and footer."""
    return (winner[0] == "plst" or scan_set_model.may_reproduce_front(winner)
            or next(reproduced_fronts(winner, by_key, registry), None) is not None)


def reproduced_fronts(winner, by_key, registry):
    """Other catalogue rows whose stamp may be the only difference visible on this front."""
    code, number = winner
    art = by_key[winner].get("illustration_id")
    stamped = scan_set_model.may_reproduce_front(winner)
    # Mystery Booster numbers need not encode the source edition they reproduce.
    # Without a verified registry a promo pack sibling can also carry this footer.
    for key, p in by_key.items():
        if key == winner:
            continue
        if scan_set_model.printed_identity(key) == scan_set_model.printed_identity(winner):
            yield key
        elif (stamped or scan_set_model.may_reproduce_front(key)) and scan_set_model._same_art(p, art):
            yield key
        elif (key[0] == "p" + code and key[1].lower() in (number.lower() + "p", number.lower() + "s")
                and (not registry.get(key[0]) or code in scan_set_model.footer_identity(key, registry)[0])):
            yield key
        elif (code == "p" + key[0] and number.lower() in (key[1].lower() + "p", key[1].lower() + "s")
                and (not registry.get(code) or key[0] in scan_set_model.footer_identity(winner, registry)[0])):
            yield key


def unmarked_choices(name, by_key=None, art=None):
    """Complete review choices, even for a title whose early printings fall outside the visual shortlist."""
    by_key = paper_for(name) if by_key is None else by_key
    registry = scan_set_model.catalogue()
    keys = scan_set_model.unmarked_printings(by_key)
    if (art or {}).get("illustration_id"):
        preferred = scan_set_model.unmarked_printings(by_key, art)
        keys = list(dict.fromkeys([*preferred, *keys]))
    choices = []
    for code, number in keys:
        p = by_key[code, number]
        choices.append({"set": code, "collector_number": number, "set_name": scan_set_model.set_name(code, p, registry),
                        "canonical_name": name, "name": p["name"], "finish": "", "language": "",
                        "how": "unmarked choice", "unmarked_candidate": True})
    return choices


def physical_state(states):
    if "symbol" not in states:
        return {}
    return {"symbol_state": {"absent": "unmarked", "unreadable": "uncertain", "present": "present"}[states["symbol"]]}


def review(photo, name, corners=None):
    """Rank plausible editions for explicit selection. The API has already resolved the name."""
    detection = scan_visual.identify(photo)
    art = _face_hint(name, detection)
    if corners is None and detection:
        corners = detection["corners"]
    by_key = paper_for(name)
    paper = list(by_key.values())
    fields = scan_printing_footer.evidence(photo, paper, corners)
    registry = scan_set_model.catalogue()
    footer = [key for key in by_key if _matches_footer(key, fields, registry)] if fields else []
    marks, states, observed = scan_set_model.inspect_details(photo, corners)
    unmarked = unmarked_choices(name, by_key, art)
    unmarked_keys = {(p["set"], p["collector_number"]) for p in unmarked}
    absence_matches = unmarked_keys
    if states.get("code") == "absent":
        # Both regions were independently localized. A modern symbol-free
        # treatment with a printed code remains available in the manual list.
        absence_matches = {key for key in unmarked_keys
                           if registry.get(scan_set_model.printed_identity(key)[0], {}).get("footer", {}).get("can_be_absent")}
    refs, more, offline = _references(paper, art, set(footer))
    ranked, compared = scan_printing_match.rank(photo, refs, corners) if refs else ([], 0)
    # An unresolved List sibling stays a choice. Surface collector-text evidence even
    # when the matching reference is missing or other editions score higher visually.
    partial = next(iter(fields)) if len(fields) == 1 else None
    supported = scan_set_model.promote(ranked, by_key, marks, art, observed=observed, registry=registry)
    if not supported and states.get("symbol") == "absent" and "code" in marks:
        # Artwork can suggest one illustration strongly enough to hide a real
        # differently illustrated namesake. A legible modern code remains an
        # explicit possibility before the historical unmarked editions.
        supported = scan_set_model.promote(ranked, by_key, {"code": marks["code"]},
                                           observed=observed, registry=registry)
    order = _candidate_order(ranked, footer, partial, supported)
    conflicts, sides = {}, []
    if len(marks) == 2 and not supported:
        for cue, aliases in marks.items():
            side = scan_set_model.promote(ranked, by_key, {cue: aliases}, art, observed=observed, registry=registry)
            options = [key for key in side if side[key] != ("reprint",)]
            if options:
                sides.append(options[0])
                conflicts.update((key, [cue]) for key in options)
        if len(sides) != 2:
            conflicts, sides = {}, []
    tentative = {}
    for cue, mark in observed.items():
        for key in scan_set_model.promote(ranked, by_key, {cue: mark["catalogue_matches"]}, art):
            # One possible affiliate cannot substantiate another marked reprint.
            if key[0] in mark["catalogue_matches"]:
                tentative.setdefault(key, []).append(cue)
    if states.get("symbol") == "absent" and unmarked:
        # An empty symbol is shared by several editions. Keep any direct footer/code
        # evidence, then show all compatible unmarked editions together for review.
        preferred = [key for key in order if key in footer or key in supported]
        unmarked_order = [key for key in dict.fromkeys([*ranked, *((p["set"], p["collector_number"])
                                                                   for p in unmarked)]) if key in absence_matches]
        order = list(dict.fromkeys([*preferred, *unmarked_order, *order]))
    if tentative or conflicts:
        # Keep any physically supported choices and the best aligned reference
        # ahead of display-only affiliations, even for a very confident model.
        physical = [key for key in order if key in supported or key in footer
                    or (states.get("symbol") == "absent" and key in absence_matches)]
        order = list(dict.fromkeys([*physical, *order[:1], *sides, *tentative, *order, *conflicts]))
    choices = []
    for key in order[:MAX_CHOICES]:
        p = by_key[key]
        choices.append({"set": p["set"], "collector_number": p["collector_number"], "canonical_name": name,
                        "name": p["name"], "set_name": scan_set_model.set_name(key[0], p, registry),
                        "how": "printing comparison", "finish": "", "language": "",
                        "footer_match": key in footer and not partial, "image_match": key in ranked,
                        **({"unmarked_candidate": True} if key in unmarked_keys else {}),
                        **({"set_model_cues": list(supported[key])} if key in supported else {}),
                        **({"catalogue_cues": tentative[key]} if key in tentative else {}),
                        **({"conflicting_set_cues": conflicts[key]} if key in conflicts else {}),
                        **({"footer_part": partial} if partial and key in footer else {})})
    total = len(paper)
    if states.get("symbol") == "absent":
        recommended = "The symbol position appears unmarked. Compare the editions by their corners, border and copyright line."
    elif states.get("symbol") == "unreadable":
        recommended = "The set symbol could not be read. Compare the printings by eye or retake the photo."
    elif choices:
        recommended = "Check the set symbol and collector text before choosing the printing."
    elif compared:
        recommended = "No close visual match. Choose a printing by eye or retake a clear whole-card photo."
    else:
        recommended = "No usable photo comparison. Choose a printing by eye or retake a clear whole-card photo."
    message = f"Compared {compared} of {total} paper printings. {recommended}"
    if "code" in observed and "code" not in marks:
        message += f" Lettering looks like {observed['code']['label'].upper()}. Check the printing by eye."
    if conflicts:
        message += " The set lettering and expansion symbol suggest different editions."
    if partial and footer:
        field_name = "set code" if partial == "set" else "collector number"
        count = len(footer)
        message += f" Read {field_name} {fields[partial].upper()}, matching {count} {'printing' if count == 1 else 'printings'}."
    if ranked and footer and ranked[0] not in footer:
        message += " The leading image match and the collector text point to different printings."
    if offline:
        message += " Some reference pictures are temporarily unavailable."
    elif more:
        message += " Compare again to check more references."
    return {"name": name, "proposals": choices, "compared": compared, "total": total,
            **physical_state(states), **({"observed_set_marks": observed} if observed else {}),
            **({"symbol_state_basis": observed["symbol"]["absence_basis"]}
               if observed.get("symbol", {}).get("absence_basis") else {}),
            **({"unmarked_choices": unmarked} if unmarked else {}),
            **({"matched_footer": fields} if footer else {}),
            "more_references": more, "references_unavailable": offline, "message": message}
