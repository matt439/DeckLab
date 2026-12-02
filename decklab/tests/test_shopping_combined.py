"""The selected shopping list against the home and personal fixture collections."""
import contextlib
from dataclasses import replace
import http.client
import json
import threading
import unittest
import urllib.parse
from unittest import mock

from decklab.lib import access, inventory, pool, server_http
from decklab.lib.api import carddata, shopping_combined
from decklab.tests.test_pool import deck_md
from decklab.lib.api.common import ApiError
from decklab.lib.inventory import files
from decklab.tests.test_shopping_missing import RIDER, _Fixture


class _Combined(_Fixture):
    def combined(self, *ids, profile="matt"):
        with access.using({"profile": profile, "email": "", "remote": True}):
            return shopping_combined.combined_view(",".join(ids) if ids else None)

    def refused(self, *ids, profile="matt", value=None):
        with self.assertRaises(ApiError) as caught, access.using({"profile": profile, "email": "", "remote": True}):
            shopping_combined.combined_view(",".join(ids) if value is None else value)
        return caught.exception


def by_name(answer):
    return {row["name"]: row for row in answer["rows"]}


class CombinedShortfallTests(_Combined, unittest.TestCase):
    def test_single_deck_checklist_includes_the_saved_list_even_without_shortages_or_counts(self):
        self.case.cards_csv("collection.csv", ("Elvish Mystic", "cmm", "648", "nonfoil", 1))
        self.case.cards_csv("orders/incoming.csv")
        self.case.deck("check", "Check the copies", "idea", "Deck\n1 Elvish Mystic\n3 Forest\n")
        cards = [{"name": "Elvish Mystic", "qty": 1}, {"name": "Forest", "qty": 3}]

        answer = self.combined("casual/check")
        self.assertTrue(answer["ready"], answer)
        self.assertEqual(answer["rows"], [])
        self.assertEqual(answer["decks"][0]["checklist_cards"], cards)

        with mock.patch.object(pool, "load_pool", side_effect=ValueError("The pool could not be read")):
            answer = self.combined("casual/check")
        self.assertFalse(answer["ready"], answer)
        self.assertEqual(answer["rows"], [])
        self.assertEqual(answer["decks"][0]["checklist_cards"], cards)

    def test_shared_pool_counts_selected_lists_once_and_never_uses_queued_copies_as_supply(self):
        before = self.backend.load()
        with mock.patch.object(inventory, "apply", side_effect=AssertionError("read only")), \
                mock.patch.object(pool, "compare", wraps=pool.compare) as compare:
            answer = self.combined("casual/alpha", "casual/beta")
        compare.assert_called_once()
        self.assertTrue(answer["ready"], answer)
        rows = by_name(answer)
        self.assertEqual({name: (r["need"], r["available"], r["missing"]) for name, r in rows.items()},
                         {"Llanowar Elves": (8, 1, 7), "Elvish Mystic": (4, 2, 2), RIDER: (4, 1, 3)})
        self.assertEqual(answer["totals"], {"cards": 3, "copies": 12, "on_the_way": 2})
        self.assertEqual([(d["id"], d["need"]) for d in rows[RIDER]["decks"]],
                         [("casual/alpha", 3), ("casual/beta", 1)])
        self.assertEqual(rows["Llanowar Elves"]["card"]["name"], "Llanowar Elves")
        self.assertEqual(files.render(self.backend.load(), decks=True), files.render(before, decks=True))

    def test_one_copy_shared_by_two_decks_in_each_space_then_only_home_gets_incoming(self):
        card = "Elvish Mystic"
        self.case.cards_csv("collection.csv", (card, "cmm", "648", "nonfoil", 1))
        self.case.cards_csv("people/user2/collection.csv", (card, "cmm", "648", "nonfoil", 1))
        self.case.cards_csv("orders/incoming.csv")
        for slug in ("one", "two"):
            saved = deck_md(slug, "building", f"Deck\n1 {card}\n")
            self.case.write(f"decks/casual/{slug}.md", saved)
            self.case.write(f"people/user2/decks/casual/{slug}.md", saved)
        # A queued copy for home is still intent, so it does not fill either shortage.
        for profile, prefix in (("matt", ""), ("user2", "user2/")):
            ids = [prefix + "casual/" + slug for slug in ("one", "two")]
            for deck_id in ids:
                self.assertEqual(self.combined(deck_id, profile=profile)["totals"]["copies"], 0)
            both = self.combined(*ids, profile=profile)
            self.assertEqual(both["totals"], {"cards": 1, "copies": 1, "on_the_way": 0})
            self.assertEqual(by_name(both)[card]["available"], 1)
        self.case.cards_csv("orders/incoming.csv", (card, "cmm", "648", "nonfoil", 1))
        home = self.combined("casual/one", "casual/two")
        self.assertEqual(home["totals"], {"cards": 0, "copies": 0, "on_the_way": 1})
        self.assertEqual(by_name(home)[card]["on_the_way"], [{"source": "order incoming", "copies": 1}])
        personal = self.combined("user2/casual/one", "user2/casual/two", profile="user2")
        self.assertEqual(personal["totals"], {"cards": 1, "copies": 1, "on_the_way": 0})
        self.assertNotIn("order incoming", json.dumps(personal))

    def test_copies_on_the_way_count_as_available_and_are_labelled(self):
        rows = by_name(self.combined("casual/alpha", "casual/beta"))
        self.assertEqual(rows["Elvish Mystic"]["on_the_way"], [{"source": "order incoming", "copies": 1}])
        self.assertEqual(rows["Llanowar Elves"]["on_the_way"], [{"source": "order incoming", "copies": 1}])
        self.assertEqual(rows[RIDER]["on_the_way"], [])

    def test_other_built_decks_and_intact_products_hold_their_copies(self):
        rows = by_name(self.combined("casual/alpha", "casual/beta"))
        self.assertEqual(sorted((held["title"], held["copies"]) for held in rows["Llanowar Elves"]["held_elsewhere"]),
                         [("Cats (Foundations Beginner Box)", 1), ("Elves (Foundations Beginner Box)", 1), ("Holding", 1)])

    def test_a_chosen_built_deck_counts_its_own_copies(self):
        answer = self.combined("casual/alpha", "casual/holding")
        rows = by_name(answer)
        elves = rows["Llanowar Elves"]
        self.assertEqual((elves["need"], elves["available"], elves["missing"]), (6, 2, 4))
        self.assertNotIn("Holding", [held["title"] for held in elves["held_elsewhere"]])
        self.assertEqual(answer["totals"]["copies"], 7)

    def test_selected_box_contributes_only_once_even_when_its_packed_list_differs(self):
        self.case.deck("owned-only", "Owned Only", "built", "Deck\n2 Elvish Mystic\n",
                       owned=f"Deck\n1 {RIDER}\n", built_version="owned-only")
        answer = self.combined("casual/owned-only", "casual/beta")
        self.assertTrue(answer["ready"], answer)
        self.assertIs(answer.get("counts_confirmed"), False)
        self.assertNotIn(RIDER, by_name(answer))
        self.assertTrue(answer["warnings"])
        self.assertEqual({r["name"]: r["missing"] for r in answer["rows"]},
                         {"Llanowar Elves": 2, "Elvish Mystic": 1})

    def test_incoming_copies_cannot_hide_an_overbooked_box_in_the_selected_count(self):
        name = "Elvish Mystic"
        self.case.cards_csv("collection.csv", (name, "cmm", "648", "nonfoil", 1))
        self.case.cards_csv("orders/incoming.csv", (name, "cmm", "648", "nonfoil", 2))
        self.case.status(("fdn-beginner-box.csv", "owned", "no"), ("reference-only.csv", "preordered", ""))
        self.case.deck("holding", "Holding", "built", f"Deck\n2 {name}\n", built_version="target")
        self.case.deck("candidate", "Candidate", "building", f"Deck\n1 {name}\n")
        answer = self.combined("casual/candidate")
        self.assertTrue(answer["ready"], answer)
        self.assertIs(answer.get("counts_confirmed"), False)
        self.assertEqual(answer["totals"], {"cards": 0, "copies": 0, "on_the_way": 1})
        self.assertIn("fewer physical copies", " ".join(answer["warnings"]))

    def test_a_competing_provisional_box_keeps_its_reservation_as_an_estimate(self):
        self.case.deck("unconfirmed", "Unconfirmed", "built", "Deck\n1 Forest\n",
                       owned="Deck\n1 Elvish Mystic\n", built_version="owned-only")
        answer = self.combined("casual/alpha")
        self.assertTrue(answer["ready"], answer)
        self.assertIs(answer["counts_confirmed"], False)
        mystic = by_name(answer)["Elvish Mystic"]
        self.assertEqual(mystic["held_elsewhere"], [{"title": "Unconfirmed", "copies": 1}])
        self.assertEqual((mystic["available"], mystic["missing"]), (1, 2))

    def test_unrelated_overbooked_box_does_not_qualify_an_independent_shortage(self):
        self.case.deck("unrelated", "Unrelated", "built", "Deck\n2 Black Lotus\n", built_version="target")
        answer = self.combined("casual/alpha")
        self.assertTrue(answer["ready"], answer)
        self.assertIs(answer["counts_confirmed"], True)
        self.assertEqual(answer["warnings"], [])

    def test_basic_lands_are_left_out_and_the_pool_is_read_once_without_prices(self):
        with mock.patch.object(pool, "load_pool", wraps=pool.load_pool) as load, \
                mock.patch.object(pool.cards, "price_aud", side_effect=AssertionError("no prices")):
            answer = self.combined("casual/alpha", "casual/beta", "commander/gamma")
        load.assert_called_once()
        self.assertNotIn("Forest", by_name(answer))
        self.assertEqual(by_name(answer)["Pick Your Poison"]["decks"][0]["id"], "commander/gamma")

    def test_an_unknown_card_makes_the_whole_answer_unready(self):
        self.case.deck("unknown", "Unknown", "idea", "Deck\n1 Not A Card\n")
        answer = self.combined("casual/alpha", "casual/unknown")
        self.assertFalse(answer["ready"])
        self.assertEqual(answer["rows"], [])
        self.assertIn("Not A Card", json.dumps(answer["errors"]))

    def test_choice_validation(self):
        for value in ("", "casual/alpha,", ",".join(["casual/alpha"] * 13)):
            with self.subTest(value=value):
                self.assertEqual(self.refused(value=value).status, 400)
        self.assertEqual(self.refused("casual/alpha", "casual/alpha").status, 400)
        self.assertEqual(self.refused("casual/alpha", "product/fdn-beginner-box/elves").status, 400)
        missing = self.refused("casual/alpha", "casual/nothing-here")
        self.assertEqual((missing.status, str(missing)), (404, "No deck 'casual/nothing-here'"))


class CombinedPermissionTests(_Combined, unittest.TestCase):
    def test_stale_snapshot_cannot_be_used_to_plan_a_purchase(self):
        stale = replace(self.backend.load(), stale="disconnected")
        with inventory.pinned(stale), mock.patch.object(pool, "load_pool", side_effect=AssertionError("stale")):
            self.assertEqual(self.refused("casual/alpha").status, 503)

    def test_both_home_profiles_read_the_same_answer(self):
        self.assertEqual(self.combined("casual/alpha", "casual/beta", profile="matt"),
                         self.combined("casual/alpha", "casual/beta", profile="user1"))

    def test_cross_space_selection_and_missing_foreign_ids_get_identical_refusals_before_counting(self):
        with mock.patch.object(pool, "load_pool", side_effect=AssertionError("scope first")):
            for profile in ("user2", "user3", "user4"):
                for deck_id in ("casual/alpha", "casual/nonexistent"):
                    with self.subTest(profile=profile, deck_id=deck_id):
                        refused = self.refused(deck_id, profile=profile)
                        self.assertEqual((refused.status, str(refused)), (404, f"No deck '{deck_id}'"))

    def test_choices_only_include_saved_lists_in_the_viewers_own_space(self):
        home = self.combined()
        personal = self.combined(profile="user2")
        self.assertEqual(personal["space"], "user2")
        self.assertEqual([d["id"] for d in personal["choices"]], ["user2/casual/private"])
        self.assertEqual(home["space"], "home")
        self.assertTrue(home["choices"])
        self.assertTrue(all(d["id"].startswith(("casual/", "commander/")) for d in home["choices"]))

    def test_cheapest_estimate_has_a_printing_and_both_dates_and_an_unpriced_list_still_works(self):
        with mock.patch.object(carddata, "_cached_rate", return_value={"rate": 2.0, "date": "2026-11-28"}), \
                mock.patch.object(pool.cards, "price_date", return_value="2026-11-29"):
            row = by_name(self.combined("casual/alpha"))["Elvish Mystic"]
        self.assertIsNotNone(row["estimate"])
        cheapest = pool.cards.cheapest_usd(row["name"])
        self.assertEqual((row["estimate"]["aud"], row["estimate"]["set"], row["estimate"]["collector_number"]),
                         (round(cheapest[0] * 2.0, 2), cheapest[1], cheapest[2]))
        self.assertEqual((row["estimate"]["price_date"], row["estimate"]["rate_date"]), ("2026-11-29", "2026-11-28"))
        with mock.patch.object(carddata, "_cached_rate", return_value=None):
            answer = self.combined("casual/alpha")
        self.assertTrue(answer["ready"])
        self.assertGreater(answer["totals"]["copies"], 0)
        self.assertTrue(all(r["estimate"] is None for r in answer["rows"]))

    def test_a_deck_the_viewer_cannot_see_answers_as_a_missing_deck(self):
        refused = self.refused("casual/alpha", "user2/casual/private")
        self.assertEqual((refused.status, str(refused)), (404, "No deck 'user2/casual/private'"))
        self.assertNotIn("User2 secret", str(refused))


class CombinedHttpTests(_Combined, unittest.TestCase):
    def setUp(self):
        super().setUp()
        web = self.root / "web"
        web.mkdir()
        patches = contextlib.ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(mock.patch.object(server_http, "log", self.logs.append))
        patches.enter_context(mock.patch.object(server_http.visits, "recorder", return_value=mock.Mock()))
        self.httpd = server_http.make_server("127.0.0.1", 0, web_dir=web)
        self.addCleanup(self.httpd.server_close)
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.httpd.shutdown)

    def request(self, profile, query, method="GET"):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            connection.request(method, "/api/shopping/combined?" + query, headers={access.VIEWER_HEADER: profile})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_home_listener_answers_home_profiles_and_refuses_remote_profiles_and_bad_queries(self):
        query = urllib.parse.urlencode({"decks": "casual/alpha,casual/beta"})
        for profile in ("matt", "user1"):
            with self.subTest(profile=profile):
                status, body = self.request(profile, query)
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body)["totals"]["copies"], 12)
        status, body = self.request("matt", "")
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["choices"])
        status, body = self.request("user2", query)
        self.assertEqual(status, 403, body)
        status, body = self.request("matt", query + "&other=1")
        self.assertEqual(status, 400, body)
        status, body = self.request("matt", query, method="POST")
        self.assertIn(status, (403, 405), body)


if __name__ == "__main__":
    unittest.main()
