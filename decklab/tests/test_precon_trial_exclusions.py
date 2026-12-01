"""Tests for E3-S39's exclusions: a trial deck (a precon the space doesn't own, decks/trial.py) is
kept out of other decks' field, Shopping's missing cards, the nightly shop
snapshot's names, arrival notices, Build decks, usual opponents, the card viewer's decks, the wishlist's short decks and
"Where these go", while an ordinary idea deck made from a precon stays in each as before.

Runs in test_precon_trial's sandbox (test_precons' fixture MTGJSON lists, the sandbox's files as
the inventory; never the real database or Forge).

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_precon_trial_exclusions
"""
from unittest import mock

from decklab.lib import arrivals, decks, inventory, pool, shop_needs
from decklab.lib.api import (assembly, card_decks, collection_filing, opponents, precon_coverage,
                             shopping, wishlist_short)
from decklab.lib.forge import field, lists
from decklab.tests.test_precon_trial import TrialApiTestCase

MATT = {"id": "matt", "name": "Matt", "plays_as": "user", "role": "admin", "space": "home"}


class ExclusionTestCase(TrialApiTestCase):

    def setUp(self):
        super().setUp()
        # Home's trial of the 60-card precon, and an ordinary idea deck started from a precon.
        self.trial = self.start("matt", "home")["id"]
        with self.as_("matt"):
            self.idea = self.call(precon_coverage.start_deck, "matt", space="home", file="BigElves_TST",
                                  title="Elves Idea")["id"]
        self.assertEqual((self.trial, self.idea), ("casual/big-elves", "casual/elves-idea"))

    def ids(self, items, key="id"):
        return {item[key] if isinstance(item, dict) else item for item in items}

    def assertOnlyIdea(self, found):
        found = set(found)
        self.assertIn(self.idea, found)
        self.assertNotIn(self.trial, found)


class ForgeTests(ExclusionTestCase):

    def test_never_in_another_decks_field(self):
        with mock.patch.object(lists, "_source", lambda deck_id, path=None: None):
            entries, _ = field._field("Constructed")
        self.assertOnlyIdea(self.ids(entries))

class InventoryTests(ExclusionTestCase):

    def test_no_shopping_missing_cards(self):
        given = []

        def gather(summaries, *args, **kwargs):
            given.extend(s["id"] for s in summaries)
            return {"rows": []}, []
        records = {"to_buy": [], "orders": [], "warnings": []}
        with self.as_("matt"), mock.patch.object(shopping.shopping_missing, "gather", gather),                 mock.patch.object(shopping.purchases, "overview", return_value=records):
            answer = shopping._overview()
        self.assertOnlyIdea(given)
        self.assertIn(self.trial, self.ids(answer["queue_decks"]))      # still a deck the queue can name

    def test_no_shop_snapshot_names(self):
        found, _ = shop_needs._summaries(inventory.current())
        self.assertOnlyIdea(self.ids(found))

    def test_no_arrival_notices(self):
        self.assertOnlyIdea(arrivals._home_decks())

    def test_not_a_deck_the_card_viewer_says_wants_it(self):
        p = pool.load_pool()
        wants = card_decks.deck_use(p, decks.list_decks(), ["Llanowar Elves"], "home",
                                    sees=lambda summary: True, records=True)["Llanowar Elves"]["wants"]
        self.assertOnlyIdea(self.ids(wants))

    def test_never_short_of_a_wished_card(self):
        found, _ = wishlist_short._own_decks("home", MATT)
        self.assertOnlyIdea(self.ids(found))

    def test_no_card_is_filed_into_it(self):
        snapshot = inventory.current()
        records = [snapshot.deck(deck_id) for deck_id in (self.trial, self.idea)]      # not the broken fixture
        after = mock.Mock(space_decks=lambda space: records)
        with self.as_("matt"):
            found = collection_filing._candidate_decks(after, "home", MATT, [0])
        self.assertOnlyIdea(self.ids(deck for deck, _ in found))


class DeckUseTests(ExclusionTestCase):

    def test_not_a_deck_to_build(self):
        with self.as_("matt"):
            choices = assembly.assembly_view()["choices"]
        self.assertOnlyIdea(self.ids(choices))

    def test_not_a_usual_opponent(self):
        with self.as_("matt"):
            choices = opponents.opponents_view("casual/gruul-test")["choices"]
            self.assertOnlyIdea(self.ids(choices))
            # Its own page still answers, read-only: a trial isn't played at the table.
            view = opponents.opponents_view(self.trial)
            self.assertEqual((view["id"], view["editable"]), (self.trial, False))
            self.assertEqual(view["why_not"], opponents.NOT_AT_THE_TABLE)
            self.assertTrue(opponents.opponents_view(self.idea)["editable"])
            with self.assertRaises(opponents.ApiError) as raised:
                self.call(opponents.save_opponents, "matt", id=self.trial, sha256=view["sha256"],
                          opponents=["casual/gruul-test"])
        self.assertEqual(raised.exception.status, 400)


class StaysTests(ExclusionTestCase):

    def test_still_in_the_library_and_global_search(self):
        from decklab.lib.api import deck_page, global_search
        with self.as_("matt"):
            index = {d["id"]: d for d in deck_page.decks_index()["decks"]}
            self.assertEqual(index[self.trial]["trial"], "BigElves_TST")
            self.assertIsNone(index[self.idea]["trial"])
            found = global_search.search_view(q="big elves")
        self.assertIn(self.trial, str(found))

    def test_built_after_a_status_change_it_is_an_ordinary_deck(self):
        stored = inventory.current().deck(self.trial)
        deck = decks.parse_deck(stored.data, stored.slug, stored.kind)
        decks.set_status(deck, "building")
        self.assertIsNone(decks.trial_of(deck))
