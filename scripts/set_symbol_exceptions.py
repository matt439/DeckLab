"""Printed cue exceptions to the paper set catalogue.

Families are possible shapes or literal words on a card. When several source
editions occur in one product, the individual printing determines the family.
"""

WIZARDS = "https://magic.wizards.com/en/news/"
CARD = "https://scryfall.com/card/"
EARLY = {"lea", "leb", "2ed", "3ed", "4ed", "4bb", "fbb", "sum", "ced", "cei"}
FIFTH = WIZARDS + "feature/fifth-edition-symbol-2002-12-12"
REPRINTS = "https://help.cardmarket.com/en/CoreSets"
MYSTERY = WIZARDS + "feature/mystery-booster-release-notes-2019-11-11"
MYSTERY2 = WIZARDS + "feature/mystery-booster-2-release-notes"
COMMANDER_MYSTERY = WIZARDS + "feature/whats-inside-mystery-booster-commander-edition"
THE_LIST = WIZARDS + "making-magic/set-boosters-2020-07-25"
HORIZONS2 = WIZARDS + "feature/modern-horizons-2-release-notes-2021-06-04"
HORIZONS3 = WIZARDS + "feature/modern-horizons-3-release-notes"
DOUBLE = WIZARDS + "feature/innistrad-double-feature-product-overview-2021-11-15"
TIMESHIFT = WIZARDS + "making-magic/27-things-you-might-not-have-known-about-time-spiral-block-2021-03-08"
STELLAR = WIZARDS + "feature/collecting-edge-of-eternities"
WITHIN = WIZARDS + "announcements/whats-new-on-the-list-for-wilds-of-eldraine"
STAR_TREK = WIZARDS + "feature/collecting-star-trek"
FRACTURE = WIZARDS + "feature/collecting-reality-fracture"

# The named publisher assets are corroborated by these published paper fronts.
PUBLISHER_MARKS = {
    "frc": (FRACTURE, "frc/1/jace-multiverse-architect"),
    "trk": (STAR_TREK, "trk/1/70000-light-years-from-home"),
    "trc": (STAR_TREK, "trc/1/the-borg-queen"),
    "sds": (STAR_TREK, "sds/16/sen-triplets"),
}
# Possible marks actually visible on these printings. The lower-left foil comet
# and the program watermark inside the rules box are separate from the type line.
PROMO_FRONTS = {
    "dci": (("dci",), "dci/1/wood-elves"),
    "f01": (("dci",), "f01/6/swords-to-plowshares"),
    "f02": (("dci",), "f02/1/soltari-priest"),
    "f03": (("dci",), "f03/1/bottle-gnomes"),
    "f04": (("dci",), "f04/1/willbender"),
    "g00": (("dci",), "g00/1/counterspell", "g00/2/vampiric-tutor"),
    "pjse": (("dci",), "pjse/1E06/sakura-tribe-elder"),
    "pjas": (("dci",), "pjas/1U06/sakura-tribe-elder"),
    "pjjt": (("dci",), "pjjt/1N08/glorious-anthem"),
    "psus": (("usg", "dci"), "psus/1/thran-quarry", "psus/10/slith-firewalker"),
    "fnm": (("6ed",), "fnm/1/river-boa", "fnm/6/shock"),
    "jgp": (("usg",), "jgp/2/stroke-of-genius", "jgp/1/lightning-bolt"),
    "g99": (("6ed",), "g99/1/memory-lapse"),
    "j12": (("sld",), "j12/1/xiahou-dun-the-one-eyed"),
    "sld": (("sld",), "sld/1/snow-covered-plains", "sld/346/othelm-sigardian-outcast"),
    "pgru": (("pgru",), "pgru/1/plains"),
    "phpr": (("phpr",), "phpr/1/arena"),
}

# These are examples of visible cues on the actual published card fronts.
# A token type line can sit much lower than a conventional creature's.
PARENT_FRONT = {
    "tfdn": ("fdn", "tfdn/31/phyrexian-goblin"),
    "pfdn": ("fdn", "pfdn/30s/archmage-of-runes"),
    "tmh2": ("mh2", "tmh2/13/insect"),
    "pmh2": ("mh2", "pmh2/26s/resurgent-belief"),
}


def _rule(status, families, note, *sources, absent=False):
    return {"status": status, "families": families, "can_be_absent": absent,
            "note": note, "sources": sources}


def symbol_exception(code):
    """Return an evidence-backed catalogue exception, or None for the normal rules."""
    code = code.lower()
    if code in PUBLISHER_MARKS:
        guide, example = PUBLISHER_MARKS[code]
        return _rule("conditional", (code,), "The publisher's expansion icon appears on the paper example.",
                     guide, CARD + example, absent=True)
    if code in PROMO_FRONTS:
        families, *fronts = PROMO_FRONTS[code]
        return _rule("conditional", families, "The listed type-line mark occurs on the published example. "
                     "Other printings in a promotional series can differ.",
                     *(CARD + front for front in fronts), absent=True)
    if code in {"palp", "pelp"}:
        return _rule("unmarked", (), "These regional basic-land designs leave the type-line symbol area empty.",
                     CARD + f"{code}/1/forest", CARD + f"{code}/8/mountain", absent=True)
    if code in EARLY:
        return _rule("unmarked", (), "These early core-set faces omit a printed expansion symbol.",
                     FIFTH, REPRINTS, absent=True)
    if code == "5ed":
        return _rule("conditional", ("5ed",), "Only Simplified Chinese Fifth Edition bears the serif V.",
                     FIFTH, absent=True)
    if code in {"chr", "bchr", "ren", "rin"}:
        families = ("arn", "atq") if code == "rin" else ("arn", "atq", "leg", "drk")
        return _rule("reproduced", families, "Original expansion marks depend on the card and language edition.",
                     REPRINTS, "https://mtg.wiki/page/Renaissance", absent=code in {"ren", "rin"})
    if code in {"plst", "mb1", "fmb1"}:
        return _rule("reproduced", (), "The reproduced edition supplies the type-line shape. "
                     "The small lower-left Planeswalker stamp is a separate cue.", THE_LIST, MYSTERY, absent=True)
    if code in {"mb2", "mbc"}:
        source, example = ((MYSTERY2, "mb2/5/cathar-commando") if code == "mb2"
                           else (COMMANDER_MYSTERY, "mbc/49/rikala-homarid-king"))
        return _rule("conditional", (code,), "Dedicated treatments can show this mark. "
                     "Other cards in the product reproduce an earlier edition or use a playtest frame.",
                     source, CARD + example, absent=True)
    if code in {"cmb1", "cmb2"}:
        return _rule("uncertain", (), "Playtest frames can expose a mark from the background card.",
                     MYSTERY2, CARD + "cmb1/81/maros-gone-nuts", absent=True)
    if code == "tsb":
        return _rule("inherited", ("tsp",), "The Time Spiral hourglass is printed in purple.", TIMESHIFT)
    if code == "cst":
        return _rule("reproduced", ("ice", "all"), "The modern-frame theme-deck reprints retain their "
                     "Ice Age or Alliances symbol and add rarity colouring.",
                     WIZARDS + "making-magic/coldsnap-qa-2006-02-06",
                     "https://www.cardkingdom.com/mtg/coldsnap-theme-decks/about",
                     CARD + "cst/208/orcish-healer")
    if code == "h1r":
        return _rule("inherited", ("mh1",), "These retro cards use the original Modern Horizons symbol.",
                     HORIZONS2, CARD + "h1r/27/ice-fang-coatl")
    if code == "h2r":
        return _rule("reproduced", ("mh1", "mh2"), "The retro card bears its source expansion's symbol.",
                     HORIZONS3, CARD + "h2r/1/abiding-grace")
    if code == "dbl":
        return _rule("reproduced", ("mid", "vow"), "Double Feature uses the source set's symbol.",
                     DOUBLE, "https://draftsim.com/innistrad-double-feature/", CARD + "dbl/254/jack-o-lantern")
    if code == "eos":
        return _rule("unmarked", (), "The Stellar Sights lands omit their digital catalogue icon.",
                     STELLAR, absent=True)
    if code == "slx":
        return _rule("inherited", ("sld",), "The Universes Within front shows the Secret Lair shooting star.",
                     WITHIN, CARD + "slx/12/aisha-of-sparks-and-smoke")
    if code in PARENT_FRONT:
        parent, example = PARENT_FRONT[code]
        return _rule("inherited", (parent,), "The published example shows the parent expansion's type-line mark.",
                     CARD + example, absent=True)
    return None


def footer_exception(code):
    """Literal printed set identifiers in the footer; exclude collector numbers and dates."""
    code = code.lower()
    if code in PUBLISHER_MARKS:
        guide, example = PUBLISHER_MARKS[code]
        return _rule("conditional", (code,), "The primary collector panel prints the published set code.",
                     guide, CARD + example, absent=True)
    if code in {"sld", "f03", "f04"}:
        _, first, *_ = PROMO_FRONTS[code]
        return _rule("conditional", (code,), "The collector panel on the published example includes the code.",
                     CARD + first, absent=True)
    if code in EARLY | {"5ed", "chr", "bchr", "ren", "rin", "tsb", "cst", "h1r", "h2r"}:
        # Retro frames can print a number or number/total without any set letters.
        examples = {"h1r": "h1r/27/ice-fang-coatl", "h2r": "h2r/1/abiding-grace",
                    "cst": "cst/208/orcish-healer", "tsb": "tsb/93/jasmine-boreal"}
        return _rule("unmarked", (), "This historical or retro collector panel omits a literal set code.",
                     CARD + examples[code] if code in examples else f"https://scryfall.com/sets/{code}",
                     absent=True)
    if code in {"plst", "mb1", "fmb1"}:
        return _rule("reproduced", (), "A stamped reproduction may carry its source footer.", THE_LIST, MYSTERY,
                     absent=True)
    if code in {"mb2", "mbc"}:
        source, example = ((MYSTERY2, "mb2/5/cathar-commando") if code == "mb2"
                           else (COMMANDER_MYSTERY, "mbc/49/rikala-homarid-king"))
        return _rule("conditional", (code,), "New collector panels can show the product code. "
                     "Reproduced and Future Sight frame panels need separate evidence.",
                     source, CARD + example, absent=True)
    if code in {"eos", "slx", "dbl"}:
        facts = {"eos": ("The EOS set code is printed on Stellar Sights lands.", STELLAR),
                 "slx": ("The primary footer code is SLX. An equals sign can introduce another printing's ID.",
                         CARD + "slx/12/aisha-of-sparks-and-smoke"),
                 "dbl": ("The monochrome treatment prints the DBL set code.", CARD + "dbl/254/jack-o-lantern")}
        note, source = facts[code]
        return _rule("conditional", (code,), note, source)
    if code in PARENT_FRONT:
        parent, example = PARENT_FRONT[code]
        return _rule("inherited", (parent,), "The example prints the parent set's code. "
                     "Its token or promo catalogue prefix is absent.", CARD + example, absent=True)
    return None
