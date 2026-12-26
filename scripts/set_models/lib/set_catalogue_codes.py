"""Classify the literal set words that a paper catalogue entry can contribute."""


M15_FRAME = "https://magic.wizards.com/en/news/feature/magic-2015-core-set-release-notes-2014-07-07"
TOKEN_CODES = "https://magic.wizards.com/en/news/card-preview/the-tokens-of-outlaws-of-thunder-junction"
CARD = "https://scryfall.com/card/"
ORDINARY = {"core", "expansion", "commander", "masters", "draft_innovation", "duel_deck", "eternal"}
EARLY_FRAMES = {"1993", "1997", "2003", "future"}
FIRST_MODERN = "2014-07-18"

# One example establishes a possible printed word, including treatments with
# unusual frames. It does not establish that all editions share that footer.
VISIBLE_EXAMPLES = {
    "bot": "26", "clu": "57", "ddn": "13", "hoc": "13", "j22": "673",
    "j25": "57", "jmp": "8", "mar": "80", "mul": "5", "otp": "77",
    "spg": "60", "tle": "157", "wot": "39", "cc2": "3", "exp": "29", "fca": "50",
    "gk1": "50", "gk2": "106", "gn2": "11", "gn3": "95", "gnt": "61", "med": "WS2",
    "mps": "42", "pca": "11", "pza": "14", "ss2": "3", "ss3": "7",
    "und": "33", "unf": "219c", "ust": "162", "v15": "9", "v16": "14", "v17": "5",
    "zne": "18",
}
PUBLISHED_CODES = {
    "sta": "https://magic.wizards.com/en/news/feature/strixhaven-school-mages-and-commander-2021-edition-release-notes-2021-04-16",
    "soa": "https://magic.wizards.com/en/news/feature/secrets-of-strixhaven-release-notes",
}


def _cue(status, families, absent, note, *links):
    return {"status": status, "families": list(families), "can_be_absent": absent, "note": note,
            "sources": list(dict.fromkeys(link for link in links if link))}


def footer_info(record, observations, parent):
    """Describe possible visible words after any explicitly curated exceptions have run."""
    code = record["code"].lower()
    kind = record.get("set_type")
    release = record.get("released_at") or ""
    paper = observations.get("paper_printings", 0)
    modern = observations.get("modern_normal", 0)
    example = observations.get("example")
    if code in VISIBLE_EXAMPLES:
        return _cue("conditional", (code,), False, "The published example carries this literal footer code.",
                    f"{CARD}{code}/{VISIBLE_EXAMPLES[code]}")
    if code in PUBLISHED_CODES:
        return _cue("conditional", (code,), False, "Wizards identifies this code on the supplementary cards.",
                    PUBLISHED_CODES[code])
    if code in {"mp2", "puma"}:
        family, number = {"mp2": ("mps", "13"), "puma": ("uma", "U33")}[code]
        return _cue("inherited", (family,), False, "The printed footer uses a different catalogue family's code.",
                    f"{CARD}{code}/{number}")
    if paper and kind in ORDINARY and modern and release >= FIRST_MODERN:
        return _cue("own", (code,), False,
                    "Conventional modern cards in this release use the set-code collector panel.",
                    M15_FRAME, example)

    # A parent link by itself says nothing about the ink. Require a matching
    # printing for promos. For token catalogues require the normal token family
    # spelling, an observed modern token face, and an ordinary parent release.
    if parent and (parent.get("released_at") or "") >= FIRST_MODERN:
        parent_code = parent["code"].lower()
        if kind == "promo" and observations.get("matching_parent_promos", 0) and parent.get("set_type") in ORDINARY:
            return _cue("inherited", (parent_code,), False,
                        "Stamped promos match parent printings by card, illustration and collector number.",
                        M15_FRAME, example)
        if (kind == "token" and observations.get("modern_token", 0) and code == "t" + parent_code
                and parent.get("set_type") in ORDINARY):
            return _cue("conditional", (parent_code,), False,
                        "Modern tokens in a parent release can print its code beneath the T rarity mark.",
                        TOKEN_CODES, M15_FRAME, example)

    frames = set(observations.get("frames", {}))
    if paper and kind in ORDINARY | {"token"} and release and release < FIRST_MODERN and frames:
        if frames <= EARLY_FRAMES:
            return _cue("unmarked", (), True, "The historical card frames predate the printed set-code panel.",
                        M15_FRAME, example)
        if frames & EARLY_FRAMES:
            if modern:
                return _cue("conditional", (code,), True,
                            "Historical printings predate the set-code panel, while a later modern printing carries it.",
                            M15_FRAME, example)
            return _cue("unmarked", (), True,
                        "Historical printings predate the set-code panel with no conventional modern printing.",
                        M15_FRAME, example)
    return _cue("uncertain", (), False, "The available records do not establish a literal code for this footer.",
                example or record.get("scryfall_uri") or f"https://scryfall.com/sets/{code}")
