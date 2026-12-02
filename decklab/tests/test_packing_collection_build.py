"""Pack and take apart competing decks in two independent fixture collections."""
import json
from unittest import mock

from decklab.lib import access, accessories, cards, decks, inventory, spaces, state, tokens
from decklab.lib.api import assembly, assembly_checklist, assembly_completion, guard, saving
from decklab.lib.api.common import ApiError
from decklab.lib.decks import printings
from decklab.lib.inventory import ops_decks
from decklab.lib.state.memory import MemoryStore
from decklab.tests import household_config
from decklab.tests.test_assembly_completion import TABLE
from decklab.tests.test_collection_assembly import PreparationCase
from decklab.tests.test_pool import deck_md, setUpModule, tearDownModule  # noqa: F401
from decklab.tests.test_tokens import FIXTURES, HEADER as TOKEN_HEADER


CARD = "Llanowar Elves"


class PackingCollectionBuildTests(PreparationCase):
    def setUp(self):
        super().setUp()
        household_config.use(self)
        store = MemoryStore()
        self.addCleanup(state.use(store))
        self.write("accessories.csv", ",".join(accessories.FIELDS) + "\n"
                   "home-box,deck_box,home,UG,Home,black,1,100,,,,,\n"
                   "member-box,deck_box,user2,UG,Member,blue,1,100,,,,,\n")
        (self.magic / "people/user2/decks/casual").mkdir(parents=True)
        for space, prefix in (("home", ""), ("user2", "people/user2/")):
            for surface in ("collection", "decks"):
                store.visibility_set(space, surface, True, state.Actor("test", "test"), "Fixture visibility")
            finish = "nonfoil" if space == "home" else "foil"
            self.cards_csv(prefix + "collection.csv", (CARD, "fdn", "227", finish, 1))
            for slug in ("first", "second"):
                target = f"Deck\n1 {CARD}\n"
                text = deck_md(slug.title(), "building", target, table=TABLE)
                if space != "home":
                    text = text.replace("- **Played by:** either\n", "")
                self.write(prefix + f"decks/casual/{slug}.md", text)

    def login(self, profile):
        return access.using({"profile": profile, "email": profile + "@example.com", "remote": True})

    def selected(self, space, *slugs):
        return [{"id": spaces.join_deck_id(space, "casual", slug), "version": "target"} for slug in slugs]

    def preview(self, selected):
        return assembly.assembly_preview(json.dumps({"decks": selected}))

    def resume_pull(self, profile, selected, box, finish):
        first = selected["selections"][0]
        pull = json.dumps([first["id"] + ":target", "pull|" + CARD, 1, '[["",1]]'], separators=(",", ":"))
        checklist = {"decks": [first], "ticks": [pull], "plan_key": selected["plan_key"],
                     "kit": {first["id"]: {"sleeves": None, "deck_box": box}},
                     "printings": {first["id"]: [{"name": CARD, "quantity": 1, "set": "fdn",
                                                  "collector_number": "227", "finish": finish}]}}
        revision = assembly_checklist.checklist_view()["revision"]
        assembly_checklist.save_checklist(json.dumps({"profile": profile, "expect": revision, "checklist": checklist}))
        with self.login("user3"):
            self.assertIsNone(assembly_checklist.checklist_view()["checklist"])
        with self.login(profile):
            resumed = assembly_checklist.checklist_view()["checklist"]
            self.assertEqual(resumed, checklist)
            current = self.preview(resumed["decks"])
            self.assertEqual(current["plan_key"], resumed["plan_key"])
        return {"decks": resumed["decks"], "confirmed": True, "fingerprint": current["completion"]["fingerprint"],
                "kit": resumed["kit"], "printings": resumed["printings"]}

    def test_build_reserves_one_copy_in_its_collection_and_taking_apart_releases_it(self):
        for profile, space, box, finish in (("matt", "home", "home-box", "nonfoil"),
                                            ("user2", "user2", "member-box", "foil")):
            with self.subTest(space=space), self.login(profile):
                first, second = self.selected(space, "first", "second")
                both = self.preview([first, second])
                self.assertEqual((both["totals"]["from_storage"], both["totals"]["missing"]), (1, 1))
                selected = self.preview([first])
                self.assertTrue(selected["completion"]["can_mark_built"])
                body = self.resume_pull(profile, selected, box, finish)
                initial = inventory.current()
                foreign = {d.id: d.sha256 for d in initial.decks.values() if d.space != space}

                # A reader who can see this deck and its cards cannot confirm the collector's build.
                with self.login("user3"):
                    self.assertTrue(guard.sees_inventory(space) and guard.sees_deck(first["id"]))
                    with self.assertRaises(ApiError) as refused:
                        assembly_completion.mark_built(json.dumps(dict(body, profile="user3")))
                    self.assertEqual(refused.exception.status, 403)
                saved = assembly_completion.mark_built(json.dumps(dict(body, profile=profile)))
                self.assertNotIn("tables", saved)
                self.assertEqual(foreign, {d.id: d.sha256 for d in inventory.current().decks.values() if d.space != space})
                built = ops_decks.parsed_deck(inventory.current().deck(first["id"]))
                self.assertEqual((built.status, built.deck_box), ("built", box))
                self.assertEqual(printings.printings(built), [printings.PrintingLine(1, CARD, "fdn", "227", finish)])
                blocked = self.preview([second])
                self.assertEqual((blocked["totals"]["from_storage"], blocked["totals"]["missing"]), (0, 1))
                release = saved["plan"]["decks"][0]["take_apart"]
                self.assertTrue(release["can_take_apart"])
                request = {"id": first["id"], "sha256": release["sha256"], "fields": {"status": "building"}}
                with self.login("user3"), self.assertRaises(ApiError) as refused:
                    saving.save_deck(json.dumps(dict(request, profile="user3")))
                self.assertEqual(refused.exception.status, 403)
                saving.save_deck(json.dumps(dict(request, profile=profile)))
                freed = self.preview([second])
                self.assertEqual((freed["totals"]["from_storage"], freed["totals"]["missing"]), (1, 0))
                self.assertEqual(inventory.current().collection(space), initial.collection(space))
                self.assertEqual(foreign, {d.id: d.sha256 for d in inventory.current().decks.values() if d.space != space})

    def test_member_build_packs_only_the_members_free_tokens(self):
        card_index = cards.build_index(FIXTURES / "tokens_cards.jsonl", FIXTURES / "oracle_tags.jsonl",
                                       {}, log=lambda *args: None)
        self.write("people/user2/tokens.csv", TOKEN_HEADER + "Zombie,Zombie Knight,,,,,1,2/2; black,,\n")
        self.write("tokens.csv", TOKEN_HEADER + "Zombie,,,,,,1,2/2; black,,\n")
        text = deck_md("Army", "building", "Deck\n1 Army of the Damned\n", table=TABLE)
        self.write("people/user2/decks/casual/army.md", text.replace("- **Played by:** either\n", ""))
        self.cards_csv("people/user2/collection.csv", ("Army of the Damned", "tst", "1", "nonfoil", 1))
        selected = self.selected("user2", "army")
        with self.login("user2"), mock.patch.object(cards, "_index", cards._prepare(card_index)), \
                mock.patch.object(tokens, "incoming", side_effect=AssertionError("Home's incoming tokens")) as incoming:
            plan = self.preview(selected)
            assembly_completion.mark_built(json.dumps({"profile": "user2", "decks": selected, "confirmed": True,
                                                      "fingerprint": plan["completion"]["fingerprint"]}))
            incoming.assert_not_called()
        built = ops_decks.parsed_deck(inventory.current().deck(selected[0]["id"]))
        self.assertEqual(decks.token_cards(built), [decks.TokenCardLine(1, "Zombie", "Zombie Knight")])

    def test_confirmed_transfers_keep_recorded_printings_and_never_assign_an_unknown_copy_twice(self):
        for profile, space, path in (("matt", "home", ""), ("user2", "user2", "people/user2/")):
            with self.subTest(space=space), self.login(profile):
                self.cards_csv(path + "collection.csv", (CARD, "fdn", "227", "nonfoil", 2),
                               (CARD, "m19", "314", "foil", 2))
                donor = deck_md("Source", "built", f"Deck\n1 {CARD}\n", owned=f"Deck\n4 {CARD}\n",
                                table=TABLE, built_version="owned-only")
                donor = donor.replace("- **Status:** built", f"- **Status:** built\n- **Printings in box:** "
                                      f"1 {CARD} (FDN) 227; 1 {CARD} (M19) 314 foil; 1 {CARD} (FDN) 227")
                for slug, text in (("first", donor), ("second", deck_md("Second", "building", f"Deck\n1 {CARD}\n", table=TABLE)),
                                   ("third", deck_md("Third", "building", f"Deck\n2 {CARD}\n", table=TABLE))):
                    if space != "home":
                        text = text.replace("- **Played by:** either\n", "")
                    self.write(path + f"decks/casual/{slug}.md", text)
                selected = self.selected(space, "first", "second", "third")
                initial = inventory.current()
                plan = self.preview(selected)
                moves = [deck["steps"][0]["transfers"][0] for deck in plan["decks"][1:]]
                self.assertEqual([(move["from"], move["to"], move["quantity"]) for move in moves],
                                 [(selected[0]["id"], selected[1]["id"], 1), (selected[0]["id"], selected[2]["id"], 2)])
                self.assertEqual([[(p["quantity"], p["label"]) for p in move["printings"]] for move in moves],
                                 [[(1, "FDN 227")], [(1, "M19 314 foil")]])
                self.assertNotEqual(moves[0]["printing_key"], moves[1]["printing_key"])
                body = {"profile": profile, "decks": selected, "fingerprint": plan["completion"]["fingerprint"]}
                for change, code in (({"confirmed": False}, 400), ({"confirmed": True, "fingerprint": "old"}, 409)):
                    with self.assertRaises(ApiError) as caught:
                        assembly_completion.mark_built(json.dumps({**body, **change}))
                    self.assertEqual(caught.exception.status, code)
                self.assertEqual(inventory.current().decks, initial.decks)
                assembly_completion.mark_built(json.dumps(dict(body, confirmed=True)))
                after = inventory.current()
                records = [printings.printings(ops_decks.parsed_deck(after.deck(item["id"]))) for item in selected]
                fdn = printings.PrintingLine(1, CARD, "fdn", "227")
                self.assertEqual(records, [[fdn], [fdn], [printings.PrintingLine(1, CARD, "m19", "314", "foil")]])
                self.assertEqual(after.collection(space), initial.collection(space))
                self.assertEqual([d for d in after.decks.values() if d.space != space],
                                 [d for d in initial.decks.values() if d.space != space])

    def test_an_unknown_transfer_does_not_make_a_stale_recipient_record_true(self):
        self.cards_csv("collection.csv", (CARD, "fdn", "227", "nonfoil", 2))
        for slug, target, before in (("first", "1 Forest", f"1 Forest\n1 {CARD}"),
                                     ("second", f"2 {CARD}", f"1 {CARD}")):
            text = deck_md(slug, "built", f"Deck\n{target}\n", owned=f"Deck\n{before}\n",
                           built_version="owned-only", table=TABLE)
            if slug == "second":
                text = text.replace("- **Status:** built", f"- **Status:** built\n- **Printings in box:** 2 {CARD} (FDN) 227")
            self.write(f"decks/casual/{slug}.md", text)
        selected = self.selected("home", "first", "second")
        with self.login("matt"):
            plan = self.preview(selected)
            move, = plan["decks"][1]["steps"][0]["transfers"]
            self.assertNotIn("printings", move)
            assembly_completion.mark_built(json.dumps({"profile": "matt", "decks": selected, "confirmed": True,
                                                       "fingerprint": plan["completion"]["fingerprint"]}))
        built = ops_decks.parsed_deck(inventory.current().deck(selected[1]["id"]))
        self.assertEqual(printings.printings(built), [printings.PrintingLine(1, CARD, "fdn", "227")])

    def test_stale_donor_printing_is_reviewed_and_only_valid_held_copies_are_carried(self):
        self.cards_csv("collection.csv", (CARD, "fdn", "227", "nonfoil", 1), (CARD, "fdn", "227", "foil", 1))
        donor = deck_md("First", "built", f"Deck\n1 {CARD}\n", owned=f"Deck\n2 {CARD}\n", built_version="owned-only", table=TABLE)
        donor = donor.replace("- **Status:** built", f"- **Status:** built\n- **Printings in box:** "
                              f"1 {CARD} (M19) 314; 1 {CARD} (FDN) 227")
        self.write("decks/casual/first.md", donor)
        selected = self.selected("home", "first", "second")
        with self.login("matt"):
            plan = self.preview(selected)
            self.assertEqual(plan["decks"][0]["reconciled_printings"], f"1 {CARD} (FDN) 227")
            self.assertNotIn("printings", plan["decks"][1]["steps"][0]["transfers"][0])
            assembly_completion.mark_built(json.dumps({"profile": "matt", "decks": selected, "confirmed": True,
                                                       "fingerprint": plan["completion"]["fingerprint"]}))
        records = [printings.printings(ops_decks.parsed_deck(inventory.current().deck(item["id"]))) for item in selected]
        self.assertEqual(records, [[printings.PrintingLine(1, CARD, "fdn", "227")], []])

    def test_repack_can_record_a_storage_pull_beside_valid_parts_of_an_old_record(self):
        new_card = "Elvish Mystic"
        self.cards_csv("collection.csv", (CARD, "m19", "314", "nonfoil", 2),
                       (new_card, "cmm", "648", "nonfoil", 1))
        text = deck_md("First", "built", f"Deck\n2 {CARD}\n1 {new_card}\n", owned=f"Deck\n2 {CARD}\n",
                       built_version="owned-only", table=TABLE)
        kept = printings.PrintingLine(1, CARD, "m19", "314")
        text = text.replace("- **Status:** built", f"- **Status:** built\n- **Printings in box:** "
                            f"1 {CARD} (FDN) 227; {kept.text()}")
        self.write("decks/casual/first.md", text)
        selected = self.selected("home", "first")
        before = inventory.current()
        with self.login("matt"):
            plan = self.preview(selected)
            self.assertTrue(plan["completion"]["can_mark_built"])
            self.assertEqual(plan["totals"]["transfers"], 0)
            self.assertEqual(plan["decks"][0]["printing_choices"][new_card]["only"]["label"], "CMM 648")
            request = {"profile": "matt", "decks": selected, "confirmed": True,
                       "printings": {selected[0]["id"]: [{"name": new_card, "set": "cmm", "collector_number": "648",
                                                          "finish": "nonfoil", "quantity": 1}]}}
            result = assembly_completion.mark_built(json.dumps({**request,
                "fingerprint": plan["completion"]["fingerprint"]}))
        self.assertTrue(result["saved"])
        self.assertEqual(plan["decks"][0]["reconciled_printings"], kept.text())
        self.assertNotEqual(plan["completion"]["fingerprint"], assembly_completion._fingerprint(before, selected))
        after = inventory.current()
        built = ops_decks.parsed_deck(after.deck(selected[0]["id"]))
        self.assertEqual(printings.printings(built), [kept, printings.PrintingLine(1, new_card, "cmm", "648")])
        self.assertEqual(after.collection(), before.collection())

    def test_storage_picks_respect_unreviewed_records_without_guessing_the_only_printing(self):
        self.cards_csv("collection.csv", (CARD, "fdn", "227", "nonfoil", 1), (CARD, "m19", "314", "nonfoil", 2))
        for slug in ("first", "second"):
            text = deck_md(slug, "built", f"Deck\n1 {CARD}\n", table=TABLE)
            self.write(f"decks/casual/{slug}.md", text.replace("- **Status:** built", f"- **Status:** built\n"
                                                                 f"- **Printings in box:** 1 {CARD} (FDN) 227"))
        self.deck("third", "Third", "building", f"Deck\n1 {CARD}\n", table=TABLE)
        selected = self.selected("home", "third")
        before = inventory.current()
        with self.login("matt"):
            plan = self.preview(selected)
            self.assertEqual((plan["totals"]["from_storage"], plan["ready"]), (1, True))
            choice = plan["decks"][0]["printing_choices"][CARD]
            self.assertEqual([option["label"] for option in choice["options"]], ["M19 314"])
            self.assertIsNone(choice["only"])
            request = {"profile": "matt", "decks": selected, "confirmed": True,
                       "fingerprint": plan["completion"]["fingerprint"]}
            pick = {"name": CARD, "quantity": 1, "finish": "nonfoil"}
            with self.assertRaises(ApiError) as refused:
                assembly_completion.mark_built(json.dumps({**request, "printings": {selected[0]["id"]: [
                    {**pick, "set": "fdn", "collector_number": "227"}]}}))
            self.assertEqual(refused.exception.status, 409)
            self.assertIn("isn't offered", refused.exception.message)
            self.assertEqual(inventory.current().decks, before.decks)
            assembly_completion.mark_built(json.dumps({**request, "printings": {selected[0]["id"]: [
                {**pick, "set": "m19", "collector_number": "314"}]}}))
        after = inventory.current()
        built = ops_decks.parsed_deck(after.deck(selected[0]["id"]))
        self.assertEqual(printings.printings(built), [printings.PrintingLine(1, CARD, "m19", "314")])
        for slug in ("first", "second"):
            self.assertEqual(after.deck(f"casual/{slug}"), before.deck(f"casual/{slug}"))
        self.assertEqual(after.collection(), before.collection())

    def test_combined_transfers_that_exceed_the_box_record_limit_are_refused_atomically(self):
        self.cards_csv("collection.csv", (CARD, "fdn", "227", "nonfoil", 1), (CARD, "m19", "314", "foil", 1))
        for slug, printing in (("first", "(FDN) 227"), ("second", "(M19) 314 foil")):
            donor = deck_md(slug, "built", "Deck\n1 Forest\n", owned=f"Deck\n1 {CARD}\n", built_version="owned-only", table=TABLE)
            self.write(f"decks/casual/{slug}.md", donor.replace("- **Status:** built",
                       f"- **Status:** built\n- **Printings in box:** 1 {CARD} {printing}"))
        self.deck("third", "Third", "building", f"Deck\n2 {CARD}\n", table=TABLE)
        selected = self.selected("home", "first", "second", "third")
        initial = inventory.current().decks
        with self.login("matt"), mock.patch.object(printings, "MAX_LINES", 1):
            plan = self.preview(selected)
            self.assertEqual(plan["totals"]["transfers"], 2)
            with self.assertRaises(ApiError) as caught:
                assembly_completion.mark_built(json.dumps({"profile": "matt", "decks": selected, "confirmed": True,
                                                           "fingerprint": plan["completion"]["fingerprint"]}))
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("would exceed the limit", caught.exception.message)
        self.assertEqual(inventory.current().decks, initial)

    def test_private_and_missing_box_choices_get_the_same_refusal(self):
        first, = self.selected("user2", "first")
        with self.login("user2"):
            plan = self.preview([first])
            errors = []
            for box in ("home-box", "missing-box"):
                with self.assertRaises(ApiError) as caught:
                    assembly_completion.mark_built(json.dumps({
                        "profile": "user2", "decks": [first], "confirmed": True,
                        "fingerprint": plan["completion"]["fingerprint"], "kit": {first["id"]: {"sleeves": None, "deck_box": box}}}))
                errors.append((caught.exception.status, caught.exception.message))
            self.assertEqual(errors, [(400, "Choose a deck box from the accessories list.")] * 2)

    def test_checklist_and_confirmation_count_each_printing_once(self):
        self.cards_csv("collection.csv", (CARD, "fdn", "227", "nonfoil", 1), (CARD, "m19", "314", "nonfoil", 1))
        first, second = self.selected("home", "first", "second")
        fdn = {"name": CARD, "quantity": 1, "set": "fdn", "collector_number": "227", "finish": "nonfoil"}
        with self.login("matt"):
            for combined in (True, False):
                if combined:
                    selected = [first, second]
                    picks = {first["id"]: [fdn], second["id"]: [fdn]}
                else:
                    self.deck("first", "First", "building", f"Deck\n2 {CARD}\n", table=TABLE)
                    selected = [first]
                    picks = {first["id"]: [fdn, fdn]}
                plan = self.preview(selected)
                self.assertTrue(plan["ready"])
                draft = {"decks": selected, "ticks": [], "plan_key": plan["plan_key"], "printings": picks}
                build = {"profile": "matt", "decks": selected, "printings": picks, "confirmed": True,
                         "fingerprint": plan["completion"]["fingerprint"]}
                for endpoint, body in ((assembly_checklist.save_checklist, {"profile": "matt", "expect": 0, "checklist": draft}),
                                       (assembly_completion.mark_built, build)):
                    with self.subTest(combined=combined, action=endpoint.__name__), self.assertRaises(ApiError) as refused:
                        endpoint(json.dumps(body))
                    self.assertEqual(refused.exception.status, 400)
                    self.assertIn("FDN 227", refused.exception.message)
                self.assertIsNone(assembly_checklist.checklist_view()["checklist"])
                self.assertEqual(ops_decks.parsed_deck(inventory.current().deck(first["id"])).status, "building")
            picks[first["id"]][1] = dict(fdn, set="m19", collector_number="314")
            saved = assembly_completion.mark_built(json.dumps(build))
            self.assertTrue(saved["saved"])
