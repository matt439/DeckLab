"""Rulebreaker exceptions under Commander rule 903.5e."""
import unittest

from decklab.lib.stats.rulebreaker import commander_permissions


def card(name, type_line, colours="", *, layout="normal", cmc=0, text=""):
    return {"name": name, "type_line": type_line, "color_identity": list(colours),
            "layout": layout, "cmc": cmc, "oracle_text": text}


def commander(name, colours, permission):
    return card(name, "Legendary Creature", colours, text=f"Rulebreaker — {permission}")


class CommanderRulebreakerTests(unittest.TestCase):
    def test_each_printed_category_permission_preserves_other_colour_limits(self):
        cases = (
            ("Seluma, Light of Aysen", "W", "Angel", "Creature — Angel", "Creature — Bird", 0),
            ("Valko Indorian", "B", "Phyrexian", "Kindred Enchantment — Phyrexian", "Creature — Insect", 0),
            ("The Unluckiest Planeswalker", "R", "Aura", "Enchantment — Aura", "Enchantment — Saga", 0),
            ("Maular, the Next Evolution", "G", "creature with mana value 7 or greater", "Creature", "Sorcery", 7),
            ("The Everforger", "", "artifact creature and Equipment", "Artifact — Equipment", "Artifact", 0),
        )
        for name, identity, rule, accepted, refused, cmc in cases:
            with self.subTest(commander=name):
                leader = commander(name, identity, f"A deck with this commander can have {rule} cards "
                                                   "of any color identity and any basic land cards.")
                library = [card("Eligible card", accepted, "U", cmc=cmc), card("Outside category", refused, "U", cmc=cmc),
                           card("Island", "Basic Land — Island", "U"), card("Nonbasic Island", "Land — Island", "U")]
                self.assertEqual(commander_permissions([leader], library, set(identity)),
                                 (False, {"Eligible card", "Island"}, []))

    def test_land_permission_uses_front_face_and_leaves_other_card_types_subject_to_identity(self):
        leader = commander("Grizzlegom, Hurloon Hero", "RG", "A deck with this commander can have any land cards.")
        library = [card("Nonbasic Island", "Land — Island", "U"),
                   card("Creature // Land", "Creature // Land", "U", layout="modal_dfc"),
                   card("Land // Land", "Land // Land", "U", layout="modal_dfc"),
                   card("Flashback spell", "Sorcery", "U")]
        self.assertEqual(commander_permissions([leader], library, {"R", "G"}),
                         (False, {"Nonbasic Island", "Land // Land"}, []))

    def test_creature_threshold_and_everforger_equipment_boundary(self):
        maular = commander("Maular, the Next Evolution", "G", "A deck with this commander can have creature cards "
                           "with mana value 7 or greater of any color identity and any basic land cards.")
        creatures = [card("Creature seven", "Creature", "U", cmc=7), card("Creature six", "Creature", "U", cmc=6)]
        self.assertEqual(commander_permissions([maular], creatures, {"G"}), (False, {"Creature seven"}, []))

        everforger = commander("The Everforger", "", "A deck with this commander can have artifact creature "
                               "and Equipment cards of any color identity and any basic land cards.")
        artifacts = [card("Artifact creature", "Artifact Creature", "U"), card("Equipment", "Artifact — Equipment", "U"),
                     card("Not Equipment // Equipment", "Creature // Artifact — Equipment", "U", layout="modal_dfc")]
        self.assertEqual(commander_permissions([everforger], artifacts, set()),
                         (False, {"Artifact creature", "Equipment"}, []))

    def test_tolabow_requires_one_additional_colour_for_the_whole_library(self):
        leader = commander("Tolabow, Loch Rascal", "U", "If Tolabow, Loch Rascal is your commander, the color identity of "
                           "instant and sorcery cards in your deck can include one color of your choice not in your commander's "
                           "color identity, and your deck can have any basic land cards.")
        library = [card("Red spell", "Instant", "R"), card("Blue-red spell", "Sorcery", "UR"),
                   card("Blue // Red spell", "Instant // Sorcery", "UR", layout="split"),
                   card("Red creature // Red spell", "Creature // Instant — Adventure", "R", layout="adventure"),
                   card("Green basic", "Basic Land — Forest", "G"), card("Red nonbasic", "Land — Mountain", "R")]
        self.assertEqual(commander_permissions([leader], library, {"U"}),
                         (False, {"Red spell", "Blue-red spell", "Blue // Red spell", "Green basic"}, []))
        self.assertEqual(commander_permissions([leader], library + [card("Blue-green spell", "Sorcery", "UG")], {"U"}),
                         (False, {"Green basic"}, []))

    def test_changeling_and_other_characteristic_defining_creature_types_apply_in_the_library(self):
        leader = commander("Seluma, Light of Aysen", "W",
                           "A deck with this commander can have Angel cards of any color identity and any basic land cards.")
        library = [card("Changeling card", "Creature — Shapeshifter", "R",
                        text="Flying, changeling (This card is every creature type.)"),
                   card("Mistform Ultimus", "Legendary Creature — Illusion", "U",
                        text="Mistform Ultimus is every creature type (even if this card isn't on the battlefield)."),
                   card("Changeling granter", "Creature — Wizard", "B", text="Other creatures you control have changeling.")]
        self.assertEqual(commander_permissions([leader], library, {"W"}),
                         (False, {"Changeling card", "Mistform Ultimus"}, []))

    def test_only_designated_commanders_grant_permissions_and_unknown_rules_remain_unchecked(self):
        leader = commander("Whtz, the Bibliophile", "WU", "A deck with this commander has no maximum deck size.")
        unknown = commander("Future commander", "R", "A deck with this commander can have a card from any format.")
        library = [card("Forest", "Basic Land — Forest", "G"), leader, unknown]
        self.assertEqual(commander_permissions([leader], library, {"W", "U"}), (True, set(), []))
        self.assertEqual(commander_permissions([unknown], library, {"R"}), (False, set(), ["Future commander"]))
        self.assertEqual(commander_permissions([card("Ordinary commander", "Legendary Creature", "U")], library, {"U"}),
                         (False, set(), []))
