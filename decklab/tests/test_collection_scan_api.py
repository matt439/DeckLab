"""Exercise POST /api/collection/scan with stand-in OCR and the fixture card index.

Cover scan permissions, printing proposals, photo cleanup and collection import previews.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_collection_scan_api
"""
import base64
import json
from io import BytesIO
from unittest import mock

from decklab.lib import scan, scan_printing_footer, scan_printing_review, scan_visual
from decklab.lib.api import card_lookup
from decklab.lib.api import collection_edit as ce
from decklab.lib.api import collection_scan as cs
from decklab.lib import scan_burst, scan_image
from decklab.tests import test_collection_edit as tce

PNG = scan_image.png(["FDN EN"], scale=2)
PHOTO = base64.b64encode(PNG).decode("ascii")
ALTERNATE = base64.b64encode(scan_image.png(["C 0227"], scale=2)).decode("ascii")
ELVES = ["Llanowar Elves", "Creature — Elf Druid", "{T}: Add {G}.", "0227 C", "FDN • EN Artist", "1/1"]


class ScanApiTests(tce.CollectionEditTestCase):

    def setUp(self):
        super().setUp()
        self.read = []                  # (path, bytes, exists) of each photo the stand-in OCR read
        self.lines = list(ELVES)

        def fake_ocr(path):
            self.read.append((path, path.read_bytes(), path.exists()))
            if isinstance(self.lines, Exception):
                raise self.lines
            return self.lines
        self.enterContext(mock.patch.object(cs, "OCR", fake_ocr))
        self.visual = self.enterContext(mock.patch.object(scan_visual, "identify", return_value=None))
        self.enterContext(mock.patch.object(scan_visual, "available", return_value=False))
        self.enterContext(mock.patch.object(scan_printing_review, "available", return_value=False))
        self.enterContext(mock.patch.object(scan_printing_footer, "evidence", return_value={}))
        self.enterContext(mock.patch.object(scan_printing_review, "confirm_partial", return_value=None))

    def scan(self, space="home", profile="matt", **data):
        data.setdefault("photo", PHOTO)
        return self.call(cs.scan_photo, profile, space=space, **data)

    def test_audit_card_name_preserves_both_faces_and_imports_keep_the_printed_name(self):
        ghalta = "Ghalta, Primal Hunger"
        delver = "Delver of Secrets // Insectile Aberration"
        for lines, printed, canonical, exact in [
            ([ghalta, "R 1124", "SLD • EN"], ghalta + " // " + ghalta, ghalta, True),
            (["R 1124", "SLD • EN"], ghalta + " // " + ghalta, ghalta, False),
            (["Delver of Secrets", "C 0051", "ISD • EN"], delver, delver, True),
            (["Llanowar Elvcs"], "Llanowar Elves", "Llanowar Elves", False),
            (["Unreadable title", "Llanowar Elves"], "Llanowar Elves", "Llanowar Elves", False),
            (["?", "Llanowar Elves"], "Llanowar Elves", "Llanowar Elves", False),
        ]:
            with self.subTest(lines=lines):
                self.lines = lines
                result = self.scan()
                proposal = result["proposals"][0]
                self.assertEqual((proposal["name"], proposal["canonical_name"]), (printed, canonical))
                self.assertIs(result["read"]["name_exact"], exact)

    def test_a_photo_is_answered_with_its_printing_and_nothing_is_written(self):
        before = self.magic_files()
        answer = self.scan()
        self.assertEqual(self.magic_files(), before)
        self.assertEqual(self.writes, [])
        self.assertFalse(answer["unread"])
        self.assertEqual(answer["space"], "home")
        self.assertEqual(answer["lines"], ELVES)
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertEqual(answer["read"]["numbers"], ["227"])
        first = answer["proposals"][0]
        self.assertEqual({k: first[k] for k in ("name", "set", "collector_number", "finish", "language", "how")},
                         {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "nonfoil",
                          "language": "en", "how": "name and number"})
        self.assertEqual(first["img_small"], "/img/fdn/227/small")
        self.assertEqual(first["finishes"], ["nonfoil", "foil"])     # the pending row's finish choices
        self.assertEqual(first["owned"], 5)         # the home collection's copies of that printing and finish
        self.assertIn("Llanowar Elves, FDN 227", answer["message"])
        self.assertNotIn("condition", first)        # the person holding the card says

    def test_diagnostics_keep_both_burst_reads_and_report_the_conflict(self):
        second = ["Delver of Secrets", "C 0051", "ISD • EN"]
        before = self.magic_files()
        with mock.patch.object(cs, "OCR", side_effect=[ELVES, second]):
            answer = self.scan(alternate_photo=ALTERNATE, diagnostics=True)
        trace = answer.pop("diagnostics")
        with mock.patch.object(cs, "OCR", side_effect=[ELVES, second]):
            self.assertEqual(answer, self.scan(alternate_photo=ALTERNATE))
        self.assertTrue(answer["frame_conflict"])
        reads = [event for event in trace if event["stage"] == "frame-result"]
        self.assertEqual([(e["frame"], e["lines"]) for e in reads], [("primary", ELVES), ("alternate", second)])
        self.assertEqual([e["proposals"][0]["how"] for e in reads], ["name and number"] * 2)
        self.assertEqual(trace[-1]["outcome"], "frames-conflict")
        self.assertEqual(trace[-1]["selected_frame"], answer["selected_frame"])
        diagnostic_json = json.dumps(trace)
        for key in ('"owned"', '"img_small"', '"space"', '"profile"', '"photo"'):
            self.assertNotIn(key, diagnostic_json)
        self.assertEqual(self.magic_files(), before)
        self.assertEqual(self.writes, [])

    def test_scan_diagnostics_use_the_same_access_checks_and_are_opt_in(self):
        with self.as_("user2"):
            self.assertApiError(403, self.scan, "home", "user2", diagnostics=True)
        self.assertApiError(400, self.scan, diagnostics="true")
        self.assertEqual(self.read, [])
        self.assertNotIn("diagnostics", self.scan(diagnostics=False))

    def test_diagnostics_distinguish_a_fuzzy_title_from_an_unrelated_illustration(self):
        self.lines = ["Llanowar Elvcs"]
        self.visual.return_value = {"confidence": "review", "corners": [],
                                    "candidates": [{"name": "Ghalta, Primal Hunger", "set": "sld",
                                                    "collector_number": "1124", "layout": "reversible_card"}]}
        trace = self.scan(diagnostics=True)["diagnostics"]
        title = next(e for e in trace if e["stage"] == "title-resolution")
        art = next(e for e in trace if e["stage"] == "artwork-decision")
        self.assertEqual((title["outcome"], title["name"]), ("similar-title", "Llanowar Elves"))
        self.assertGreater(title["similarity"], .75)
        self.assertEqual((art["confidence"], art["names"]), ("review", ["Ghalta, Primal Hunger"]))

    def test_the_photo_is_kept_only_while_it_is_read(self):
        self.scan()
        (path, data, existed), = self.read
        self.assertEqual(data, PNG)
        self.assertTrue(existed)
        self.assertEqual(path.suffix, ".png")
        self.assertFalse(path.exists())
        self.assertFalse(path.parent.exists())
        jpeg = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffc0000b080020002001011100"
                             "ffda0008010100003f00d2cf20ffd9")
        self.scan(photo=base64.b64encode(jpeg).decode("ascii"))
        self.assertEqual(self.read[-1][0].suffix, ".jpg")

    def test_scan_distinguishes_disputed_marks_from_a_missing_read_on_retry(self):
        clean = self.scan()["read"]
        self.assertTrue(clean["nonfoil"])
        self.assertNotIn("foil_conflict", clean)
        self.assertNotIn("language_conflict", clean)
        self.lines = [*ELVES, "FDN ★ FR"]
        disputed = self.scan()["read"]
        self.assertIs(disputed["foil_conflict"], True)
        self.assertIs(disputed["language_conflict"], True)
        self.assertIs(disputed["foil"], False)
        self.assertNotIn("nonfoil", disputed)
        self.assertEqual(disputed["language"], "")

    def test_close_up_preserves_an_observed_dot_until_it_reads_a_star(self):
        previous = {"name": "Llanowar Elves", "number": "227", "nonfoil": True}
        for code, conflict in (("FDN", False), ("FDN • EN", False), ("FDN ★ EN", True)):
            with self.subTest(code=code):
                self.lines = [code]
                result = self.scan(audit=True, footer=previous)
                self.assertEqual(result["proposals"][0]["how"], "name and number")
                self.assertEqual(result["read"].get("nonfoil", False), not conflict)
                self.assertEqual(result["read"].get("foil_conflict", False), conflict)
                self.assertFalse(result["read"]["foil"])

    def test_owned_copies_are_the_scanning_space_s_own(self):
        with self.as_("user2"):
            answer = self.scan("user2", "user2")
        self.assertEqual(answer["space"], "user2")
        self.assertEqual(answer["proposals"][0]["owned"], 2)
        self.assertEqual(self.writes, [])

    def test_a_token_with_the_same_name_is_not_a_playing_card_proposal(self):
        self.lines = ["Llanowar Elves", "0012 T", "TTSR • EN"]
        answer = self.scan()
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertNotIn("ttsr", [proposal["set"] for proposal in answer["proposals"]])
        self.assertTrue(all(proposal["how"] == "name" for proposal in answer["proposals"]))
        self.assertIn("choose the printing", answer["message"])
        self.assertEqual(self.writes, [])

    def test_a_known_printing_still_returns_when_its_owned_count_cannot_be_read(self):
        with mock.patch.object(cs, "_read", side_effect=cs.ApiError(503, "Database unavailable", reason="database")):
            answer = self.scan()
        self.assertFalse(answer["unread"])
        first, = answer["proposals"]
        self.assertEqual((first["set"], first["collector_number"]), ("fdn", "227"))
        self.assertIsNone(first["owned"])
        self.assertEqual(self.writes, [])

    def test_old_inventory_counts_do_not_appear_in_proposals(self):
        with mock.patch("decklab.lib.inventory.pinned_stale", return_value="Database unavailable"):
            first, = self.scan()["proposals"]
        self.assertIsNone(first["owned"])

    def test_an_unknown_photo_does_not_need_to_read_inventory(self):
        self.lines = []
        with mock.patch.object(cs, "_read", side_effect=AssertionError("inventory wasn't needed")):
            self.assertEqual(self.scan()["proposals"], [])

    def test_audit_scans_do_not_rebuild_ownership_counts_for_each_card(self):
        with mock.patch.object(cs, "_owned_counts", side_effect=AssertionError("read inventory")):
            answer = self.scan(audit=True)
        self.assertIsNone(answer["proposals"][0]["owned"])
        self.assertEqual(answer["proposals"][0]["collector_number"], "227")
        self.assertApiError(400, self.scan, audit="true", contains="must be true or false")

    def test_retries_can_compare_printed_details_to_a_different_catalogue_identity(self):
        observed = scan.propose(ELVES)
        ordinary = observed["proposals"][0]
        promo = dict(ordinary, set="pfdn", collector_number="227p")
        registry = {"pfdn": {"set_type": "promo", "parent": "fdn", "footer": {"families": ["fdn"]}}}
        with mock.patch.object(cs.scan_set_model, "catalogue", return_value=registry):
            for how in ("name and number", "art and number", scan.REFERENCE_MATCH):
                answer = dict(observed, proposals=[dict(promo, how=how), ordinary])
                with self.subTest(how=how), mock.patch.object(cs, "_read_frame", return_value=(ELVES, answer)):
                    first, second = self.scan(audit=True)["proposals"]
                    self.assertEqual((first["set"], first["collector_number"]), ("pfdn", "227p"))
                    self.assertEqual((first["footer_codes"], first["footer_number"]), (["fdn"], "227"))
                    self.assertNotIn("footer_codes", second)
                    self.assertNotIn("footer_number", second)

    def test_close_up_combines_only_observed_details_for_the_known_audit_card(self):
        footer = {"name": "llanowar elves", "number": "227", "foil": True, "language": "de"}
        self.lines = ["FDN"]
        with mock.patch.object(cs.scan_art, "review_choices", side_effect=AssertionError("no illustration")), \
                mock.patch.object(cs, "_owned_counts", side_effect=AssertionError("no inventory")):
            result = self.scan(audit=True, footer=footer)
        self.assertEqual(result["lines"], ["FDN"])
        self.assertEqual(result["read"], {"name": "Llanowar Elves", "name_exact": False, "sets": ["FDN"],
                                         "numbers": ["227"], "foil": True, "language": "de"})
        p, = result["proposals"]
        self.assertEqual((p["how"], p["set"], p["collector_number"], p["finish"]),
                         ("name and number", "fdn", "227", "foil"))
        self.assertIsNone(p["owned"])
        path, _, existed = self.read[0]
        self.assertTrue(existed)
        self.assertFalse(path.parent.exists())
        self.assertFalse(self.writes)

        self.lines = ["0227"]
        result = self.scan(audit=True, footer={"name": "Llanowar Elves", "set": "fdn"})
        self.assertEqual(result["proposals"][0]["how"], "name and number")
        self.assertEqual(result["read"]["numbers"], ["227"])
        self.assertFalse(result["read"]["foil"])

    def test_close_up_leaves_incomplete_conflicting_and_unrelated_set_text_for_review(self):
        known = {"name": "Llanowar Elves"}
        for lines, previous, expected in (
                (["FDN • EN"], {}, [("fdn", "227")]),
                (["C 0227"], {}, [("fdn", "227")]),
                (["R 1124", "SLD EN"], {}, []),  # the other printing belongs to Ghalta
                (["C 0227", "FDN EN"], {"number": "999"}, [("fdn", "227")]),
                (["C 0227", "FDN EN"], {"set": "sld"}, [("fdn", "227")]),
                ([], {"set": "fdn", "number": "227"}, [])):
            with self.subTest(lines=lines, previous=previous):
                self.lines = lines
                result = self.scan(audit=True, footer=known | previous)
                self.assertEqual([(p["set"], p["collector_number"]) for p in result["proposals"]], expected)
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
                self.assertEqual(result["read"]["name"], "Llanowar Elves")

    def test_close_up_only_preserves_qualified_previous_finish_when_the_new_read_agrees(self):
        known = {"name": "Llanowar Elves", "set": "FDN", "number": "227", "language": "en", "foil": True}
        self.lines = ["C 0227", "FDN * EN"]
        self.assertNotIn("finish_confirmed", self.scan(audit=True, footer=known)["read"])
        known["finish_confirmed"] = True
        self.assertTrue(self.scan(audit=True, footer=known)["read"]["finish_confirmed"])
        for missing in ("set", "number", "language"):
            with self.subTest(missing=missing):
                partial = {key: value for key, value in known.items() if key != missing}
                read = self.scan(audit=True, footer=partial)["read"]
                self.assertTrue(read["foil"])
                self.assertNotIn("finish_confirmed", read)
        self.lines = ["C 0227", "FDN • EN"]
        read = self.scan(audit=True, footer=known)["read"]
        self.assertTrue(read["foil_conflict"])
        self.assertNotIn("finish_confirmed", read)

    def test_close_up_preserves_the_list_alternative_despite_both_footer_fields(self):
        lookup = cs.cards.printing
        reprint = dict(lookup("fdn", "227"), set="plst", collector_number="FDN-227")
        self.lines = ["FDN EN"]
        with mock.patch.object(cs.cards, "printing", side_effect=lambda code, number:
                               reprint if (code, number) == ("plst", "FDN-227") else lookup(code, number)):
            result = self.scan(audit=True, footer={"name": "Llanowar Elves", "number": "227"})
        self.assertEqual([(p["set"], p["how"]) for p in result["proposals"]],
                         [("fdn", "name and number"), ("plst", "name and number")])
        self.assertIn("reprint", result["message"])

    def test_close_up_includes_same_name_rules_variants(self):
        self.lines = ["R 0049d", "UST EN"]
        result = self.scan(audit=True, footer={"name": "Very Cryptic Command"})
        self.assertEqual([(p["collector_number"], p["how"]) for p in result["proposals"]], [("49d", "name and number")])

    def test_close_up_uses_the_unprocessed_image_for_missing_or_conflicting_text(self):
        for prepared_read, expected_how in ((["C 0227"], "name and number"), (["C 0222"], "name"),
                                            (scan.OcrUnavailable("Unreadable crop"), "name and number")):
            with self.subTest(prepared_read=prepared_read), mock.patch.object(cs, "OCR", side_effect=[
                    prepared_read, ["C 0227 fdn • en"]]) as ocr:
                result = self.scan(audit=True, footer={"name": "Llanowar Elves"})
                self.assertEqual(result["proposals"][0]["how"], expected_how)
                self.assertEqual(result["read"]["sets"], ["FDN"])
                prepared, raw = [call.args[0] for call in ocr.call_args_list]
                self.assertNotEqual(prepared, raw)
                self.assertFalse(raw.parent.exists())

    def test_close_up_obeys_audit_permissions_and_validates_prior_evidence_before_ocr(self):
        known = {"name": "Llanowar Elves"}
        with self.as_("user2"):
            self.assertApiError(403, self.scan, profile="user2", audit=True, footer={})
        self.assertApiError(400, self.scan, footer=known)
        for footer in (None, "name", {}, {"name": "unknown card"}, known | {"number": []},
                       known | {"set": "bad code"}, known | {"foil": "false"}, known | {"language": ["en"]},
                       known | {"nonfoil": "true"}, known | {"nonfoil": True, "foil": True}):
            self.assertApiError(400, self.scan, audit=True, footer=footer)
        self.assertFalse(self.read)
        with self.as_("user1"):
            self.assertTrue(self.scan(profile="user1", audit=True, footer=known)["ok"])

    def test_visual_suggestion_passes_through_as_a_choice(self):
        self.lines = ["Llanowar Elves"]
        def similar(photo, answer):
            self.assertEqual(photo, PNG)
            return [dict(answer["proposals"][-1], similar_art=True)]
        with mock.patch.object(cs.scan_art, "review_choices", side_effect=similar):
            proposal, = self.scan(audit=True)["proposals"]
        self.assertTrue(proposal["similar_art"])
        self.assertEqual(proposal["how"], "name")

    def test_card_framed_photo_reads_enlarged_footer_then_falls_back_when_needed(self):
        from PIL import Image

        with Image.new("RGB", (434, 606), "white") as frame, BytesIO() as buffer:
            frame.save(buffer, "JPEG")
            photo = base64.b64encode(buffer.getvalue()).decode("ascii")
        observed = []

        def reader(path):
            with Image.open(path) as image:
                observed.append((path, image.size))
            return ELVES

        with mock.patch.object(cs, "OCR", side_effect=reader):
            answer = self.scan(photo=photo, audit=True)
        self.assertEqual(answer["proposals"][0]["how"], "name and number")
        (path, (width, height)), = observed
        self.assertGreater(width, 434)
        self.assertGreater(width, height)
        self.assertFalse(path.exists())
        for strips, original, expected in [
                ([], ELVES, ELVES),
                (["Llanowar Elves"], [], ["Llanowar Elves"]),
                (["Llanowar Elves", "0227 C"], ELVES, ELVES),
                (["R 0227", "FDN EN"], ELVES, ELVES),
                (["Llanowar Elves"], scan.OcrUnavailable("unreadable"), ["Llanowar Elves"])]:
            with self.subTest(strips=strips, original=original), \
                    mock.patch.object(cs, "OCR", side_effect=[strips, original]) as engine:
                self.assertEqual(self.scan(photo=photo, audit=True)["lines"], expected)
                self.assertEqual(engine.call_count, 2)
        for title, expected_how in (("Llanowar Elves", "name and number"), ("Elvish Mystic", "number")):
            with self.subTest(title=title), mock.patch.object(cs, "OCR", side_effect=[["R 0227", "FDN EN"], [title]]):
                result = self.scan(photo=photo, audit=True)
                self.assertEqual(result["proposals"][0]["how"], expected_how)
                self.assertIn(title, [p["name"] for p in result["proposals"]])
        with mock.patch.object(cs, "OCR", side_effect=[["Llanowar Elves Be"], ["lv"]]):
            result = self.scan(photo=photo, audit=True)
            self.assertEqual(result["read"]["name"], "Llanowar Elves")
            self.assertFalse(result["read"]["name_exact"])
            self.assertEqual(result["proposals"][0]["how"], "name")

    def test_a_better_crop_of_a_photo_keeps_any_finish_dispute(self):
        with mock.patch.object(cs.scan_focus, "_write_strips", return_value=True), \
                mock.patch.object(cs, "OCR", side_effect=[["Llanowar Elves", "FDN ★ EN"], ELVES]):
            result = self.scan(audit=True)
        self.assertEqual(result["proposals"][0]["how"], "name and number")
        self.assertTrue(result["read"]["foil_conflict"])
        self.assertFalse(result["read"]["foil"])
        self.assertNotIn("nonfoil", result["read"])

    def test_a_crop_cannot_turn_the_set_size_into_the_collector_number(self):
        name = "Llanowar Elves"
        clipped = [name, "227 C"]
        for row, number in [('"S/ 227 C', None), (" /227 C", None), ("314 / 227 C", "314"),
                            ("227 / 227 C", "227")]:
            for frames in (([name, row], clipped), (clipped, [name, row])):
                with self.subTest(row=row, frames=frames), mock.patch.object(cs.scan_focus, "_write_strips", return_value=True), \
                        mock.patch.object(cs, "OCR", side_effect=frames):
                    result = self.scan()
                self.assertTrue(result["read"]["name_exact"])
                self.assertEqual(result["read"]["numbers"], [number] if number else [])
                self.assertEqual([p["collector_number"] for p in result["proposals"] if p["how"] == "name and number"],
                                 [number] if number else [])
        self.lines = [name, "227/", "227 C"]
        self.assertEqual(self.scan()["read"]["numbers"], ["227"])

    def test_correcting_a_set_size_keeps_disputed_marks_from_the_previous_crops(self):
        title = "Llanowar Elves"
        crops = [[title, "314 C", "FDN • EN"], [title, "314 C", "FDN ★ FR"], [title, "/314 C"]]
        with mock.patch.object(cs.scan_focus, "_write_strips", side_effect=lambda src, dest, **kw: dest.write_bytes(PNG)), \
                mock.patch.object(cs, "OCR", scan.ocr), mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                mock.patch.object(cs.scan_focus.scan_scene_text, "is_flat_label", return_value=False), \
                mock.patch.dict(scan.ENGINES, windows=mock.Mock(side_effect=crops)):
            result = self.scan()
        self.assertEqual(result["read"]["numbers"], [])
        self.assertTrue(result["read"]["foil_conflict"])
        self.assertTrue(result["read"]["language_conflict"])
        self.assertEqual(result["read"]["language"], "")

    def test_other_exposure_can_locate_a_number_after_the_slash(self):
        name = "Llanowar Elves"
        first, second = [name, "227 C"], [name, '"S/ 227 C']
        for frames in ((first, second), (second, first)):
            with self.subTest(frames=frames), mock.patch.object(cs, "OCR", side_effect=frames):
                result = self.scan(alternate_photo=ALTERNATE)
            self.assertTrue(result["frame_conflict"])
            self.assertEqual(result["agreed_name"], name)
            self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))

    def test_only_a_known_different_front_illustration_vetoes_a_number_only_edition(self):
        name = "Llanowar Elves"
        self.lines = [name, "227 C"]
        printing = cs.cards.printing
        for confidence, art, target_art, how in [
                ("strong", "shared-art", "different-art", "name"), ("review", "shared-art", "different-art", "name and number"),
                ("strong", "shared-art", "shared-art", "name and number"), ("strong", "shared-art", None, "name and number")]:
            def lookup(code, number):
                p = printing(code, number)
                return dict(p, illustration_id=target_art) if (code, number) == ("fdn", "227") else p
            self.visual.return_value = {"confidence": confidence, "corners": [], "candidates": [
                {"set": "m19", "collector_number": "314", "name": name, "layout": "normal", "face": 0, "illustration_id": art}]}
            with self.subTest(confidence=confidence, target_art=target_art), mock.patch.object(cs.cards, "printing", side_effect=lookup):
                result = self.scan()
            self.assertEqual(result["proposals"][0]["how"], how)
            self.assertTrue(result["read"]["name_exact"])
            self.assertEqual(result["read"]["numbers"], [] if how == "name" else ["227"])
            if how == "name":
                self.assertTrue(result["collector_conflict"])
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))

    def test_name_only_alternate_can_dispute_the_numbered_frames_illustration(self):
        name = "Llanowar Elves"
        numbered = ([name, "227 C"], scan.propose([name, "227 C"]))
        printing = cs.cards.printing
        def lookup(code, number):
            p = printing(code, number)
            return dict(p, illustration_id="numbered-art") if (code, number) == ("fdn", "227") else p
        with mock.patch.object(cs.cards, "printing", side_effect=lookup):
            for art, conflict in (("other-art", True), ("numbered-art", False), (None, False)):
                unnumbered = ([name], dict(scan.propose([name]), front_illustration_id=art))
                for frames in ((numbered, unnumbered), (unnumbered, numbered)):
                    with self.subTest(art=art, numbered_first=frames[0] is numbered):
                        _, result = scan_burst.choose(*frames)
                        self.assertEqual(bool(result.get("frame_conflict")), conflict)
                        if conflict:
                            self.assertEqual(result["agreed_name"], name)
                        else:
                            self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_a_whole_photo_word_needs_title_location_or_other_card_evidence(self):
        name = "Llanowar Elves"
        for localized, second_line, expected in (([], "Storage bin 1", False), ([name], "Storage bin 1", True),
                                                 (["Llanowar Elvcs"], "Storage bin 1", False),
                                                 (["Llanowar Elvcs"], cs.cards.card(name)["type_line"], True)):
            with self.subTest(localized=localized), mock.patch.object(cs, "OCR", scan.ocr), \
                    mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                    mock.patch.dict(scan.ENGINES, windows=lambda path: [name, second_line]), \
                    mock.patch.object(cs.scan_focus, "_write_strips", return_value=False), \
                    mock.patch.object(cs.scan_focus.scan_scene_text, "is_flat_label", return_value=False), \
                    mock.patch.object(cs.scan_focus, "rectified_title", return_value=localized):
                result = self.scan(audit=True)
                self.assertEqual(result["read"]["name"], "Llanowar Elves")
                self.assertEqual(result["read"]["name_exact"], expected)
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))

    def test_conflicting_whole_text_or_number_cannot_override_another_rectified_title(self):
        for lines in (["Llanowar Elves", "Storage bin 1"], ["R 0227", "FDN • EN"]):
            with self.subTest(lines=lines), mock.patch.object(cs, "OCR", scan.ocr), \
                    mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                    mock.patch.dict(scan.ENGINES, windows=lambda _: lines), \
                    mock.patch.object(cs.scan_focus, "_write_strips", return_value=False), \
                    mock.patch.object(cs.scan_focus, "rectified_title", return_value=["Elvish Mystic"]):
                result = self.scan(audit=True)
                self.assertTrue(result["name_conflict"])
                self.assertFalse(result["read"]["name_exact"])
                self.assertEqual({p["canonical_name"] for p in result["proposals"][:2]}, {"Llanowar Elves", "Elvish Mystic"})
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
                self.visual.assert_not_called()

    def test_short_name_in_nominal_crop_needs_evidence_of_a_card(self):
        printing = {"name": "Ow", "set": "ugl", "collector_number": "36", "finishes": ["nonfoil"]}
        self.enterContext(mock.patch.object(cs.cards, "resolve", side_effect=lambda s: "Ow" if s.lower() == "ow" else None))
        self.enterContext(mock.patch.object(cs.cards, "printings", return_value=[printing]))
        self.enterContext(mock.patch.object(cs, "OCR", scan.ocr))
        self.enterContext(mock.patch.object(scan, "platform_engines", return_value=("tesseract",)))
        self.enterContext(mock.patch.dict(scan.ENGINES, tesseract=lambda _: []))
        self.enterContext(mock.patch.object(cs.scan_focus.scan_tesseract_card, "focused_lines", return_value=["ow"]))
        self.enterContext(mock.patch.object(cs.scan_focus.scan_scene_text, "is_flat_label", return_value=False))
        self.enterContext(mock.patch.object(cs.scan_focus.scan_partial_title, "matches", return_value=False))
        for physical_title, expected in (([], False), (["Ow"], True)):
            with self.subTest(physical_title=physical_title), mock.patch.object(
                    cs.scan_focus, "rectified_title", return_value=physical_title):
                answer = self.scan(audit=True)
                self.assertEqual(answer["read"]["name"], "Ow")
                self.assertIs(answer["read"]["name_exact"], expected)
                self.assertEqual(answer["proposals"][0]["how"], "name")

    def test_focused_title_can_displace_a_fuzzy_guess_only_with_a_matching_literal_footer(self):
        crop = ["Unreadable first line", "Llanowar Elves"]
        for title, code, matched in (("Elvish Mystc", "FDN", True), ("Elvish Mystic", "FDN", False),
                                     ("Elvish Mystc", "FON", False)):
            whole = [title, "R 0227", code + " EN"]
            with self.subTest(title=title, code=code), mock.patch.object(cs.scan_focus, "_write_strips", return_value=True), \
                    mock.patch.object(cs, "OCR", side_effect=[crop, whole]):
                result = self.scan(audit=True)
                editions = [p for p in result["proposals"] if p["how"] in scan_burst.EDITION_MATCHES]
                self.assertEqual([(p["name"], p["set"], p["collector_number"]) for p in editions],
                                 [("Llanowar Elves", "fdn", "227")] if matched else [])

    def test_agreeing_collector_fields_keep_language_from_the_clearer_crop(self):
        whole = ["Llanowar Elves", "0227 C", "FDN"]
        for cropped, expected, conflict in ((["FDN • FR"], "fr", False), (["FDN • FR", "FDN • EN"], "", True)):
            with self.subTest(cropped=cropped), mock.patch.object(cs.scan_focus, "_write_strips", return_value=True), \
                    mock.patch.object(cs, "OCR", side_effect=[cropped, whole]):
                result = self.scan(audit=True)
            self.assertEqual(result["read"]["language"], expected)
            self.assertEqual(result["read"].get("language_conflict", False), conflict)
            self.assertEqual(result["proposals"][0]["language"], expected)

    def test_windows_retries_the_enlarged_collector_panel_if_the_set_is_missing(self):
        from PIL import Image

        with Image.new("RGB", (434, 606), "white") as frame, BytesIO() as buffer:
            frame.save(buffer, "JPEG")
            photo = base64.b64encode(buffer.getvalue()).decode("ascii")
        number_only = ["Llanowar Elves", "0227 C"]
        other_card = ["Ghalta, Primal Hunger", "R 1124", "SLD EN"]
        title = ["Llanowar Elves"]
        failure = scan.OcrUnavailable("unreadable")
        for whole, last, expected in ((title, ELVES, ELVES), (failure, ELVES, ELVES),
                                      (title, other_card, number_only), (title, failure, number_only)):
            with self.subTest(whole=whole, last=last), mock.patch.object(cs, "OCR", scan.ocr), \
                    mock.patch.object(scan, "platform_engines", return_value=("windows",)):
                reads = iter((number_only, whole, last))
                widths = []

                def windows_reader(path):
                    with Image.open(path) as image:
                        widths.append(image.width)
                    lines = next(reads)
                    if isinstance(lines, Exception):
                        raise lines
                    return lines

                with mock.patch.dict(scan.ENGINES, windows=windows_reader):
                    result = self.scan(photo=photo, audit=True)
                self.assertEqual(result["lines"], expected)
                wide, original, panel = widths
                self.assertEqual(original, 434)
                self.assertGreater(wide, panel)
                self.assertGreater(panel, original)

    def test_windows_collector_retry_disputes_an_unsupported_whole_photo_title(self):
        from PIL import Image

        with Image.new("RGB", (434, 606), "white") as image, BytesIO() as buffer:
            image.save(buffer, "JPEG")
            photo = base64.b64encode(buffer.getvalue()).decode("ascii")
        reads = iter(([], ["Llanowar Elves"], ["Elvish Mystic"]))
        with mock.patch.object(cs, "OCR", scan.ocr), \
                mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                mock.patch.dict(scan.ENGINES, windows=lambda _: next(reads)):
            result = self.scan(photo=photo, audit=True)
        self.assertTrue(result.get("name_conflict"))
        self.assertFalse(result["read"]["name_exact"])
        self.assertEqual({p["canonical_name"] for p in result["proposals"]}, {"Llanowar Elves", "Elvish Mystic"})

    def test_a_pending_card_s_other_printings_count_the_scanning_space_s_own_copies(self):
        # The pending list's "Other printings…" is the shared printing picker (GET /api/cards/printings): its copies
        # are the viewer's own space's, the one they scan into, as the scan's proposals are; never home's for a member.
        def fdn_owned():
            answer = card_lookup.printings("Llanowar Elves")
            return next(p["owned"] for p in answer["printings"] if (p["set"], p["number"], p["finish"]) == ("fdn", "227", "nonfoil"))
        with mock.patch.object(card_lookup.cards, "usd_to_aud", side_effect=RuntimeError("offline")):
            with self.as_("user2"):
                self.assertEqual(fdn_owned(), self.scan("user2", "user2")["proposals"][0]["owned"])
                self.assertEqual(fdn_owned(), 2)
            with self.as_("matt"):
                self.assertEqual(fdn_owned(), 5)
        self.assertEqual(self.writes, [])

    def test_only_the_space_s_own_people_may_scan_into_it(self):
        # Only the collector may scan into a collection. Each refusal precedes OCR.
        with self.as_("user1"):
            self.assertApiError(403, self.scan, profile="user1")
        with self.as_("user2"):
            error = self.assertApiError(403, self.scan, "home", "user2")
            self.assertEqual(error.message, "That collection isn't public.")
            self.assertApiError(403, self.scan, "user3", "user2", contains="That collection isn't public.")
            self.assertApiError(403, self.scan, "nobody", "user2", contains="That collection isn't public.")
        self.assertApiError(403, self.scan, "user2", "matt", contains="That collection isn't public.")
        with self.as_("user2"):
            self.assertApiError(403, self.scan, "user2", "user3")       # not as someone else
        self.assertEqual(self.read, [])
        self.assertEqual(self.writes, [])

    def test_second_household_profile_may_read_a_photo_only_as_an_own_space_audit(self):
        with self.as_("user1"):
            self.assertApiError(403, self.scan, profile="user1", audit=False)
            self.assertApiError(403, self.scan, "user2", "user1", audit=True)
            self.assertEqual(self.read, [])
            answer = self.scan(profile="user1", audit=True)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["space"], "home")
        self.assertEqual(answer["proposals"][0]["name"], "Llanowar Elves")
        self.assertIsNone(answer["proposals"][0]["owned"])
        self.assertEqual(self.writes, [])

    def test_an_engine_that_cant_read_is_a_plain_sentence_and_no_proposals(self):
        self.lines = scan.OcrMissing(scan.NOT_SET_UP, detail="Tesseract isn't installed.")
        answer = self.scan()
        self.assertEqual(answer["message"], scan.NOT_SET_UP)        # never the PC's detail
        self.assertTrue(answer["unread"])
        self.assertEqual((answer["proposals"], answer["read"], answer["lines"]), ([], None, []))
        self.assertTrue(answer["message"].endswith("Type the card's name instead."))
        self.assertFalse(self.read[0][0].exists())

    def test_a_long_read_keeps_the_name_and_the_bottom_line(self):
        self.lines = ["Llanowar Elves"] + [f"art {i}" for i in range(98)] + ["R 0227", "FDN • EN"]
        answer = self.scan()
        self.assertEqual(len(answer["lines"]), cs.MAX_LINES)
        self.assertEqual((answer["lines"][0], answer["lines"][-1]), ("Llanowar Elves", "FDN • EN"))
        first = answer["proposals"][0]
        self.assertEqual((first["set"], first["collector_number"], first["how"]), ("fdn", "227", "name and number"))

    def test_the_views_say_whether_this_server_can_scan(self):
        from decklab.lib.api import collection
        for available in (True, False):
            with self.subTest(available=available), \
                    mock.patch.object(scan, "engine_status", return_value={"engine": None, "available": available,
                                                                           "reason": "missing", "detail": "/private"}):
                for view in (ce.rows_view("home"), collection.collection_view(space="home")):
                    self.assertTrue(view["editable"])
                    self.assertEqual(view["scan"], {"available": available})     # no engine, path or detail
        with mock.patch.object(scan, "engine_status", side_effect=RuntimeError("broken")):
            self.assertEqual(collection.scan_flag(), {"available": True})       # the photo's answer says unread
        with mock.patch.object(collection, "editable", return_value=False), \
                mock.patch.object(scan, "engine_status", side_effect=AssertionError("checked for a reader")):
            self.assertNotIn("scan", collection.collection_view(space="home"))

    def test_model_only_server_can_scan_cards_and_offer_printing_review(self):
        from decklab.lib.api import collection
        with mock.patch.object(scan, "engine_status", return_value={"available": False}), \
                mock.patch.object(scan_visual, "available", return_value=True), \
                mock.patch.object(scan_printing_review, "available", return_value=True):
            self.assertEqual(collection.scan_flag(), {"available": True, "printing_review": True})
            self.assertEqual(collection.scan_flag(tokens_only=True), {"available": False})

    def test_illustration_recovers_a_name_without_claiming_a_printing_or_finish(self):
        self.visual.return_value = {"confidence": "strong", "corners": [[0, 0], [1, 0], [1, 1], [0, 1]],
                                    "candidates": [{"name": "Insectile Aberration", "set": "isd",
                                                    "collector_number": "51", "layout": "transform", "face": 1}]}
        for failure in ([], scan.OcrMissing(scan.NOT_SET_UP)):
            with self.subTest(failure=failure):
                self.lines = failure
                result = self.scan(audit=True)
                self.assertFalse(result["unread"])
                self.assertIsNone(result["read"]["name"])
                self.assertEqual(result["visual"]["names"], ["Delver of Secrets // Insectile Aberration"])
                self.assertEqual(set(result["visual"]), {"names", "confidence", "corners"})
                self.assertEqual(result["proposals"], [])

    def test_artwork_checks_an_unsupported_title_but_a_weak_alternative_cannot_dispute_it(self):
        self.visual.return_value = {"confidence": "review", "corners": [],
                                    "candidates": [{"name": "Ghalta, Primal Hunger", "set": "sld",
                                                    "collector_number": "1124", "layout": "reversible_card"}]}
        self.scan()
        self.visual.assert_not_called()
        self.lines = ["Llanowar Elves"]
        title = self.scan()
        self.visual.assert_called_once()
        self.assertTrue(title["read"]["name_exact"])
        self.assertNotIn("visual", title)
        self.lines = ["Llanowar Elvcs"]
        result = self.scan()
        self.assertEqual(result["proposals"][0]["name"], "Llanowar Elves")
        self.assertFalse(result["read"]["name_exact"])
        self.assertEqual(result["visual"]["names"], ["Ghalta, Primal Hunger"])

    def test_strong_art_can_locate_a_legible_title_with_no_readable_edition(self):
        self.lines = ["Llanowar Elvcs"]
        name = "Llanowar Elves"
        corners = [[.2, .15], [.8, .1], [.85, .9], [.22, .95]]
        visual = {"confidence": "strong", "names": [name], "corners": corners}
        with mock.patch.object(cs, "_illustration_choices", return_value=visual):
            for located, exact in (([name], True), (["Elvish Mystic"], False), (["Llanowar Elvcs"], False), ([], False)):
                with self.subTest(located=located), mock.patch.object(cs.scan_focus, "rectified_title", return_value=located) as lookup:
                    result = self.scan()
                    self.assertEqual(lookup.call_args.args[-1], corners)
                    self.assertEqual(result["read"]["name_exact"], exact)
                    self.assertEqual(result["visual"], visual)
                    self.assertEqual(bool(result.get("name_conflict")), located == ["Elvish Mystic"])
                    self.assertEqual({p["how"] for p in result["proposals"]}, {"name"})
                    self.assertEqual((result["read"]["sets"], result["read"]["numbers"]), ([], []))

    def test_exact_word_and_strong_unrelated_art_cannot_count_a_deck_or_settle_a_burst(self):
        self.lines = ["Elvish Mystic", "CMM • DE"]
        visual = {"confidence": "strong", "names": ["Llanowar Elves"], "corners": []}
        with mock.patch.object(cs, "_illustration_choices", return_value=visual):
            result = self.scan()
            self.assertTrue(result["name_conflict"])
            self.assertIsNone(result["read"]["name"])
            self.assertEqual(result["visual"]["names"], ["Llanowar Elves"])
            self.assertEqual({p["canonical_name"] for p in result["proposals"]}, {"Elvish Mystic"})
            self.assertEqual({p["language"] for p in result["proposals"]}, {""})
            for frames in ([self.lines, ELVES], [ELVES, self.lines]):
                with mock.patch.object(cs, "OCR", side_effect=frames):
                    burst = self.scan(alternate_photo=ALTERNATE)
                    self.assertTrue(burst["frame_conflict"])
                    self.assertNotIn("agreed_name", burst)
                    self.assertEqual({p["how"] for p in burst["proposals"]}, {"name"})
                    self.assertEqual({p["language"] for p in burst["proposals"]}, {""})

    def test_conflicting_physically_located_title_overrides_an_agreeing_footer_and_illustration(self):
        self.lines = ["C 0227", "FDN • EN"]
        visual = {"confidence": "strong", "names": ["Llanowar Elves"], "corners": [[.1,.1],[.8,.1],[.8,.9],[.1,.9]]}
        with mock.patch.object(cs, "_illustration_choices", return_value=visual), \
                mock.patch.object(cs.scan_focus, "rectified_title", return_value=["Elvish Mystic"]):
            result = self.scan()
        self.assertTrue(result["name_conflict"])
        self.assertIsNone(result["read"]["name"])
        self.assertEqual({p["how"] for p in result["proposals"]}, {"name"})

    def test_substring_disagreement_requires_fresh_full_title_from_the_pictured_card(self):
        name = "Llanowar Elves"
        original = scan.propose([name])
        fragment = dict(original, read=dict(original["read"], name="Elves"))
        conflict = cs.scan_focus._title_disagreement(original, fragment)
        numbered_fragment = dict(fragment, read=dict(fragment["read"], numbers=["314"]))
        self.assertNotIn("title_observations", cs.scan_focus._title_disagreement(original, numbered_fragment))
        corners = [[.1, .1], [.8, .1], [.8, .9], [.1, .9]]
        visual = {"confidence": "strong", "names": [name], "corners": corners}
        with mock.patch.object(cs, "_recognize_text", return_value=(["Elves", name], conflict)), \
                mock.patch.object(cs, "_illustration_choices", return_value=visual), \
                mock.patch.object(cs.scan_focus, "verified_longer_title", side_effect=[None, name]) as wider:
            self.assertTrue(self.scan()["name_conflict"])
            recovered = self.scan()
            self.assertEqual(wider.call_args.args[-3:], (corners, "Elves", name))
            self.assertEqual((recovered["read"]["name"], recovered["read"]["name_exact"]), (name, True))
            self.assertEqual((recovered["read"]["sets"], recovered["read"]["numbers"]), ([], []))
            self.assertNotIn("name_conflict", recovered)

    def test_strong_illustration_name_confirms_a_unique_literal_footer_from_a_different_edition(self):
        self.lines = ["M 0227", "FDN • EN"]
        self.visual.return_value = {"confidence": "strong", "corners": [],
                                    "candidates": [{"name": "Llanowar Elves", "set": "m19",
                                                    "collector_number": "314", "layout": "normal"}]}
        answer = self.scan(audit=True)
        self.assertIsNone(answer["read"]["name"])
        self.assertEqual(answer["visual"]["names"], ["Llanowar Elves"])
        proposal, = answer["proposals"]
        self.assertEqual((proposal["how"], proposal["set"], proposal["collector_number"]),
                         ("art and number", "fdn", "227"))
        self.assertIn("FDN 227", answer["message"])

    def test_wider_name_bar_can_recover_a_missing_word_with_art_and_literal_footer(self):
        name = "Ghalta, Primal Hunger"
        visual = {"confidence": "strong", "names": [name], "corners": [[0, 0], [1, 0], [1, 1], [0, 1]]}
        footer = ["R 1124", "SLD • EN"]
        for lines, recovered, attempted in ((footer, name, True), (footer, None, True),
                                             (["R 0124", "SLD • EN"], None, False)):
            with self.subTest(lines=lines, recovered=recovered):
                self.lines = lines
                with mock.patch.object(cs, "_illustration_choices", return_value=visual), \
                        mock.patch.object(cs.scan_focus, "rectified_title", return_value=["Primal Hunger"]), \
                        mock.patch.object(cs.scan_focus, "verified_longer_title", return_value=recovered) as wider:
                    result = self.scan(audit=True)
                self.assertEqual(wider.called, attempted)
                if attempted:
                    self.assertEqual(wider.call_args.args[-2:], ("Primal Hunger", name))
                    self.assertTrue(wider.call_args.kwargs["widen_left"])
                self.assertEqual(result["read"]["name_exact"], bool(recovered))
                if recovered:
                    self.assertEqual(result["read"]["name"], name)

    def test_illustration_cannot_confirm_uncertain_or_conflicting_footer_evidence(self):
        literal = ["M 0227", "FDN • EN"]
        for lines, confidence, names in (
                (literal, "review", ["Llanowar Elves"]),
                (literal, "strong", ["Elvish Mystic"]),
                (["Elvish Mystic", *literal], "strong", ["Llanowar Elves"]),
                (["M 0227", "FON • EN"], "strong", ["Llanowar Elves"]),
                (["M 0228", *literal], "strong", ["Llanowar Elves"]),
                (["M19 • EN", *literal], "strong", ["Llanowar Elves"])):
            with self.subTest(lines=lines, confidence=confidence, names=names), mock.patch.object(
                    cs, "_illustration_choices", return_value={"names": names, "corners": [], "confidence": confidence}):
                self.lines = lines
                self.assertNotIn("art and number", [p["how"] for p in self.scan(audit=True)["proposals"]])

        self.lines = literal
        lookup = cs.cards.printing
        reprint = dict(lookup("fdn", "227"), set="plst", collector_number="FDN-227")
        with mock.patch.object(cs.cards, "printing", side_effect=lambda code, number:
                               reprint if (code, number) == ("plst", "FDN-227") else lookup(code, number)), \
                mock.patch.object(cs, "_illustration_choices", return_value={
                    "names": ["Llanowar Elves"], "corners": [], "confidence": "strong"}):
            self.assertEqual([(p["set"], p["how"]) for p in self.scan(audit=True)["proposals"]],
                             [("fdn", "number"), ("plst", "number")])

    def test_an_illustrated_token_does_not_promote_a_playing_card_runner_up(self):
        self.lines = []
        self.visual.return_value = {"confidence": "review", "corners": [],
                                    "candidates": [{"name": "Llanowar Elves", "set": "ttsr", "collector_number": "12",
                                                    "layout": "token"}, {"name": "Llanowar Elves", "set": "fdn",
                                                                         "collector_number": "227", "layout": "normal"}]}
        result = self.scan()
        self.assertNotIn("visual", result)
        self.assertEqual(result["proposals"], [])

    def test_nothing_readable_proposes_nothing(self):
        self.lines = []
        answer = self.scan()
        self.assertFalse(answer["unread"])
        self.assertEqual(answer["proposals"], [])
        self.assertIn("type the card's name", answer["message"])

    def test_only_the_name_offers_its_printings(self):
        self.lines = ["Llanowar Elves", "Creature — Elf Druid"]
        answer = self.scan()
        self.assertTrue(answer["proposals"])
        self.assertTrue(all(p["how"] == "name" and p["name"] == "Llanowar Elves" for p in answer["proposals"]))
        self.assertIn("choose the printing", answer["message"])

    def test_burst_returns_one_result_from_the_stronger_frame_with_its_own_finish_and_lines(self):
        foil_footer = ["Llanowar Elves", "R 0227", "FDN ★ EN"]
        no_mark = ["Llanowar Elves", "R 0227", "FDN EN"]
        with mock.patch.object(cs, "OCR", side_effect=[no_mark, foil_footer]) as ocr:
            answer = self.scan(alternate_photo=ALTERNATE)
        self.assertEqual(answer["selected_frame"], "alternate")
        self.assertTrue(answer["read"]["foil"])
        self.assertEqual(answer["lines"], foil_footer)
        self.assertEqual(answer["proposals"][0]["finish"], "foil")
        self.assertEqual(ocr.call_count, 2)
        self.assertFalse(any(call.args[0].exists() for call in ocr.call_args_list))
        self.assertEqual(self.writes, [])
        with mock.patch.object(cs, "OCR", side_effect=[foil_footer, foil_footer]) as ocr:
            self.assertEqual(self.scan(alternate_photo=ALTERNATE)["selected_frame"], "primary")
            self.assertEqual(ocr.call_count, 2, "A second physical view can dispute even a clear star")
        with mock.patch.object(cs, "OCR", side_effect=[["Llanowar Elves"]]) as ocr:
            self.assertEqual(self.scan(alternate_photo=PHOTO)["selected_frame"], "primary")
            self.assertEqual(ocr.call_count, 1, "Repeating the same pixels is not independent evidence")

    def test_a_finish_needs_a_clear_printed_glyph_or_agreeing_physical_frames(self):
        def footer(separator):
            return ["Llanowar Elves", "R 0227", f"FDN {separator} EN"]

        for separator, confirmed in (("★", True), ("•", True), ("·", True), ("*", False), (".", False), ("-", False)):
            with self.subTest(single=separator):
                self.lines = footer(separator)
                self.assertIs(bool(self.scan()["read"].get("finish_confirmed")), confirmed)
        for first, second, expected in (("*", "*", False), ("*", "☆", False), ("☆", "☆", True),
                                        ("*", "", False), ("*", "•", False)):
            with self.subTest(marks=(first, second)), mock.patch.object(cs, "OCR", side_effect=[footer(first), footer(second)]):
                read = self.scan(alternate_photo=ALTERNATE)["read"]
                self.assertIs(bool(read.get("finish_confirmed")), expected)
                self.assertIs(bool(read.get("foil_conflict")), second == "•")
                if first == second == "*":
                    self.assertTrue(read["foil"], "A repeated OCR asterisk is only a tentative observation")
        self.lines = footer("*")
        self.assertNotIn("finish_confirmed", self.scan(alternate_photo=PHOTO)["read"])
        self.lines = ["Llanowar Elves", "R 0227", "FDN EN", "An ability can have a ★ in its text."]
        self.assertFalse(self.scan()["read"]["foil"])
        for separator, mark in (("★", "foil"), ("☆", "foil"), ("•", "nonfoil")):
            with self.subTest(detached=separator):
                self.lines = ["Llanowar Elves", "R 0227", "no collector text", "still no footer", f"FDN {separator} EN"]
                for photos in ({}, {"alternate_photo": ALTERNATE}):
                    read = self.scan(**photos)["read"]
                    self.assertTrue(read[mark])
                    self.assertNotIn("finish_confirmed", read)

    def test_matching_dot_shapes_on_distinct_frames_can_confirm_nonfoil(self):
        self.lines = ["Llanowar Elves", "R 0227", "FDN + EN"]
        panel = {"set": "fdn", "number": "227", "language": "en", "nonfoil": True, "finish_mark_near_number": True}
        corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
        with mock.patch.object(cs.scan_focus, "guide_corners", return_value=corners), \
                mock.patch.object(scan_printing_footer, "evidence", return_value=panel):
            first = self.scan()["read"]
            self.assertTrue(first["nonfoil"])
            self.assertNotIn("finish_confirmed", first)
            second = self.scan(alternate_photo=ALTERNATE)["read"]
            self.assertTrue(second["nonfoil"])
            self.assertTrue(second["finish_confirmed"])

    def test_measured_dot_on_a_partial_panel_needs_its_own_number_and_a_second_frame(self):
        self.lines = ["Llanowar Elves", "R 0227", "FDN EN"]
        corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
        partial = {"set": "fdn", "language": "en", "nonfoil": True, "pixel_dot": True}
        row = {"set": "fdn", "language": "en", "number": "227"}
        with mock.patch.object(cs.scan_focus, "guide_corners", return_value=corners), \
                mock.patch.object(scan_printing_footer, "evidence", return_value=partial), \
                mock.patch.object(cs.scan_capture_printing.scan_collector_rows, "recover") as recover:
            recover.return_value = row
            self.assertNotIn("finish_confirmed", self.scan()["read"])
            self.assertTrue(self.scan(alternate_photo=ALTERNATE)["read"]["finish_confirmed"])
            for other in ({}, dict(row, language="de"), dict(row, number="999")):
                with self.subTest(other=other):
                    recover.side_effect = [row, other]
                    self.assertNotIn("finish_confirmed", self.scan(alternate_photo=ALTERNATE)["read"])

    def test_visible_dot_can_resolve_an_ascii_asterisk_but_disputes_an_outlined_star(self):
        panel = {"set": "fdn", "number": "227", "language": "en", "nonfoil": True,
                 "pixel_dot": True, "finish_mark_near_number": True}
        corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
        for separator, conflict in (("*", False), ("☆", True)):
            self.lines = ["Llanowar Elves", "R 0227", f"FDN {separator} EN"]
            with self.subTest(separator=separator), mock.patch.object(cs.scan_focus, "guide_corners", return_value=corners), \
                    mock.patch.object(scan_printing_footer, "evidence", return_value=panel):
                single = self.scan()["read"]
                self.assertNotIn("finish_confirmed", single)
                both = self.scan(alternate_photo=ALTERNATE)["read"]
                self.assertEqual(bool(both.get("nonfoil")), not conflict)
                self.assertEqual(bool(both.get("finish_confirmed")), not conflict)
                self.assertEqual(bool(both.get("foil_conflict")), conflict)

    def test_burst_uses_a_matching_title_and_literal_collector_fields_from_separate_frames(self):
        name = "Llanowar Elves"
        for a, b in (([name], ["R 0227", "FDN • EN"]), ([name, "R 0227"], [name, "FDN • EN"])):
            for observations in ((a, b), (b, a)):
                with self.subTest(observations=observations), mock.patch.object(cs, "OCR", side_effect=observations):
                    result = self.scan(audit=True, alternate_photo=ALTERNATE)
                    self.assertNotIn("frame_conflict", result)
                    self.assertEqual(result["lines"], observations[result["selected_frame"] == "alternate"])
                    self.assertEqual(result["lines"][0], name)
                    self.assertTrue(result["read"]["name_exact"])
                    self.assertTrue(result["read"]["nonfoil"])
                    self.assertEqual((result["read"]["sets"], result["read"]["numbers"]), (["FDN"], ["227"]))
                    choice, = result["proposals"]
                    self.assertEqual((choice["set"], choice["collector_number"], choice["how"], choice["finish"]),
                                     ("fdn", "227", "name and number", "nonfoil"))
        self.assertFalse(self.writes)

    def test_burst_does_not_borrow_a_lone_number_or_disagreeing_footer_to_confirm_a_printing(self):
        title = ["Llanowar Elves", "FDN EN"]
        for footer in (["R 0227"], ["R 0648", "CMM • EN"], ["R 0227", "FDN EN", "M19 EN"]):
            with self.subTest(footer=footer), mock.patch.object(cs, "OCR", side_effect=[title, footer]):
                result = self.scan(audit=True, alternate_photo=ALTERNATE)
                self.assertTrue(all(p["how"] not in scan_burst.EDITION_MATCHES for p in result["proposals"]))

    def test_burst_disputed_finish_preserves_the_edition_and_requires_choosing_the_treatment(self):
        second = ["Llanowar Elves", "R 0227", "FDN ★ EN"]
        for observations in ((ELVES, second), (second, ELVES)):
            with mock.patch.object(cs, "OCR", side_effect=observations):
                answer = self.scan(audit=True, alternate_photo=ALTERNATE)
            self.assertTrue(answer["read"]["foil_conflict"])
            self.assertFalse(answer["read"]["foil"])
            self.assertFalse(answer["read"].get("nonfoil"))
            self.assertNotIn("finish_confirmed", answer["read"])
            self.assertEqual(answer["proposals"][0]["how"], "name and number")

    def test_burst_cannot_count_a_printing_when_the_other_literal_footer_identifies_a_different_copy(self):
        for footer in (["R 0648", "CMM • EN"], ["314/280 C", "M19 • EN"]):
            for observations in ((ELVES, footer), (footer, ELVES)):
                with self.subTest(observations=observations), mock.patch.object(cs, "OCR", side_effect=observations):
                    answer = self.scan(audit=True, alternate_photo=ALTERNATE)
                self.assertTrue(answer.get("frame_conflict"))
                self.assertTrue(all(p["how"] == "name" for p in answer["proposals"]))

    def test_burst_frame_failure_keeps_the_other_read_and_its_exact_visual_geometry(self):
        fail = scan.OcrUnavailable("Camera frame unreadable")
        for observations, selected in (([fail, ELVES], "alternate"), ([ELVES, fail], "primary")):
            with self.subTest(selected=selected), mock.patch.object(cs, "OCR", side_effect=observations):
                answer = self.scan(audit=True, alternate_photo=ALTERNATE)
                self.assertEqual(answer["selected_frame"], selected)
                self.assertEqual(answer["read"]["name"], "Llanowar Elves")
                self.assertTrue(all(p["owned"] is None for p in answer["proposals"]))
        visual = {"names": ["Llanowar Elves"], "confidence": "strong", "corners": [[.1, .2], [.8, .2], [.8, .9], [.1, .9]]}
        with mock.patch.object(cs, "OCR", return_value=[]), mock.patch.object(cs, "_illustration_choices", side_effect=[None, visual]):
            answer = self.scan(alternate_photo=ALTERNATE)
            self.assertEqual((answer["selected_frame"], answer["visual"]), ("alternate", visual))
        with mock.patch.object(cs, "OCR", side_effect=fail):
            answer = self.scan(alternate_photo=ALTERNATE)
            self.assertTrue(answer["unread"])
            self.assertEqual(answer["selected_frame"], "primary")

    def test_burst_uses_a_reference_confirmed_edition_and_checks_the_other_printed_field(self):
        title = ["Llanowar Elves"]
        whole = scan.propose(ELVES)
        for partial, conflict, field in (("R 0227", "M19 • EN", "sets"), ("FDN • EN", "R 0314", "numbers")):
            with self.subTest(partial=partial):
                result = scan.propose(title + [partial])
                result["proposals"] = [dict(whole["proposals"][0], how=scan.REFERENCE_MATCH)]
                frame = (title + [partial], result)
                _, selected = scan_burst.choose((title, scan.propose(title)), frame)
                self.assertEqual(selected["selected_frame"], "alternate")
                self.assertEqual(selected["read"][field], [])
                _, selected = scan_burst.choose(frame, (ELVES, whole))
                self.assertEqual(selected["selected_frame"], "alternate")
                result["read"].update(foil=True, nonfoil=False)
                unmarked = ["Llanowar Elves", "FDN EN", "R 0227"]
                _, selected = scan_burst.choose(frame, (unmarked, scan.propose(unmarked)))
                self.assertEqual(selected["selected_frame"], "primary", "This frame also established foil")
                other = title + [conflict]
                _, selected = scan_burst.choose(frame, (other, scan.propose(other)))
                self.assertTrue(selected["frame_conflict"])
                self.assertEqual(selected["agreed_name"], title[0])
                self.assertTrue(all(p["how"] == "name" for p in selected["proposals"]))

    def test_burst_keeps_the_confirmed_foil_frame_when_its_title_needed_a_spelling_correction(self):
        foil_footer = ["Llanowar Elvcs", "R 0227", "FDN ★ EN"]
        with mock.patch.object(cs, "OCR", side_effect=[["Llanowar Elves", "R 0227", "FDN EN"], foil_footer]):
            answer = self.scan(audit=True, alternate_photo=ALTERNATE)
        self.assertNotIn("frame_conflict", answer)
        self.assertEqual(answer["selected_frame"], "alternate")
        self.assertEqual(answer["lines"], foil_footer)
        self.assertTrue(answer["read"]["foil"])
        self.assertFalse(answer["read"]["name_exact"])
        printing, = answer["proposals"]
        self.assertEqual((printing["canonical_name"], printing["set"], printing["collector_number"], printing["finish"]),
                         ("Llanowar Elves", "fdn", "227", "foil"))

    def test_burst_keeps_the_literal_frame_when_only_the_other_set_code_was_misread(self):
        typo = ["Llanowar Elves", "0227 C", "FON • EN Artist"]
        for observations, selected in (([typo, ELVES], "alternate"), ([ELVES, typo], "primary")):
            with self.subTest(selected=selected), mock.patch.object(cs, "OCR", side_effect=observations):
                answer = self.scan(audit=True, alternate_photo=ALTERNATE)
                self.assertNotIn("frame_conflict", answer)
                self.assertEqual((answer["selected_frame"], answer["lines"]), (selected, ELVES))
                first, = answer["proposals"]
                self.assertEqual((first["set"], first["collector_number"], first["how"]), ("fdn", "227", "name and number"))

    def test_matching_art_and_number_can_resolve_one_unrecognized_set_spelling(self):
        name = "Llanowar Elves"
        art = {"confidence": "strong", "names": [name]}
        typo = ["C 0227", "FON EN"]
        literal = ["C 0227", "FDN • EN"]
        choices = [dict(scan.propose(ELVES)["proposals"][0], how="art and number")]
        first = dict(scan.propose(typo), proposals=choices, visual=art)
        second = dict(scan.propose(literal), proposals=choices, visual=art)
        for frames in (((typo, first), (literal, second)), ((literal, second), (typo, first))):
            lines, answer = scan_burst.choose(*frames)
            self.assertNotIn("frame_conflict", answer)
            self.assertEqual(lines, literal)
            self.assertEqual(answer["read"]["sets"], ["FDN"])
            self.assertEqual(answer["proposals"], choices)
            self.assertTrue(answer["read"]["nonfoil"])
            self.assertEqual(answer["read"].get("finish_confirmed"), second["read"].get("finish_confirmed"))

        for uncorroborated in (dict(first, visual=dict(art, confidence="review")),
                               dict(first, visual=dict(art, names=["Elvish Mystic"])),
                               dict(first, proposals=[dict(choices[0], how="number")]),
                               dict(first, read=dict(first["read"], name="Elvish Mystic"))):
            with self.subTest(uncorroborated=uncorroborated):
                self.assertTrue(scan_burst.choose((typo, uncorroborated), (literal, second))[1]["frame_conflict"])

    def test_correctable_set_spelling_cannot_override_a_second_edition_or_conflicting_fields(self):
        for number, footer in (("0227", "FON ★ EN"), ("0227", "FON • DE"), ("0314", "FON • EN")):
            first = ["Llanowar Elves", number + " C", footer]
            with self.subTest(first=first), mock.patch.object(cs, "OCR", side_effect=[first, ELVES]):
                self.assertTrue(self.scan(audit=True, alternate_photo=ALTERNATE)["frame_conflict"])
        typo = ["Llanowar Elves", "0227 C", "FON • EN"]
        with mock.patch.object(cs.cards, "has_set", return_value=True), mock.patch.object(cs, "OCR", side_effect=[typo, ELVES]):
            self.assertTrue(self.scan(audit=True, alternate_photo=ALTERNATE)["frame_conflict"])
        # The installed set registry can know a release before the local card index contains it.
        with mock.patch.object(cs.scan_set_model, "catalogue", return_value={"fon": {}}), mock.patch.object(
                cs, "OCR", side_effect=[typo, ELVES]):
            self.assertTrue(self.scan(audit=True, alternate_photo=ALTERNATE)["frame_conflict"])
        # A shared physical footer such as a List reprint can resolve to two paper editions.
        answer = scan.propose(ELVES)
        answer["proposals"].append(dict(answer["proposals"][0], set="plst", collector_number="FDN-227"))
        with mock.patch.object(cs, "_recognize", side_effect=[(typo, scan.propose(typo)), (ELVES, answer)]):
            self.assertTrue(self.scan(audit=True, alternate_photo=ALTERNATE)["frame_conflict"])

    def test_burst_resolves_an_unknown_code_only_when_the_number_has_one_physical_printing(self):
        typo = ["Llanowar Elves", "0227 C", "FDM • EN"]
        partial, exact = (typo, scan.propose(typo)), (ELVES, scan.propose(ELVES))
        self.assertTrue(all(p["how"] == "name" for p in partial[1]["proposals"]))
        for frames in ((partial, exact), (exact, partial)):
            self.assertEqual(scan_burst.choose(*frames)[0], ELVES)
        paper = scan_printing_review.paper_for("Llanowar Elves")
        for code, number in (("new", "227"), ("plst", "FDN-227"), ("pfdn", "227p")):
            with self.subTest(code=code), mock.patch.object(scan_printing_review, "paper_for", return_value={
                    **paper, (code, number): dict(paper["fdn", "227"], set=code, collector_number=number)}):
                self.assertTrue(scan_burst.choose(partial, exact)[1]["frame_conflict"])
        with mock.patch.object(cs.scan_set_model, "catalogue", return_value={"promo": {"footer": {"families": ["fdm"]}}}):
            self.assertTrue(scan_burst.choose(partial, exact)[1]["frame_conflict"])

    def test_burst_conflicting_reads_require_a_choice_in_deck_and_printing_audits(self):
        different_card = ["Elvish Mystic", "R 0648", "CMM • EN"]
        different_edition = ["Llanowar Elves", "314/280 C", "M19 • EN"]
        for second, agreed_name in ((different_card, None), (different_edition, "Llanowar Elves"),
                                   (["Llanowar Elvcs", *different_edition[1:]], None)):
            with self.subTest(second=second), mock.patch.object(cs, "OCR", side_effect=[ELVES, second]):
                answer = self.scan(audit=True, alternate_photo=ALTERNATE)
                self.assertTrue(answer["frame_conflict"])
                self.assertEqual(answer.get("agreed_name"), agreed_name)
                self.assertIn("Check the printing" if agreed_name else "two camera frames disagree", answer["message"])
                self.assertFalse(answer["read"]["name_exact"])
                self.assertEqual((answer["read"]["sets"], answer["read"]["numbers"], answer["read"]["foil"]), ([], [], False))
                self.assertTrue(all(p["how"] == "name" and p["owned"] is None for p in answer["proposals"]))
                self.assertEqual(len({(p["set"], p["collector_number"]) for p in answer["proposals"][:2]}), 2)

    def test_shared_art_suggestion_does_not_override_two_different_exact_titles(self):
        first = ["Elvish Mystic", "R 0227", "FDN • EN"]
        art = {"confidence": "strong", "names": ["Llanowar Elves"]}
        with mock.patch.object(cs, "OCR", side_effect=[first, ELVES]), \
                mock.patch.object(cs, "_illustration_choices", return_value=art):
            answer = self.scan(audit=True, alternate_photo=ALTERNATE)
        self.assertTrue(answer["frame_conflict"])
        self.assertFalse(answer["read"]["name_exact"])
        self.assertEqual({p["how"] for p in answer["proposals"]}, {"name"})

    def test_two_numbered_title_matches_can_agree_on_name_while_set_codes_conflict(self):
        name = "Llanowar Elves"
        first_lines = ["Llanowar Elvcs", "R 0227", "FDN • EN"]
        first = scan.propose(first_lines)
        self.assertFalse(first["read"]["name_exact"])
        second = dict(first, read=dict(first["read"], sets=["FON"]))
        _, review = scan_burst.choose((first_lines, first), (["FON • EN"], second))
        self.assertTrue(review["frame_conflict"])
        self.assertEqual(review["agreed_name"], name)
        self.assertEqual({p["how"] for p in review["proposals"]}, {"name"})
        second["read"]["numbers"] = ["228"]
        _, review = scan_burst.choose((first_lines, first), ([], second))
        self.assertNotIn("agreed_name", review)

    def test_burst_checks_access_both_pictures_and_closeup_exclusion_before_ocr(self):
        self.assertApiError(400, self.scan, alternate_photo="broken!")
        self.assertApiError(413, self.scan, alternate_photo="A" * (cs.accessory_upload.MAX_BASE64 + 4))
        self.assertApiError(400, self.scan, audit=True, footer={"name": "Llanowar Elves"}, alternate_photo=ALTERNATE)
        with self.as_("user2"):
            self.assertApiError(403, self.scan, profile="user2", alternate_photo="broken!")
        self.assertEqual(self.read, [])
        self.assertNotIn("selected_frame", self.scan())

    def test_what_was_read_is_bounded(self):
        self.lines = ["x" * 500] * 100
        answer = self.scan()
        self.assertEqual(len(answer["lines"]), cs.MAX_LINES)
        self.assertTrue(all(len(line) == cs.MAX_LINE for line in answer["lines"]))

    def test_bad_photos_are_refused_before_ocr(self):
        webp = b"RIFF" + (26).to_bytes(4, "little") + b"WEBPVP8L" + (10).to_bytes(4, "little") + b"\0" * 10
        for photo, status, words in (
                ("", 400, "photo must be"),
                (5, 400, "photo must be"),
                ("not base64!", 400, "isn't valid base64"),
                (base64.b64encode(b"just text").decode("ascii"), 400, "isn't a JPEG or PNG"),
                (base64.b64encode(webp).decode("ascii"), 400, "isn't a JPEG or PNG"),
                (base64.b64encode(PNG[:-12]).decode("ascii"), 400, "isn't a JPEG or PNG"),
                ("A" * (cs.accessory_upload.MAX_BASE64 + 4), 413, "more than 4 MiB")):
            with self.subTest(words=words, photo=str(photo)[:12]):
                self.assertApiError(status, self.scan, photo=photo, contains=words)
        self.assertApiError(400, self.scan, price=1, contains="Unknown key")
        self.assertApiError(400, lambda: self.call(cs.scan_photo, "matt"), contains="needs photo")
        self.assertEqual(self.read, [])

    def test_a_tiny_picture_is_refused(self):
        tiny = scan_image.png([" "], scale=1, margin=1)     # 8 by 12 pixels
        self.assertApiError(400, self.scan, photo=base64.b64encode(tiny).decode("ascii"), contains="16 to 4,000")

    def test_one_photo_at_a_time(self):
        self.assertTrue(cs._scan_lock.acquire(blocking=False))
        try:
            self.assertApiError(429, self.scan, contains="Another photo")
        finally:
            cs._scan_lock.release()
        self.assertTrue(self.scan()["ok"])

    def test_one_photo_limit_includes_the_unmarked_model_read(self):
        self.lines, names = ["Llanowar Elves"], []
        def choices(name):
            names.append(name)
            self.assertTrue(cs._scan_lock.locked())
            return []
        with mock.patch.object(scan_printing_review, "unmarked_choices", side_effect=choices):
            self.assertTrue(self.scan()["ok"])
        self.assertEqual(names, ["Llanowar Elves"])

    def test_the_lock_is_released_after_an_engine_failure(self):
        self.lines = OSError("disk full")
        self.assertApiError(500, self.scan, contains="couldn't be read on the PC")
        self.assertTrue(cs._scan_lock.acquire(blocking=False))
        cs._scan_lock.release()

    def test_a_proposal_previews_as_a_collection_columns_import(self):
        # The page's Review: each pending card as a row in the collection's own columns, condition left blank.
        first = self.scan()["proposals"][0]
        text = tce.HEADER + ",".join([first["name"], first["set"], first["collector_number"], first["finish"],
                                      "2", "", first["language"], ""]) + "\n"
        preview = self.call(ce.import_preview, "matt", space="home", filename="scan-2026-10-29.csv", text=text)
        self.assertEqual(preview["format"], "collection")
        self.assertEqual(preview["problems"], [])
        self.assertEqual(preview["adds"], {"rows": 1, "cards": 2})
        self.assertEqual(preview["rows"][0]["condition"], "")
        self.assertEqual(self.writes, [])

    def test_the_route_is_a_write_route_with_its_own_body_limit(self):
        from decklab.lib import feature_routes
        gets, posts = feature_routes.route_tables()
        self.assertNotIn(("collection", "scan"), gets)
        self.assertEqual(posts[("collection", "scan")], (cs.scan_photo, cs.MAX_BURST_BODY))
        self.assertEqual(cs.MAX_BURST_BODY, cs.MAX_SCAN_BODY + cs.accessory_upload.MAX_BASE64)
        self.assertGreater(cs.MAX_SCAN_BODY, cs.accessory_upload.MAX_BASE64)
