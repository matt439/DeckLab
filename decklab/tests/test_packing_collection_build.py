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
                   "home-box,deck_box,shared,UG,Home,black,1,100,,,,,\n"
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
                self.assertIsNone(saved["tables"]["error"])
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
