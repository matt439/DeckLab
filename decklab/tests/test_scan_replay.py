"""Captured bytes reach the same recognition code as the web scanner without opening a collection."""

import json
import shutil
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import mock, skipUnless
from zipfile import ZipFile

from decklab.lib import scan, scan_diagnostics, scan_replay
from decklab.lib import scan_verification_replay as verification
from decklab.lib.api import collection_scan as cs
from decklab.tests import test_collection_edit as tce
from decklab.tests import test_collection_scan_api as frames


class ScanReplayTests(tce.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.box.root / "recording.json"
        self.recording = {"format": "decklab-scan-debug", "version": 1, "events": [], "samples": [], "captures": []}
        self.enterContext(mock.patch.object(cs, "OCR", return_value=frames.ELVES))
        self.enterContext(mock.patch.object(cs.scan_visual, "identify", return_value=None))
        self.enterContext(mock.patch.object(cs, "_owned_counts", side_effect=AssertionError("inventory read")))
        self.enterContext(mock.patch.object(scan, "engine_status", return_value={"engine": "test"}))

    def test_replays_the_original_burst_and_shows_the_phone_error_beside_it(self):
        capture = {"source": "Live card 1", "photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE,
                   "error": {"stage": "response", "message": "test failure"}}
        self.recording["captures"].append(capture)
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        web = self.call(cs.scan_photo, audit=True, photo=frames.PHOTO, alternate_photo=frames.ALTERNATE)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(scan_replay.main([str(self.path)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["input"]["kind"], "submitted capture")
        self.assertEqual(result["recorded"]["error"], capture["error"])
        self.assertEqual(result["replay"]["selected_frame"], web["selected_frame"])
        self.assertEqual(result["replay"]["lines"], web["lines"])
        self.assertEqual(result["replay"]["read"], web["read"])
        self.assertTrue(any(row["stage"] == "frame-result" and row["frame"] == "primary"
                            for row in result["replay"]["diagnostics"]))
        first, = result["replay"]["proposals"]
        self.assertEqual(first["collector_number"], web["proposals"][0]["collector_number"])
        self.assertEqual(first["finishes"], web["proposals"][0]["finishes"])
        self.assertNotIn("owned", first)
        self.assertNotIn("img_small", first)
        self.assertNotIn(frames.PHOTO, output.getvalue())
        self.assertEqual(self.writes, [])

    def test_denoising_is_a_replay_option_and_the_live_route_never_enables_it(self):
        self.recording["captures"] = [{"photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with mock.patch.object(cs.scan_collector_retry, "recover", wraps=cs.scan_collector_retry.recover) as recover:
            for args, expected in ((["--denoise-collector"], True), ([], False)):
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(scan_replay.main([str(self.path), *args]), 0)
                self.assertEqual(json.loads(output.getvalue()).get("denoise_collector", False), expected)
                self.assertEqual(recover.call_args.kwargs["denoise"], expected)
            self.call(cs.scan_photo, audit=True, photo=frames.PHOTO, alternate_photo=frames.ALTERNATE)
            self.assertFalse(recover.call_args.kwargs["denoise"])
            self.assertApiError(400, self.call, cs.scan_photo, audit=True, photo=frames.PHOTO, denoise_collector=True)

    def test_opt_in_printing_verification_uses_only_complete_submitted_captures(self):
        self.recording.update(version=2, captures=[
            {"photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE},
            {"photo": frames.PHOTO, "alternate_omitted_reason": "compact"},
            {"photo": frames.PHOTO, "footer": {"name": "Llanowar Elves"}},
            {"photo": frames.ALTERNATE, "photo_source": "alternate"},
            {"photo": frames.PHOTO, "recognition": {"selected_frame": "primary"}},
        ], samples=[{"photo": frames.PHOTO}])
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with (mock.patch.object(verification.scan_field_reader, "PaddleReader") as load,
              mock.patch.object(verification, "verify_capture", return_value={"edition": "fdn/227"}) as check):
            baseline = scan_replay.replay(self.recording, capture=1)
            self.assertNotIn("printing_verification", baseline)
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(scan_replay.main([str(self.path), "--verify-printing", "example.onnx"]), 0)
            checked, compact, footer, alternate_only, primary_only = json.loads(output.getvalue())["captures"]
            self.assertEqual(checked["printing_verification"], {"edition": "fdn/227"})
            self.assertEqual(checked["replay"]["read"], baseline["replay"]["read"])
            self.assertEqual(compact["printing_verification"]["reasons"], ["incomplete-burst"])
            for partial in (alternate_only, primary_only):
                self.assertEqual(partial["printing_verification"]["reasons"], ["incomplete-burst"])
            self.assertEqual(footer["printing_verification"]["reasons"], ["collector-close-up"])
            sample = scan_replay.replay(self.recording, sample=1, field_reader=load.return_value)
            self.assertEqual(sample["printing_verification"]["reasons"], ["guide-sample"])
            self.assertEqual(check.call_count, 1)
            self.assertEqual(check.call_args.args[:2], (cs._photo(frames.PHOTO)[0], cs._photo(frames.ALTERNATE)[0]))
            self.assertIs(check.call_args.args[3], load.return_value)
            self.assertEqual(load.call_count, 1)
        self.assertEqual(self.writes, [])

    def test_printing_verification_binds_original_ocr_and_artwork_to_each_exposure(self):
        def trace(frame, code):
            return [{"stage": "frame-result", "frame": frame,
                     "read": {"name": "Llanowar Elves", "name_exact": True, "numbers": ["2026"]}},
                    {"stage": "printing-panel", "frame": frame, "outcome": "read", "evidence": {"set": code}}]

        answer = {"read": {"name": "Llanowar Elves", "name_exact": True},
                  "proposals": [{"name": "Llanowar Elves", "how": "name"}],
                  "diagnostics": trace("primary", "fdn") + trace("alternate", "m19")}
        photos = [cs._photo(frame)[0] for frame in (frames.PHOTO, frames.ALTERNATE)]
        hit = {"confidence": "strong", "corners": [(0, 0), (1, 0), (1, 1), (0, 1)],
               "candidates": [{"illustration_id": "art"}]}
        with (mock.patch.object(verification.scan_set_model, "catalogue", return_value={"fdn": {}}),
              mock.patch.object(verification, "_browser_baseline", return_value=("Llanowar Elves", None)) as browser,
              mock.patch.object(verification.scan_visual, "identify", return_value=hit),
              mock.patch.object(verification.scan_visual, "card_name", return_value="Llanowar Elves"),
              mock.patch.object(verification, "observe", side_effect=lambda *a, **k: {"evidence": {}}) as observe,
              mock.patch.object(verification, "decide", return_value={"edition": None}) as decide):
            reader = object()
            self.assertIsNone(verification.verify_capture(*photos, answer, reader)["edition"])
            self.assertEqual([c.args[0] for c in observe.call_args_list], photos)
            self.assertEqual([c.kwargs["native"] for c in observe.call_args_list],
                             [{"sets": [code], "numbers": [], "conflict": False} for code in ("fdn", "m19")])
            self.assertEqual([f["evidence"]["frame"] for f in decide.call_args.args[1]], ["primary", "alternate"])
            for override, reason in (({"frame_conflict": True}, "disputed-capture"),
                                     ({"diagnostics": trace("alternate", "fdn")}, "missing-original-read")):
                result = verification.verify_capture(*photos, answer | override, reader)
                self.assertEqual(result["reasons"], [reason])
            browser.return_value = None, None
            self.assertEqual(verification.verify_capture(*photos, answer, reader)["reasons"], ["no-accepted-name"])
            self.assertEqual(decide.call_count, 1)

    @skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_printing_replay_retains_the_browser_edition_or_withholds_a_contradicted_baseline(self):
        name = "Llanowar Elves"
        read = {"name": None, "name_exact": False, "numbers": ["227"], "sets": ["FDN"]}
        answer = {"read": read, "proposals": [{"name": name, "set": "fdn", "collector_number": "227",
                   "how": "art and number", "finishes": ["nonfoil"]}],
                  "diagnostics": [{"stage": "frame-result", "frame": "primary", "read": read}]}
        evidence = {"frame_sha256": "a"*64, "visible_card": True, "fields": {}}
        paper = {("fdn", "227"): {}, ("m19", "314"): {}}
        with (mock.patch.object(verification, "observed_card",
                                return_value={"photo": b"original", "corners": None, "evidence": evidence}),
              mock.patch.object(verification.scan_set_model, "catalogue", return_value={"fdn": {}, "m19": {}}),
              mock.patch.object(verification.scan_printing_review, "paper_for", return_value=paper),
              mock.patch.object(verification.scan_planeswalker_stamp, "cached_references", return_value={})):
            checked = verification.verify_capture(b"original", None, answer, object())
            self.assertEqual(checked["accepted_name"], name)
            self.assertEqual(checked["baseline_storage_edition"], "fdn/227")
            self.assertEqual(checked["edition"], "fdn/227")
            self.assertIn("baseline-retained", checked["reasons"])
            evidence["fields"] = {"number": {"value": "314"}, "code": {"value": "m19"}}
            disputed = verification.verify_capture(b"original", None, answer, object())
            self.assertIsNone(disputed["edition"])
            self.assertEqual(disputed["reader_edition"], "m19/314")
            self.assertIn("baseline-footer-conflict", disputed["reasons"])

    def test_only_printing_verification_requires_node(self):
        self.recording["captures"] = [{"photo": frames.PHOTO}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with (mock.patch.object(verification.scan_field_reader, "PaddleReader"),
              mock.patch.object(verification.subprocess, "run", side_effect=FileNotFoundError) as node,
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err):
            self.assertEqual(scan_replay.main([str(self.path)]), 0)
            node.assert_not_called()
            self.assertEqual(scan_replay.main([str(self.path), "--verify-printing", "model.onnx"]), 1)
            self.assertIn("Install Node.js", err.getvalue())

    def test_missing_reference_reuses_original_fields_and_keeps_catalogue_sibling(self):
        ordinary, marked = ("c18", "222"), ("plst", "C18-222")
        paper = {key: {"illustration_id": "shared-art"} for key in (ordinary, marked)}
        refs = {ordinary: "ordinary.jpg", marked: "marked.jpg"}
        fields = {"frame_sha256": "a"*64, "corners": [[0, 0], [.99, 0], [.99, .99], [0, .99]],
                  "fields": {"number": {"value": "222"}, "code": {"value": "c18"}}}
        def stamp(photo, corners, *, references):
            self.assertEqual(corners, fields["corners"])
            pair = all(references.values())
            return {"field": "planeswalker_stamp", "state": "present" if pair else "unreadable",
                    "frame_sha256": fields["frame_sha256"], "supports": ["plst/C18-222"] if pair else [],
                    "excludes": ["c18/222"] if pair else []}
        with (mock.patch.object(verification.scan_field_reader, "read_fields", return_value=fields) as read,
              mock.patch.object(verification.scan_planeswalker_stamp, "cached_references",
                                side_effect=AssertionError("explicit references only")),
              mock.patch.object(verification.scan_planeswalker_stamp, "read_stamp", side_effect=stamp)):
            frame = verification.observe(b"exposure", None, object(), geometry="crop")
            masked = verification.decide("Sol Ring", [frame], {}, paper=paper, references=refs, missing_references=[marked])
            full = verification.decide("Sol Ring", [frame], {}, paper=paper, references=refs)
            self.assertIsNone(masked["edition"])
            self.assertEqual(masked["candidates"], ["c18/222", "plst/C18-222"])
            self.assertEqual(full["edition"], "plst/C18-222")
            self.assertEqual(read.call_count, 1)
            self.assertNotIn("stamp", frame["evidence"])
            self.assertNotIn("exposure", json.dumps(full["observations"]))

    def test_review_shortlist_locates_card_without_identifying_its_illustration(self):
        corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        reading = {"frame_sha256": "c"*64, "corners": corners,
                   "fields": {"code": {"value": "c19"}, "number": {"value": "165"}}}
        known = {"name": "Farseek", "illustration_id": "first"}
        other = {"name": "Another card", "illustration_id": "other"}
        mystery = {"name": None, "illustration_id": "unknown"}
        paper = {("c19", "165"): {"illustration_id": "first"}, ("alt", "165"): {"illustration_id": "second"}}
        registry = {"alt": {"footer": {"families": ["C19"]}}}
        with (mock.patch.object(verification.scan_visual, "identify") as detect,
              mock.patch.object(verification.scan_visual, "card_name", side_effect=lambda row: row["name"]),
              mock.patch.object(verification.scan_field_reader, "read_fields", side_effect=lambda *a, **kw: dict(reading))):
            for confidence, candidates, quad, visible, edition, conflict in (
                ("review", [other, known], corners, True, None, False),
                ("review", [known], corners, True, None, False),
                ("review", [other, mystery], corners, False, None, False),
                ("review", [known], None, False, None, False),
                ("strong", [other], corners, False, None, True),
                ("strong", [known], corners, True, "c19/165", False),
            ):
                with self.subTest(confidence=confidence, candidates=candidates, corners=quad):
                    detect.return_value = {"confidence": confidence, "candidates": candidates, "corners": quad}
                    frame = verification.observed_card(b"exposure", "Farseek", object(), geometry="artwork")
                    self.assertEqual(frame["evidence"]["visible_card"], visible)
                    self.assertEqual(bool(frame["evidence"].get("artwork_name_conflict")), conflict)
                    result = verification.decide("Farseek", [frame], registry, paper=paper)
                    self.assertEqual(result["edition"], edition)
                    if confidence == "review":
                        self.assertNotIn("strong_illustrations", frame["evidence"])
                        self.assertEqual(["alt/165", "c19/165"], result["candidates"])

    def test_preview_only_recording_uses_last_sample_and_allows_selecting_an_earlier_one(self):
        self.recording["samples"] = [{"ms": 10, "photo": frames.PHOTO}, {"ms": 30, "photo": frames.ALTERNATE}]
        latest = scan_replay.replay(self.recording)
        self.assertEqual(latest["input"], {"kind": "lower-resolution camera guide sample", "sample": 2, "ms": 30})
        self.assertEqual(latest["replay"]["read"]["name"], "Llanowar Elves")
        self.recording["samples"].append({"ms": 40, "background": True, "photo": frames.PHOTO})
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 2)
        for item in self.recording["samples"]:
            item["background"] = True
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 3)
        self.recording["captures"].append({"source": "Live card 1", "photo": frames.ALTERNATE})
        self.assertEqual(scan_replay.replay(self.recording, 1)["input"]["ms"], 10)
        with self.assertRaisesRegex(ValueError, "outside the recorded range"):
            scan_replay.replay(self.recording, 0)

    def test_manual_replay_uses_a_photo_showing_the_card_even_after_it_was_removed(self):
        outlined = {"corners": [[2, 2], [10, 2], [10, 14], [2, 14]]}
        self.recording["samples"] = [{"ms": 1, "background": False, "photo": frames.PHOTO, "outline_input": outlined},
                                     {"ms": 2, "background": False, "photo": frames.ALTERNATE},
                                     {"ms": 3, "background": False, "outline_input": outlined}]
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 1)
        self.assertEqual(scan_replay.replay(self.recording, 2)["input"]["sample"], 2)
        with self.assertRaisesRegex(ValueError, "Sample 3 has no guide photo"):
            scan_replay.replay(self.recording, 3)
        self.recording["samples"] = self.recording["samples"][2:]
        self.assertIsNone(scan_replay.replay(self.recording)["input"])

    def test_truncated_card_index_reports_how_to_restore_recognition(self):
        self.recording["captures"] = [{"photo": frames.PHOTO}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with mock.patch.object(scan_replay.cards, "info", side_effect=EOFError), redirect_stderr(StringIO()) as err:
            self.assertEqual(scan_replay.main([str(self.path)]), 1)
        self.assertIn("python -m decklab.lib.cards update", err.getvalue())

    def test_replays_every_submitted_card_in_order_and_can_select_one(self):
        self.recording.update(version=2, captures=[
            {"source": "Live card 1", "error": {"stage": "encode"}},
            {"source": "Live card 2", "photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE},
            {"source": "Live card 3", "images_omitted": True, "outcome": {"status": "review"}},
            {"source": "Invalid upload", "photo": "not base64"},
            {"source": "Live card 4", "photo": frames.ALTERNATE},
        ], samples=[{"ms": 700, "photo": frames.PHOTO}])
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(scan_replay.main([str(self.path)]), 0)
            batch = json.loads(output.getvalue())["captures"]
            self.assertEqual([item["recorded"]["source"] for item in batch],
                             [item["source"] for item in self.recording["captures"]])
            self.assertIsNone(batch[0]["input"])
            self.assertEqual(batch[0]["recorded"]["error"], {"stage": "encode"})
            self.assertEqual(batch[1]["replay"]["read"]["name"], "Llanowar Elves")
            self.assertIsNone(batch[2]["replay"])
            self.assertIn("image limit", batch[2]["message"])
            self.assertEqual(batch[2]["recorded"]["outcome"], {"status": "review"})
            self.assertIn("base64", batch[3]["message"])
            self.assertEqual(batch[4]["replay"]["read"]["name"], "Llanowar Elves")
            self.assertEqual(recognize.call_count, 2)
            self.assertEqual(recognize.call_args_list[0].args[:2], (cs._photo(frames.PHOTO), cs._photo(frames.ALTERNATE)))
            self.assertEqual(recognize.call_args_list[1].args[:2], (cs._photo(frames.ALTERNATE), None))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(scan_replay.main([str(self.path), "--capture", "3"]), 0)
            self.assertIn("image limit", json.loads(output.getvalue())["message"])
            self.assertEqual(recognize.call_count, 2)
            with redirect_stderr(StringIO()) as err:
                self.assertEqual(scan_replay.main([str(self.path), "--capture", "6"]), 1)
            self.assertIn("5 captures", err.getvalue())
            self.assertEqual(scan_replay.replay(self.recording, sample=1)["recorded"], {})

    def test_timeline_survives_when_neither_camera_nor_ocr_received_an_image(self):
        self.recording["events"] = [{"ms": 420, "message": "No fresh frame"}]
        self.recording["captures"].append({"error": {"stage": "encode"}})
        with mock.patch.object(cs, "recognize_capture", side_effect=AssertionError("no frame")):
            report = scan_replay.replay(self.recording)
        self.assertIsNone(report["replay"])
        self.assertEqual(report["events"], self.recording["events"])
        self.assertEqual(report["recorded"]["error"]["stage"], "encode")

    def test_stack_recording_does_not_attribute_a_later_guide_photo_to_its_only_capture(self):
        self.recording.update(version=2, events=[{"ms": 2100, "type": "camera-geometry"}],
                              captures=[{"source": "Live card 1", "error": {"stage": "encode"}}],
                              samples=[{"ms": 3000, "photo": frames.PHOTO}])
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            result = scan_replay.replay(self.recording)
            self.assertIsNone(result["replay"])
            self.assertEqual(result["recorded"]["source"], "Live card 1")
            self.assertEqual(result["events"], self.recording["events"])
            recognize.assert_not_called()
            sample = scan_replay.replay(self.recording, sample=1)
            self.assertEqual(sample["recorded"], {})
            self.assertEqual(sample["replay"]["read"]["name"], "Llanowar Elves")

    def test_rejects_unknown_versions_and_invalid_photos(self):
        self.path.write_text(json.dumps(self.recording | {"version": 3}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "version 1"):
            scan_replay.load_recording(self.path)
        self.recording["captures"].append({"photo": "not base64"})
        with self.assertRaises(cs.ApiError):
            scan_replay.replay(self.recording)

    def test_summary_reads_latest_recorded_evidence_without_running_recognition(self):
        self.recording.update(version=2, transfer="compact", duration_ms=3500, end_reason="manual",
                              events=[{"type": "instruction", "words": "Place the next card", "space": "private"}],
                              motion=[{"action": "frame", "state": "capture", "luma": "motion-pixels"}],
                              samples=[{"photo": "guide-pixels"}])
        self.recording["captures"] = [{
            "source": "Live card 1", "ms": 320, "method": "auto", "photo": frames.PHOTO,
            "alternate_omitted_reason": "compact",
            "outcome": {"status": "review", "label": "Check this copy", "storage_review": "finish_first"},
            "storage_review": "printing_check",
            "recognition": {"selected_frame": "primary", "frame_conflict": True,
                            "read": {"name": "Llanowar Elves", "name_exact": True, "sets": ["fdn"], "numbers": ["227"]},
                            "visual": {"confidence": "review", "names": ["Raise the Alarm"]},
                            "proposals": [{"name": "Llanowar Elves", "set": "fdn", "collector_number": "227",
                                           "how": "name and number", "owned": 400}],
                            "lines": ["Creature Elf Druid"], "diagnostics_abbreviated": True,
                            "diagnostics": [{"stage": "title-resolution", "outcome": "similar-title", "ms": 40,
                                             "name": "Raise the Alarm", "similarity": 0.87},
                                            {"stage": "artwork-search", "frame": "alternate", "ms": 55,
                                             "top_margin": 0.02, "candidates": [{"name": "Raise the Alarm", "score": 0.7}],
                                             "raw_payload": "private"}]},
            "shown_choices": [{"name": "Raise the Alarm"}],
            "review": [{"action": "guided-tilt", "outcome": "partial", "duration_ms": 2100,
                        "name": "Llanowar Elves", "set": "fdn", "collector_number": "227"},
                       {"action": "identified", "name": "Llanowar Elves"}],
        }, {"source": "Live card 2", "outcome": {"status": "added"}}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with (mock.patch.object(scan_diagnostics, "latest_recording", return_value=self.path) as latest,
              mock.patch.object(cs, "recognize_capture", side_effect=AssertionError("recognition ran")),
              redirect_stdout(StringIO()) as output):
            self.assertEqual(scan_replay.main(["--summary", "--capture", "1"]), 0)
        latest.assert_called_once_with()
        rendered = output.getvalue()
        for snippet in ("diagnostics (compact)", "capture 1", "Place the next card", "primary frame selected",
                        "frames disagree", "title Llanowar Elves (exact), sets fdn, numbers 227",
                        "Artwork review: Raise the Alarm", "FDN/227 [name and number]",
                        "Choices shown: Raise the Alarm", "Review: identified Llanowar Elves", "Creature Elf Druid",
                        "Guided tilt: partial | 2100 ms | Llanowar Elves FDN/227",
                        "First pass: finish choice pending (later recorded as printing check)",
                        "similar-title | 40 ms | Raise the Alarm | similarity 0.87",
                        "left out the alternate photo", "shortened this capture's recognition trace",
                        "alternate | artwork-search | 55 ms", "score 0.7", "top margin 0.02"):
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, rendered)
        for snippet in ("Live card 2", "private", "owned", "guide-pixels", "motion-pixels", frames.PHOTO):
            self.assertNotIn(snippet, rendered)
        self.assertIn("2. Live card 2", scan_replay.summarize(self.recording))
        self.assertNotIn("artwork-search", scan_replay.summarize(self.recording))
        with self.assertRaisesRegex(ValueError, "outside the recorded range"):
            scan_replay.summarize(self.recording, capture=3)

    def test_photo_export_uses_recorded_frame_and_never_overwrites(self):
        self.recording["captures"] = [{"photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE,
                                      "recognition": {"selected_frame": "alternate"}}]
        self.recording["samples"] = [{"photo": frames.PHOTO}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        original = self.path.read_bytes()
        export = self.box.root / "capture.png"
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(scan_replay.main([str(self.path), "--capture", "1", "--export-photo", str(export)]), 0)
        self.assertIn("Recorded alternate frame saved", output.getvalue())
        self.assertEqual(export.read_bytes(), cs._photo(frames.ALTERNATE)[0])
        with self.assertRaises(FileExistsError):
            scan_replay.export_photo(self.recording, export, sample=1)
        self.assertEqual(export.read_bytes(), cs._photo(frames.ALTERNATE)[0])
        self.assertEqual(self.path.read_bytes(), original)
        self.recording["captures"][0].pop("alternate_photo")
        with self.assertRaisesRegex(ValueError, "Recorded alternate frame is missing"):
            scan_replay.export_photo(self.recording, export, capture=1)
        with self.assertRaisesRegex(ValueError, "needs a .png destination"):
            scan_replay.export_photo(self.recording, export.with_suffix(".jpg"), sample=1)
        guide = export.with_name("guide.png")
        scan_replay.export_photo(self.recording, guide, sample=1)
        self.assertEqual(guide.read_bytes(), cs._photo(frames.PHOTO)[0])

    def test_replay_reports_compact_capture_and_alternate_omissions(self):
        self.recording.update(version=2, transfer="compact", captures=[
            {"images_omitted": True, "images_omitted_reason": "compact"},
            {"photo": frames.PHOTO, "alternate_omitted_reason": "compact"},
            {"photo": frames.ALTERNATE, "photo_source": "alternate", "primary_omitted_reason": "compact",
             "recognition": {"selected_frame": "alternate", "diagnostics_omitted_reason": "compact",
                             "detail_abbreviated": True}},
        ])
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            results = scan_replay.replay(self.recording)["captures"]
        self.assertIn("compact recording left out the photos", results[0]["message"])
        self.assertIn("Replaying the primary only", results[1]["input"]["message"])
        self.assertEqual(results[1]["replay"]["read"]["name"], "Llanowar Elves")
        self.assertEqual(results[2]["input"]["retained_frame"], "alternate")
        self.assertIn("Replaying the alternate only", results[2]["input"]["message"])
        self.assertEqual(recognize.call_args.args[:2], (cs._photo(frames.ALTERNATE), None))
        summary = scan_replay.summarize(self.recording, capture=3)
        for value in ("alternate photo", "left out the primary photo", "left out this capture's detailed recognition trace",
                      "shortened this capture's OCR details"):
            self.assertIn(value, summary)
        export = self.box.root / "alternate.png"
        self.assertIn("Recorded alternate frame saved", scan_replay.export_photo(self.recording, export, capture=3))
        self.assertEqual(export.read_bytes(), cs._photo(frames.ALTERNATE)[0])

    def bundle(self, recordings, assets):
        path = self.path.with_suffix(".zip")
        manifest = self.recording | {"version": 2, "transfer": "server", "captures": recordings}
        with ZipFile(path, "w") as archive:
            archive.writestr("recording.json", json.dumps(manifest))
            for name, data in assets.items():
                archive.writestr(name, data)
        return path

    def test_server_batch_analyzes_twenty_complete_captures_and_replays_a_selected_pair(self):
        captures = []
        session = "a" * 32
        primary, alternate = cs._photo(frames.PHOTO)[0], cs._photo(frames.ALTERNATE)[0]
        for number in range(1, 21):
            scan_diagnostics.stash("matt", session, number, (primary, "png"), (alternate, "png"))
            captures.append({"source": f"Live card {number}", "review": [{"action": "identified", "name": "Island"}],
                             "shown_choices": [{"name": "Mountain"}], "recognition": {"selected_frame": "alternate"}})
        self.recording.update(version=2, transfer="server", samples=[{"photo": frames.PHOTO}], captures=captures)
        identifier, with_photos = scan_diagnostics.finalize("matt", session, self.recording)
        self.assertEqual(with_photos, 20)
        path = self.box.data / "scan-diagnostics" / f"decklab-scan-debug-{identifier}.zip"
        with mock.patch.object(scan_replay, "_bundle_member", wraps=scan_replay._bundle_member) as read:
            loaded = scan_replay.load_recording(path)
            self.assertIn("20 captures", scan_replay.summarize(loaded))
            self.assertEqual([call.args[1] for call in read.call_args_list], ["recording.json"])
        output = self.box.root / "analysis"
        with (mock.patch.object(cs, "recognize_capture", side_effect=AssertionError("recognition ran")),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors):
            self.assertEqual(scan_replay.main([str(path), "--analyze", str(output)]), 0)
            self.assertEqual(scan_replay.main([str(path), "--analyze", str(output)]), 1)
        self.assertIn("Could not analyze", errors.getvalue())
        self.assertEqual(len(list(output.glob("capture-*.png"))), 40)
        self.assertEqual(len(list(output.glob("capture-*.txt"))), 20)
        self.assertEqual((output / "capture-20-primary.png").read_bytes(), primary)
        self.assertEqual((output / "capture-20-alternate.png").read_bytes(), alternate)
        self.assertEqual((output / "guide-01.png").read_bytes(), primary)
        summary = (output / "summary.txt").read_text(encoding="utf-8")
        self.assertIn("Saved 40 original photos across 20 of 20 captures", summary)
        self.assertIn("capture-20.txt", summary)
        detailed = (output / "capture-20.txt").read_text(encoding="utf-8")
        self.assertIn("Choices shown: Mountain", detailed)
        self.assertIn("Review: identified Island", detailed)
        self.assertIn("capture-20-alternate.png", detailed)
        self.assertNotIn(frames.PHOTO, summary)
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            scan_replay.replay(loaded, capture=20)
            self.assertEqual(recognize.call_args.args[:2], ((primary, "png"), (alternate, "png")))
        selected = output / "selected.png"
        scan_replay.export_photo(loaded, selected, capture=20)
        self.assertEqual(selected.read_bytes(), alternate)

    def test_batch_analysis_also_accepts_legacy_photos_and_reports_invalid_or_unavailable_ones(self):
        self.recording.update(version=2, captures=[
            {"photo": frames.ALTERNATE, "photo_source": "alternate", "recognition": {"selected_frame": "alternate"}},
            {"photo": "not a photo", "outcome": {"status": "review"}},
            {"images_omitted": True, "images_omitted_reason": "server"},
        ])
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        output = self.box.root / "analysis"
        scan_replay.write_analysis(scan_replay.load_recording(self.path), output)
        self.assertEqual((output / "capture-01-alternate.png").read_bytes(), cs._photo(frames.ALTERNATE)[0])
        self.assertIn("Primary photo could not be exported", (output / "capture-02.txt").read_text(encoding="utf-8"))
        self.assertIn("No submitted image was available on the server",
                      (output / "capture-03.txt").read_text(encoding="utf-8"))
        self.assertIn("Saved 1 original photo across 1 of 3 captures", (output / "summary.txt").read_text(encoding="utf-8"))

    def test_server_batch_rejects_missing_unsafe_and_unreferenced_photo_members(self):
        photo = cs._photo(frames.PHOTO)[0]
        for name, assets in (("../outside.png", {"../outside.png": photo}),
                             ("capture/01-primary.png", {}),
                             ("capture/01-primary.png", {"capture/01-primary.png": photo, "unreferenced.png": photo})):
            with self.subTest(name=name, assets=list(assets)):
                path = self.bundle([{"photo_file": name}], assets)
                with self.assertRaisesRegex(ValueError, "photo reference|unexpected files"):
                    scan_replay.load_recording(path)
