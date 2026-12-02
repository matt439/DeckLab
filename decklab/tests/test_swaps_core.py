"""The rules of stand-ins for missing cards (E2-S07, lib/decks/swaps.py): what fits, the ranking,
the strength note and the swaps a Play-now list makes. No card data or database: the cards are
written out here as cards.card() gives them."""
import unittest

from decklab.lib.decks import DeckLine
from decklab.lib.decks import swaps


def card(name, type_line, cmc=0, colors=(), identity=None, **extra):
    return {"name": name, "type_line": type_line, "cmc": cmc, "colors": list(colors),
            "color_identity": list(identity if identity is not None else colors), "keywords": [], "roles": [],
            "power": None, "toughness": None, "printings": [("fdn", "1")], **extra}


GLORY = card("Glorybringer", "Creature — Dragon", 5, "R", power="4", toughness="4",
             keywords=["Flying", "Haste", "Exert"], roles=["removal"])
VENTMAW = card("Savage Ventmaw", "Creature — Dragon", 6, "RG", power="4", toughness="4", keywords=["Flying"])
GIANT = card("Ravenous Giant", "Creature — Giant", 3, "R", power="5", toughness="1")
WURM = card("Pelakka Wurm", "Creature — Wurm", 7, "G", power="7", toughness="7")
ROBOT = card("Steel Overseer", "Artifact Creature — Construct", 3, (), power="1", toughness="1")
GOLEM = card("Bronze Golem", "Artifact Creature — Golem", 4, (), power="3", toughness="3")
SHOCK = card("Shock", "Instant", 1, "R", roles=["removal", "burn"])
BOLT = card("Lightning Bolt", "Instant", 1, "R", roles=["removal", "burn"])
STRIKE = card("Lightning Strike", "Instant", 2, "R", roles=["removal", "burn"])
BLAST = card("Boltwing Marauder", "Creature — Dragon", 5, "BR", power="5", toughness="4")
SORCERY = card("Volcanic Fallout", "Sorcery", 1, "R")
CRAG = card("Rootbound Crag", "Land", 0, (), "RG")
HIGHLANDS = card("Rugged Highlands", "Land", 0, (), "RG")
WASTES_LAND = card("Rogue's Passage", "Land", 0, ())
ARBOR = card("Dryad Arbor", "Land Creature — Forest Dryad", 0, (), "G")
ADVENTURE = card("Bonecrusher Giant // Stomp", "Creature — Giant // Instant — Adventure", 3, "R",
                 power="4", toughness="3")
MDFC = card("Emeria's Call // Emeria, Shattered Skyclave", "Sorcery // Land", 7, "W")
ENCHANTED = card("Eidolon of Countless Battles", "Enchantment Creature — Eidolon", 2, "W", power="0", toughness="0")
X_SPELL = card("Banefire", "Sorcery", 1, "R")       # {X}{R}: X counts as 0
SPLIT = card("Fire // Ice", "Instant // Instant", 4, "UR")


class TypeTests(unittest.TestCase):

    def test_a_cards_primary_type(self):
        for c, expected in ((ROBOT, "creature"), (ENCHANTED, "creature"), (ARBOR, "land"), (ADVENTURE, "creature"),
                            (MDFC, "sorcery"), (SPLIT, "instant"), (CRAG, "land"), (SHOCK, "instant"),
                            (card("Sol Ring", "Artifact", 1), "artifact"),
                            (card("Tarmogoyf", "Kindred Instant — Elf", 2, "G"), "instant"),
                            (card("Plane", "Plane — Dominaria"), None)):
            with self.subTest(c["name"]):
                self.assertEqual(swaps.primary_type(c), expected)

    def test_instants_and_sorceries_stay_apart(self):
        self.assertTrue(swaps.fits(BOLT, SHOCK, set("R"), "casual"))
        self.assertFalse(swaps.fits(BOLT, SORCERY, set("R"), "casual"))

    def test_a_creature_stands_in_for_an_artifact_creature(self):
        self.assertTrue(swaps.fits(GOLEM, ROBOT, set("R"), "casual"))
        self.assertFalse(swaps.fits(GOLEM, card("Sol Ring", "Artifact", 4), set("R"), "casual"))


class ColourTests(unittest.TestCase):

    def test_sharing_a_colour(self):
        self.assertTrue(swaps.fits(GLORY, VENTMAW, set("RG"), "casual"))
        self.assertFalse(swaps.fits(GLORY, card("Big Wurm", "Creature — Wurm", 5, "G"), set("RG"), "casual"))

    def test_colourless_matches_only_colourless(self):
        self.assertTrue(swaps.fits(GOLEM, ROBOT, set(), "casual"))
        self.assertFalse(swaps.fits(GOLEM, GIANT, set("R"), "casual"))
        self.assertFalse(swaps.fits(GIANT, ROBOT, set("R"), "casual"))

    def test_a_stand_in_must_be_castable(self):
        # Boltwing Marauder is black and red: not in a red-green deck.
        self.assertFalse(swaps.fits(GLORY, BLAST, set("RG"), "casual"))
        self.assertTrue(swaps.fits(GLORY, BLAST, set("BRG"), "casual"))
        # Commander: the colour identity within the commander's.
        hybrid = card("Hybrid Dragon", "Creature — Dragon", 5, "R", identity="RW")
        self.assertFalse(swaps.fits(GLORY, hybrid, set("RG"), "commander"))
        self.assertTrue(swaps.fits(GLORY, hybrid, set("RGW"), "commander"))

    def test_deck_colours(self):
        sections = {"Deck": [DeckLine(4, "Glorybringer"), DeckLine(2, "Rootbound Crag"), DeckLine(9, "Forest"),
                             DeckLine(1, "Unknown")], "Sideboard": [DeckLine(1, "Pelakka Wurm")]}
        lookup = {c["name"]: c for c in (GLORY, CRAG, WURM)}.get
        self.assertEqual(swaps.deck_colours(sections, "casual", lookup), set("RG"))
        commander = {"Commander": [DeckLine(1, "Hybrid")], "Deck": [DeckLine(1, "Glorybringer")]}
        hybrid = card("Hybrid", "Legendary Creature — Elf", 3, "G", identity="GW")
        self.assertEqual(swaps.deck_colours(commander, "commander", {"Hybrid": hybrid, "Glorybringer": GLORY}.get),
                         set("GW"))


class LandAndManaValueTests(unittest.TestCase):

    def test_lands_match_only_lands(self):
        self.assertTrue(swaps.fits(CRAG, HIGHLANDS, set("RG"), "casual"))
        self.assertFalse(swaps.fits(CRAG, VENTMAW, set("RG"), "casual"))
        self.assertFalse(swaps.fits(GIANT, ARBOR, set("RG"), "casual"))
        self.assertTrue(swaps.fits(card("Forest Arbor", "Land — Forest", 0, (), "G"), ARBOR, set("G"), "casual"))
        self.assertTrue(swaps.fits(card("Mutavault", "Land", 0), WASTES_LAND, set("R"), "casual"))
        self.assertFalse(swaps.fits(CRAG, WASTES_LAND, set("RG"), "casual"))

    def test_basics_are_offered_for_a_land(self):
        self.assertEqual(swaps.basics_for(CRAG, set("RG"), "casual"), ["Mountain", "Forest"])
        self.assertEqual(swaps.basics_for(CRAG, set("R"), "casual"), ["Mountain"])
        self.assertEqual(swaps.basics_for(GIANT, set("R"), "casual"), [])
        self.assertEqual(swaps.basics_for(WASTES_LAND, set("R"), "casual"), [])
        self.assertEqual(swaps.basics_for(WASTES_LAND, set(), "commander"), ["Wastes"])
        self.assertFalse(swaps.fits(CRAG, card("Forest", "Basic Land — Forest", 0, (), "G"), set("RG"), "casual"))

    def test_a_lands_colours_are_the_mana_it_makes(self):
        # Command Tower's identity is none, but it makes every colour: not a colourless land.
        tower = card("Command Tower", "Land", 0, (), (), produced_mana=list("WUBRG"))
        passage = card("Rogue's Passage", "Land", 0, (), (), produced_mana=["C"])
        self.assertEqual(swaps.colours_of(tower), set("WUBRG"))
        self.assertEqual(swaps.colours_of(passage), set())
        self.assertFalse(swaps.fits(tower, passage, set("RG"), "commander"))
        self.assertTrue(swaps.fits(tower, CRAG, set("RG"), "commander"))
        self.assertEqual(swaps.basics_for(tower, set("RG"), "commander"), ["Mountain", "Forest"])
        self.assertEqual(swaps.basics_for(tower, set(), "commander"), [])
        # The note counts only the deck's colours: a red-green land loses nothing there.
        self.assertEqual(swaps.swap_note(tower, CRAG, set("RG"))["words"], "Close to even")
        self.assertEqual(swaps.basic_note(tower, "Forest", set("RG"))["text"], "A little weaker: makes no red mana.")

    def test_a_casual_decks_land_makes_only_its_colours(self):
        foundry = card("Sacred Foundry", "Land — Mountain Plains", 0, (), "RW", produced_mana=["R", "W"])
        brass = card("City of Brass", "Land", 0, (), (), produced_mana=list("WUBRG"))
        self.assertFalse(swaps.fits(CRAG, foundry, set("RG"), "casual"))
        self.assertTrue(swaps.fits(CRAG, foundry, set("RGW"), "casual"))
        self.assertTrue(swaps.fits(CRAG, brass, set("RG"), "casual"))       # every colour, the deck's too
        self.assertFalse(swaps.fits(CRAG, brass, set(), "casual"))

    def test_mana_value_within_one(self):
        self.assertTrue(swaps.fits(GLORY, VENTMAW, set("RG"), "casual"))            # 6 for 5
        self.assertFalse(swaps.fits(GLORY, GIANT, set("R"), "casual"))              # 3 for 5
        self.assertTrue(swaps.fits(STRIKE, X_SPELL.copy() | {"type_line": "Instant"}, set("R"), "casual"))
        self.assertFalse(swaps.fits(card("Three", "Sorcery", 3, "R"), X_SPELL, set("R"), "casual"))

    def test_the_missing_card_is_never_its_own_stand_in(self):
        self.assertFalse(swaps.fits(GLORY, GLORY, set("R"), "casual"))


class RankAndNoteTests(unittest.TestCase):

    def test_ranking(self):
        # Shared roles first, then subtypes, then the same mana value before cheaper before dearer.
        plain = card("Plain Bolt", "Instant", 1, "R")
        order = sorted([plain, STRIKE, SHOCK], key=lambda c: swaps.rank_key(BOLT, c, 1))
        self.assertEqual([c["name"] for c in order], ["Shock", "Lightning Strike", "Plain Bolt"])
        dragon = card("Red Dragon", "Creature — Dragon", 5, "R")
        beast = card("Red Beast", "Creature — Beast", 5, "R")
        self.assertLess(swaps.rank_key(GLORY, dragon, 1), swaps.rank_key(GLORY, beast, 1))
        cheaper = card("Cheap", "Creature — Beast", 4, "R")
        dearer = card("Dear", "Creature — Beast", 6, "R")
        names = sorted([dearer, cheaper, beast], key=lambda c: swaps.rank_key(GLORY, c, 1))
        self.assertEqual([c["name"] for c in names], ["Red Beast", "Cheap", "Dear"])
        # A copy here before one only on the way.
        self.assertLess(swaps.rank_key(GLORY, beast, 1), swaps.rank_key(GLORY, beast, 0))

    def test_ranked_copies_follow_card_text_in_both_formats(self):
        unlimited = card("Relentless Rats", "Creature — Rat", 3, "B",
                         oracle_text="A deck can have any number of cards named Relentless Rats.")
        limited = card("Nazgûl", "Creature — Wraith Knight", 3, "B",
                       oracle_text="A deck can have up to nine cards named Nazgûl.")
        slot = card("Missing Creature", "Creature", 3, "B")
        spares = [(c["name"], 3, c) for c in (unlimited, limited)]
        in_list = {unlimited["name"]: 6, limited["name"]: 8}
        for kind in ("commander", "casual"):
            with self.subTest(kind=kind):
                result = swaps.ranked(slot, spares, {"B"}, kind, 3, in_list, {})
                self.assertEqual({name: take for _, name, _, take in result}, {unlimited["name"]: 3, limited["name"]: 1})

    def test_the_note(self):
        note = swaps.swap_note(GLORY, VENTMAW)
        self.assertEqual(note["text"], "Clearly weaker: costs 1 more (6 vs 5); loses haste, exert and its removal.")
        self.assertEqual((note["severity"], note["words"]), (5, "Clearly weaker"))
        self.assertEqual(swaps.swap_note(BOLT, SHOCK), {"severity": 0, "words": "Close to even",
                                                        "text": "Close to even: the same job at the same cost."})
        small = swaps.swap_note(card("Big", "Creature — Wurm", 4, "G", power="5", toughness="5"),
                                card("Small", "Creature — Wurm", 3, "G", power="3", toughness="3",
                                     keywords=["Trample"]))
        self.assertEqual(small["text"], "A little weaker: costs 1 less (3 vs 4); 3/3 instead of 5/5; gains trample.")
        self.assertEqual(swaps.swap_note(CRAG, HIGHLANDS)["words"], "Close to even")
        self.assertEqual(swaps.basic_note(CRAG, "Forest")["text"], "A little weaker: makes no red mana.")
        self.assertEqual(swaps.severity_words(3), "Clearly weaker")

    def test_mechanics_arent_strengths(self):
        delver = card("Delver of Secrets // Insectile Aberration", "Creature — Human Wizard // Creature — Human Insect",
                      1, "U", power="1", toughness="1", keywords=["Flying", "Transform"])
        sailor = card("Spectral Sailor", "Creature — Spirit Pirate", 1, "U", power="1", toughness="1",
                      keywords=["Flying", "Flash"])
        self.assertEqual(swaps.swap_note(delver, sailor)["text"], "Close to even: gains flash.")
        goose = card("Gilded Goose", "Creature — Bird", 1, "G", power="0", toughness="2", keywords=["Flying", "Food"])
        self.assertNotIn("food", swaps.swap_note(card("Bird", "Creature — Bird", 1, "G", power="0", toughness="2",
                                                       keywords=["Flying"]), goose)["text"])


if __name__ == "__main__":
    unittest.main()
