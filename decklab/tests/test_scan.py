"""Proposing printings from text read off a card (E7-S32's spike); no network.

The card index is built from the trimmed Scryfall fixture. The OCR engines are
faked, except one end-to-end test that runs Windows' own engine on a synthetic
bottom line (tests/scan_image.py) and skips wherever that engine isn't there.
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decklab.lib import cards, scan, scan_focus, scan_set_model
from decklab.lib import scan_image

FIXTURES = Path(__file__).parent / "fixtures"


def setUpModule():
    global _patch
    built = cards.build_index(FIXTURES / "default_cards.jsonl", FIXTURES / "oracle_tags.jsonl",
                              {"default_cards": "2026-10-02T09:05:45+00:00"}, log=lambda _: None)
    _patch = mock.patch.object(cards, "_index", cards._prepare(built))
    _patch.start()


def tearDownModule():
    _patch.stop()


def top(lines):
    answer = scan.propose(lines)
    first = answer["proposals"][0] if answer["proposals"] else None
    return answer, first and (first["set"], first["collector_number"], first["how"])


class ReadLinesTests(unittest.TestCase):
    def test_each_bottom_line_layout_gives_its_number(self):
        for line, number in [("R 0107", "107"), ("c 0012", "12"), ("0227 C", "227"),
                             ("002/274 c", "2"), ("153/259 M", "153"), ("O227 C", "227"), ("u 0l35", "135")]:
            with self.subTest(line=line):
                self.assertEqual(scan.read_lines([line])["numbers"], [number])

    def test_power_toughness_and_names_are_not_numbers(self):
        read = scan.read_lines(["2/4", "1/1", "Old Man of the Sea", "Island"])
        self.assertEqual(read["numbers"], [])
        self.assertEqual(read["names"], ["Old Man of the Sea", "Island"])

    def test_old_footer_fraction_stays_together_at_an_ocr_line_break(self):
        for lines, expected in [(["165/", "302 C"], ["165"]), (["165", "/ 302 C"], ["165"]),
                                (["165", "/", "302 C"], ["165"]), (['"S/', "302 C"], []), (["/", "302 C"], [])]:
            with self.subTest(lines=lines):
                self.assertEqual(scan.read_lines(lines)["numbers"], expected)
                self.assertIn("302", scan.fraction_rows(lines))
        self.assertEqual(scan.read_lines(["Shock", "/302 C"])["names"][0], "Shock")

    def test_short_set_sizes_need_a_rarity_and_cannot_become_collector_numbers(self):
        for lines in (["42/84 U"], ["42/", "84 U"], ["42", "/", "84 U"]):
            with self.subTest(lines=lines):
                self.assertEqual(scan.read_lines(lines)["numbers"], ["42"])
                self.assertIn("84", scan.fraction_rows(lines))
        self.assertEqual(scan.fraction_rows(["20/20", "7/7"]), {})

    def test_a_two_letter_word_cannot_supply_a_suffixed_number(self):
        for text in ("R OF 23", "OF R", "R OF"):
            with self.subTest(text=text):
                self.assertEqual(scan.read_footer(["R O723", text], set())["numbers"], ["723"])
        for text, number in (("R 0F", "0f"), ("R O72B", "72b"), ("R OI", "1"), ("R IOOa", "100a")):
            with self.subTest(text=text):
                self.assertEqual(scan.read_lines([text])["numbers"], [number])

    def test_short_joined_text_away_from_the_footer_cannot_dispute_a_clear_number(self):
        footer = ["227/300 C", "FDN:EN Artist"]
        answer, first = top(["Llanowar Elves", "U4", "a", *footer])
        self.assertEqual(answer["read"]["numbers"], ["227"])
        self.assertEqual(first, ("fdn", "227", "name and number"))
        for rival in (["U4", "FDN EN"], ["R0004"], ["R 4"]):
            with self.subTest(rival=rival):
                answer, _ = top(["Llanowar Elves", *rival, *footer])
                self.assertEqual(answer["read"]["numbers"], ["4", "227"])
                self.assertFalse(any(p["how"] == "name and number" for p in answer["proposals"]))

    def test_set_line_gives_code_language_and_a_foil_star(self):
        read = scan.read_lines(["FDN • EN Artist Name"])
        self.assertEqual((read["sets"], read["language"], read["foil"]), (["FDN"], "en", False))
        read = scan.read_lines(["DSK ★ JP Someone"])
        self.assertEqual((read["sets"], read["language"], read["foil"]), (["DSK"], "ja", True))
        self.assertEqual(scan.read_lines(["FDN EN"])["sets"], ["FDN"])   # the dot often goes unread

    def test_only_an_uncontested_centered_dot_identifies_nonfoil(self):
        for separator in ("•", "·", "", ".", "-", "+", "e", "*", "★", "**", "•."):
            with self.subTest(separator=separator):
                read = scan.read_lines([f"FDN {separator} EN"])
                self.assertEqual(read["nonfoil"], separator in ("•", "·"))
        disputed = scan.read_lines(["FDN • EN", "FDN ★ EN"])
        self.assertTrue(disputed["foil_conflict"])
        self.assertFalse(disputed["nonfoil"])

    def test_rules_text_in_capitals_is_not_a_set_line(self):
        read = scan.read_lines(["LORD OF THE PIT", "Mentor (Whenever t • creature attacks"])
        self.assertEqual(read["sets"], [])

    def test_ocr_can_join_or_split_the_number_and_set_rows(self):
        for lines in (["C0227 FDN • EN"], ["FDN • EN C 0227"], ["C", "0227", "FDN", "EN"],
                      ["0227", "C", "F DN • EN"], ["227", "FDN •", "EN Artist"], ["227 FDN • EN"]):
            with self.subTest(lines=lines):
                read = scan.read_lines(lines)
                self.assertEqual((read["sets"], read["numbers"], read["language"]), (["FDN"], ["227"], "en"))
        self.assertEqual(scan.read_lines(["C 17 • EN Artist"])["numbers"], [])
        self.assertEqual(scan.read_lines(["C 17 • EN Artist"])["sets"], ["C17"])
        self.assertEqual(scan.read_lines(["100 damage", "FDN • EN"])["numbers"], [])
        self.assertEqual(scan.read_lines(["Rules text", "227"])["numbers"], [])

    def test_old_card_number_in_the_copyright_line(self):
        for footer in ("© 1993-2010 Wizards of the Coast LLC 67/249", "199322007 Wizards ofthe Coast, 67 249"):
            with self.subTest(footer=footer):
                self.assertEqual(scan.read_lines([footer])["numbers"], ["67"])
        self.assertEqual(scan.read_lines(["Create 3 100/100 creatures"])["numbers"], [])

    def test_noisy_tesseract_separators_and_doubled_rarity(self):
        for line, code in (("FDN «EN JOHAN GRENIER", "FDN"), ("MKM-+EN Artist", "MKM"),
                           ("NEO*+EN", "NEO")):
            read = scan.read_lines(["Cc 0544", line])
            self.assertEqual((read["sets"], read["numbers"], read["foil"]), ([code], ["544"], False))


class ProposeTests(unittest.TestCase):
    def test_closeup_returns_the_entire_exact_footer_family_before_finish_review(self):
        keys = [(f"s{i}", "5") for i in range(scan.MAX_NAME_ONLY + 2)]
        rows = {key: {"name": "One Card", "set": key[0], "collector_number": key[1]}
                for key in keys}
        with mock.patch.object(cards, "named_printing_keys", return_value=keys), \
                mock.patch.object(cards, "printing", side_effect=lambda *key: rows.get(key)), \
                mock.patch.object(scan_set_model, "catalogue", return_value={}), \
                mock.patch.object(scan_set_model, "footer_identity", return_value=(("fdn",), "5")):
            all_matches = scan.propose_footer(["C 0005", "FDN • EN"], "One Card", {})
            partial = scan.propose_footer(["FDN • EN"], "One Card", {})
        self.assertEqual([p["set"] for p in all_matches["proposals"]], [code for code, _ in keys])
        self.assertTrue(all(p["how"] == "name and number" for p in all_matches["proposals"]))
        self.assertEqual(len(partial["proposals"]), scan.MAX_NAME_ONLY)
        self.assertTrue(all(p["how"] == "name" for p in partial["proposals"]))

    def test_named_card_with_a_verified_promo_word_and_no_literal_paper_set(self):
        registry = {"m19": {"footer": {"families": ["prm"], "general_families": [],
                                        "printing_families": {"314": ["prm"]}}}}
        with mock.patch.object(scan_set_model, "catalogue", return_value=registry):
            answer, first = top(["Llanowar Elves", "R 0314", "PRM • EN"])
            self.assertEqual(first, ("m19", "314", "name and number"))
            self.assertFalse(any(p["how"] == "name and number" for p in
                                 scan.propose(["Llanowar Elves", "R 0227", "PRM • EN"])["proposals"]))

    def test_language_can_be_lost_when_title_code_and_number_still_agree(self):
        for footer in (["C 0227", "Artist name", "FDN"], ["C 0227", "FDN •Unreadable"],
                       ["C 0227", "FDN N Artist"], ["C 0227", "FDN v Artist"]):
            answer, first = top(["Llanowar Elves", *footer])
            self.assertEqual(answer["read"]["sets"], ["FDN"])
            self.assertEqual(answer["read"]["language"], "")
            self.assertFalse(answer["read"]["foil"] or answer["read"].get("nonfoil"))
            self.assertEqual(first, ("fdn", "227", "name and number"))
        self.assertEqual(top(["Llanowar Elves", "C 0227", "BADER"])[0]["read"]["sets"], [])
        self.assertEqual(top(["BADER", "C 0227", "FDN"])[0]["read"]["sets"], [])
        for footer in (["C 0227", "Copyright", "FDN N Artist"], ["C 0227", "M19 v Artist"],
                       ["C 0227", "FDN Artist"], ["C 0227 Text", "FDN N Artist"]):
            self.assertEqual(top(["Llanowar Elves", *footer])[0]["read"]["sets"], [], footer)

    def test_a_numbered_printing_can_confirm_its_title_despite_an_ocr_artifact(self):
        for title in ("Llanowar Elves Le", "Llanowar Elves Elves 3.) 3@"):
            with mock.patch.object(cards, "close_names", side_effect=AssertionError("footer and whole name agree")):
                answer, first = top(["o>", title, "C 0227", "FDN • EN"])
            self.assertEqual(first, ("fdn", "227", "name and number"))
            self.assertFalse(answer["read"]["name_exact"])
            self.assertFalse(answer["read"]["name_direct"])
        answer, first = top(["Elvish Mystic", "Llanowar Elves Le", "C 0227", "FDN • EN"])
        self.assertEqual(first, ("fdn", "227", "number"))
        self.assertEqual(answer["read"]["name"], "Elvish Mystic")
        for lines in (["Elvish Mystic"], ["?", "Elvish Mystic"], ["Elvish Mystic {G}"]):
            self.assertTrue(scan.propose(lines)["read"]["name_direct"])

    def test_the_list_reprints_and_their_original_share_the_printed_footer(self):
        printing = cards.printing
        reprint = {**printing("fdn", "227"), "set": "plst", "collector_number": "FDN-227"}
        def lookup(code, number):
            return reprint if (code, number) == ("plst", "FDN-227") else printing(code, number)
        with mock.patch.object(cards, "printing", side_effect=lookup):
            for lines in (["C 0227", "FDN • EN"], ["C 0227"]):
                answer, _ = top(["Llanowar Elves", *lines])
                same_footer = [(p["set"], p["collector_number"]) for p in answer["proposals"] if p["how"] == "name and number"]
                self.assertEqual(same_footer, [("fdn", "227"), ("plst", "FDN-227")])
                self.assertIn("The List", answer["message"])

    def test_mana_symbols_beside_the_title_do_not_need_fuzzy_matching(self):
        with mock.patch.object(cards, "close_names", side_effect=AssertionError("expected an exact title")):
            answer, first = top(["Llanowar Elves {G}", "R0227 FDN • EN"])
        self.assertTrue(answer["read"]["name_exact"])
        self.assertEqual(first, ("fdn", "227", "name and number"))

    def test_a_set_without_the_number_ranks_all_its_printings_for_review(self):
        printings = [{"name": "Llanowar Elves", "set": code, "collector_number": str(i)}
                     for i, code in enumerate(["abc"] * (scan.MAX_NAME_ONLY + 1) + ["fdn", "fdn"])]
        with mock.patch.object(cards, "printings", return_value=printings):
            answer, _ = top(["Llanowar Elves", "FDN • EN"])
        self.assertEqual([p["set"] for p in answer["proposals"][:2]], ["fdn", "fdn"])
        self.assertTrue(all(p["how"] == "name" for p in answer["proposals"]))

    def test_copyright_year_ranks_equal_numbers_without_choosing_the_set(self):
        printings = [{"name": "Llanowar Elves", "set": code, "collector_number": "314", "released_at": date}
                     for code, date in (("abc", "2019-01-01"), ("m19", "2018-07-13"))]
        with mock.patch.object(cards, "printings", return_value=printings):
            answer, first = top(["Llanowar Elves", "© 1993-2018 Wizards of the Coast, 314/280"])
        self.assertEqual(first, ("m19", "314", "name and number"))
        self.assertEqual([p["how"] for p in answer["proposals"]], ["name and number", "name and number"])

    def test_name_and_bottom_line_agree(self):
        answer, first = top(["Llanowar Elves", "Creature — Elf Druid", "{T}: Add {G}.", "0227 c",
                             "FDN • EN Artist", "1/1"])
        self.assertEqual(first, ("fdn", "227", "name and number"))
        self.assertEqual(answer["proposals"][0]["finish"], "nonfoil")
        self.assertEqual(answer["proposals"][0]["language"], "en")
        self.assertEqual(len(answer["proposals"]), 1)
        self.assertIn("Llanowar Elves, FDN 227", answer["message"])

    def test_a_foil_star_suggests_foil_only_where_the_printing_has_one(self):
        answer, _ = top(["Llanowar Elves", "R 0227", "FDN ★ EN"])
        self.assertEqual(answer["proposals"][0]["finish"], "foil")
        answer, _ = top(["Llanowar Elves", "314/280 C", "M19 ★ EN"])
        self.assertEqual(answer["proposals"][0]["finish"], "nonfoil")    # m19 314 is non-foil only

    def test_ocr_confusions_in_the_set_code_are_tried(self):
        self.assertEqual(top(["R 0227", "FON EN"])[1], ("fdn", "227", "number"))
        self.assertEqual(top(["Llanowar Elves", "314/280 C", "MI9 • EN"])[1], ("m19", "314", "name and number"))

    def test_a_known_code_or_printed_alias_cannot_be_corrected_into_another_edition(self):
        for index_has_code, registry in ((True, {}), (False, {"prm": {"footer": {"families": ["fon"]}}})):
            with self.subTest(index_has_code=index_has_code), mock.patch.object(cards, "has_set", return_value=index_has_code), \
                    mock.patch.object(scan_set_model, "catalogue", return_value=registry):
                answer, first = top(["Llanowar Elves", "R 0227", "FON • EN"])
                self.assertEqual(answer["read"]["sets"], ["FON"])
                self.assertEqual(first, ("fdn", "227", "name"))

    def test_a_misread_name_is_matched_closely(self):
        self.assertEqual(top(["Llanowar Elvcs", "0227 C", "FDN • EN"])[1], ("fdn", "227", "name and number"))

    def test_numbered_title_accepts_leading_border_punctuation_without_overriding_exact_title(self):
        answer, first = top(["SS", "(Llanowar Elves", "C 0227", "FDN • EN"])
        self.assertEqual(first, ("fdn", "227", "name and number"))
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertFalse(answer["read"]["name_exact"])
        self.assertFalse(answer["read"]["name_direct"])

        competing, first = top(["Elvish Mystic", "(Llanowar Elves", "C 0227", "FDN • EN"])
        self.assertEqual(competing["read"]["name"], "Elvish Mystic")
        self.assertTrue(competing["read"]["name_exact"])
        self.assertEqual(first, ("fdn", "227", "number"))

    def test_close_names_skips_short_noise_first_line_but_not_word_fragments(self):
        answer, first = top(["SS", "(Llanowar Elvcs"])
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertEqual(first[2], "name")
        self.assertFalse(answer["read"]["name_exact"])

        rejected, first = top(["tart", "Llanowar Elvcs"])
        self.assertIsNone(rejected["read"]["name"])
        self.assertIsNone(first)

    def test_a_collector_number_suffix_read_in_capitals_still_matches(self):
        self.assertEqual(top(["Very Cryptic Command", "R 0049A", "UST • EN"])[1],
                         ("ust", "49a", "name and number"))

    def test_a_number_naming_another_card_is_flagged(self):
        answer, first = top(["Elvish Mystic", "0227 C", "FDN • EN"])
        self.assertEqual(first, ("fdn", "227", "number"))
        self.assertIn(("cmm", "648", "name"),
                      [(p["set"], p["collector_number"], p["how"]) for p in answer["proposals"]])
        self.assertIn("check it's this card", answer["message"])

    def test_without_a_set_code_the_name_and_number_still_pick_a_printing(self):
        self.assertEqual(top(["Llanowar Elves", "314/280 C"])[1], ("m19", "314", "name and number"))

    def test_name_and_number_do_not_override_a_conflicting_set_code(self):
        answer, first = top(["Llanowar Elves", "0314 C", "FDN • EN"])
        self.assertEqual(first, ("m19", "314", "name"))
        self.assertIn("choose the printing", answer["message"])
        self.assertFalse(any(p["how"] == "name and number" for p in answer["proposals"]))

    def test_number_only_cannot_confirm_a_name_inferred_from_a_later_line(self):
        answer, first = top(["Unreadable title", "Llanowar Elves", "314/280 C"])
        self.assertFalse(answer["read"]["name_exact"])
        self.assertEqual(first, ("m19", "314", "name"))

    def test_overlapping_set_code_variants_do_not_duplicate_a_printing(self):
        answer, first = top(["Llanowar Elves", "0227 C", "FON • EN", "FDN • EN"])
        self.assertEqual(first, ("fdn", "227", "name and number"))
        self.assertEqual(len(answer["proposals"]), 1)

    def test_disagreeing_collector_fields_require_a_printing_choice_even_with_an_exact_title(self):
        for footer in (["C 0227", "FDN • EN", "M19 • EN"], ["C 0227", "C 0314", "FDN • EN"]):
            with self.subTest(footer=footer):
                answer, _ = top(["Llanowar Elves", *footer])
                self.assertTrue(answer["read"]["name_exact"])
                self.assertIn(("fdn", "227"), [(p["set"], p["collector_number"]) for p in answer["proposals"]])
                self.assertFalse(any(p["how"] == "name and number" for p in answer["proposals"]))

    def test_reprints_sharing_the_number_read_are_not_taken_as_certain(self):
        printings = [{"name": "Llanowar Elves", "set": set_code, "collector_number": "314", "finishes": ["nonfoil"]}
                     for set_code in ("aaa", "bbb")]
        with mock.patch.object(cards, "printings", return_value=printings):
            answer, first = top(["Llanowar Elves", "314/280 C"])
        self.assertEqual(first, ("aaa", "314", "name and number"))
        self.assertEqual([p["how"] for p in answer["proposals"]], ["name and number", "name and number"])
        self.assertIn("more than one printing has that number", answer["message"])

    def test_an_old_card_gives_its_name_and_every_paper_printing(self):
        answer, first = top(["Llanowar Elves", "Creature — Elf Druid", "Illus. Someone"])
        self.assertEqual(first[2], "name")
        found = {(p["set"], p["collector_number"]) for p in answer["proposals"]}
        self.assertIn(("fdn", "227"), found)
        self.assertNotIn(("ttsr", "12"), found)        # the token printing isn't the card
        self.assertIn("choose the printing", answer["message"])

    def test_a_keyword_lower_down_is_not_taken_for_the_name(self):
        answer, _ = top(["Legendary Creaturg — Cat Warlock", "Vigilance", "Wrath of God"])
        self.assertIsNone(answer["read"]["name"])

    def test_nothing_readable_says_to_type_the_name(self):
        answer, first = top(["", "& 2024 Wizards of the Coast"])
        self.assertIsNone(first)
        self.assertIn("type the card's name", answer["message"])
        answer, _ = top(["R 0999", "FDN • EN"])
        self.assertIn("names no printing", answer["message"])


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.photo = Path(self.folder.name) / "card.png"
        self.photo.write_bytes(scan_image.png(["R 0227", "FDN EN"]))

    def test_windows_worker_receives_the_photo_and_timeout(self):
        with mock.patch.object(scan, "_powershell", return_value="powershell.exe"), \
                mock.patch.object(scan.scan_windows.worker, "read", return_value=["R 0227", "FDN EN"]) as read:
            self.assertEqual(scan.windows_ocr(self.photo), ["R 0227", "FDN EN"])
        read.assert_called_once_with("powershell.exe", self.photo, scan.OCR_TIMEOUT)

    def test_windows_worker_failure_uses_the_normal_ocr_fallback(self):
        with mock.patch.object(scan, "_powershell", return_value="powershell.exe"), \
                mock.patch.object(scan.scan_windows.worker, "read",
                                  side_effect=scan.scan_windows.WorkerError("Reading the photo took too long.")):
            with self.assertRaisesRegex(scan.OcrUnavailable, "too long"):
                scan.windows_ocr(self.photo)

    @unittest.skipUnless(sys.platform == "win32", "Windows' OCR engine is only on Windows")
    def test_windows_engine_says_plainly_that_a_file_isnt_a_picture(self):
        not_a_picture = Path(self.folder.name) / "notes.jpg"
        not_a_picture.write_text("not a picture\n", encoding="utf-8")
        with self.assertRaises(scan.OcrUnavailable) as caught:
            scan.windows_ocr(not_a_picture)
        message = str(caught.exception)
        if "no OCR language installed" in message:
            self.skipTest("Windows OCR has no language here")
        self.assertIn("isn't a picture Windows can open", message)
        self.assertNotIn("<", message)

    def test_auto_names_every_engine_missing(self):
        # One fixed sentence for the page wherever no engine is here; what's missing is the PC's detail.
        for platform, detail in (("win32", "Windows' OCR engine is only on Windows. Tesseract isn't installed."),
                                 ("linux", "Tesseract isn't installed.")):
            with self.subTest(platform=platform), mock.patch.object(scan, "sys", SimpleNamespace(platform=platform)), \
                    mock.patch.object(scan, "_powershell", return_value=None), \
                    mock.patch.object(scan.shutil, "which", return_value=None):
                with self.assertRaises(scan.OcrMissing) as caught:
                    scan.ocr(self.photo)
                self.assertEqual(str(caught.exception), scan.NOT_SET_UP)
                self.assertEqual(caught.exception.detail, detail)
        self.assertNotIn("Windows", scan.NOT_SET_UP)
        self.assertIn("Type the card's name", scan.NOT_SET_UP)
        with self.assertRaisesRegex(scan.OcrUnavailable, "No photo"):
            scan.ocr(Path(self.folder.name) / "missing.jpg")

    def test_command_prints_proposals_from_text_and_reports_a_failed_photo(self):
        text = Path(self.folder.name) / "lines.txt"
        text.write_text("Llanowar Elves\nR 0227\nFDN • EN\n", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(scan.main(["--text", str(text), "--json"]), 0)
        answer = json.loads(out.getvalue())[0]
        self.assertEqual(answer["proposals"][0]["set"], "fdn")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(scan, "ocr", side_effect=scan.OcrUnavailable("Tesseract isn't installed.")), \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(scan.main([str(self.photo)]), 1)
        self.assertIn("Tesseract isn't installed.", out.getvalue())

    @unittest.skipUnless(sys.platform == "win32", "Windows' OCR engine is only on Windows")
    def test_windows_engine_reads_a_synthetic_bottom_line(self):
        try:
            lines = scan.windows_ocr(self.photo)
        except scan.OcrUnavailable as e:
            self.skipTest(f"Windows OCR isn't usable here: {e}")
        self.assertEqual(top(lines)[1][:2], ("fdn", "227"))
        # Windows' decoder can retain a file handle even after stream.Dispose(). The worker
        # stays alive between scans; the caller must immediately be able to replace the photo.
        self.photo.write_bytes(b"")

    def test_truncated_bracket_number_is_not_parsed_as_a_collector_number(self):
        self.assertEqual(scan.read_lines(["R 068)", "FDN • EN"])["numbers"], [])
        self.assertEqual(scan.read_lines(["068) R", "FDN • EN"])["numbers"], [])
        self.assertEqual(scan.read_lines(["R 0681", "FDN • EN"])["numbers"], ["681"])

    def test_footer_only_tie_prefers_focused_crop_and_keeps_rectified_title_conflict(self):
        lookup = cards.printing
        lookup_card = cards.printing_card
        truncated = {"name": "Elvish Mystic", "set": "fdn", "collector_number": "2",
                     "set_name": "Foundations", "finishes": ["nonfoil"], "games": ["paper"]}
        card_obj = lookup_card("cmm", "648")
        with mock.patch.object(cards, "printing", side_effect=lambda c, n:
                               truncated if (c.lower(), n) == ("fdn", "2") else lookup(c, n)), \
                mock.patch.object(cards, "printing_card", side_effect=lambda c, n:
                                  card_obj if (c.lower(), n) == ("fdn", "2") else lookup_card(c, n)), \
                mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                mock.patch.object(scan_focus, "_write_strips",
                                  side_effect=lambda src, dest, collector_panel=False: (
                                      bool(dest.write_bytes(src.read_bytes())) if not collector_panel else False)), \
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False):
            for located, conflict in (([], False), (["Elvish Mystic"], True)):
                with self.subTest(located=located), \
                        mock.patch.dict(scan.ENGINES, windows=mock.Mock(side_effect=[["R 0227", "FDN EN"], ["R 02", "FDN EN"]])), \
                        mock.patch.object(scan_focus, "rectified_title", return_value=located):
                    _, answer = scan_focus.read_card(self.photo, scan.ocr, list)
                if conflict:
                    self.assertTrue(answer.get("name_conflict"))
                else:
                    self.assertFalse(answer.get("name_conflict"))
                    self.assertEqual((answer["proposals"][0]["set"], answer["proposals"][0]["collector_number"]),
                                     ("fdn", "227"))

    def test_interleaved_two_row_footer_extracts_printing_without_synthesizing_finish(self):
        cases = (
            ("SPM R 0166 EN he KEVIN GLINT", ["SPM"], ["166"], "en"),
            ("R SPM 0166 +EN Artist", ["SPM"], ["166"], "en"),
            ("U FDN 0250 EN Artist", ["FDN"], ["250"], "en"),
        )
        for line, sets, numbers, lang in cases:
            with self.subTest(line=line):
                read = scan.read_lines([line])
                self.assertEqual((read["sets"], read["numbers"], read["language"]), (sets, numbers, lang))
                self.assertFalse(read["foil"])
                self.assertFalse(read["nonfoil"])
        for rejected in ("SPM R 0166 XX Artist", "SPM R 16 EN Artist", "2025 R 0166 EN Artist", "R 2025 0166 EN Artist"):
            with self.subTest(rejected=rejected):
                self.assertEqual(list(scan._footer_lines([rejected])), [rejected])
                read = scan.read_lines([rejected])
                self.assertNotIn("SPM", read["sets"])
                self.assertNotIn("2025", read["sets"])

    def test_disputed_footer_tolerates_single_char_unknown_set_noise_only(self):
        with mock.patch.object(scan, "known_set_code", side_effect=lambda code, _reg=None: code in {"dsc", "fdn", "m19"}):
            self.assertFalse(scan._disputed_footer({"numbers": ["253"], "sets": ["DSC", "DEC"]}))
            self.assertTrue(scan._disputed_footer({"numbers": ["253"], "sets": ["FDN", "M19"]}))
            self.assertTrue(scan._disputed_footer({"numbers": ["253"], "sets": ["DSC", "XYZ"]}))
            self.assertTrue(scan._disputed_footer({"numbers": ["253"], "sets": ["DEC", "DBC"]}))

    def test_disputed_footer_blocks_numbered_title_and_footer_only_crop_tie_break(self):
        disputed = scan.read_lines(["(Llanowar Elves", "R 0227", "FDN *EN", "VELEN ES ULLUCECU"])
        self.assertIsNone(scan._numbered_title(disputed))
        with mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                mock.patch.object(scan_focus, "_write_strips",
                                  side_effect=lambda src, dest, collector_panel=False: (
                                      bool(dest.write_bytes(src.read_bytes())) if not collector_panel else False)), \
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False), \
                mock.patch.object(scan_focus, "rectified_title", return_value=[]), \
                mock.patch.dict(scan.ENGINES, windows=mock.Mock(side_effect=[
                    ["R 0227", "FDN *EN", "VELEN ES ULLUCECU"],
                    ["R 0227", "FDN EN"],
                ])):
            _, answer = scan_focus.read_card(self.photo, scan.ocr, list)
        self.assertEqual(answer["read"]["sets"], ["FDN"])
        self.assertEqual(answer["read"]["language"], "en")
        self.assertFalse(answer["read"].get("foil"))
        self.assertFalse(answer["read"].get("language_conflict"))

    def test_rules_text_and_lone_letter_artifacts_do_not_yield_unanchored_collector_numbers(self):
        for noisy in ("i R RIERYLUK vast", "4 m As type. this creature enters, choose acreature",
                      "m4 to its other types.", "1/1 C", "type get +1/+1.", "1 C", "R 1 get +1/+1"):
            with self.subTest(noisy=noisy):
                self.assertEqual(scan.read_lines([noisy])["numbers"], [])
        self.assertEqual(scan.read_lines(["1 C", "FDN • EN"])["numbers"], ["1"])
        self.assertEqual(scan.read_lines(["R 4"])["numbers"], ["4"])
        self.assertEqual(scan.read_lines(["C 17 • EN Artist"])["sets"], ["C17"])

    def test_two_char_set_code_requires_separator_mark(self):
        read = scan.read_lines(["Foundry Inspector", "LL IT", "0385", "CMM «EN Me JASON A. ENGLE"])
        self.assertEqual((read["sets"], read["numbers"], read["language"]), (["CMM"], ["385"], "en"))
        self.assertFalse(read.get("language_conflict"))
        self.assertEqual(scan.read_lines(["IS IT"])["sets"], [])
        self.assertEqual(scan.read_lines(["XY • EN"])["sets"], ["XY"])

    def test_numbered_title_with_one_char_set_noise_cleans_read_sets(self):
        with mock.patch.object(scan, "known_set_code", side_effect=lambda code, _reg=None: code in {"fdn", "m19"}):
            answer, first = top(["(Llanowar Elves", "C 0227", "FDN • EN", "FZN • EN"])
            self.assertEqual(first, ("fdn", "227", "name and number"))
            self.assertEqual(answer["read"]["sets"], ["FDN"])
            self.assertFalse(answer["read"]["name_exact"])
            for rival in ("M19 • EN", "XYZ • EN"):
                with self.subTest(rival=rival):
                    disputed, _ = top(["(Llanowar Elves", "C 0227", "FDN • EN", rival])
                    self.assertEqual(len(disputed["read"]["sets"]), 2)
                    self.assertFalse(any(p["how"] == "name and number" for p in disputed["proposals"]))

    def test_unlocalized_short_whole_ocr_noise_replaced_by_corroborated_rectified_title(self):
        real_resolve = cards.resolve
        real_printings = cards.printings
        x_printing = {"name": "X", "set": "ust", "collector_number": "137", "finishes": ["nonfoil"], "games": ["paper"]}
        with mock.patch.object(cards, "resolve", side_effect=lambda s: "X" if s.strip().lower() == "x" else real_resolve(s)), \
                mock.patch.object(cards, "printings", side_effect=lambda n: [x_printing] if n == "X" else real_printings(n)), \
                mock.patch.object(scan, "platform_engines", return_value=("windows",)), \
                mock.patch.object(scan_focus, "_write_strips", return_value=False), \
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False), \
                mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elves"]):
            with mock.patch.dict(scan.ENGINES, windows=mock.Mock(return_value=["x", "WS", "R 0227", "FDN • EN"])):
                _, answer = scan_focus.read_card(self.photo, scan.ocr, list)
            self.assertFalse(answer.get("name_conflict"))
            self.assertEqual(answer["read"]["name"], "Llanowar Elves")
            self.assertTrue(answer["read"]["name_exact"])
            self.assertEqual((answer["proposals"][0]["set"], answer["proposals"][0]["collector_number"],
                              answer["proposals"][0]["how"]), ("fdn", "227", "name and number"))

            # Real >2-char title conflicts and conflicting footers remain name_conflict.
            for lines in (["Elvish Mystic", "Storage bin 1"], ["x", "R 0648", "CMM • EN"]):
                with self.subTest(lines=lines), \
                        mock.patch.dict(scan.ENGINES, windows=mock.Mock(return_value=lines)):
                    _, conflict = scan_focus.read_card(self.photo, scan.ocr, list)
                self.assertTrue(conflict.get("name_conflict"))

    def test_close_names_caches_noisy_lookups_is_bounded_and_invalidates_on_reload(self):
        import difflib

        cards._index.close_cache.clear()
        real_match = difflib.get_close_matches
        with mock.patch.object(difflib, "get_close_matches", wraps=real_match) as spy:
            first = cards.close_names("Llanowar Elvcs")
            second = cards.close_names("  llanowar elvcs  ")
            self.assertEqual(first, ["Llanowar Elves"])
            self.assertEqual(second, ["Llanowar Elves"])
            self.assertEqual(spy.call_count, 1)
            first.append("Mutated")
            self.assertEqual(cards.close_names("Llanowar Elvcs"), ["Llanowar Elves"])
            self.assertEqual(spy.call_count, 1)
            cards.close_names("Llanowar Elvcs", paper_only=False)
            self.assertEqual(spy.call_count, 2)

        with mock.patch.object(cards, "_CLOSE_CACHE_MAX", 2):
            cards._index.close_cache.clear()
            cards.close_names("Llanowar Elvcs")
            cards.close_names("Delver of Secrts")
            cards.close_names("Ghalta Primal Hung")
            self.assertLessEqual(len(cards._index.close_cache), 2)

        # Replacing the loaded index cleanly invalidates prior cached entries.
        fresh = cards._prepare({
            "cards": {"Fresh Test Card": {"name": "Fresh Test Card", "paper": True, "printings": []}},
            "aliases": {}, "printings": {}, "source_dates": {},
        })
        with mock.patch.object(cards, "_index", fresh):
            self.assertEqual(cards.close_names("Llanowar Elvcs"), [])
            self.assertEqual(cards.close_names("Fresh Test Crd"), ["Fresh Test Card"])


if __name__ == "__main__":
    unittest.main()
