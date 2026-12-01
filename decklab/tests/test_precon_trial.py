"""Compatibility checks for stored precon trials, including explicit conversion and owned imports.

The file-backed fixtures recreate an older deck with its Trial header, independent of the
current precon importer. The published lists and card data come from the disposable sandbox.
"""
import json
import unittest
from unittest import mock

from decklab.lib import decks, inventory
from decklab.lib.api import field_page, gauntlet_history
from decklab.lib.api import precon_trial as api
from decklab.lib.api import precons as add
from decklab.lib.api import shopping_combined
from decklab.lib.forge import field, gauntlet
from decklab.tests.test_api import _write
from decklab.tests.test_forge import stored as stored_games
from decklab.tests.test_precons import PreconTestCase, card

# A 60-card Theme Deck: casual, and big enough to test against the 60-card field and gauntlet.
BIG_ELVES = {"data": {
    "name": "Big Elves", "code": "TST", "type": "Theme Deck",
    "mainBoard": [card("Llanowar Elves", "FDN", "227", 4), card("Elvish Mystic", "CMM", "648", 4),
                  card("Forest", "FDN", "280", 52)],
}}

TEXT = """# Big Elves

- **Format:** Casual 60-card, 1v1
- **Status:** idea
- **Trial:** precon BigElves_TST

## Decklist

```
Deck
4 Llanowar Elves (FDN) 227
4 Elvish Mystic (CMM) 648
52 Forest
```

## Notes

Keep the opening-hand test results with this list.
"""


def parsed(text=TEXT, kind="casual"):
    return decks.parse_deck(text.encode("utf-8"), "trial-deck", kind)


class TrialLineTests(unittest.TestCase):

    def test_parse_trial_file(self):
        self.assertEqual(decks.parse_trial("precon BigElves_TST"), "BigElves_TST")
        self.assertEqual(decks.parse_trial("  precon   BigElves_TST "), "BigElves_TST")
        for value in (None, "", "precon", "BigElves_TST", "precon ../escape", "precon a b", "product X"):
            with self.subTest(value=value):
                self.assertIsNone(decks.parse_trial(value))

    def test_a_trial_is_an_idea_deck_with_the_line(self):
        self.assertEqual(decks.trial_of(parsed()), "BigElves_TST")
        self.assertEqual(decks.trial_of(parsed(TEXT.replace("- **Status:** idea\n", ""))), "BigElves_TST")
        self.assertIsNone(decks.trial_of(parsed(TEXT.replace("Status:** idea", "Status:** building"))))
        self.assertIsNone(decks.trial_of(parsed(TEXT.replace("precon BigElves_TST", "precon ../x"))))
        self.assertIsNone(decks.trial_of(parsed(TEXT.replace("- **Trial:** precon BigElves_TST\n", ""))))

    def test_remove_trial_strips_only_its_headers(self):
        expected = TEXT.replace("- **Trial:** precon BigElves_TST\n", "")
        for text in (TEXT, expected, TEXT.replace("- **Trial:**", "- **Trial:** precon Other_TST\n- **Trial:**")):
            with self.subTest(text=text):
                deck = parsed(text)
                decks.remove_trial(deck)
                self.assertEqual(decks.render_deck_file(deck), expected)

    def test_a_status_other_than_idea_ends_the_trial(self):
        deck = parsed()
        decks.set_status(deck, "idea")
        self.assertEqual(decks.render_deck_file(deck), TEXT)
        decks.set_status(deck, "building")
        self.assertNotIn("**Trial:**", decks.render_deck_file(deck))

    def test_other_saves_keep_the_line(self):
        deck = parsed()
        decks.set_field(deck, "Archetype", "Elves")
        self.assertIn("- **Trial:** precon BigElves_TST", decks.render_deck_file(deck))


class TrialApiTestCase(PreconTestCase):

    def setUp(self):
        super().setUp()
        self.listed("BigElves_TST", BIG_ELVES, kind="Theme Deck")

    def saved_trial(self, space="user2", title="Big Elves"):
        folder = self.box.magic if space == "home" else self.box.magic / "people" / space
        slug = decks.title_slug(title)
        _write(folder / "decks" / "casual" / f"{slug}.md", TEXT.replace("# Big Elves", f"# {title}"))
        return f"casual/{slug}" if space == "home" else f"{space}/casual/{slug}"


class KeepTrialTests(TrialApiTestCase):

    def keep(self, deck_id, sha, profile="user2"):
        with self.as_(profile):
            return self.call(api.keep_trial, profile, id=deck_id, expected_sha=sha)

    def test_keep_removes_only_the_trial_line(self):
        for space, owner in (("home", "matt"), ("user2", "user2")):
            with self.subTest(space=space):
                deck_id = self.saved_trial(space)
                before = inventory.current()
                old = before.deck(deck_id)
                with self.as_(owner):
                    self.assertApiError(400, shopping_combined.combined_view, deck_id)
                    answer = self.keep(deck_id, old.sha256, owner)
                    shopping = shopping_combined.combined_view()
                self.assertIn(deck_id, [deck["id"] for deck in shopping["choices"]])
                after = inventory.current()
                expected = TEXT.replace("- **Trial:** precon BigElves_TST\n", "")
                self.assertEqual(after.deck(deck_id).data.decode(), expected)
                self.assertEqual(answer, {"ok": True, "id": deck_id, "sha256": decks.text_sha(expected)})
                self.assertIsNone(decks.find_summary(deck_id)["trial"])
                self.assertEqual(after.collection(space), before.collection(space))
                self.assertApiError(400, self.keep, deck_id, answer["sha256"], owner)

    def test_saved_outside_result_follows_the_converted_deck(self):
        deck_id = self.saved_trial()
        with self.as_("user2"):
            _, entry = field_page._field_entry(self.box.forge, deck_id, "target")
        sha, sample = entry["card_sha"], "sample:0123456789ab"
        cards = {"Main": [[4, "Elvish Mystic"], [52, "Forest"], [4, "Llanowar Elves"]]}
        result = stored_games([(0, "win", 0), (1, "win", 1)], cards_a=cards)
        mine, opponent = result["sides"]
        mine.update(card_sha=sha, card_count=60)
        mine["seen_as"][0].update(id=deck_id, title="Big Elves")
        opponent["seen_as"][0].update(id="gauntlet:forge/duels/bears", title="Bears")
        folder = self.box.data / "gauntlet-results"
        _write(folder / f"{result['key']}.json", json.dumps(result))
        note = {"sample": sample, "deck": {"id": deck_id, "version": "target"},
                "when": result["updated"], "played": 2, "per_opponent": {result["key"]: 2}}
        _write(field._notes_path(entry, folder, space="user2"), json.dumps({"runs": [note]}))

        def read_receipt():
            index = gauntlet_history.history_view(deck_id, archive="samples")
            detail = gauntlet_history.history_view(deck_id, archive=sample, list_sha=sha)
            return index, detail

        with mock.patch.object(gauntlet, "RESULTS_DIR", folder):
            with self.as_("user2"):
                index, detail = read_receipt()
                receipt, = index["samples"]
                self.assertEqual((receipt["list_sha"], receipt["games_added"], receipt["current"]), (sha, 2, True))
                row, = detail["opponents"]
                self.assertEqual((row["title"], row["games"], detail["cards"]), ("Bears", 2, cards))
                self.keep(deck_id, inventory.current().deck(deck_id).sha256)
                self.assertEqual(read_receipt(), (index, detail))
            with self.as_("user3"):
                self.assertApiError(404, gauntlet_history.history_view, deck_id, archive="samples")
                self.assertApiError(404, gauntlet_history.history_view, deck_id, archive=sample, list_sha=sha)

    def test_a_stale_sha_another_space_or_no_edit_right(self):
        deck_id = self.saved_trial()
        sha = inventory.current().deck(deck_id).sha256
        home = self.saved_trial("home")
        home_sha = inventory.current().deck(home).sha256
        before = self.magic_files()
        self.assertApiError(409, self.keep, deck_id, "0" * 64)
        self.assertApiError(404, self.keep, deck_id, sha, "user3")
        self.assertApiError(400, self.keep, deck_id, "short")
        self.assertApiError(403, self.keep, home, home_sha, "user1")
        self.assertEqual(self.magic_files(), before)
        self.assertEqual(self.writes_made(), 0)


class AddAfterTrialTests(TrialApiTestCase):

    def test_long_precon_title_leaves_room_for_the_owned_deck_suffix(self):
        title = "Big Elves and Their Allies from the Old Forest Beyond the Northern Mountains"
        self.listed("BigElves_TST", {"data": {**BIG_ELVES["data"], "name": title}}, kind="Theme Deck")
        trial_id = self.saved_trial(title=title)
        with self.as_("user2"):
            answer = self.add("BigElves_TST", "user2")
            again = add.precon_preview("BigElves_TST", "user2")
        self.assertNotEqual(answer["deck"]["id"], trial_id)
        self.assertTrue(answer["deck"]["id"].endswith("-2"))
        self.assertTrue(again["title"].endswith(" 3"))
        self.assertIsNone(again["exists"])

    def test_importing_an_owned_precon_preserves_the_earlier_trial(self):
        trial_id = self.saved_trial()
        old = inventory.current().deck(trial_id)
        with self.as_("user3"):
            own_preview = add.precon_preview("BigElves_TST", "user3")
            self.assertEqual((own_preview["title"], own_preview["exists"]), ("Big Elves", None))
        with self.as_("user2"):
            preview = add.precon_preview("BigElves_TST", "user2")
            self.assertEqual((preview["title"], preview["exists"]), ("Big Elves 2", None))
            answer = self.add("BigElves_TST", "user2")
        self.assertEqual(answer["deck"]["id"], "user2/casual/big-elves-2")
        self.assertEqual(answer["collection"]["added"]["cards"], 8)
        self.assertNotIn("trials", answer)
        bought = decks.find_summary(answer["deck"]["id"])
        self.assertEqual((bought["status"], bought["trial"]), ("built", None))
        self.assertEqual(inventory.current().deck(trial_id), old)


if __name__ == "__main__":
    unittest.main()
