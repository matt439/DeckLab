"""The starting-list conditions of Commander companions on synthetic indexed cards."""
import unittest
from collections import Counter

from decklab.lib.stats.cardtext import Entry
from decklab.lib.stats.companions import companion_rules


def _card(name, *, kind="Creature — Elf", cmc=2, cost="{1}{G}", text="", qty=1, section="Deck", **extra):
    return Entry(qty, name, section, {"name": name, "type_line": kind, "cmc": cmc,
                                      "mana_cost": cost, "oracle_text": text, **extra})


class CommanderCompanionTests(unittest.TestCase):
    def review(self, name, *starting, unresolved=None, **kwargs):
        return companion_rules([_card(name, section="Companion")], starting, unresolved or Counter(), **kwargs)

    def test_one_companion_including_unresolved_copies(self):
        self.assertEqual(companion_rules([], [], Counter()), ([], []))
        resolved = _card("Keruga, the Macrosage", section="Companion", qty=2)
        problems, unchecked = companion_rules([resolved], [], Counter({("Companion", "Unseen"): 1}))
        self.assertEqual(problems[0][1], [resolved.name, "Unseen"])
        self.assertIn("3 companions", problems[0][0])
        self.assertFalse(unchecked)

    def test_non_companion_is_refused_and_unsupported_conditions_stay_unknown(self):
        problems, unchecked = self.review("Ordinary creature")
        self.assertIn("does not have a companion ability", problems[0][0])
        self.assertFalse(unchecked)
        future = _card("Novel companion", text="Companion — Your starting deck contains only Rebel cards.")
        problems, unchecked = companion_rules([future], [], Counter())
        self.assertFalse(problems)
        self.assertEqual(unchecked[0][1], [future.name])

    def test_starting_deck_includes_commander_and_uses_actual_mana_values(self):
        land = _card("Island", kind="Basic Land — Island", cmc=0, cost="")
        commander = _card("Odd commander", kind="Legendary Creature — Elf", cmc=3, section="Commander")
        split = _card("Combined split", kind="Instant // Sorcery", cmc=5, layout="split", cost="{W} // {3}{G}")
        problems, unchecked = self.review("Gyruda, Doom of Depths", land, commander, split)
        self.assertEqual(problems[0][1], ["Gyruda, Doom of Depths", commander.name, split.name])
        self.assertFalse(unchecked)
        self.assertEqual(self.review("Obosh, the Preypiercer", land, commander, split), ([], []))
        self.assertTrue(self.review("Keruga, the Macrosage", land, _card("Cheap", cmc=2))[0])
        self.assertEqual(self.review("Lurrus of the Dream-Den", land, _card("Expensive spell", kind="Sorcery", cmc=8)),
                         ([], []))
        self.assertTrue(self.review("Lurrus of the Dream-Den", commander)[0])

    def test_jegantha_uses_split_halves_but_only_the_front_of_a_modal_card(self):
        split = _card("Split with repeated mana", kind="Instant // Sorcery", cost="{G} // {1}{G}", layout="split")
        modal = _card("Front and back", layout="modal_dfc", faces=[
            {"mana_cost": "{G}{1}", "type_line": "Creature — Elf", "oracle_text": ""},
            {"mana_cost": "{G}{G}", "type_line": "Creature — Wurm", "oracle_text": ""},
        ])
        hybrid = _card("Distinct hybrid and red", cost="{R/G}{R}")
        problems, unchecked = self.review("Jegantha, the Wellspring", split, modal, hybrid)
        self.assertEqual(problems[0][1], ["Jegantha, the Wellspring", split.name])
        self.assertFalse(unchecked)

    def test_kaheera_checks_creature_types_and_changeling(self):
        changeling = _card("Changeling", kind="Creature — Shapeshifter",
                           text="Changeling (This card is every creature type.)\nDeathtouch")
        mistform = _card("Mistform Ultimus", kind="Legendary Creature — Illusion",
                         text="Mistform Ultimus is every creature type (even if this card isn't on the battlefield).")
        beast = _card("Beast Wizard", kind="Creature — Beast Wizard")
        grist = _card("Grist, the Hunger Tide", kind="Legendary Planeswalker — Grist",
                      text="As long as Grist isn't on the battlefield, it's a 1/1 Insect creature in addition to its other types.")
        problems, unchecked = self.review("Kaheera, the Orphanguard", beast, changeling, mistform, grist)
        self.assertEqual(problems[0][1], ["Kaheera, the Orphanguard", grist.name])
        self.assertFalse(unchecked)

    def test_umori_needs_one_type_shared_across_the_entire_starting_deck(self):
        artifact_creature = _card("Artifact creature", kind="Artifact Creature")
        artifact = _card("Artifact", kind="Legendary Artifact", section="Commander")
        creature = _card("Creature", kind="Legendary Creature")
        arbor = _card("Dryad Arbor", kind="Land Creature — Forest Dryad")
        self.assertEqual(self.review("Umori, the Collector", artifact_creature, creature, arbor), ([], []))
        problems, unchecked = self.review("Umori, the Collector", artifact_creature, artifact, creature)
        self.assertEqual(problems[0][1], ["Umori, the Collector", artifact_creature.name, artifact.name, creature.name])
        self.assertFalse(unchecked)

    def test_zirda_recognizes_intrinsic_keyword_and_explicit_abilities(self):
        dual = _card("Moonlit Vale", kind="Land — Plains Swamp")
        station = _card("Station Alpha", kind="Artifact — Spacecraft", text="Station (Tap another creature.)")
        cycler = _card("Cycler", text="Basic landcycling {2} ({2}, Discard this card: Search for a basic land.)")
        walker = _card("Planeswalker", kind="Legendary Planeswalker", text="[+1]: You gain 1 life.")
        self.assertEqual(self.review("Zirda, the Dawnwaker", dual, station, cycler, walker), ([], []))

    def test_zirda_excludes_granted_only_abilities_actions_and_back_faces(self):
        grant = _card("Granter", kind="Enchantment", text="Other creatures have “{T}: Add {G}.”")
        disguise = _card("Disguise only", text="Disguise {3} (Turn it face up any time for its disguise cost.)")
        modal = _card("No front ability", layout="modal_dfc", keywords=["Equip"], faces=[
            {"type_line": "Artifact", "oracle_text": "Indestructible"},
            {"type_line": "Artifact — Equipment", "oracle_text": "Equip {3}"},
        ])
        problems, unchecked = self.review("Zirda, the Dawnwaker", grant, disguise, modal)
        self.assertEqual(problems[0][1], ["Zirda, the Dawnwaker", grant.name, disguise.name, modal.name])
        self.assertFalse(unchecked)

    def test_zirda_recognizes_equip_with_a_nonmana_cost_on_the_front_face(self):
        ring = _card("My Precious // Allure of Power", layout="adventure", keywords=["Equip"], faces=[
            {"type_line": "Legendary Artifact — Equipment",
             "oracle_text": "Equipped creature has hexproof and can't be blocked.\nEquip—{2}, Pay 2 life."},
            {"type_line": "Instant — Adventure", "oracle_text": "As an additional cost to cast this spell, "
             "sacrifice a creature.\nDraw two cards."},
        ])
        self.assertEqual(self.review("Zirda, the Dawnwaker", ring), ([], []))

    def test_yorion_checks_the_actual_size_against_the_minimum_plus_twenty(self):
        land = _card("Island", kind="Basic Land — Island", cmc=0, qty=99)
        commander = _card("Commander", kind="Legendary Creature", section="Commander")
        problems, unchecked = self.review("Yorion, Sky Nomad", land, commander)
        self.assertIn("at least 120 cards", problems[0][0])
        self.assertFalse(unchecked)
        land.qty = 119
        self.assertEqual(self.review("Yorion, Sky Nomad", land, commander), ([], []))

    def test_incomplete_starting_deck_data_cannot_silently_pass(self):
        problems, unchecked = self.review("Gyruda, Doom of Depths", _card("Unknown cost", cmc=None),
                                          unresolved=Counter({("Commander", "Unknown commander"): 1}))
        self.assertFalse(problems)
        self.assertEqual(unchecked[0][1], ["Gyruda, Doom of Depths", "Unknown cost", "Unknown commander"])
        self.assertEqual(self.review("Lutri, the Spellchaser"), ([], []))


if __name__ == "__main__":
    unittest.main()
