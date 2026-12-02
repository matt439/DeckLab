"""Storage locations on collection rows (E8-S22) and the storage box's count (E8-S19), on the files
backend: the rule, the operations (a location set, kept, moved with its row and gone with it), the
Collection page's answers and card-sheet save, Build decks' storage_locations, and the command
line's collection edit --location and collection locations. The database's column (migration
0016), and the schema before it, are test_collection_locations_pg's.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_collection_locations
"""
import contextlib
import hashlib
import io
from types import SimpleNamespace
from unittest import mock

from decklab.lib import config, inventory
from decklab.lib.api import assembly_locations, collection_edit as ce, collection_locations as places
from decklab.lib.inventory import rules
from decklab.tests.test_collection_edit import CollectionEditTestCase

ELVES = {"set": "fdn", "collector_number": "227", "finish": "nonfoil"}
# Home's built-in box says which row holds each group (E8-S25 slice 7).
HOME_SECTIONS = {"creatures": "Row 1", "spells": "Row 2", "lands": "Row 3", "tokens": "Row 4"}


class LocationRuleTests(CollectionEditTestCase):

    def test_clean_location_tidies_and_refuses(self):
        self.assertEqual(rules.clean_location("  Row 2,   B "), "Row 2, B")
        self.assertEqual(rules.clean_location(""), "")
        self.assertEqual(rules.clean_location(None), "")
        for bad in ("x" * 41, "Row\t2", "Row\n2", "=SUM(A1)", "@home", 3):
            with self.assertRaises(ValueError, msg=repr(bad)):
                rules.clean_location(bad)


class LocationOpTests(CollectionEditTestCase):

    def edit(self, location=None, **row):
        current = next(r for r in self.rows()["rows"] if r["set"] == "fdn" and r["collector_number"] == "227")
        body = {"action": "edit", "row": {**current, **row}, "original": ELVES}
        if location is not None:
            body["location"] = location
        return self.save(**body)

    def test_a_location_is_saved_beside_the_row_and_keeps_the_rows_sha(self):
        before = self.edit(location="Row 1")         # the fixture's file is rewritten in Deck Lab's order first
        self.writes.clear()
        answer = self.edit(location=" Row 2,  B ")
        self.assertEqual(answer["locations"], {"ready": True, "sha256": hashlib.sha256(
                         (self.box.magic / "locations.csv").read_bytes()).hexdigest(),
                                               "rows": {"fdn|227|nonfoil": "Row 2, B"}})
        self.assertEqual(answer["sha256"], before["sha256"])         # the eight columns didn't change
        self.assertEqual((self.box.magic / "locations.csv").read_text(encoding="utf-8"),
                         'set,collector_number,finish,location\nfdn,227,nonfoil,"Row 2, B"\n')
        self.assertEqual(self.last_write()[0], "edit card Llanowar Elves (FDN 227) in the home collection")
        self.assertEqual(self.extra(), ["Storage location: Row 2, B."])
        self.assertEqual(len(self.writes), 1)                        # one change

    def test_an_edit_without_a_location_keeps_it_and_a_new_printing_takes_it(self):
        self.edit(location="Binder")
        self.edit(quantity="3")
        self.assertEqual(self.rows()["locations"]["rows"], {"fdn|227|nonfoil": "Binder"})
        self.edit(finish="foil")
        self.assertEqual(self.rows()["locations"]["rows"], {"fdn|227|foil": "Binder"})

    def test_location_change_requires_the_reviewed_location_when_supplied(self):
        opened = self.edit(location="Row 1")
        row = next(row for row in opened["rows"] if rules.ident(row) == rules.ident(ELVES))
        current = self.edit(location="Binder")
        self.assertEqual(opened["sha256"], current["sha256"])
        self.writes.clear()
        request = {"action": "edit", "original": ELVES, "sha256": opened["sha256"],
                   "row": {**row, "notes": "Verified"}, "location": "Row 2"}
        with self.assertRaises(ce.ApiError) as refused:
            self.save(**request, expected_location="Row 1")
        self.assertEqual(refused.exception.status, 409)
        self.assertEqual(refused.exception.extra["locations"]["rows"], {"fdn|227|nonfoil": "Binder"})
        self.assertEqual(self.writes, [])
        accepted = self.save(**request, expected_location="Binder")
        self.assertEqual(accepted["locations"]["rows"], {"fdn|227|nonfoil": "Row 2"})
        self.assertEqual(len(self.writes), 1)

    def test_clearing_and_removing(self):
        self.edit(location="Row 1")
        self.edit(location="")
        self.assertEqual(self.rows()["locations"]["rows"], {})
        self.assertFalse((self.box.magic / "locations.csv").exists())
        lotus = {"set": "lea", "collector_number": "232", "finish": "nonfoil"}
        self.save(action="edit", original=lotus, location="Row 4", row={"name": "Black Lotus", **lotus,
                  "quantity": "1", "condition": "NM", "language": "en", "notes": ""})
        self.assertEqual(self.rows()["locations"]["rows"], {"lea|232|nonfoil": "Row 4"})
        try:
            self.save(action="remove", original=lotus, reason="traded")
        except ce.ApiError as e:                                    # held by a built deck: confirmed
            self.save(action="remove", original=lotus, reason="traded", confirm_in_use=e.extra["confirm_in_use"])
        self.assertEqual(self.rows()["locations"]["rows"], {})
        self.assertFalse((self.box.magic / "locations.csv").exists())

    def test_a_merge_keeps_locations(self):
        self.edit(location="Row 3, C")
        self.save(action="add", row={"name": "Llanowar Elves", "set": "fdn", "collector_number": "227",
                                     "finish": "nonfoil", "quantity": "1"})
        self.assertEqual(self.rows()["locations"]["rows"], {"fdn|227|nonfoil": "Row 3, C"})

    def test_an_add_may_set_its_location(self):
        self.save(action="add", location="Binder", row={"name": "Llanowar Elves", "set": "fdn",
                                                         "collector_number": "227", "finish": "foil", "quantity": "1"})
        self.assertEqual(self.rows()["locations"]["rows"], {"fdn|227|foil": "Binder"})

    def test_a_bad_location_is_refused_with_nothing_saved(self):
        before = self.magic_files()
        self.assertApiError(400, self.edit, location="=1+1", contains="formula")
        self.assertApiError(400, self.edit, location="x" * 41, contains="40")
        self.assertEqual(self.magic_files(), before)

    def test_without_the_migration_the_page_still_works_and_a_location_is_refused(self):
        loaded = self.backend.load

        def old_schema():
            return loaded().replace(locations_ready=False)
        with mock.patch.object(self.backend, "load", old_schema):
            view = self.rows()
            self.assertEqual(view["locations"], {"ready": False, "sha256": ce.EMPTY_SHA, "rows": {}})
            self.assertApiError(409, self.edit, location="Row 1", contains="migration 0016")
            self.edit(quantity="5")                                   # other edits go on
            self.edit(location="")                                    # a blank one isn't a location
        self.assertEqual(self.rows()["rows"][1]["quantity"], "5")

    def test_another_space_cant_read_or_set_home_locations(self):
        with self.as_("user2"):
            self.assertApiError(403, self.rows, "home")
            self.assertApiError(403, self.edit, location="Row 1")


class StorageBoxTests(CollectionEditTestCase):

    def test_home_gets_the_box_count_and_a_person_doesnt(self):
        box = self.rows()["storage_box"]
        self.assertEqual(set(box), {"cards", "capacity", "over", "not_counted", "elsewhere"})
        self.assertEqual(box["capacity"], 2400)
        with self.as_("user2"):
            self.assertIsNone(self.rows("user2")["storage_box"])

    def test_count_leaves_out_held_copies_and_basic_lands(self):
        rows = [{"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "nonfoil", "quantity": "4"},
                {"name": "Forest", "set": "fdn", "collector_number": "280", "finish": "foil", "quantity": "3"}]
        storage = {"error": None, "rows": {"fdn|227|nonfoil": {"held": 1, "guess": False},
                                           "fdn|280|foil": {"held": None, "guess": False}}}
        box = places.storage_box("home", rows, storage, ce._picture_key)
        self.assertEqual(box, {"cards": 3, "capacity": 2400, "over": False, "not_counted": 3, "elsewhere": 0})
        with mock.patch.object(config, "load", return_value={"storage_box_capacity": 2}):
            self.assertTrue(places.storage_box("home", rows, storage, ce._picture_key)["over"])
        with mock.patch.object(config, "load", return_value={"storage_box_capacity": "lots"}):
            self.assertEqual(places.capacity(), 2400)
        self.assertIsNone(places.storage_box("home", rows, {"error": "no pool", "rows": {}}, ce._picture_key))


    def test_copies_kept_outside_the_box_rows_arent_in_its_count(self):
        self.assertTrue(places.in_box("") and places.in_box("Row 2, B") and places.in_box("row 3"))
        # Home's built-in box is Row 1 to Row 4 only (E8-S25, Q3): "row3" and "Row 5" are elsewhere now.
        self.assertFalse(places.in_box("Binder") or places.in_box("Trade box, row 1") or places.in_box("row3")
                         or places.in_box("Row 5"))
        held = self.rows()["storage"]["rows"][ce._picture_key(ELVES)]["held"] or 0
        row = next(r for r in self.rows()["rows"] if r["set"] == "fdn" and r["collector_number"] == "227")
        free = int(row["quantity"]) - held
        self.assertGreater(free, 0)
        before = self.rows()["storage_box"]
        for place, moved in (("Row 2, B", 0), ("Binder", free)):
            with self.subTest(place=place):
                self.save(action="edit", original=ELVES, location=place, row=row)
                box = self.rows()["storage_box"]
                self.assertEqual((box["cards"], box["elsewhere"]), (before["cards"] - moved, moved))


class StorageSetupTests(CollectionEditTestCase):
    """The rows answers' storage_setup (E8-S25 slice 3): one count per container, from the setting."""

    def setup(self, space="home", **record):
        from decklab.lib import state
        actor = state.Actor("matt", "Matt", "home")
        expect = self.box.state.space_storage(space)["revision"]
        return self.box.state.space_storage_put(space, record, expect, actor, "Set the storage setup")

    def locate(self, place):
        row = next(r for r in self.rows()["rows"] if rules.ident(r) == rules.ident(ELVES))
        self.save(action="edit", original=ELVES, location=place, row=row)
        held = self.rows()["storage"]["rows"][ce._picture_key(ELVES)]["held"] or 0
        return int(row["quantity"]) - held

    def test_home_default_is_the_built_in_box_and_matches_storage_box(self):
        answer = self.rows()
        setup, box = answer["storage_setup"], answer["storage_box"]
        self.assertEqual((setup["source"], setup["default"]), ("default", "box"))
        self.assertEqual([(c["id"], c["name"], c["capacity"], c["sleeved"]) for c in setup["containers"]],
                         [("box", "Storage box", 2400, False)])
        self.assertEqual((setup["containers"][0]["cards"], setup["not_counted"]), (box["cards"], box["not_counted"]))
        self.assertEqual(setup["elsewhere"] + setup["unplaced"], box["elsewhere"])
        self.assertEqual(setup["suggestions"], ["Row 1", "Row 2", "Row 3", "Row 4"])
        with self.as_("user2"):
            member = self.rows("user2")["storage_setup"]
        self.assertEqual((member["source"], member["containers"], member["suggestions"]), ("none", [], []))

    def test_a_saved_setup_counts_each_container_and_suggests_its_sections(self):
        before = self.rows()["storage_box"]
        self.setup(default="box", containers=[
            {"id": "box", "name": "Shoebox", "capacity": 50, "sections": ["Front", "Back"], "order": "name"},
            {"id": "binder", "name": "Binder", "kind": "binder", "capacity": 2, "sleeved": True}])
        free = self.locate("Binder, page 3")
        answer = self.rows()
        setup = answer["storage_setup"]
        shoebox, binder = setup["containers"]
        self.assertEqual((binder["cards"], binder["over"], binder["sleeved"]), (free, free > 2, True))
        self.assertEqual(shoebox["cards"], before["cards"] - free)
        self.assertEqual(answer["storage_box"], {"cards": shoebox["cards"], "capacity": 50, "over": shoebox["cards"] > 50,
                                                 "not_counted": before["not_counted"], "elsewhere": free})
        self.assertEqual(setup["suggestions"], ["Front", "Back", "Binder"])
        self.locate("Row 2")                                       # no longer one of home's sections
        setup = self.rows()["storage_setup"]
        self.assertEqual((setup["containers"][1]["cards"], setup["elsewhere"]), (0, free))

    def test_filing_order_uses_each_printings_own_location_and_the_longest_matching_section(self):
        self.setup(default=None, containers=[
            {"name": "Box", "order": "colour-type", "sections": ["Front", "Back"],
             "holds": {"Front": "lands", "Back": "creatures"}},
            {"name": "Binder", "order": "set", "sections": ["Front pocket"]}])
        self.locate("FRONT pocket, 4")
        answer = self.save(action="add", location="back, 3", row={"name": "Llanowar Elves", **ELVES,
                           "finish": "foil", "quantity": "1"})
        setup = answer["storage_setup"]
        self.assertIsNone(setup["default"])
        self.assertEqual([(c["id"], c["order"], c["sections"], c["holds"]) for c in setup["containers"]],
                         [("box", "colour-type", ["Front", "Back"], {"Front": "lands", "Back": "creatures"}),
                          ("binder", "set", ["Front pocket"], {})])
        self.assertEqual(answer["locations"]["rows"], {"fdn|227|nonfoil": "FRONT pocket, 4", "fdn|227|foil": "back, 3"})
        self.assertEqual(setup["placements"], {"FRONT pocket, 4": ["binder", "Front pocket"], "back, 3": ["box", "Back"]})
        self.locate("Somewhere else")
        self.assertEqual(self.rows()["storage_setup"]["placements"]["Somewhere else"], [None, None])

    def test_no_default_container_means_no_box_count(self):
        self.setup(default=None, containers=[{"name": "Binder", "kind": "binder"}])
        answer = self.rows()
        self.assertIsNone(answer["storage_box"])
        setup = answer["storage_setup"]
        self.assertEqual((setup["containers"][0]["capacity"], setup["containers"][0]["over"]), (None, None))
        self.assertGreater(setup["unplaced"], 0)                   # no location and nowhere to go
        self.setup(containers=[])                                  # the opt-out
        self.assertIsNone(self.rows()["storage_box"])
        self.assertEqual(self.rows()["storage_setup"]["suggestions"], [])

    def test_a_member_saved_setup_reaches_only_their_answer(self):
        self.setup("user2", default="binder", containers=[{"name": "Binder", "kind": "binder", "capacity": 100}])
        with self.as_("user2"):
            member = self.rows("user2")
        self.assertIsNone(member["storage_box"])                   # home's only, as before
        self.assertEqual([c["name"] for c in member["storage_setup"]["containers"]], ["Binder"])
        self.assertEqual(self.rows()["storage_setup"]["source"], "default")


class StoragePreviewTests(CollectionEditTestCase):
    """POST /api/storage/preview (E8-S25 slice 4): what a proposed setup would count, writing nothing."""
    locate = StorageSetupTests.locate

    def preview(self, storage, space="home", profile="matt"):
        from decklab.lib.api import storage as storage_api
        with self.as_(profile):
            return self.call(storage_api.preview, profile, space=space, storage=storage)

    def test_counts_now_and_after_and_the_locations_that_move(self):
        free = self.locate("Binder, page 3")                       # in the built-in box's "somewhere else"
        binder = {"name": "Binder", "kind": "binder", "capacity": 360, "sleeved": True}
        box = {"id": "box", "name": "Shoebox", "capacity": 50, "sections": ["Row 1", "Row 2"]}
        answer = self.preview({"default": "box", "containers": [box, binder]})
        self.assertIsNone(answer["counts_error"])
        self.assertEqual(answer["now"]["source"], "default")
        self.assertEqual([c["name"] for c in answer["after"]["containers"]], ["Shoebox", "Binder"])
        self.assertEqual(answer["after"]["containers"][1]["cards"], free)
        self.assertEqual(answer["moves"], [{"from": None, "to": "Binder", "locations": 1}])
        self.assertNotIn("placements", answer["now"])
        self.assertNotIn("placements", answer["after"])
        self.assertEqual(answer["storage"]["containers"][1]["id"], "binder")
        self.assertEqual(self.box.state.space_storage("home")["revision"], 0)      # nothing saved
        self.assertEqual(self.preview({"default": "box", "containers": [box]})["moves"], [])  # a rename moves nothing
        self.locate("Row 2")
        self.assertEqual(self.preview({"containers": [binder]})["moves"],
                         [{"from": "Storage box", "to": None, "locations": 1}])

    def test_only_the_spaces_own_people_and_a_bad_record_is_refused(self):
        self.assertApiError(403, self.preview, {"containers": []}, "home", "user2")
        self.assertApiError(403, self.preview, {"containers": []}, "user2", "matt")
        self.assertApiError(400, self.preview, {"containers": [{"name": "Tin", "kind": "tin"}]})
        with self.as_("user2"):
            answer = self.preview({"containers": [{"name": "Binder"}]}, "user2", "user2")
        self.assertEqual(answer["after"]["containers"][0]["name"], "Binder")


class StorageOrderTests(CollectionEditTestCase):
    """Build decks' "storage_order" (E8-S25 slice 5): home's default container's rule and, for a set
    order, each card's printing filed there."""
    setup = StorageSetupTests.setup

    def order(self, *names):
        from decklab.lib.api import assembly_locations
        return assembly_locations.storage_order(inventory.current(), set(names))

    def test_member_pulls_use_their_filed_printings_and_storage_setup(self):
        from decklab.lib import pool
        from decklab.lib.api import assembly_printings

        name = "Llanowar Elves"
        home_row = next(row for row in self.rows()["rows"] if rules.ident(row) == rules.ident(ELVES))
        self.save(action="edit", original=ELVES, row=home_row, location="Row 1")
        self.setup("user2", default="binder", containers=[{"id": "binder", "name": "Green binder",
                                                          "sections": ["Page 3"], "order": "set"}])
        with self.as_("user2"):
            self.save("user2", "user2", action="add", location="Page 3", row={
                "name": name, "set": "m19", "collector_number": "314", "finish": "nonfoil", "quantity": 1})
            plan = {"space": "user2", "rows": [{"name": name, "from_storage": 1}],
                    "decks": [{"steps": [{"name": name, "storage": 1}]}]}
            with inventory.pinned():
                assembly_locations.annotate(plan, inventory.current())
                assembly_printings.annotate(plan, pool.load_pool("user2"))
        self.assertEqual(plan["storage_locations"]["cards"], {name: ["Page 3"]})
        self.assertEqual(plan["storage_order"]["container"], "Green binder")
        self.assertEqual(plan["storage_order"]["printings"], {name: ["m19", "314"]})
        choices = plan["decks"][0]["printing_choices"][name]
        self.assertIsNone(choices["only"])
        self.assertEqual([(row["set"], row["collector_number"], row["free"]) for row in choices["options"]],
                         [("fdn", "227", 2), ("m19", "314", 1)])

    def test_the_built_in_box_a_set_binder_and_no_default(self):
        self.assertEqual(self.order("Llanowar Elves"), {"rule": "colour-type", "container": "Storage box", "sleeved": False,
                                                        "sections": HOME_SECTIONS, "section_order": list(HOME_SECTIONS.values())})
        self.setup(default="binder", containers=[{"name": "Shoebox", "order": "name"},
                                                 {"id": "binder", "name": "Binder", "kind": "binder", "order": "set",
                                                  "sleeved": True}])
        order = self.order("Llanowar Elves", "Not A Card")
        self.assertEqual((order["rule"], order["container"], order["sleeved"]), ("set", "Binder", True))
        self.assertEqual(order["printings"], {"Llanowar Elves": ["fdn", "227"]})
        self.setup(default=None, containers=[{"name": "Shoebox", "order": "set"}])
        order = self.order("Llanowar Elves")
        self.assertIsNone(order["container"])
        self.assertEqual([c["order"] for c in order["containers"]], ["set"])
        self.assertEqual(order["placed"], {"Llanowar Elves": None})
        self.setup(default=None, containers=[])
        self.assertIsNone(self.order("Llanowar Elves"))

    def test_a_set_order_prefers_the_copy_filed_in_the_container(self):
        from decklab.lib.api import assembly_locations

        class Row(dict):
            def text(self, key):
                return self[key]
        rows = [Row(name="Llanowar Elves", set=s, collector_number=n, finish="nonfoil") for s, n in
                (("dom", "168"), ("fdn", "227"), ("m19", "314"))]
        record = {"default": "binder", "containers": [{"id": "binder", "name": "Binder", "sections": ["Page 1"]}]}

        def pick(found):
            inv = SimpleNamespace(locations_ready=True, locations_of=lambda _space: found,
                                  collection=lambda _space: SimpleNamespace(rows=rows))
            return assembly_locations._printings(inv, record, {"Llanowar Elves": "binder"})["Llanowar Elves"]
        self.assertEqual(pick({("dom", "168", "nonfoil"): "Shelf", ("fdn", "227", "nonfoil"): "Shelf",
                               ("m19", "314", "nonfoil"): "Page 1, 3"}), ["m19", "314"])    # filed in the binder
        self.assertEqual(pick({("dom", "168", "nonfoil"): "Shelf"}), ["fdn", "227"])     # no location: the default's
        self.assertEqual(pick({k: "Shelf" for k in (("dom", "168", "nonfoil"), ("fdn", "227", "nonfoil"),
                                                    ("m19", "314", "nonfoil"))}), ["dom", "168"])   # else its first row

    def test_two_or_more_containers_place_each_card(self):
        """Slice 7: containers and each card's container, from its recorded locations."""
        lotus = {"set": "lea", "collector_number": "232", "finish": "nonfoil"}
        self.save(action="edit", original=ELVES, location="Page 3, 2",
                  row=next(r for r in self.rows()["rows"] if r["set"] == "fdn" and r["collector_number"] == "227"))
        self.save(action="edit", original=lotus, location="Attic",
                  row=next(r for r in self.rows()["rows"] if r["set"] == "lea" and r["collector_number"] == "232"))
        self.setup(default="box", containers=[
            {"id": "box", "name": "Storage box", "sections": ["Row 1", "Row 2"], "order": "colour-type",
             "holds": {"Row 1": "creatures"}},
            {"id": "binder", "name": "Binder", "kind": "binder", "sections": ["Page 3"], "order": "set", "sleeved": True}])
        answer = {"rows": [{"name": n, "from_storage": 1} for n in ("Llanowar Elves", "Black Lotus", "Sol Ring")],
                  "decks": []}
        with inventory.pinned():
            assembly_locations.annotate(answer, inventory.current())
        order = answer["storage_order"]
        self.assertEqual((order["rule"], order["container"], order["sleeved"]), ("colour-type", "Storage box", False))
        self.assertEqual(order["containers"], [
            {"id": "box", "name": "Storage box", "order": "colour-type", "sleeved": False,
             "sections": {"creatures": "Row 1"}, "section_order": ["Row 1", "Row 2"]},
            {"id": "binder", "name": "Binder", "order": "set", "sleeved": True, "section_order": ["Page 3"]}])
        self.assertEqual(order["sections"], {"creatures": "Row 1"})
        self.assertEqual(order["filed_sections"], {"Llanowar Elves": "Page 3"})
        self.assertEqual(order["placed"], {"Llanowar Elves": "binder", "Black Lotus": None, "Sol Ring": "box"})
        self.assertEqual(order["printings"], {"Llanowar Elves": ["fdn", "227"]})     # only the set-ordered binder's
        self.setup(default="box", containers=[{"id": "box", "name": "Storage box", "order": "colour-type"}])
        with inventory.pinned():
            order = assembly_locations.storage_order(inventory.current(), {"Llanowar Elves"})
            self.assertEqual(order["placed"], {"Llanowar Elves": None})    # its explicit location is elsewhere

    def test_a_card_in_two_containers_goes_under_the_first_matching_location(self):
        self.setup(default="box", containers=[{"id": "box", "name": "Storage box", "sections": ["Row 1"]},
                                              {"id": "binder", "name": "Binder", "sections": []}])
        places = {"One": ["Binder, 4", "Row 1"], "Two": ["Row 1", "Binder"], "Three": ["Attic", "Binder"],
                  "Four": ["Attic"], "Five": []}
        order = assembly_locations.storage_order(inventory.current(), set(places), places)
        self.assertEqual(order["placed"], {"One": "binder", "Two": "box", "Three": "binder", "Four": None, "Five": "box"})
        self.assertEqual(order["filed_sections"], {"Two": "Row 1"})


class StorageWordsTests(CollectionEditTestCase):
    """The default container the words name (E8-S25 slice 6): storage_setting.default_place, and the
    filing guide's storage_default for the collection's own space only."""
    setup = StorageSetupTests.setup
    BOX = {"name": "Storage box", "kind": "box", "sleeved": False, "sections": HOME_SECTIONS}

    def guide(self, space):
        from decklab.lib.api import collection_filing
        return collection_filing._with_locations({"added": [], "destinations": []}, inventory.current(), space)

    def test_built_in_box_saved_binder_and_none(self):
        from decklab.lib import storage_setting
        self.assertEqual(storage_setting.default_place("home"), self.BOX)
        self.assertIsNone(storage_setting.default_place("user2"))
        self.assertEqual(self.guide("home")["storage_default"], self.BOX)
        self.assertIsNone(self.guide("user2")["storage_default"])
        self.setup("user2", default="binder", containers=[{"id": "binder", "name": "Blue binder", "kind": "binder",
                                                           "sleeved": True}])
        binder = {"name": "Blue binder", "kind": "binder", "sleeved": True}
        self.assertEqual(self.guide("user2")["storage_default"], binder)
        self.assertEqual(self.guide("home")["storage_default"], self.BOX)       # never another space's
        self.setup(default=None, containers=[{"name": "Shoebox"}])
        self.assertIsNone(storage_setting.default_place("home"))
        self.assertIsNone(self.guide("home")["storage_default"])
        self.assertIsNone(storage_setting.place(None))


class PackingPlanTests(CollectionEditTestCase):

    def test_pulled_and_returned_cards_name_their_locations(self):
        self.save(action="edit", original=ELVES, location="Row 2, B",
                  row={"name": "Llanowar Elves", **ELVES, "quantity": "2", "condition": "", "language": "", "notes": ""})
        answer = {"rows": [{"name": "Llanowar Elves", "from_storage": 1}, {"name": "Black Lotus", "from_storage": 0}],
                  "decks": [{"returns": [{"name": "Elvish Mystic", "quantity": 1}]}]}
        with inventory.pinned():
            assembly_locations.annotate(answer, inventory.current())
        self.assertEqual(answer["storage_locations"], {"ready": True, "cards": {"Llanowar Elves": ["Row 2, B"]}})

    def test_nothing_recorded(self):
        answer = {"rows": [], "decks": []}
        assembly_locations.annotate(answer, SimpleNamespace(locations_of=lambda space: {}, locations_ready=False))
        self.assertEqual(answer["storage_locations"], {"ready": False, "cards": {}})


class CommandLineTests(CollectionEditTestCase):

    def run_cli(self, *argv):
        from decklab.db import inv_collection
        import argparse
        parser = argparse.ArgumentParser()
        inv_collection.register(parser.add_subparsers(dest="cmd"))
        args = parser.parse_args(["collection", *argv])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = args.func(args)
        return code, out.getvalue(), err.getvalue()

    def test_edit_location_then_list_them(self):
        expect = self.rows()["sha256"][:12]
        code, out, _ = self.run_cli("edit", "fdn", "227", "nonfoil", "--location", "Row 1, A", "--expect", expect,
                                    "-m", "Shelve the elves")
        self.assertEqual(code, 0)
        self.assertIn("location (blank) -> Row 1, A", out)
        self.assertEqual(self.writes[-1][0], "Shelve the elves")
        code, out, err = self.run_cli("locations")
        self.assertEqual(out, "set,collector_number,finish,name,location\nfdn,227,nonfoil,Llanowar Elves,\"Row 1, A\"\n")
        self.assertIn("1 of 3 rows have a storage location", err)
        expect = self.rows()["sha256"][:12]
        code, out, _ = self.run_cli("edit", "fdn", "227", "nonfoil", "--location", "Row 1, A", "--expect", expect,
                                    "-m", "Again")
        self.assertIn("Nothing to change", out)
        with self.assertRaisesRegex(ValueError, "formula"):
            self.run_cli("edit", "fdn", "227", "nonfoil", "--location=-x", "--expect", expect, "-m", "Bad")

    def test_list_csv_stays_eight_columns(self):
        self.save(action="edit", original=ELVES, location="Binder",
                  row={"name": "Llanowar Elves", **ELVES, "quantity": "2", "condition": "", "language": "", "notes": ""})
        _, out, _ = self.run_cli("list")
        self.assertEqual(out.splitlines()[0], ",".join(rules.FIELDS))
        self.assertNotIn("Binder", out)


if __name__ == "__main__":
    import unittest
    unittest.main()
