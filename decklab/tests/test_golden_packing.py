"""Compatibility ignores only documented additive/default packing projections."""
import copy
import hashlib
import json
import unittest

from decklab.tests import golden_packing


def product_summary(**changes):
    return {"id": "product/box/deck", "source": "magic/products/box.csv", "read_only": True,
            "holder_sha256": "a" * 64, "card_count": 20, "kit": {"sleeves": "keep this value"}, **changes}


def picker(**changes):
    return {"tokens_sha256": None, "expect": "a" * 64,
            "product": {"stem": "box", "status_sha256": "a" * 64}, "editable": True, "written": False,
            "lines": [], "choices": [{"row": 0, "front": "Zombie", "back": "", "set": "", "number": "",
                                        "quantity": 3, "free": 1, "packed": 0}], **changes}


def physical():
    return {"available": True, "reason": None, "can_take_apart": True, "why_not": None,
            "sha256": "b" * 64, "source": "built-list", "version": "target", "card_count": 3,
            "sections": {"Deck": [{"kind": "card", "name": "Opt", "quantity": 2, "basic": False, "for": None},
                                  {"kind": "marker", "name": None, "quantity": 1, "basic": None, "for": "Forest"}]}}


def box_participant(**changes):
    rows = physical()
    text = json.dumps({"version": rows["version"], "sections": rows["sections"]}, ensure_ascii=False,
                      sort_keys=True, separators=(",", ":"))
    check = {"expect": rows["sha256"], "recipe_sha256": hashlib.sha256(text.encode()).hexdigest(),
             "checked_on": None, "editable": True, "why_not": None}
    return {"id": "casual/a", "take_apart": rows, "box_check": {**check, **changes},
            "steps": [{"need": 2, "keep": 1, "storage": 1, "missing": 0}]}


def box_art(**changes):
    return {"name": "Opt", "mana_cost": "{U}", "cmc": 1.0, "type_line": "Instant", "oracle_text": "Scry 1.",
            "colors": ["U"], "color_identity": ["U"], "roles": [], "produced_mana": [], "img": None,
            "img_small": None, "power": None, "toughness": None, "loyalty": None, "defense": None, **changes}


def ordinary_summary(**changes):
    return {"id": "casual/a", "kind": "casual", "space": "home", "read_only": False,
            "source": "casual/a", **changes}


def library_summary(**changes):
    return ordinary_summary(**{"status": "built", "versions": ["target"], "card_count": 60, "sideboard_count": 15,
                               "title": "Fixture deck", "missing": {"target": 2}, "box_check": {"checked_on": None}, **changes})


class GoldenPackingTests(unittest.TestCase):
    def test_home_checklist_receipt_is_additive_only_for_home_goldens(self):
        previous = {"decks": [], "totals": {"missing": 1}}
        current = {**previous, "space": "home", "plan_key": "a" * 64}
        sample = {"assembly": {"a": current}, "by_viewer": {"user2": {"assembly": {"a": dict(current)}}}}
        normalised = golden_packing.normalise(sample)
        self.assertEqual(normalised["assembly"]["a"], previous)
        self.assertEqual(normalised["by_viewer"], sample["by_viewer"])
        for fields in ({"space": "user2"}, {"plan_key": "unexpected"}):
            plan = {**current, **fields}
            self.assertEqual(golden_packing.normalise({"assembly": {"a": plan}})["assembly"]["a"], plan)

    def test_historical_member_refusal_maps_only_the_exact_message_for_a_home_deck(self):
        old = {"__error__": "ApiError: The shopping list, deliveries and packing plan are private."}
        sample = {"by_viewer": {"user2": {"assembly": {"casual/a": old, "user2/casual/b": dict(old),
                                                       "casual/c": {**old, "detail": "unexpected"}}}}}
        plans = golden_packing.normalise(sample)["by_viewer"]["user2"]["assembly"]
        self.assertEqual(plans["casual/a"], {"__error__": "ApiError: You can only pack decks in your own collection."})
        self.assertEqual(plans["user2/casual/b"], old)
        self.assertEqual(plans["casual/c"], {**old, "detail": "unexpected"})

    def test_library_default_date_omission_is_exact_and_preserves_metadata_scope_and_input(self):
        index = {"decks_index": {"decks": [library_summary()], "warnings": ["Keep warning"], "halves": [], "decks_revision": "keep"}}
        original = {**copy.deepcopy(index), "by_viewer": {viewer: copy.deepcopy(index) for viewer in ("matt", "user1", "(local)", "user2", "unknown")},
                    "unrelated": copy.deepcopy(index)}
        before = copy.deepcopy(original)
        result = golden_packing.normalise(original)
        self.assertEqual(original, before)
        expected = copy.deepcopy(index)
        expected["decks_index"]["decks"][0].pop("box_check")
        self.assertEqual(result["decks_index"], expected["decks_index"])
        for viewer in ("matt", "user1", "(local)"):
            self.assertEqual(result["by_viewer"][viewer], expected)
        for viewer in ("user2", "unknown"):
            self.assertEqual(result["by_viewer"][viewer], index)
        self.assertEqual(result["unrelated"], index)

    def test_library_written_dates_malformed_shapes_and_noneligible_summaries_stay_comparable(self):
        base = library_summary()
        changes = [{"box_check": value} for value in (None, [], {}, {"checked_on": "2026-10-26"}, {"checked_on": "bad"},
                                                       {"checked_on": False}, {"checked_on": None, "unexpected": "keep"})]
        changes += [{"status": value} for value in (None, "idea", "building", True)]
        changes += [{"versions": value} for value in (None, [], ["owned"], ["target", "target"], "target")]
        changes += [{"card_count": value} for value in (None, 0, -1, True, "60")]
        changes += [{"sideboard_count": value} for value in (None, -1, True, "15")]
        changes += [{"space": "user2"}, {"read_only": True}, {"id": "product/box"}, {"kind": "product"},
                    {"id": "user2/casual/a"}, {"source": "casual/other"}, {"error": None}, {"error": "Unreadable"}]
        for changed in changes:
            with self.subTest(changed=changed):
                original = {"decks_index": {"decks": [{**base, **changed}]}}
                self.assertEqual(golden_packing.normalise(original), original)

    def test_default_box_receipts_and_name_only_art_drop_only_at_exact_paths_without_mutation(self):
        base = {"assembly": {"a": {"decks": [box_participant()], "box_check_cards": {"Opt": box_art()},
                                   "cards": {"Opt": {"name": "Keep existing card metadata"}}, "totals": {"missing": 0}}},
                "deck_view": {"a@target": {"summary": ordinary_summary(), "box_checked_on": None,
                                           "owned": {"missing": 1}}}}
        original = {**base, "by_viewer": {"matt": copy.deepcopy(base)},
                    "unrelated": {"box_check": box_participant()["box_check"], "box_check_cards": {"Opt": box_art()},
                                  "box_checked_on": None}}
        before = copy.deepcopy(original)
        result = golden_packing.normalise(original)
        self.assertEqual(original, before)
        self.assertEqual(result["unrelated"], before["unrelated"])
        for mine in (result, result["by_viewer"]["matt"]):
            plan = mine["assembly"]["a"]
            self.assertEqual(plan["decks"], [{"id": "casual/a", "steps": box_participant()["steps"]}])
            self.assertNotIn("box_check_cards", plan)
            self.assertEqual(plan["cards"], base["assembly"]["a"]["cards"])
            self.assertEqual(plan["totals"], {"missing": 0})
            self.assertEqual(mine["deck_view"]["a@target"], {"summary": ordinary_summary(), "owned": {"missing": 1}})

    def test_written_nondefault_malformed_or_unbound_box_metadata_remains_visible(self):
        bad = [box_participant(checked_on="2026-10-27"), box_participant(editable=False),
               box_participant(why_not="Cannot record"), box_participant(expect="bad"),
               box_participant(expect="c" * 64), box_participant(recipe_sha256="bad"),
               box_participant(recipe_sha256="c" * 64), box_participant(unexpected="keep"),
               box_participant(resume_key=None), box_participant(resume_key="c" * 64),
               box_participant(scan=None), box_participant(scan={"available": 1}),
               box_participant(scan={"available": True, "unexpected": True}),
               box_participant(scan={"available": True, "printing_review": 1})]
        for key, value in (("available", False), ("sha256", "c" * 64), ("version", "future"),
                           ("card_count", True), ("card_count", 4), ("source", "invented"),
                           ("reason", "Cannot read"), ("sections", {"Deck": []})):
            participant = box_participant()
            participant["take_apart"][key] = value
            bad.append(participant)
        for participant in bad:
            with self.subTest(participant=participant):
                original = {"assembly": {"a": {"decks": [participant], "box_check_cards": {"Opt": box_art()}}}}
                found = golden_packing.normalise(original)["assembly"]["a"]
                self.assertEqual(found["decks"][0]["box_check"], participant["box_check"])
                self.assertEqual(found["box_check_cards"], {"Opt": box_art()})

    def test_default_box_resume_key_and_scan_flag_can_be_omitted_with_their_receipt(self):
        participant = box_participant(printings={}, scan={"available": True, "printing_review": True})
        check = participant["box_check"]
        resume = f'["{participant["id"]}",0,0,"{check["recipe_sha256"]}"]'
        check["resume_key"] = hashlib.sha256(resume.encode()).hexdigest()
        original = {"assembly": {"a": {"decks": [participant], "box_check_cards": {"Opt": box_art()}}}}
        plan = golden_packing.normalise(original)["assembly"]["a"]
        self.assertNotIn("box_check", plan["decks"][0])
        self.assertNotIn("box_check_cards", plan)

    def test_only_unrecorded_single_printing_offers_for_the_physical_box_are_additive(self):
        option = {"set": "abc", "collector_number": "1", "finish": "nonfoil", "label": "ABC 1",
                  "set_name": "", "recorded": 0, "free": 2}
        offer = {"held": 2, "recorded": 0, "options": [option]}
        for offers, additive in [({"Opt": offer}, True), ({"Opt": {**offer, "options": []}}, True),
                                 ({"Wrong card": offer}, False), ({"Opt": {**offer, "held": 1}}, False),
                                 ({"Opt": {**offer, "recorded": 1}}, False),
                                 ({"Opt": {**offer, "options": [option, option]}}, False),
                                 ({"Opt": {**offer, "options": [{**option, "recorded": 1}]}}, False)]:
            with self.subTest(offers=offers):
                participant = box_participant(printings={}, audit_printings=offers)
                actual = golden_packing.normalise({"assembly": {"a": {"decks": [participant]}}})
                self.assertEqual("box_check" not in actual["assembly"]["a"]["decks"][0], additive)

    def test_art_map_with_wrong_names_unknown_facts_or_shape_remains_comparable(self):
        for art in (None, [], {"Forest": box_art(name="Forest")}, {"Opt": None},
                    {"Opt": box_art(name="Forest")}, {"Opt": box_art(quantity=3)},
                    {"Opt": box_art(cmc=True)}, {"Opt": box_art(cmc=float("inf"))},
                    {"Opt": box_art(colors="U")}, {"Opt": box_art(faces=[])},
                    {"Opt": box_art(faces=[{"name": "Opt"}])}):
            with self.subTest(art=art):
                original = {"assembly": {"a": {"decks": [box_participant()], "box_check_cards": art}}}
                self.assertEqual(golden_packing.normalise(original)["assembly"]["a"]["box_check_cards"], art)
        original = {"assembly": {"a": {"decks": [], "box_check_cards": {}}}}
        self.assertEqual(golden_packing.normalise(original), original)

    def test_only_null_date_on_actual_ordinary_home_page_is_omitted(self):
        for value, summary in (("2026-10-27", ordinary_summary()), ("invalid", ordinary_summary()),
                               (False, ordinary_summary()), (None, ordinary_summary(space="user2")),
                               (None, ordinary_summary(read_only=True)), (None, ordinary_summary(id="product/box")),
                               (None, ordinary_summary(source="casual/other")), (None, None)):
            with self.subTest(value=value, summary=summary):
                original = {"deck_view": {"x": {"summary": summary, "box_checked_on": value}}}
                self.assertEqual(golden_packing.normalise(original), original)

    def test_exact_api_paths_drop_projections_but_preserve_allocations_counts_and_input(self):
        base = {"assembly": {"a": {"decks": [{"id": "casual/a", "take_apart": {"card_count": 3},
                                               "steps": [{"need": 4, "keep": 1, "storage": 2, "missing": 1}]}],
                                      "rows": [{"name": "Opt", "missing": 1, "held_elsewhere": [
                                          {"id": "product/box/deck", "quantity": 2, "intact_product": {"id": "box"}}]}]}},
                "deck_view": {"product/box/deck@target": {"summary": product_summary(),
                    "tokens": {"needs": [{"name": "Zombie", "state": "none"}], "packed": picker()}}}}
        original = {**base, "by_viewer": {"matt": copy.deepcopy(base)},
                    "unrelated": {"take_apart": "keep", "intact_product": "keep", "packed": picker(),
                                  "holder_sha256": "a" * 64}}
        before = copy.deepcopy(original)
        found = golden_packing.normalise(original)
        self.assertEqual(original, before)
        self.assertEqual(found["unrelated"], before["unrelated"])
        for mine in (found, found["by_viewer"]["matt"]):
            plan = mine["assembly"]["a"]
            self.assertEqual(plan["decks"], [{"id": "casual/a", "steps": [{"need": 4, "keep": 1, "storage": 2, "missing": 1}]}])
            self.assertEqual(plan["rows"], [{"name": "Opt", "missing": 1, "held_elsewhere": [{"id": "product/box/deck", "quantity": 2}]}])
            page = mine["deck_view"]["product/box/deck@target"]
            self.assertEqual(page["summary"], {k: v for k, v in product_summary().items() if k != "holder_sha256"})
            self.assertEqual(page["tokens"], {"needs": [{"name": "Zombie", "state": "none"}]})

    def test_written_nonempty_malformed_and_unrecognised_picker_data_stays_comparable(self):
        values = [picker(written=True), picker(lines=[{"text": "1 Zombie"}]), picker(error="Cannot read"),
                  picker(unexpected="keep"), picker(expect="not a hash"), picker(editable="yes"),
                  picker(product={"stem": "other", "status_sha256": "a" * 64}), picker(tokens_sha256="bad"),
                  picker(expect="b" * 64, product={"stem": "box", "status_sha256": "b" * 64})]
        for choice_change in ({"packed": 1}, {"free": 4}, {"row": True}, {"row": -1}, {"front": ""}):
            value = picker()
            value["choices"][0].update(choice_change)
            values.append(value)
        for value in values:
            with self.subTest(value=value):
                original = {"deck_view": {"x": {"summary": product_summary(), "tokens": {"packed": value}}}}
                self.assertEqual(golden_packing.normalise(original)["deck_view"]["x"]["tokens"]["packed"], value)

    def test_unrelated_or_forged_product_summaries_keep_their_receipts_and_pickers(self):
        for summary in (product_summary(id="casual/a"), product_summary(source="magic/products/other.csv"),
                        product_summary(source="magic/decks/casual/a.md"), product_summary(read_only=False),
                        product_summary(holder_sha256="bad")):
            original = {"deck_view": {"x": {"summary": summary, "tokens": {"packed": picker()}}}}
            found = golden_packing.normalise(original)["deck_view"]["x"]
            self.assertEqual(found["summary"]["holder_sha256"], summary["holder_sha256"])
            self.assertEqual(found["tokens"]["packed"], picker())
