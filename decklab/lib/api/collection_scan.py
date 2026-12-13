"""The Collection page's Scan cards (E7-S32): one photo of one card, read on the PC, answered with
the printings it may be. Imported when first needed, by feature_routes.dispatch.

    POST /api/collection/scan   scan_photo(body): read a photo and propose printings

The body accepts {"profile", "space"?, "photo", "alternate_photo"?, "audit"?, "footer"?, "diagnostics"?, "recording"?}.
Set diagnostics=true to include a bounded recognition trace in the response. A household recording can stage the
original submitted frames with `recording: {"id", "capture"}`. Supply photo as a
base64 JPEG or PNG of at most 4 MiB. The page shrinks a phone's photo on a canvas to at most
3000 pixels on its long side and sends it as a JPEG (decklab/design/scanning-spike.md). An audit needs cards.audit on the
space. Intake needs collection.edit, as its import does. For both modes the
refusal for anyone else is the same 403 a hidden collection gets, before the photo is looked at.
For a close-up of a known audit card's collector text, footer holds its name and the optional
set, number, foil or nonfoil mark, finish_confirmed flag and language observed on the earlier photo of that copy. The close-up is read
as text and matched only against that name's paper printings.

A live presentation may also supply one alternate whole-card frame of the same size limit.
Deck Lab checks both distinct frames and returns one result. selected_frame identifies
the image for review. A frame_conflict needs a
printing choice. When both titles agree, agreed_name can still count a deck copy.
When both titles agree and the edition remains unresolved, the scanner can reread
the straightened collector rows from the genuine frames. The cropped text can confirm
an edition only when both exposures support it. collector_conflict reports conflicting
collector observations even when the disputed fields were cleared.

The photo is written to a temporary folder only while OCR reads its title and collector details
(Windows' native OCR or Tesseract). Locally cached reference illustrations can corroborate a
literal footer when the title is hard to read, or rank the printing choices for a known name.
If the text leaves the name unresolved, an installed local illustration model can also suggest
card names. A strong name match corroborates a unique printing identified by its literal footer.
The representative image supplies no evidence of the physical copy's edition or finish.
One photo is read at a time (429 while another is). The temporary images are deleted after each read.
Its lines are cut to MAX_LINES keeping the top and the bottom (cut_lines). Whether this server
has an engine at all is the Collection and Tokens views' scan.available (collection.scan_flag), so
a page can say so before a photo is taken.

The answer is {ok, space, lines (what was read, at most MAX_LINES lines of MAX_LINE characters),
read ({name, name_exact, numbers, sets, foil, nonfoil?, finish_confirmed?, language}, or null when nothing could be read), proposals
[{name, canonical_name, set, collector_number, set_name, finish, finishes, language, how, img_small, owned, similar_art?}] best
first (scan.propose's, with the printing's paper finishes, its small picture and the copies of that
printing and finish the space's collection has now, or null when counts are unavailable or audit is true), message (one plain sentence)
and unread (true when the OCR engine
couldn't read the photo at all: missing on this host, too slow, or not a picture it can open;
the page then offers the card's name typed in instead)}. read.name_exact means the first nonblank
OCR line resolved directly to the card. A foil or nonfoil mark can be tentative.
finish_confirmed is true when the glyph and collector footer support the observation on one identified printing.
Unknown condition stays blank: it's the
person holding the card who says; language is the one printed on the card when it was read, else
blank (never assumed English). The pending list offers each card's proposals as its printing
choices, with the shared printing picker (GET /api/cards/printings) for its other printings.
When stamped printings still share the observed footer, stamp_check describes the mark to inspect.
For confirmed editions, optional footer_codes and footer_number give the printed forms when
they differ from the catalogue ID. A retry can compare a previous observation to those forms.
Counting for an audit uses the deck or section's snapshot. Scanning new copies stages a separate
collection import that the collector previews and saves.
"""
import base64
import binascii
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

from decklab.lib import accessory_fetch, accessory_upload, cards, inventory, scan, scan_art, scan_burst, scan_focus, scan_visual
from decklab.lib import scan_capture_printing, scan_collector_line, scan_collector_line_art, scan_collector_retry, scan_collector_transfer
from decklab.lib import scan_ctc, scan_printing_review, scan_set_model, scan_trace, scan_vlm, scan_vlm_resolve
from decklab.lib.inventory import rules

from . import guard, scan_diagnostics
from .card_lookup import image_url
from .carddata import _require_cards
from .collection import space_param
from .collection_edit import _read
from .common import MAX_NAME, NUMBER_RE, SET_RE, ApiError, _flag, _keys, _parse_body, _public
from .settings import _writer

MAX_PHOTO = accessory_fetch.MAX_IMAGE           # bytes of a photo (4 MiB), as the Sleeves & boxes page's
MAX_SCAN_BODY = accessory_upload.MAX_BASE64 + 4096
MAX_BURST_BODY = MAX_SCAN_BODY + accessory_upload.MAX_BASE64
MAX_WARM_BODY = 4096
WARM_COOLDOWN_S = 15.0
MAX_SIDE = 4000                                 # reject oversized photos before OCR or image decoding
MAX_LINES = 60                                  # lines read that are answered and proposed from
HEAD_LINES = 20                                 # of them from the top (the name); the rest from the bottom (the printing)
MAX_LINE = 200                                  # characters of each
OCR = scan.ocr                                  # path -> lines read; the tests replace it
_DEFAULT_OCR = OCR
_DEFAULT_SCAN_OCR = scan.ocr
TOO_BIG = "That photo is more than 4 MiB. Take it again, or choose a smaller one (JPEG or PNG)."
NOT_A_PHOTO = "That isn't a JPEG or PNG photo, or it's incomplete. Take it again."
_MULTIPART_ALLOWED = frozenset({"meta", "photo", "alternate_photo"})
_MULTIPART_MAX_PARTS = 4
_MULTIPART_MAX_HEADERS = 2048
_BOUNDARY_RE = re.compile(r"^[0-9A-Za-z'()+_,\-./:=?]{1,70}$")

_scan_lock = threading.Lock()
_warm_lock = threading.Lock()
_warm_inflight = False
_warm_last = None


def _photo_bytes(data):
    """(bytes, "jpg"|"png") from validated raw photo bytes: complete JPEG or PNG within size and dimension caps."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ApiError(400, NOT_A_PHOTO)
    data = bytes(data)
    if len(data) > MAX_PHOTO:
        raise ApiError(413, TOO_BIG)
    ext = accessory_fetch.sniff(data)
    complete = accessory_upload._jpeg(data) if ext == "jpg" else accessory_upload._png(data) if ext == "png" else False
    if not complete:
        raise ApiError(400, NOT_A_PHOTO)
    size = accessory_fetch.dimensions(data, ext)
    if size is None or not all(16 <= side <= MAX_SIDE for side in size):
        raise ApiError(400, f"That photo can't be read: photos of 16 to {MAX_SIDE:,} pixels a side can be.")
    return data, ext


def _photo(value):
    """(bytes, "jpg"|"png") of the request's photo: strict base64 of a complete JPEG or PNG."""
    if not isinstance(value, str) or not value:
        raise ApiError(400, "photo must be the photo's base64 bytes")
    if len(value) > accessory_upload.MAX_BASE64:
        raise ApiError(413, TOO_BIG)
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise ApiError(400, "The photo didn't arrive whole (it isn't valid base64). Take it again.") from None
    return _photo_bytes(data)


def _read_photo(data, ext, reader):
    """Let the reader use a private file for the lifetime of this one scan."""
    with tempfile.TemporaryDirectory(prefix="decklab-scan-") as folder:
        path = Path(folder) / f"card.{ext}"
        path.write_bytes(data)
        return reader(path)


def cut_lines(lines):
    """At most MAX_LINES lines of at most MAX_LINE characters: the first HEAD_LINES and the last
    ones when there are more, since the name is at the top and the set code and number at the
    bottom (sparse OCR reads a lot of card art as text in between)."""
    lines = [str(line)[:MAX_LINE] for line in list(lines)]
    return lines if len(lines) <= MAX_LINES else lines[:HEAD_LINES] + lines[HEAD_LINES - MAX_LINES:]


def _footer_context(value):
    if not isinstance(value, dict):
        raise ApiError(400, "footer must describe the card whose collector details you are scanning")
    _keys(value, ("name",), ("set", "number", "foil", "nonfoil", "finish_confirmed", "language"))
    name = value["name"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME:
        raise ApiError(400, "A collector close-up needs a card name")
    context = dict(value, name=name.strip(), foil=_flag(value, "foil"), nonfoil=_flag(value, "nonfoil"))
    if context["foil"] and context["nonfoil"]:
        raise ApiError(400, "The previous finish cannot be both foil and nonfoil")
    confirmed = _flag(value, "finish_confirmed")
    if confirmed and not (context["foil"] or context["nonfoil"]):
        raise ApiError(400, "A confirmed finish needs a mark from the earlier scan")
    if "set" in value:
        if not isinstance(value["set"], str) or not SET_RE.fullmatch(value["set"].lower()):
            raise ApiError(400, "The previous set code must be a set code read on the card")
        context["set"] = value["set"].upper()
    if "number" in value and (not isinstance(value["number"], str) or not NUMBER_RE.fullmatch(value["number"])):
        raise ApiError(400, "The previous collector number must be a number read on the card")
    if "language" in value and value["language"] not in scan.LANGUAGES.values():
        raise ApiError(400, "The previous language must be a language read on the card")
    if confirmed and not all(key in context for key in ("set", "number", "language")):
        # A retained mark can outlive a disputed collector field. Keep it tentative.
        context.pop("finish_confirmed")
    return context


def _recognize_text(photo, ext, footer, *, defer_whole=False, prefocused=None, corners=None):
    if footer is not None:
        name = cards.resolve(footer["name"])
        if not name:
            raise ApiError(400, "The named card could not be found. Check its name before scanning the collector text.")
        def interpret(raw):
            lines = cut_lines(raw)
            return lines, scan.propose_footer(lines, name, footer)

        return _read_photo(photo, ext, lambda path: scan_focus.read_footer(path, OCR, interpret))

    def review_choices(answer):
        return scan_art.review_choices(photo, answer)

    def read_card(path):
        return scan_focus.read_card(path, OCR, cut_lines, review_choices,
                                    defer_whole=defer_whole, prefocused=prefocused, corners=corners)

    lines, answer = _read_photo(photo, ext, read_card)
    # Footer-only evidence was already checked against the reference image before
    # deciding whether to run a second OCR pass. Rank remaining choices for review.
    if not any(p["how"] in ("art and number", "number") for p in answer["proposals"]):
        answer["proposals"] = review_choices(answer)
    if answer["proposals"] and answer["proposals"][0]["how"] == "art and number":
        answer["message"] = _art_match_message(answer["proposals"][0])
    return lines, answer


def _art_match_message(printing):
    return (f"Matched {printing['name']}, {printing['set'].upper()} {printing['collector_number']}, "
            "by its collector details and illustration.")


def _illustration_choices(photo, *, expected_name=None):
    result = scan_visual.identify(photo, expected_name=expected_name)
    if not result:
        scan_trace.event("artwork-decision", outcome="no-usable-match")
        return None
    names = []
    for hit in result["candidates"]:
        name = scan_visual.card_name(hit)
        if not names and not name:
            # A token or an unknown card won. A runner-up is no substitute for it.
            scan_trace.event("artwork-decision", outcome="top-artwork-not-a-known-paper-card")
            return None
        if name and name not in names:
            names.append(name)
        if len(names) == 3:
            break
    if names:
        scan_trace.event("artwork-decision", outcome="suggested", names=list(names), confidence=result["confidence"])
        choice = {"names": names, "confidence": result["confidence"], "corners": result["corners"]}
        if "orientation" in result:
            choice["orientation"] = result["orientation"]
        # Only compare the unambiguous front of a conventional card. Alternate
        # faces can legitimately have a different illustration in the catalogue.
        hit = result["candidates"][0]
        if hit.get("layout") == "normal" and hit.get("face") == 0 and hit.get("illustration_id"):
            choice.update(top_name=names[0], top_illustration_id=hit["illustration_id"])
            if result["confidence"] == "strong" and len(result["candidates"]) == 1:
                choice["front_illustration_id"] = hit["illustration_id"]
        return choice
    return None


def _title_conflict(answer, visual):
    # A rules word or another object in a poorly framed picture can be a known
    # card name. Hold the copy even when another frame arrives in this burst.
    scan_trace.event("title-check", outcome="text-art-conflict")
    review = scan.propose([])
    review.update(proposals=[dict(p, how="name") for p in answer["proposals"]], visual=visual,
                  name_conflict=True, message="The text and artwork suggest different cards. Check the name.")
    return review


def _check_art_title(photo, ext, lines, answer, visual):
    """Localize the name bar independently when a strong illustration match has no reliable title."""
    name, = visual["names"]
    disputed = answer.get("title_observations")
    original = disputed[0] if disputed else answer
    read = original["read"]
    rival_footer = any(p["how"] != "name" and p["canonical_name"] != name for p in original["proposals"])

    def longer_than(shorter, *, widen_left=False):
        if rival_footer or not visual.get("corners"):
            return None
        return _read_photo(photo, ext, lambda path: scan_focus.verified_longer_title(
            path, OCR, visual["corners"], shorter, name, widen_left=widen_left))

    if disputed:
        # A partial but literal card name can itself be another real title. Only a
        # fresh read of the full name bar can settle that particular disagreement.
        title = longer_than(disputed[1]) if disputed[2] == name else None
        if not title:
            return lines, answer
    elif read["name_exact"] or answer.get("unlocalized_name"):
        if read["name"] == name:
            # The picture corroborates the literal word. Keep the existing printed-rim
            # search for edition evidence rather than changing its geometry.
            return lines, dict(answer, read=dict(read, name_exact=True),
                               front_illustration_id=visual.get("front_illustration_id"))
        title = longer_than(read["name"])
        if not title:
            return lines, _title_conflict(answer, visual)
    else:
        if not visual.get("corners") or rival_footer:
            return lines, answer
        numbered_title = any(p["how"] == "name and number" and p["collector_number"] in read["numbers"]
                             for p in answer["proposals"])
        if read["name"] == name and read["sets"] and numbered_title:
            # The illustration corroborates the numbered title. Use its outline to recheck
            # the uncertain set spelling in the collector panel on this same frame.
            return lines, dict(answer, visual=visual)
        title_lines = _read_photo(photo, ext, lambda path: scan_focus.rectified_title(path, OCR, visual["corners"]))
        title = next((line for line in title_lines if line.strip()), None)
        if not title:
            return lines, answer
        located_name = scan_focus.exact_title([title])
        if not located_name:
            # The printed name can start to the left of the usual OCR crop.
            # Only retry when the artwork and literal collector details agree.
            # The wider crop must independently read the complete title.
            literal = any(p["how"] == "number" and p["canonical_name"] == name and
                          read["sets"] == [p["set"].upper()] and read["numbers"] == [p["collector_number"]]
                          for p in original["proposals"])
            if not literal or read.get("name_direct"):
                return lines, answer
            title = longer_than(title, widen_left=True)
            if not title:
                return lines, answer
        elif located_name != name:
            longer = longer_than(located_name)
            if not longer:
                return cut_lines([title, *lines]), _title_conflict(scan.propose([title]), visual)
            title = longer
    # The title comes from the pictured card. Keep the original collector evidence
    # and disagreements accumulated from other crops of this same exposure.
    evidence = cut_lines([title, *lines])
    matched = scan.propose(evidence)
    if any(set(read[k]) - set(matched["read"][k]) for k in ("sets", "numbers")):
        return lines, answer if disputed else _title_conflict(original, visual)
    matched = scan.apply_finish_marks(matched, scan.merged_finish_marks(read, matched["read"]))
    matched = scan.merge_language(matched, read, matched["read"])
    scan_trace.read("ocr-pass", evidence, matched, source="artwork-located-title")
    return evidence, dict(matched, visual=visual)


def _recognize(photo, ext, footer=None):
    if footer is not None:
        lines, answer = _recognize_text(photo, ext, footer)
        scan_trace.read("ocr-result", lines, answer, outcome="collector-close-up")
        return lines, answer
    can_defer_whole = OCR is scan.ocr and scan.platform_engines() == ("tesseract",) and scan_visual.available()
    whole_deferred = None
    try:
        lines, answer = _recognize_text(photo, ext, None, defer_whole=can_defer_whole)
    except scan.OcrUnavailable:
        scan_trace.event("ocr-result", outcome="unavailable")
        visual = _illustration_choices(photo)
        if not visual:
            raise
        lines, answer = [], scan.propose([])
    else:
        whole_deferred = answer.pop("_whole_deferred", None)
        if answer.get("name_conflict"):
            if answer.get("title_observations"):
                visual = _illustration_choices(photo)
                if visual and visual["confidence"] == "strong" and len(visual["names"]) == 1:
                    lines, answer = _check_art_title(photo, ext, lines, answer, visual)
                    return lines, dict(answer, collector_visual=visual)
            return lines, answer
        choices = answer["proposals"]
        if (answer["read"]["name_exact"]
                and choices and choices[0]["how"] in ("name and number", "art and number")
                and choices[0]["set"].upper() in answer["read"]["sets"]
                and choices[0]["collector_number"] in answer["read"]["numbers"]):
            scan_trace.read("ocr-result", lines, answer, outcome="name-resolved")
            return lines, answer
        scan_trace.read("ocr-result", lines, answer, outcome="check-illustration")
        visual = _illustration_choices(photo, expected_name=answer["read"]["name"] if answer["read"]["name_exact"] else None)
        if whole_deferred and not (visual and visual["confidence"] == "strong" and len(visual["names"]) == 1):
            prefocused = (None, None) if whole_deferred == "none" else (lines, answer)
            try:
                lines, answer = _recognize_text(
                    photo, ext, None, prefocused=prefocused,
                    corners=visual.get("corners") if visual else None,
                )
            except scan.OcrUnavailable:
                if not visual:
                    raise
                lines, answer = [], scan.propose([])
            else:
                if answer.get("name_conflict"):
                    return lines, answer
                choices = answer["proposals"]
                if (answer["read"]["name_exact"]
                        and choices and choices[0]["how"] in ("name and number", "art and number")
                        and choices[0]["set"].upper() in answer["read"]["sets"]
                        and choices[0]["collector_number"] in answer["read"]["numbers"]):
                    scan_trace.read("ocr-result", lines, answer, outcome="name-resolved")
                    return lines, dict(answer, collector_visual=visual) if visual else answer
    if visual:
        if visual["confidence"] == "strong" and len(visual["names"]) == 1:
            lines, answer = _check_art_title(photo, ext, lines, answer, visual)
            if answer.get("name_conflict") or answer["read"]["name_exact"]:
                return lines, dict(answer, collector_visual=visual)
        if answer["read"]["name_exact"]:
            return lines, dict(answer, collector_visual=visual)
        answer["visual"] = visual
        answer["message"] = "Check the suggested card name against the illustration."
        if visual["confidence"] == "strong":
            printing = scan_art.unique_footer(answer["proposals"], answer["read"])
            if (printing and visual["names"] == [printing["canonical_name"]]
                    and answer["read"]["name"] in (None, printing["canonical_name"])):
                answer["proposals"] = [dict(printing, how="art and number")]
                answer["message"] = _art_match_message(printing)
    return lines, answer


def _read_frame(photo, ext, *, name="primary", recover_line=True):
    with scan_trace.frame(name):
        lines, answer = _recognize(photo, ext)
        if not answer.get("name_conflict"):
            answer = scan_capture_printing.check_number_art(scan_capture_printing.refine(photo, answer))
            answer = scan_capture_printing.check_reprints(answer)
            if recover_line:
                original = lines, answer
                lines, answer = scan_collector_transfer.recover((photo,), (original,), original, _illustration_choices)
        scan_trace.read("frame-result", lines, answer)
        return lines, answer


_DEFAULT_READ_FRAME = _read_frame


def _read_branch(started, *args, **kwargs):
    with scan_trace.capture_branch(started) as events:
        try:
            return _read_frame(*args, **kwargs), None, events
        except scan.OcrUnavailable as error:
            return None, error, events


def _corners_for_photo(photo, *, expected_name=None):
    return (scan_visual.identify(photo, expected_name=expected_name) or {}).get("corners")


def _needs_finish_recheck(first, second, answer):
    if (any(answer.get(k) for k in ("frame_conflict", "name_conflict", "collector_conflict"))
            or answer["read"].get("language_conflict") or scan_burst.confirmed_finish(answer)):
        return False
    read = answer["read"]
    if read.get("foil_conflict") and not any(frame[1]["read"].get("foil_asterisk") for frame in (first, second)):
        return False
    editions = scan_burst._editions(answer)
    if answer.get("stamp_source"):
        return len(editions) == 2
    if len(editions) != 1:
        return False
    key, = editions
    return len((cards.printing(*key) or {}).get("finishes") or ()) >= 2


def _recheck_burst_finish(photos, first, second, result, *, discovered_corners=None):
    recheck = getattr(scan_capture_printing, "recheck_burst_finish", None)
    if recheck is None or not _needs_finish_recheck(first, second, result[1]):
        return result
    expected = scan_capture_printing._known_name(result[1]) or result[1]["read"].get("name")

    def corners_fn(photo):
        found = _corners_for_photo(photo, expected_name=expected) if expected else _corners_for_photo(photo)
        if found and discovered_corners is not None:
            if photo == photos[0] and discovered_corners[0] is None:
                discovered_corners[0] = found
            elif photo == photos[1] and discovered_corners[1] is None:
                discovered_corners[1] = found
        return found

    return recheck(photos, first, second, result, corners_for_photo=corners_fn)


def _attach_burst_corners(result, corners):
    lines, answer = result
    pri_corners, alt_corners = corners
    selected = answer.get("selected_frame")
    sel_corners = scan_burst.frame_corners(answer)
    if selected == "primary" and pri_corners is None:
        pri_corners = sel_corners
    elif selected == "alternate" and alt_corners is None:
        alt_corners = sel_corners
    return lines, dict(answer, _burst_corners=(pri_corners, alt_corners))


def _finish_burst_pair(photos, first, second, *, denoise_collector=False):
    corners = [scan_burst.frame_corners(first[1]), scan_burst.frame_corners(second[1])]
    result = scan_burst.choose(first, second)
    result = _recheck_burst_finish(photos, first, second, result, discovered_corners=corners)
    result = scan_collector_retry.recover(photos, first, second, result, denoise=denoise_collector)
    result = scan_collector_transfer.recover(photos, (first, second), result, _illustration_choices)
    return _attach_burst_corners(result, corners)


def _recognize_burst(primary, alternate, *, denoise_collector=False):
    """One physical copy. Keep usable evidence if either frame cannot be read."""
    parallel = (alternate != primary and _read_frame is _DEFAULT_READ_FRAME
                and OCR is _DEFAULT_OCR and scan.ocr is _DEFAULT_SCAN_OCR)
    if parallel:
        started = scan_trace.current_start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_first = pool.submit(_read_branch, started, *primary, recover_line=False)
            f_second = pool.submit(_read_branch, started, *alternate, name="alternate", recover_line=False)
            first, first_err, first_events = f_first.result()
            second, second_err, second_events = f_second.result()
        scan_trace.extend(first_events)
        scan_trace.extend(second_events)
        if first_err and second_err:
            raise first_err
        if first_err:
            scan_trace.event("burst", outcome="primary-unavailable", selected_frame="alternate")
            return second[0], dict(second[1], selected_frame="alternate",
                                   _burst_corners=(None, scan_burst.frame_corners(second[1])))
        if second_err:
            scan_trace.event("burst", outcome="alternate-unavailable", selected_frame="primary")
            return first[0], dict(first[1], selected_frame="primary",
                                  _burst_corners=(scan_burst.frame_corners(first[1]), None))
        return _finish_burst_pair((primary[0], alternate[0]), first, second, denoise_collector=denoise_collector)
    try:
        first = _read_frame(*primary, recover_line=alternate == primary)
    except scan.OcrUnavailable:
        if alternate == primary:
            raise
        scan_trace.event("burst", outcome="primary-unavailable", selected_frame="alternate")
        lines, answer = _read_frame(*alternate, name="alternate", recover_line=False)
        return lines, dict(answer, selected_frame="alternate",
                           _burst_corners=(None, scan_burst.frame_corners(answer)))
    if alternate != primary:
        try:
            second = _read_frame(*alternate, name="alternate", recover_line=False)
        except scan.OcrUnavailable:
            scan_trace.event("burst", outcome="alternate-unavailable", selected_frame="primary")
        else:
            return _finish_burst_pair((primary[0], alternate[0]), first, second, denoise_collector=denoise_collector)
    else:
        scan_trace.event("burst", outcome="identical-frames", selected_frame="primary")
    lines, answer = first
    return lines, dict(answer, selected_frame="primary",
                       _burst_corners=(scan_burst.frame_corners(answer), None))


def _owned_counts(space):
    try:
        rows, _ = _read(space)
    except ApiError as error:
        if error.status == 409 or error.extra.get("reason") == "database":
            return None
        raise
    if inventory.pinned_stale():
        return None
    owned = {}
    for row in rows:
        key = rules.ident(row)
        owned[key] = owned.get(key, 0) + int(row["quantity"] or 0)
    return owned


def _proposals(found, space, *, count_owned=True):
    """Add catalogue finishes. A web response also carries its pictures and available owned counts."""
    if not found:
        return []
    owned = _owned_counts(space) if space is not None and count_owned else None
    registry = scan_set_model.catalogue() if any(p["how"] in scan_burst.EDITION_MATCHES for p in found) else {}
    out = []
    for p in found:
        printing = cards.printing(p["set"], p["collector_number"]) or {}
        finishes = [f for f in printing.get("finishes") or [] if f in rules.FINISHES]
        row = {**p, "finishes": finishes}
        if p["how"] in scan_burst.EDITION_MATCHES:
            # Retry evidence is read from the card. A promo or List printing can
            # show its source's lettering and number under a different catalogue ID.
            codes, number = scan_set_model.footer_identity((p["set"], p["collector_number"]), registry)
            number = re.sub(r"^0+(?=\d)", "", number.lower())
            if codes != (p["set"],):
                row.setdefault("footer_codes", list(codes))
            if number != p["collector_number"]:
                row.setdefault("footer_number", number)
        if space is not None:
            key = (p["set"], p["collector_number"], p["finish"])
            row["img_small"] = image_url(p["set"], p["collector_number"], "small") if printing.get("image_small") else None
            row["owned"] = owned.get(key, 0) if owned is not None else None
        out.append(row)
    return out


def describe_capture(answer, space=None, *, count_owned=False):
    """Include the printing choices the phone uses to resolve the observed finish."""
    clean = {k: v for k, v in answer.items() if not k.startswith("_")}
    result = dict(clean, proposals=_proposals(answer["proposals"], space, count_owned=count_owned))
    if "unmarked_choices" in answer:
        result["unmarked_choices"] = _proposals(answer["unmarked_choices"], space, count_owned=False)
    return result


def _settled_numbered_modern(answer):
    """Return True when the capture already settled on one numbered modern printing (no unmarked review needed)."""
    read = answer.get("read") or {}
    if not (read.get("sets") and read.get("numbers")):
        return False
    if scan_vlm_resolve.needs_escalation(answer):
        return False
    edition_props = [p for p in (answer.get("proposals") or ()) if p.get("how") in scan_burst.EDITION_MATCHES]
    if not edition_props:
        return False
    code, number = str(edition_props[0]["set"]).lower(), edition_props[0]["collector_number"]
    printed_code, _ = scan_set_model.printed_identity((code, number))
    excluded = scan_set_model.EARLY_NAMES.keys() | scan_set_model.STAMPED_REPRINTS
    if code in excluded or printed_code in excluded:
        return False
    registry = scan_set_model.catalogue()
    return registry.get(printed_code, {}).get("symbol", {}).get("can_be_absent") is not True


def _unmarked_review(answer, photo):
    visual = answer.get("visual") or {}
    names = visual.get("names", [])
    name = answer["read"].get("name") or (names[0] if len(names) == 1 else None)
    if not name or answer.get("frame_conflict") or answer.get("name_conflict") or _settled_numbered_modern(answer):
        return {}
    choices = scan_printing_review.unmarked_choices(name)
    if not choices:
        return {}
    corners = (visual.get("corners")
               or answer.get("collector_visual", {}).get("corners")
               or answer.get("collector_outline"))
    _, states = scan_set_model.inspect(photo, corners)
    return {"unmarked_choices": choices, **scan_printing_review.physical_state(states)}


def recognize_capture(primary, alternate=None, footer=None, *, denoise_collector=False):
    """Read one validated capture for the phone or a local diagnostic replay, without inventory."""
    photo, ext = primary
    try:
        if alternate:
            lines, answer = _recognize_burst(primary, alternate, denoise_collector=denoise_collector)
        elif footer:
            with scan_trace.frame("footer"):
                lines, answer = _recognize(photo, ext, footer)
                answer = scan_capture_printing.check_reprints(answer)
                scan_trace.read("frame-result", lines, answer)
        else:
            lines, answer = _read_frame(photo, ext)
        answer = scan_capture_printing.check_missing_source(scan_capture_printing.check_stamped_finish(answer))
        if not footer and scan_vlm.enabled():
            answer = scan_vlm_resolve.escalate(primary, alternate, answer, corners_fn=_corners_for_photo)
        if any(k.startswith("_") for k in answer):
            answer = {k: v for k, v in answer.items() if not k.startswith("_")}
        alt_selected = bool(alternate and answer.get("selected_frame") == "alternate")
        frames = [(photo, not alt_selected)]
        if alternate and alternate != primary:
            frames.append((alternate[0], alt_selected))
        answer = scan_collector_line_art.check_unmapped_promos(answer, frames, _illustration_choices)
        frame = alternate[0] if alt_selected else photo
        manual = _unmarked_review(answer, frame) if not footer else {}
    except scan.OcrUnavailable as e:
        return {"lines": [], "read": None, "proposals": [], "unread": True, "message": _public(e),
                **({"selected_frame": "primary"} if alternate else {})}
    read = answer["read"]
    return {"lines": lines,
            "read": {**{k: read[k] for k in ("name", "numbers", "sets", "foil", "language")},
                     **{k: True for k in ("nonfoil", "foil_conflict", "language_conflict", "set_inferred_from_fraction")
                        if read.get(k)},
                     **({"damaged_set_word": read["damaged_set_word"]} if read.get("damaged_set_word") else {}),
                     **({"finish_confirmed": True} if scan_burst.confirmed_finish(answer) else {}),
                     "name_exact": read.get("name_exact") is True},
            # Every candidate describes the same photographed copy. A conflict
            # can clear its language after the original proposals were made.
            "proposals": [dict(p, language=read["language"]) for p in answer["proposals"]], **manual,
            **({"visual": {k: v for k, v in answer["visual"].items()
                           if k not in ("front_illustration_id", "top_illustration_id", "top_name", "orientation")}}
               if "visual" in answer else {}),
            **{k: answer[k] for k in ("selected_frame", "frame_conflict", "name_conflict", "collector_conflict",
                                      "agreed_name", "stamp_check") if k in answer},
            "message": answer["message"], "unread": False}


def _execute_scan(profile, space, audit, diagnostics, recording, footer, primary, alternate):
    if not recording:
        _require_cards()
    if not _scan_lock.acquire(blocking=False):
        raise ApiError(429, "Another photo is being read right now; try again in a moment.")
    recording_saved = None
    try:
        if recording:
            recording_saved = scan_diagnostics.stage(profile["id"], *recording, primary, alternate)
            _require_cards()
        with scan_trace.capture() if diagnostics else nullcontext() as trace:
            answer = recognize_capture(primary, alternate, footer)
    except (FileNotFoundError, RuntimeError):
        _require_cards()
        raise ApiError(503, "The card data couldn't be read; try again shortly.") from None
    except OSError as e:
        raise ApiError(500, f"The photo couldn't be read on the PC: {_public(e)}") from None
    finally:
        _scan_lock.release()
    result = {"ok": True, "space": space, **describe_capture(answer, space, count_owned=not audit)}
    if trace is not None:
        result["diagnostics"] = trace
    if recording_saved is not None:
        result["recording_saved"] = recording_saved
    return result


def scan_photo(body):
    """Recognize one capture and optionally retain its original frames for diagnostics."""
    data = _parse_body(body, MAX_BURST_BODY)
    profile = _writer(data)
    space = space_param(data.get("space"))
    action = "cards.audit" if data.get("audit") is True else "collection.edit"
    guard.require_space_write(profile, action, space)
    _keys(data, ("profile", "photo"), ("space", "audit", "footer", "alternate_photo", "diagnostics", "recording"))
    audit = _flag(data, "audit")
    diagnostics = _flag(data, "diagnostics")
    if "footer" in data and not audit:
        raise ApiError(400, "A collector close-up needs an audit in progress")
    if "footer" in data and "alternate_photo" in data:
        raise ApiError(400, "A collector close-up takes one photo. Use an alternate only with a whole-card capture.")
    recording = scan_diagnostics.capture_key(data["recording"], profile, space) if "recording" in data else None
    footer = _footer_context(data["footer"]) if "footer" in data else None
    primary = _photo(data["photo"])
    alternate = _photo(data["alternate_photo"]) if "alternate_photo" in data else None
    return _execute_scan(profile, space, audit, diagnostics, recording, footer, primary, alternate)


def _split_params(text):
    parts, buf, quoted = [], [], False
    for ch in text:
        if ch == '"':
            quoted = not quoted
            buf.append(ch)
        elif ch == ";" and not quoted:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if quoted:
        raise ApiError(400, "Malformed quoted header parameter")
    parts.append("".join(buf).strip())
    return parts


def _extract_boundary(content_type):
    if not isinstance(content_type, str) or not content_type.strip():
        raise ApiError(415, "Send the body as application/json or multipart/form-data")
    segments = _split_params(content_type)
    if segments[0].lower() != "multipart/form-data":
        raise ApiError(415, "Send the body as application/json or multipart/form-data")
    boundary = None
    for param in segments[1:]:
        if not param:
            continue
        if "=" not in param:
            raise ApiError(400, "Malformed Content-Type header")
        key, value = param.split("=", 1)
        if key.strip().lower() != "boundary":
            continue
        if boundary is not None:
            raise ApiError(400, "Content-Type must specify only one boundary")
        val = value.strip()
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = val[1:-1]
        if not _BOUNDARY_RE.fullmatch(val):
            raise ApiError(400, "Malformed multipart boundary")
        boundary = val
    if boundary is None:
        raise ApiError(400, "Missing multipart boundary")
    return boundary.encode("ascii")


def _parse_part_name(raw_headers):
    if len(raw_headers) > _MULTIPART_MAX_HEADERS:
        raise ApiError(400, "Multipart part headers are too large")
    try:
        header_text = raw_headers.decode("latin-1")
    except UnicodeDecodeError:
        raise ApiError(400, "Malformed multipart part headers") from None
    disposition = None
    for line in header_text.split("\r\n"):
        if not line or line[0] in (" ", "\t") or ":" not in line:
            raise ApiError(400, "Malformed multipart part headers")
        hname, hval = line.split(":", 1)
        hkey = hname.strip().lower()
        hval = hval.strip()
        if hkey == "content-disposition":
            if disposition is not None:
                raise ApiError(400, "Duplicate Content-Disposition header")
            disposition = hval
        elif hkey == "content-transfer-encoding" and hval.lower() not in ("binary", "8bit"):
            raise ApiError(400, "Unsupported Content-Transfer-Encoding in multipart part")
    if not disposition:
        raise ApiError(400, "Multipart part is missing Content-Disposition")
    segs = _split_params(disposition)
    if segs[0].lower() != "form-data":
        raise ApiError(400, "Multipart part must use Content-Disposition: form-data")
    part_name = None
    for seg in segs[1:]:
        if not seg or "=" not in seg:
            continue
        k, v = seg.split("=", 1)
        if k.strip().lower() != "name":
            continue
        if part_name is not None:
            raise ApiError(400, "Duplicate multipart part name parameter")
        v = v.strip()
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        part_name = v
    if not part_name:
        raise ApiError(400, "Multipart part is missing a name")
    return part_name


def _parse_multipart(body, content_type):
    """Parse strict RFC 7578 multipart/form-data body into {part_name: bytes} without decoding images."""
    if not isinstance(body, (bytes, bytearray)) or not body:
        raise ApiError(400, "The multipart request body is empty")
    if len(body) > MAX_BURST_BODY:
        raise ApiError(413, f"The request body is limited to {MAX_BURST_BODY} bytes")
    boundary = _extract_boundary(content_type)
    delim = b"--" + boundary
    open_delim = delim + b"\r\n"
    if not body.startswith(open_delim):
        raise ApiError(400, "Malformed multipart body")
    pos = len(open_delim)
    next_delim = b"\r\n" + delim
    parts = {}
    count = 0
    while True:
        count += 1
        if count > _MULTIPART_MAX_PARTS:
            raise ApiError(400, "Too many multipart parts")
        idx = body.find(next_delim, pos)
        if idx < 0:
            raise ApiError(400, "The multipart request didn't arrive whole")
        chunk = body[pos:idx]
        sep = chunk.find(b"\r\n\r\n")
        if sep < 0:
            raise ApiError(400, "Malformed multipart part headers")
        part_name = _parse_part_name(chunk[:sep])
        if part_name not in _MULTIPART_ALLOWED:
            raise ApiError(400, f"Unknown multipart part {part_name!r}")
        if part_name in parts:
            raise ApiError(400, f"Duplicate multipart part {part_name!r}")
        parts[part_name] = bytes(chunk[sep + 4:])
        after = idx + len(next_delim)
        tail = body[after : after + 2]
        if tail == b"--":
            if body[after + 2 :] not in (b"", b"\r\n"):
                raise ApiError(400, "Unexpected trailing data after multipart closing boundary")
            break
        if tail != b"\r\n":
            raise ApiError(400, "Malformed multipart boundary")
        pos = after + 2
    return parts


def scan_photo_multipart(body, content_type, *, identity=None, home_only=None):
    """Recognize one binary multipart/form-data capture (meta JSON + photo + optional alternate_photo)."""
    parts = _parse_multipart(body, content_type)
    if "meta" not in parts:
        raise ApiError(400, "Multipart scan request is missing the 'meta' part")
    data = _parse_body(parts["meta"], MAX_WARM_BODY)
    if identity is not None:
        if "profile" in data:
            data["profile"] = identity["profile"]
    elif home_only is not None:
        home_only(data.get("profile"))
    profile = _writer(data)
    space = space_param(data.get("space"))
    action = "cards.audit" if data.get("audit") is True else "collection.edit"
    guard.require_space_write(profile, action, space)
    _keys(data, ("profile",), ("space", "audit", "footer", "diagnostics", "recording"))
    audit = _flag(data, "audit")
    diagnostics = _flag(data, "diagnostics")
    if "footer" in data and not audit:
        raise ApiError(400, "A collector close-up needs an audit in progress")
    if "footer" in data and "alternate_photo" in parts:
        raise ApiError(400, "A collector close-up takes one photo. Use an alternate only with a whole-card capture.")
    if "photo" not in parts:
        raise ApiError(400, "Multipart scan request is missing the 'photo' part")
    recording = scan_diagnostics.capture_key(data["recording"], profile, space) if "recording" in data else None
    footer = _footer_context(data["footer"]) if "footer" in data else None
    primary = _photo_bytes(parts["photo"])
    alternate = _photo_bytes(parts["alternate_photo"]) if "alternate_photo" in parts else None
    return _execute_scan(profile, space, audit, diagnostics, recording, footer, primary, alternate)


def _warm_scan_models():
    """Load local visual, collector PP-OCRv5, CTC set-size table, and optional VLM runtimes on a background thread."""
    try:
        scan_visual.warm()
    except Exception:  # noqa: BLE001 - best-effort GPU/model warmup
        pass
    try:
        scan_collector_line.warm()
    except Exception:  # noqa: BLE001 - best-effort collector model warmup
        pass
    try:
        scan_ctc.warm()
    except Exception:  # noqa: BLE001 - best-effort CTC set-size warmup
        pass
    try:
        if scan_vlm.enabled():
            getattr(scan_vlm, "warm", lambda: False)()
    except Exception:  # noqa: BLE001 - best-effort VLM warmup
        pass


def _run_warm():
    global _warm_inflight
    try:
        _warm_scan_models()
    finally:
        with _warm_lock:
            _warm_inflight = False


def _start_warm():
    """Kick off at most one deduplicated daemon warm-up thread per cooldown window."""
    global _warm_inflight, _warm_last
    now = time.monotonic()
    with _warm_lock:
        if _warm_inflight or (_warm_last is not None and now - _warm_last < WARM_COOLDOWN_S):
            return False
        _warm_inflight = True
        _warm_last = now
    thread = threading.Thread(target=_run_warm, name="decklab-scan-warm", daemon=True)
    try:
        thread.start()
    except RuntimeError:
        with _warm_lock:
            _warm_inflight = False
        return False
    return True


def warm_scanner(body):
    """Non-blocking warm-up ping fired when a collector or auditor opens the live scanner."""
    data = _parse_body(body, MAX_WARM_BODY)
    profile = _writer(data)
    space = space_param(data.get("space"))
    guard.require_space_write(profile, "cards.audit", space)
    _keys(data, ("profile",), ("space", "audit"))
    if "audit" in data:
        _flag(data, "audit")
    _start_warm()
    return {"ok": True, "warming": True}
