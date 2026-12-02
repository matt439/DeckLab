"""A collector can resume their own current packing tasks without reserving cards."""
import json

from decklab.lib import access, inventory, state
from decklab.lib.api import assembly, assembly_checklist
from decklab.lib.api.common import ApiError
from decklab.lib.state.memory import MemoryStore
from decklab.tests import household_config
from decklab.tests.test_assembly_kit import ACCESSORIES
from decklab.tests.test_collection_assembly import PreparationCase
from decklab.tests.test_pool import deck_md, setUpModule, tearDownModule  # noqa: F401

ELVES = "Llanowar Elves"
CARD = (ELVES, "fdn", "227", "nonfoil", 1)
DECK = "casual/elves"
MEMBER_DECK = "user2/casual/elves"


def signed_in(who):
    return access.using({"profile": who, "email": "", "remote": True})


class PackingChecklistTests(PreparationCase):
    def setUp(self):
        super().setUp()
        household_config.use(self)
        self.store = MemoryStore()
        self.addCleanup(state.use(self.store))
        (self.magic / "people/user2/decks/casual").mkdir(parents=True)
        text = deck_md("Elves", "building", "Deck\n1 Llanowar Elves\n\nSideboard\n1 Forest\n",
                       owned="Deck\n1 Forest\n")
        self.write("decks/casual/elves.md", text)
        self.write("people/user2/decks/casual/elves.md", text.replace("- **Played by:** either\n", ""))
        self.cards_csv("collection.csv", CARD)
        self.cards_csv("people/user2/collection.csv", CARD)
        self.write("accessories.csv", ACCESSORIES +
                   "personal,sleeves,user2,DS,Matte,green,100,,,,,,\n"
                   "ownbox,deck_box,user2,UG,Boulder,blue,1,100,,,,,\n")

    def checklist(self, deck_id=DECK):
        selected = [{"id": deck_id, "version": "target", "sideboard": {}, "prefer": [ELVES]}]
        plan = assembly.assembly_preview(json.dumps({"decks": selected}))
        self.assertEqual(plan["selections"], selected)
        tick = json.dumps([f"{deck_id}:target", f"pull|{ELVES}", 1, ""])
        return {"decks": selected, "ticks": [tick], "plan_key": plan["plan_key"]}

    @staticmethod
    def save(who, content, expect=0):
        return assembly_checklist.save_checklist(json.dumps({"profile": who, "expect": expect, "checklist": content}))

    def refused(self, code, call, *args):
        with self.assertRaises(ApiError) as caught:
            call(*args)
        self.assertEqual(caught.exception.status, code, caught.exception.message)

    def test_archived_list_in_an_old_checklist_returns_the_deck_for_fresh_review(self):
        with signed_in("user2"):
            legacy = {"decks": [{"id": MEMBER_DECK, "version": "owned", "sideboard": {}, "prefer": [ELVES]}],
                      "plan_key": "a" * 64, "ticks": ["an old checked pull"],
                      "kit": {MEMBER_DECK: {"deck_box": "ownbox"}}}
            saved = self.store.packing_checklist_put("user2", "user2", 0, legacy)
            resumed = assembly_checklist.checklist_view()
            self.assertEqual(resumed, {"space": "user2", "revision": saved["revision"], "review_required": True,
                                       "checklist": {"decks": [{"id": MEMBER_DECK, "version": "target"}],
                                                     "ticks": [], "plan_key": legacy["plan_key"]}})
            self.assertEqual(self.store.packing_checklist("user2", "user2"), saved)
            with self.assertRaises(ApiError):
                self.save("user2", legacy, saved["revision"])

    def test_resume_lists_choices_kit_printings_and_ticks_in_each_collection(self):
        for who, space, deck, sleeve, box in (("matt", "home", DECK, "shared", "box"),
                                               ("user2", "user2", MEMBER_DECK, "personal", "ownbox")):
            with self.subTest(who=who):
                with signed_in(who):
                    self.assertEqual(assembly_checklist.checklist_view(), {"space": space, "revision": 0, "checklist": None})
                    content = self.checklist(deck)
                    content["kit"] = {deck: {"sleeves": sleeve, "deck_box": box}}
                    content["printings"] = {deck: [{"name": ELVES, "set": "fdn", "collector_number": "227",
                                                    "finish": "nonfoil", "quantity": 1}]}
                    saved = self.save(who, content)
                    self.assertEqual(saved, {"space": space, "revision": 1, "checklist": content})
                with signed_in(who):
                    self.assertEqual(assembly_checklist.checklist_view(), saved)
        self.assertEqual(self.store.changes(), [])

    def test_choosing_another_home_profile_or_another_collection_does_not_resume_or_clear_progress(self):
        with access.viewing("matt"):
            home = self.checklist()
            saved = self.save("matt", home)
        with signed_in("user1"):
            self.refused(403, assembly_checklist.checklist_view)
            self.refused(403, self.save, "matt", None, saved["revision"])
        with signed_in("user2"):
            self.assertIsNone(assembly_checklist.checklist_view()["checklist"])
            self.refused(403, self.save, "matt", None, saved["revision"])
        with signed_in("matt"):
            self.assertEqual(assembly_checklist.checklist_view(), saved)
        with access.using(None), access.viewing(None):
            self.refused(403, assembly_checklist.checklist_view)
            self.refused(403, self.save, "matt", home)

    def test_public_deck_and_inventory_do_not_grant_foreign_checklist_access(self):
        for feature in ("decks", "collection"):
            self.store.visibility_set("home", feature, True, state.Actor("matt", "Matt"), "Fixture visibility")
        with signed_in("matt"):
            home = self.checklist()
        with signed_in("user2"):
            self.refused(403, self.save, "user2", home)
            self.assertIsNone(assembly_checklist.checklist_view()["checklist"])
        with signed_in("matt"):
            self.assertIsNone(assembly_checklist.checklist_view()["checklist"])

    def test_old_device_cannot_undo_an_edit_or_resurrect_a_cleared_checklist(self):
        with signed_in("matt"):
            content = self.checklist()
            first = self.save("matt", content)
            second = self.save("matt", {**content, "ticks": []}, first["revision"])
            self.refused(409, self.save, "matt", content, first["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), second)
            cleared = self.save("matt", None, second["revision"])
            self.assertEqual(cleared, {"space": "home", "revision": 3, "checklist": None})
            self.refused(409, self.save, "matt", content, second["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), cleared)

    def test_foreign_inventory_changes_preserve_key_own_shortage_requires_review(self):
        with signed_in("user2"):
            content = self.checklist(MEMBER_DECK)
            first = self.save("user2", content)
            self.cards_csv("collection.csv")
            self.assertEqual(self.checklist(MEMBER_DECK)["plan_key"], content["plan_key"])
            self.cards_csv("people/user2/collection.csv")
            self.refused(409, self.save, "user2", content, first["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), {
                **first, "review_required": True, "checklist": {**content, "ticks": []}})
            fresh = self.checklist(MEMBER_DECK)
            self.assertNotEqual(fresh["plan_key"], content["plan_key"])
            reviewed = self.save("user2", {**fresh, "ticks": []}, first["revision"])
            self.assertEqual(reviewed["checklist"]["ticks"], [])

    def test_deleted_proposed_box_is_withheld_even_when_the_recipe_still_matches(self):
        with signed_in("user2"):
            content = self.checklist(MEMBER_DECK)
            content["kit"] = {MEMBER_DECK: {"sleeves": "personal", "deck_box": "ownbox"}}
            saved = self.save("user2", content)
            self.write("accessories.csv", ACCESSORIES)
            self.assertEqual(self.checklist(MEMBER_DECK)["plan_key"], content["plan_key"])
            resumed = assembly_checklist.checklist_view()
            self.assertEqual(resumed["revision"], saved["revision"])
            self.assertTrue(resumed["review_required"])
            self.assertEqual(resumed["checklist"], {"decks": content["decks"], "plan_key": content["plan_key"],
                                                   "ticks": []})

    def test_invalid_progress_cannot_overwrite_the_saved_checklist(self):
        with signed_in("matt"):
            content = self.checklist()
            first = self.save("matt", content)
            for ticks in ("pull", [None], [""], ["a\x00"], ["x" * 1001], ["x"] * 2001):
                with self.subTest(invalid=type(ticks).__name__):
                    self.refused(400, self.save, "matt", {**content, "ticks": ticks}, first["revision"])
            for changes in ({"plan_key": "old"}, {"decks": []}, {"kit": {DECK: {"sleeves": "box", "deck_box": None}}},
                            {"printings": {MEMBER_DECK: []}}):
                with self.subTest(change=changes):
                    self.refused(400, self.save, "matt", {**content, **changes}, first["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), first)

    def test_store_outage_never_acknowledges_a_save_or_a_clear(self):
        with signed_in("matt"):
            first = self.save("matt", self.checklist())
            self.store.down = True
            self.refused(503, assembly_checklist.checklist_view)
            self.refused(503, self.save, "matt", None, first["revision"])
            self.store.down = False
            self.assertEqual(assembly_checklist.checklist_view(), first)

    def test_cached_inventory_cannot_save_checklist_even_if_plan_key_changed(self):
        with signed_in("matt"):
            content = self.checklist()
            first = self.save("matt", content)
            with inventory.pinned(self.inventory.load().replace(stale="Fixture database unavailable")):
                self.refused(503, self.save, "matt", {**content, "ticks": []}, first["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), first)

    def test_large_checklist_and_oversize_refusal(self):
        with signed_in("matt"):
            content = self.checklist()
            content["ticks"] = [f"pull|{index}|" + "x" * 250 for index in range(1200)]
            self.assertGreater(len(json.dumps(content)), 256 * 1024)
            first = self.save("matt", content)
            self.assertEqual(first["checklist"]["ticks"], content["ticks"])
            oversized = {**content, "ticks": ["x" * assembly_checklist.MAX_BODY]}
            self.refused(413, self.save, "matt", oversized, first["revision"])
            self.assertEqual(assembly_checklist.checklist_view(), first)
