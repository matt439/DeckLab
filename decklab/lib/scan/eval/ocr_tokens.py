"""Token printing proposal and OCR summary messages.

Split out of decklab.lib.scan.eval.ocr (which re-exports every symbol here).
"""
import difflib

from decklab.lib import cards
from .ocr import NAME_LINES, TOKEN_CUTOFF, _paper, _proposal, _set_variants, known_set_code, title_with_mark
from .ocr_lines import _clean, read_lines

def _token_name(read, title):
    """The possible face name and whether it matches the first printed line."""
    for line in read["names"][:NAME_LINES]:
        name = cards.token_face(line)
        if name:
            return name.split(" // ")[0], line == title
    if read["names"]:
        names = {cards.fold(n): n for n in cards.token_face_names()}
        close = difflib.get_close_matches(cards.fold(read["names"][0]), list(names), n=1, cutoff=TOKEN_CUTOFF)
        if close:
            return names[close[0]].split(" // ")[0], False
    return None, False


def token_printed_faces(set_code, number):
    """Ordered physical faces of the token printing, including names shared by both sides."""
    found = cards.token_faces_at(set_code, number)
    if found is None:
        return []
    oracle_id, names = found
    token = cards.token(oracle_id)
    faces = token.get("faces") if token else None
    return [face["name"] for face in faces] if faces else names


def _token_printing(code, number):
    """(printing, face names) of the token printing the set code and number read name: a token card
    prints its main set's code ("BLB"), which Scryfall files under "t" + the code ("tblb")."""
    for candidate in (f"t{code}", code):
        printing = cards.printing(candidate, number)
        if _paper(printing):
            faces = token_printed_faces(candidate, number)
            if faces:
                return printing, faces
    return None, None


def propose_tokens(lines):
    """The token cards the text read off one card may be, best first, from the card index's token,
    emblem and reminder faces (the Tokens page's Scan token cards).

    Each proposal has front (a face name), faces (the printing's face names, or [front] without
    one), set and collector_number ("" when no printing was read), set_name and how: "name and
    number" (the set code and number name a physical printing and the title names its face),
    "number" (a physical printing whose photographed face still needs checking), "name" (only
    the title was read), or "possible name" (a similar name or a name from another line). Nothing about
    the back of the card is proposed: a double-faced printing's faces are only offered. Raises
    FileNotFoundError or RuntimeError without a usable card index."""
    lines = tuple(lines)
    read = read_lines(lines)
    title = next(filter(None, map(_clean, lines)), None)
    name, name_exact = _token_name(read, title)
    folded_name = cards.fold(name) if name else None
    confirmed, numbered, seen = [], [], set()
    for code in read["sets"]:
        literal_known = known_set_code(code)
        for variant in _set_variants(code):
            if variant != code.lower() and literal_known:
                break
            matched_variant = False
            for number in read["numbers"]:
                printing, faces = _token_printing(variant, number)
                if printing is None or (printing["set"], number) in seen:
                    continue
                set_code = printing["set"]
                seen.add((set_code, number))
                preferred = next((face for face in faces if cards.fold(face) == folded_name), None)
                matches = name_exact and preferred is not None
                matched_variant |= matches
                candidates = [preferred] if matches else sorted(dict.fromkeys(faces), key=lambda face: face != preferred)
                (confirmed if matches else numbered).extend(
                    {"front": front, "faces": list(faces), "set": set_code, "collector_number": number,
                     "set_name": printing.get("set_name") or set_code.upper(),
                     "how": "name and number" if matches else "number"} for front in candidates)
            if matched_variant:
                break
    proposals = confirmed + numbered
    if name and not confirmed:
        proposals.insert(0, {"front": name, "faces": [name], "set": "", "collector_number": "", "set_name": "",
                             "how": "name" if name_exact else "possible name"})
    return {"read": dict(read, name=name), "proposals": proposals, "message": _token_message(read, name, proposals)}


def _token_message(read, name, proposals):
    if not proposals:
        if read["numbers"] or read["sets"]:
            return "The bottom line was read but names no token printing Deck Lab knows: type the token's name instead."
        return "No token name or set code could be read: try a sharper photo, or type the token's name."
    first = proposals[0]
    if first["how"] == "name and number":
        if len(proposals) > 1 and proposals[1]["how"] == "name and number":
            return f"More than one printing matches {first['front']}. Check the set and collector number."
        return f"Read {first['front']}, {first['set'].upper()} {first['collector_number']}."
    if first["how"] == "number":
        return "The set code and number identify a printing. Choose the face in the photo."
    if first["how"] == "possible name":
        return "The token's name is uncertain. Check the face and printing before adding it."
    if len(proposals) > 1:
        return f"Read {name}, but the set code and number name another token: choose which this card is."
    return f"Read {name}; its printing wasn't read, so none is recorded unless you choose one."


def _message(read, name, proposals):
    if not proposals:
        if read["numbers"] or read["sets"]:
            return "The bottom line was read but names no printing Deck Lab knows: type the card's name instead."
        return "No card name or set code could be read: try a sharper photo, or type the card's name."
    if proposals[0]["how"] == "name and number":
        if len(proposals) > 1 and proposals[1]["how"] == "name and number":
            # Reprints often share a number: without the set code read, which one isn't known.
            if any(p["set"] == "plst" and p["how"] == "name and number" for p in proposals):
                return f"Read {name}. The original and The List reprint share a footer. Check the lower-left planeswalker stamp and choose the printing."
            return f"Read {name}, but more than one printing has that number: choose the printing."
        return f"Read {name}, {proposals[0]['set'].upper()} {proposals[0]['collector_number']}."
    if proposals[0]["how"] == "number":
        return "The set code and number name a printing, but the name didn't match: check it's this card."
    return f"Read {name}, but couldn't confirm its printing: choose the printing."

