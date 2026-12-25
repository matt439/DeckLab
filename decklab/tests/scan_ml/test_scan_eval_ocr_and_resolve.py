"""Offline unit tests for scan.eval OCR engines, line parsing, tokens, and set_resolve."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from decklab.lib.scan.eval import ocr, ocr_engines, ocr_lines, ocr_tokens, set_resolve, windows


def _tsv(rows):
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    return "\n".join([header, *rows])


def _tsv_word(text, left=0, top=0, width=40, height=20, conf=90, *, page=1, block=1, par=1, line=1, num=1):
    return f"5\t{page}\t{block}\t{par}\t{line}\t{num}\t{left}\t{top}\t{width}\t{height}\t{conf}\t{text}"


class OcrLinesTests(unittest.TestCase):
    def test_clean_normalizes_nfkc_and_whitespace(self):
        self.assertEqual(ocr_lines._clean("  ＦＤＮ\t •\n EN  "), "FDN • EN")
        self.assertEqual(ocr_lines._clean(123), "123")
        self.assertEqual(ocr_lines._clean("   \t "), "")

    def test_number_fixes_ocr_confusions_and_filters_noise(self):
        self.assertEqual(ocr_lines._number("0042"), "42")
        self.assertEqual(ocr_lines._number("000"), "0")
        self.assertEqual(ocr_lines._number("O1l|A"), "111a")
        self.assertEqual(ocr_lines._number("QD00"), "0")
        self.assertEqual(ocr_lines._number("1a"), "1a")
        self.assertEqual(ocr_lines._number("O"), "0")
        self.assertIsNone(ocr_lines._number("abc"))
        self.assertIsNone(ocr_lines._number("OF"))
        self.assertIsNone(ocr_lines._number("IF"))

    def test_footer_lines_reassembles_split_codes_fractions_and_interleaved_rows(self):
        self.assertEqual(list(ocr_lines._footer_lines(["", "  ", "F DN • EN"])), ["FDN • EN"])
        self.assertEqual(list(ocr_lines._footer_lines(["M 21 • EN"])), ["M21 • EN"])
        # Four-letter split stays separate (only combined length 3 merges).
        self.assertEqual(list(ocr_lines._footer_lines(["AB CD • EN"])), ["AB CD • EN"])

        self.assertEqual(list(ocr_lines._footer_lines(["FDN R 0107 • EN"])), ["R 0107", "FDN EN"])
        self.assertEqual(list(ocr_lines._footer_lines(["R FDN 0107 • EN"])), ["R 0107", "FDN EN"])
        # Unknown language or non-alpha code is left untouched.
        self.assertEqual(list(ocr_lines._footer_lines(["FDN R 0107 • ZZ"])), ["FDN R 0107 • ZZ"])
        self.assertEqual(list(ocr_lines._footer_lines(["123 R 0107 • EN"])), ["123 R 0107 • EN"])

        self.assertEqual(list(ocr_lines._footer_lines(["002/", "274 C"])), ["002/274 C"])
        self.assertEqual(list(ocr_lines._footer_lines(["002", "/274 C"])), ["002/274 C"])
        self.assertEqual(list(ocr_lines._footer_lines(["002", "/", "274 C"])), ["002/274 C"])
        self.assertEqual(list(ocr_lines._footer_lines(["foo/", "bar"])), ["foo/", "bar"])

        self.assertEqual(list(ocr_lines._footer_lines(["FDN •", "EN"])), ["FDN • EN"])
        self.assertEqual(list(ocr_lines._footer_lines(["R", "0107"])), ["R 0107"])
        self.assertEqual(list(ocr_lines._footer_lines(["0107", "R"])), ["0107 R"])

    def test_fraction_rows_groups_by_normalized_total_after_slash(self):
        rows = ocr_lines.fraction_rows(["002/", "274 C", "02/274 C", "005", "/", "123 U", "Lightning Bolt"])
        self.assertEqual(rows, {"274": ["002/274 C", "02/274 C"], "123": ["005/123 U"]})

    def test_collector_prefix_handles_set_line_rarity_first_and_number_first(self):
        self.assertEqual(ocr_lines._collector_prefix("C17 • EN"), (None, "C17 • EN"))
        self.assertEqual(ocr_lines._collector_prefix("R 0107 FDN • EN"), ("107", "FDN • EN"))
        self.assertEqual(ocr_lines._collector_prefix("R0107"), ("107", ""))
        self.assertEqual(ocr_lines._collector_prefix("CC 0107"), ("107", ""))
        self.assertEqual(ocr_lines._collector_prefix("002/274 C"), ("2", ""))
        self.assertEqual(ocr_lines._collector_prefix("002/274"), ("2", ""))
        self.assertEqual(ocr_lines._collector_prefix("0227 C FDN • EN"), ("227", "FDN • EN"))
        # Power/toughness noise and lone non-digit letters are rejected.
        self.assertEqual(ocr_lines._collector_prefix("1/1 C"), (None, "1/1 C"))
        self.assertEqual(ocr_lines._collector_prefix("i R Artist"), (None, "i R Artist"))
        self.assertEqual(ocr_lines._collector_prefix("Lightning Bolt"), (None, "Lightning Bolt"))

    def test_unlocated_short_number_requires_adjacent_set_line(self):
        self.assertFalse(ocr_lines._unlocated_short_number(["FDN • EN"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["Lightning Bolt"], 0))
        self.assertTrue(ocr_lines._unlocated_short_number(["U4"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["U4", "FDN • EN"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["U4 FDN • EN"], 0))
        self.assertTrue(ocr_lines._unlocated_short_number(["m4 to its owner"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["m4 to its owner", "FDN • EN"], 0))
        self.assertTrue(ocr_lines._unlocated_short_number(["1 C"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["1 C", "FDN • EN"], 0))
        self.assertTrue(ocr_lines._unlocated_short_number(["12 C rules text"], 0))
        self.assertFalse(ocr_lines._unlocated_short_number(["FDN • EN", "12 C rules text"], 1))

    def test_read_lines_modern_nonfoil_and_finish_marks(self):
        found = ocr_lines.read_lines(["Lightning Bolt", "R 0107", "FDN • EN"])
        self.assertEqual(found["names"], ["Lightning Bolt"])
        self.assertEqual(found["numbers"], ["107"])
        self.assertEqual(found["sets"], ["FDN"])
        self.assertEqual(found["language"], "en")
        self.assertFalse(found["foil"])
        self.assertTrue(found["nonfoil"])
        self.assertTrue(found["set_near_number"])
        self.assertTrue(found["finish_mark_near_number"])
        self.assertTrue(found["finish_confirmed"])

        star = ocr_lines.read_lines(["Sol Ring", "U 0227", "FDN ★ EN"])
        self.assertTrue(star["foil"])
        self.assertFalse(star["nonfoil"])
        self.assertNotIn("foil_asterisk", star)
        self.assertTrue(star["finish_confirmed"])

        asterisk = ocr_lines.read_lines(["Sol Ring", "U 0227", "FDN * EN"])
        self.assertTrue(asterisk["foil"])
        self.assertTrue(asterisk["foil_asterisk"])
        self.assertNotIn("finish_mark_near_number", asterisk)

        outlined = ocr_lines.read_lines(["Sol Ring", "U 0227", "FDN ☆ EN"])
        self.assertTrue(outlined["foil"])
        self.assertTrue(outlined["finish_mark_near_number"])
        self.assertNotIn("finish_confirmed", outlined)

        period = ocr_lines.read_lines(["Sol Ring", "U 0227", "FDN . EN"])
        self.assertFalse(period["foil"])
        self.assertFalse(period["nonfoil"])
        self.assertNotIn("finish_mark_near_number", period)

    def test_read_lines_conflicts_combined_rows_bare_numbers_and_copyright(self):
        conflict = ocr_lines.read_lines(["Bolt", "R 0107", "FDN ★ EN", "FDN • DE"])
        self.assertEqual(conflict["language"], "")
        self.assertTrue(conflict["language_conflict"])
        self.assertFalse(conflict["foil"])
        self.assertFalse(conflict["nonfoil"])
        self.assertTrue(conflict["foil_conflict"])

        both_a = ocr_lines.read_lines(["Bolt", "R 0107 FDN • EN"])
        both_b = ocr_lines.read_lines(["Bolt", "FDN • EN R 0107"])
        self.assertEqual(both_a["sets"], ["FDN"])
        self.assertEqual(both_a["numbers"], ["107"])
        self.assertEqual(both_b["sets"], ["FDN"])
        self.assertEqual(both_b["numbers"], ["107"])

        bare_near = ocr_lines.read_lines(["Bolt", "0107", "FDN • EN"])
        bare_far = ocr_lines.read_lines(["Bolt", "0107", "Line A", "Line B", "FDN • EN"])
        self.assertEqual(bare_near["numbers"], ["107"])
        self.assertEqual(bare_far["numbers"], [])

        old = ocr_lines.read_lines(["Llanowar Elves", "© 1993-2019 Wizards of the Coast 042/350"])
        self.assertEqual(old["year"], "2019")
        self.assertEqual(old["numbers"], ["42"])

        broken = ocr_lines.read_lines(["Bolt", "R 0107", "FDN x"])
        self.assertEqual(broken["set_fragments"], ["FDN"])

        long_line = "A" * 61
        filtered = ocr_lines.read_lines(["12345", long_line, "U4", "Actual Name"])
        self.assertEqual(filtered["names"], ["Actual Name"])
        self.assertEqual(filtered["numbers"], [])

        far_set = ocr_lines.read_lines(["Bolt", "R 0107", "Artist", "More", "FDN • EN"])
        self.assertNotIn("set_near_number", far_set)


class OcrTokensTests(unittest.TestCase):
    def test_token_name_exact_fuzzy_and_missing(self):
        read = {"names": ["Beast // Soldier", "Other"]}
        with mock.patch.object(ocr_tokens.cards, "token_face", return_value="Beast // Soldier"):
            self.assertEqual(ocr_tokens._token_name(read, "Beast // Soldier"), ("Beast", True))
            self.assertEqual(ocr_tokens._token_name(read, "Different Title"), ("Beast", False))

        with (
            mock.patch.object(ocr_tokens.cards, "token_face", return_value=None),
            mock.patch.object(ocr_tokens.cards, "token_face_names", return_value=["Treasure", "Zombie"]),
            mock.patch.object(ocr_tokens.cards, "fold", side_effect=lambda s: s.lower()),
        ):
            self.assertEqual(ocr_tokens._token_name({"names": ["Treasur"]}, "Treasur"), ("Treasure", False))
            self.assertEqual(ocr_tokens._token_name({"names": ["Xyzzy"]}, "Xyzzy"), (None, False))
            self.assertEqual(ocr_tokens._token_name({"names": []}, None), (None, False))

    def test_token_printed_faces_and_token_printing_fallback(self):
        with mock.patch.object(ocr_tokens.cards, "token_faces_at", return_value=None):
            self.assertEqual(ocr_tokens.token_printed_faces("tblb", "1"), [])

        with (
            mock.patch.object(ocr_tokens.cards, "token_faces_at", return_value=("oid1", ["Bird"])),
            mock.patch.object(ocr_tokens.cards, "token", return_value={"faces": [{"name": "Bird"}, {"name": "Egg"}]}),
        ):
            self.assertEqual(ocr_tokens.token_printed_faces("tblb", "1"), ["Bird", "Egg"])

        with (
            mock.patch.object(ocr_tokens.cards, "token_faces_at", return_value=("oid2", ["Food"])),
            mock.patch.object(ocr_tokens.cards, "token", return_value=None),
        ):
            self.assertEqual(ocr_tokens.token_printed_faces("tblb", "2"), ["Food"])

        paper_main = {"set": "blb", "games": ["paper"], "digital": False}
        digital_t = {"set": "tblb", "games": ["arena"], "digital": True}
        with (
            mock.patch.object(
                ocr_tokens.cards, "printing",
                side_effect=lambda code, num: digital_t if code == "tblb" else paper_main,
            ),
            mock.patch.object(ocr_tokens, "token_printed_faces", return_value=["Mouse"]),
        ):
            self.assertEqual(ocr_tokens._token_printing("blb", "3"), (paper_main, ["Mouse"]))

        with mock.patch.object(ocr_tokens.cards, "printing", return_value=None):
            self.assertEqual(ocr_tokens._token_printing("blb", "99"), (None, None))

    def test_propose_tokens_confirmed_numbered_name_and_possible(self):
        tblb = {"set": "tblb", "set_name": "Bloomburrow Tokens", "games": ["paper"], "digital": False}
        with (
            mock.patch.object(ocr_tokens.cards, "token_face", return_value="Rabbit"),
            mock.patch.object(ocr_tokens.cards, "fold", side_effect=lambda s: s.lower()),
            mock.patch.object(ocr_tokens.cards, "printing", side_effect=lambda c, n: tblb if c == "tblb" else None),
            mock.patch.object(ocr_tokens, "token_printed_faces", return_value=["Rabbit", "Food"]),
        ):
            res = ocr_tokens.propose_tokens(["Rabbit", "T 0004", "BLB • EN"])
        self.assertEqual(len(res["proposals"]), 1)
        self.assertEqual(res["proposals"][0]["how"], "name and number")
        self.assertEqual(res["proposals"][0]["front"], "Rabbit")
        self.assertEqual(res["proposals"][0]["faces"], ["Rabbit", "Food"])
        self.assertEqual(res["message"], "Read Rabbit, TBLB 4.")

        # Title mismatch -> "number" proposals, double-faced printing offers both faces.
        no_name_tblb = {"set": "tblb", "games": ["paper"], "digital": False}
        with (
            mock.patch.object(ocr_tokens.cards, "token_face", return_value=None),
            mock.patch.object(ocr_tokens.cards, "token_face_names", return_value=[]),
            mock.patch.object(ocr_tokens.cards, "fold", side_effect=lambda s: s.lower()),
            mock.patch.object(
                ocr_tokens.cards, "printing",
                side_effect=lambda c, n: no_name_tblb if c == "tblb" else None,
            ),
            mock.patch.object(ocr_tokens, "token_printed_faces", return_value=["Mouse", "Treasure"]),
        ):
            res = ocr_tokens.propose_tokens(["Blurry", "T 0005", "BLB • EN"])
        self.assertEqual([p["front"] for p in res["proposals"]], ["Mouse", "Treasure"])
        self.assertTrue(all(p["how"] == "number" for p in res["proposals"]))
        self.assertEqual(res["proposals"][0]["set_name"], "TBLB")
        self.assertIn("Choose the face", res["message"])

        # Name on second line with a mismatched numbered printing -> "possible name" prepended.
        with (
            mock.patch.object(ocr_tokens.cards, "token_face", side_effect=lambda s: "Elf" if s == "Elf" else None),
            mock.patch.object(ocr_tokens.cards, "fold", side_effect=lambda s: s.lower()),
            mock.patch.object(ocr_tokens.cards, "printing", side_effect=lambda c, n: tblb if c == "tblb" else None),
            mock.patch.object(ocr_tokens, "token_printed_faces", return_value=["Goblin"]),
        ):
            res = ocr_tokens.propose_tokens(["Header", "Elf", "T 0006", "BLB • EN"])
        self.assertEqual(res["proposals"][0]["how"], "possible name")
        self.assertEqual(res["proposals"][0]["front"], "Elf")
        self.assertEqual(res["proposals"][1]["how"], "number")
        self.assertIn("uncertain", res["message"])

    def test_token_and_card_messages_cover_all_branches(self):
        self.assertIn("names no token printing", ocr_tokens._token_message({"numbers": ["1"], "sets": []}, None, []))
        self.assertIn("No token name", ocr_tokens._token_message({"numbers": [], "sets": []}, None, []))
        self.assertIn(
            "More than one printing matches",
            ocr_tokens._token_message(
                {}, "Elf",
                [{"front": "Elf", "set": "a", "collector_number": "1", "how": "name and number"},
                 {"front": "Elf", "set": "b", "collector_number": "1", "how": "name and number"}],
            ),
        )
        self.assertIn(
            "name another token",
            ocr_tokens._token_message(
                {}, "Elf",
                [{"front": "Elf", "how": "name"}, {"front": "Goblin", "how": "number"}],
            ),
        )
        self.assertIn(
            "its printing wasn't read",
            ocr_tokens._token_message({}, "Elf", [{"front": "Elf", "how": "name"}]),
        )

        self.assertIn("names no printing", ocr_tokens._message({"numbers": [], "sets": ["FDN"]}, None, []))
        self.assertIn("No card name", ocr_tokens._message({"numbers": [], "sets": []}, None, []))
        self.assertIn(
            "Read Bolt, FDN 107.",
            ocr_tokens._message({}, "Bolt", [{"set": "fdn", "collector_number": "107", "how": "name and number"}]),
        )
        self.assertIn(
            "The List",
            ocr_tokens._message(
                {}, "Bolt",
                [{"set": "fdn", "collector_number": "107", "how": "name and number"},
                 {"set": "plst", "collector_number": "FDN-107", "how": "name and number"}],
            ),
        )
        self.assertIn(
            "more than one printing",
            ocr_tokens._message(
                {}, "Bolt",
                [{"set": "fdn", "collector_number": "107", "how": "name and number"},
                 {"set": "m10", "collector_number": "107", "how": "name and number"}],
            ),
        )
        self.assertIn("name didn't match", ocr_tokens._message({}, None, [{"how": "number"}]))
        self.assertIn("couldn't confirm", ocr_tokens._message({}, "Bolt", [{"how": "name"}]))


class OcrEnginesTests(unittest.TestCase):
    def setUp(self):
        ocr_engines._status.update(at=None, value=None)

    def test_powershell_and_tesseract_helpers(self):
        with mock.patch.object(ocr_engines.sys, "platform", "linux"):
            self.assertIsNone(ocr_engines._powershell())
        with (
            mock.patch.object(ocr_engines.sys, "platform", "win32"),
            mock.patch.object(ocr_engines.shutil, "which", side_effect=[None, r"C:\Windows\powershell.exe"]),
        ):
            self.assertEqual(ocr_engines._powershell(), r"C:\Windows\powershell.exe")

        with mock.patch.object(ocr_engines.shutil, "which", return_value="/usr/bin/tesseract"):
            self.assertEqual(ocr_engines._tesseract(), "/usr/bin/tesseract")
        env = ocr_engines._tesseract_env()
        self.assertEqual(env["OMP_THREAD_LIMIT"], "1")

        self.assertIn("English language data", ocr_engines._tesseract_error("Error opening data file eng"))
        self.assertIn("English language data", ocr_engines._tesseract_error("Failed loading language 'eng'"))
        self.assertIn("JPEG or PNG", ocr_engines._tesseract_error("Error in pixReadStream"))
        self.assertIsNone(ocr_engines._tesseract_error("something else"))

    def test_run_success_errors_clixml_and_linux_memory_limit(self):
        ok = subprocess.CompletedProcess(["cmd"], 0, stdout=b"\xef\xbb\xbfhello\n", stderr=b"")
        with mock.patch.object(ocr_engines.subprocess, "run", return_value=ok) as run_mock:
            self.assertEqual(ocr_engines._run(["cmd"]), "hello\n")
            self.assertEqual(run_mock.call_args.kwargs["timeout"], ocr.OCR_TIMEOUT)

        with (
            mock.patch.object(ocr_engines.sys, "platform", "linux"),
            mock.patch.object(ocr_engines.shutil, "which", return_value=None),
        ):
            with self.assertRaises(ocr.OcrUnavailable) as ctx:
                ocr_engines._run(["tesseract"], memory_limit=1024)
            self.assertEqual(ctx.exception.detail, ocr.TESSERACT_LIMITER_HELP)

        with (
            mock.patch.object(ocr_engines.sys, "platform", "linux"),
            mock.patch.object(ocr_engines.shutil, "which", return_value="/usr/bin/prlimit"),
            mock.patch.object(ocr_engines.subprocess, "run", return_value=ok) as run_mock,
        ):
            ocr_engines._run(["tesseract", "a.png"], memory_limit=2048, timeout=5)
            self.assertEqual(run_mock.call_args.args[0], ["/usr/bin/prlimit", "--as=2048", "--", "tesseract", "a.png"])
            self.assertEqual(run_mock.call_args.kwargs["timeout"], 5)

        with mock.patch.object(ocr_engines.subprocess, "run", side_effect=subprocess.TimeoutExpired("cmd", 1)):
            with self.assertRaisesRegex(ocr.OcrUnavailable, "took too long"):
                ocr_engines._run(["cmd"])

        with mock.patch.object(ocr_engines.subprocess, "run", side_effect=OSError(2, "No such file")):
            with self.assertRaisesRegex(ocr.OcrUnavailable, "couldn't start"):
                ocr_engines._run(["cmd"])

        clixml = subprocess.CompletedProcess(
            ["ps"], 1, stdout=b"",
            stderr=b"#< CLIXML\n<Objs Version='1.1'>junk</Objs>\n  Bad photo. \n",
        )
        with mock.patch.object(ocr_engines.subprocess, "run", return_value=clixml):
            with self.assertRaises(ocr.OcrUnavailable) as ctx:
                ocr_engines._run(["ps"])
            self.assertEqual(str(ctx.exception), "The OCR engine couldn't read the photo: Bad photo.")

        with mock.patch.object(ocr_engines.subprocess, "run", return_value=clixml):
            with self.assertRaises(ocr.OcrUnavailable) as ctx:
                ocr_engines._run(["ps"], explain=lambda _s: None)
            self.assertEqual(str(ctx.exception), "The OCR engine couldn't read the photo.")

    def test_windows_ocr_and_geometry_helpers(self):
        with mock.patch.object(ocr, "_powershell", return_value=None):
            with self.assertRaises(ocr.OcrMissing):
                ocr_engines.windows_ocr("card.png")

        with (
            mock.patch.object(ocr, "_powershell", return_value="powershell.exe"),
            mock.patch.object(windows.worker, "read", return_value=["Lightning Bolt"]) as read_mock,
        ):
            self.assertEqual(ocr_engines.windows_ocr("card.png", timeout=12), ["Lightning Bolt"])
            read_mock.assert_called_once_with("powershell.exe", "card.png", 12)

        with (
            mock.patch.object(ocr, "_powershell", return_value="powershell.exe"),
            mock.patch.object(windows.worker, "read", side_effect=windows.WorkerError("boom")),
        ):
            with self.assertRaisesRegex(ocr.OcrUnavailable, "boom"):
                ocr_engines.windows_ocr("card.png")

        a = {"left": 0, "right": 40, "top": 10, "bottom": 30}
        b = {"left": 60, "right": 100, "top": 12, "bottom": 32}
        far_x = {"left": 200, "right": 240, "top": 10, "bottom": 30}
        far_y = {"left": 0, "right": 40, "top": 60, "bottom": 80}
        self.assertTrue(ocr_engines._same_line(a, b))
        self.assertFalse(ocr_engines._same_line(a, far_x))
        self.assertFalse(ocr_engines._same_line(a, far_y))
        zero_a = {"left": 0, "right": 0, "top": 5, "bottom": 5}
        zero_b = {"left": 2, "right": 2, "top": 5, "bottom": 5}
        self.assertTrue(ocr_engines._same_line(zero_a, zero_b))

    def test_tsv_lines_grouping_faint_recovery_and_errors(self):
        self.assertEqual(ocr_engines._tsv_lines("  \n\t "), [])
        with self.assertRaises(ocr.OcrUnavailable):
            ocr_engines._tsv_lines("not a tsv file")
        with self.assertRaises(ocr.OcrUnavailable):
            ocr_engines._tsv_lines("level\ttext\n5\thi")

        positions = []
        raw = _tsv([
            "1\t1\t0\t0\t0\t0\t0\t0\t500\t700\t-1\t",
            _tsv_word("!!!", left=0, top=0, conf=95),
            _tsv_word("bad", left=0, top=0, conf=95).replace("\t40\t", "\tnotint\t"),
            _tsv_word("Lightning", left=20, top=10, width=60, height=20, conf=92, line=1),
            _tsv_word("Bolt", left=90, top=10, width=30, height=20, conf=90, line=1),
            # Faint non-printing word stays dropped.
            _tsv_word("ArtNoise", left=20, top=100, width=60, height=20, conf=5, line=2),
            # Split collector row across two Tesseract lines joined via _same_line.
            _tsv_word("R", left=20, top=400, width=15, height=20, conf=88, block=2, line=1),
            _tsv_word("0107", left=45, top=400, width=40, height=20, conf=85, block=3, line=1),
            # Faint set line (conf=0) recovered whole because it reads as a set line.
            _tsv_word("FDN", left=20, top=430, width=40, height=20, conf=0, block=4, line=1),
            _tsv_word("•", left=65, top=430, width=10, height=20, conf=0, block=4, line=1),
            _tsv_word("EN", left=80, top=430, width=25, height=20, conf=0, block=4, line=1),
        ])
        lines = ocr_engines._tsv_lines(raw, positions=positions)
        self.assertEqual(lines, ["Lightning Bolt", "R 0107", "FDN • EN"])
        self.assertEqual(len(positions), 8)

    def test_tesseract_ocr_fallback_selection_and_error_handling(self):
        with mock.patch.object(ocr, "_tesseract", return_value=None):
            with self.assertRaises(ocr.OcrMissing):
                ocr_engines.tesseract_ocr("card.png")

        # Pass 1 finds both number and set -> no fallback call.
        with (
            mock.patch.object(ocr, "_tesseract", return_value="tesseract"),
            mock.patch.object(ocr, "_run", return_value="raw1") as run_mock,
            mock.patch.object(ocr, "_tsv_lines", return_value=["Bolt", "R 0107", "FDN • EN"]),
        ):
            self.assertEqual(ocr_engines.tesseract_ocr("card.png"), ["Bolt", "R 0107", "FDN • EN"])
            self.assertEqual(run_mock.call_count, 1)

        # Pass 1 finds 1 (number), pass 2 finds 2 (number + set) -> keep pass 2.
        with (
            mock.patch.object(ocr, "_tesseract", return_value="tesseract"),
            mock.patch.object(ocr, "_run", side_effect=["raw1", "raw2"]),
            mock.patch.object(
                ocr, "_tsv_lines",
                side_effect=[["Bolt", "R 0107"], ["Bolt", "R 0107", "FDN • EN"]],
            ),
        ):
            self.assertEqual(ocr_engines.tesseract_ocr("card.png"), ["Bolt", "R 0107", "FDN • EN"])

        # Tie (both find 1) -> keep pass 1.
        with (
            mock.patch.object(ocr, "_tesseract", return_value="tesseract"),
            mock.patch.object(ocr, "_run", side_effect=["raw1", "raw2"]),
            mock.patch.object(
                ocr, "_tsv_lines",
                side_effect=[["First", "R 0107"], ["Second", "R 0107"]],
            ),
        ):
            self.assertEqual(ocr_engines.tesseract_ocr("card.png"), ["First", "R 0107"])

        # Pass 2 fails after non-empty pass 1 -> keep pass 1.
        with (
            mock.patch.object(ocr, "_tesseract", return_value="tesseract"),
            mock.patch.object(ocr, "_run", side_effect=["raw1", ocr.OcrUnavailable("fail2")]),
            mock.patch.object(ocr, "_tsv_lines", return_value=["Only Pass 1"]),
        ):
            self.assertEqual(ocr_engines.tesseract_ocr("card.png"), ["Only Pass 1"])

        # Pass 1 empty and pass 2 fails -> re-raise.
        with (
            mock.patch.object(ocr, "_tesseract", return_value="tesseract"),
            mock.patch.object(ocr, "_run", side_effect=["raw1", ocr.OcrUnavailable("fail2")]),
            mock.patch.object(ocr, "_tsv_lines", return_value=[]),
        ):
            with self.assertRaisesRegex(ocr.OcrUnavailable, "fail2"):
                ocr_engines.tesseract_ocr("card.png")

    def test_platform_engines_and_ocr_dispatch(self):
        self.assertEqual(ocr_engines.platform_engines("win32"), ("windows", "tesseract"))
        self.assertEqual(ocr_engines.platform_engines("linux"), ("tesseract",))

        with self.assertRaisesRegex(ocr.OcrUnavailable, "No photo at"):
            ocr_engines.ocr("does-not-exist.png")

        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "card.png"
            photo.write_bytes(b"png")

            with (
                mock.patch.object(ocr_engines, "platform_engines", return_value=("windows", "tesseract")),
                mock.patch.object(ocr, "windows_ocr", return_value=[]),
                mock.patch.object(ocr, "tesseract_ocr", return_value=["Bolt"]),
            ):
                self.assertEqual(ocr_engines.ocr(photo), ["Bolt"])

            with (
                mock.patch.object(ocr_engines, "platform_engines", return_value=("windows", "tesseract")),
                mock.patch.object(ocr, "windows_ocr", return_value=[]),
                mock.patch.object(ocr, "tesseract_ocr", side_effect=ocr.OcrMissing("no tess")),
            ):
                self.assertEqual(ocr_engines.ocr(photo), [])

            with (
                mock.patch.object(ocr_engines, "platform_engines", return_value=("windows", "tesseract")),
                mock.patch.object(ocr, "windows_ocr", side_effect=ocr.OcrMissing("no win")),
                mock.patch.object(ocr, "tesseract_ocr", side_effect=ocr.OcrMissing("no tess")),
            ):
                with self.assertRaises(ocr.OcrMissing) as ctx:
                    ocr_engines.ocr(photo)
                self.assertEqual(str(ctx.exception), ocr.NOT_SET_UP)
                self.assertIn("no win", ctx.exception.detail)

            with (
                mock.patch.object(ocr_engines, "platform_engines", return_value=("tesseract",)),
                mock.patch.object(ocr, "tesseract_ocr", side_effect=ocr.OcrUnavailable("bad img")),
            ):
                with self.assertRaises(ocr.OcrUnavailable) as ctx:
                    ocr_engines.ocr(photo)
                self.assertTrue(str(ctx.exception).endswith("Type the card's name instead."))

    def test_tesseract_languages_status_detail_probe_and_cache(self):
        done = subprocess.CompletedProcess(
            ["tess"], 0, stdout=b"List of available languages:\neng\n", stderr=b"deu\n"
        )
        with mock.patch.object(ocr_engines.subprocess, "run", return_value=done):
            self.assertEqual(ocr_engines._tesseract_languages("tess"), {"eng", "deu"})

        bad = subprocess.CompletedProcess(["tess"], 1, stdout=b"", stderr=b"")
        with mock.patch.object(ocr_engines.subprocess, "run", return_value=bad):
            self.assertIsNone(ocr_engines._tesseract_languages("tess"))
        with mock.patch.object(ocr_engines.subprocess, "run", side_effect=OSError("boom")):
            self.assertIsNone(ocr_engines._tesseract_languages("tess"))

        self.assertIsNone(ocr_engines.status_detail("ready"))
        self.assertIn("PowerShell", ocr_engines.status_detail("missing", platform="win32"))
        self.assertIn("apt install", ocr_engines.status_detail("missing", platform="linux"))
        self.assertIn("tesseract-ocr-eng", ocr_engines.status_detail("no_language"))
        self.assertEqual(ocr_engines.status_detail("no_limiter"), ocr.TESSERACT_LIMITER_HELP)
        self.assertIn("didn't answer", ocr_engines.status_detail("unusable"))
        self.assertIn("couldn't be checked", ocr_engines.status_detail("unknown"))

        with (
            mock.patch.object(ocr_engines, "platform_engines", return_value=("windows", "tesseract")),
            mock.patch.object(ocr, "_powershell", return_value="powershell.exe"),
        ):
            self.assertEqual(ocr_engines._probe(), {"engine": "windows", "available": True, "reason": "ready"})

        with (
            mock.patch.object(ocr_engines, "platform_engines", return_value=("tesseract",)),
            mock.patch.object(ocr, "_tesseract", return_value="tess"),
            mock.patch.object(ocr_engines, "_tesseract_languages", return_value={"deu"}),
        ):
            self.assertEqual(ocr_engines._probe()["reason"], "no_language")

        with (
            mock.patch.object(ocr_engines, "platform_engines", return_value=("tesseract",)),
            mock.patch.object(ocr, "_tesseract", return_value="tess"),
            mock.patch.object(ocr_engines, "_tesseract_languages", return_value={"eng"}),
            mock.patch.object(ocr_engines.sys, "platform", "linux"),
            mock.patch.object(ocr_engines.shutil, "which", return_value=None),
        ):
            self.assertEqual(ocr_engines._probe()["reason"], "no_limiter")

        with mock.patch.object(
            ocr_engines, "_probe", return_value={"engine": "windows", "available": True, "reason": "ready"}
        ) as probe_mock:
            first = ocr_engines.engine_status()
            first["engine"] = "mutated"
            second = ocr_engines.engine_status()
            self.assertEqual(second["engine"], "windows")
            self.assertEqual(probe_mock.call_count, 1)
            ocr_engines.engine_status(refresh=True)
            self.assertEqual(probe_mock.call_count, 2)

        with mock.patch.object(ocr_engines, "_probe", side_effect=RuntimeError("boom")):
            failed = ocr_engines.engine_status(refresh=True)
        self.assertEqual(failed["reason"], "unusable")
        self.assertFalse(failed["available"])

    def test_main_cli_status_text_photos_and_errors(self):
        buf = io.StringIO()
        with (
            mock.patch.object(
                ocr_engines, "engine_status",
                return_value={"engine": "windows", "available": True, "reason": "ready", "detail": None},
            ),
            redirect_stdout(buf),
        ):
            self.assertEqual(ocr_engines.main(["--status"]), 0)
        self.assertIn("Windows' own", buf.getvalue())

        buf = io.StringIO()
        with (
            mock.patch.object(
                ocr_engines, "engine_status",
                return_value={"engine": None, "available": False, "reason": "missing", "detail": "Install it."},
            ),
            redirect_stdout(buf),
        ):
            self.assertEqual(ocr_engines.main(["--status", "--json"]), 1)
        self.assertEqual(json.loads(buf.getvalue())["reason"], "missing")

        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            ocr_engines.main([])
        self.assertEqual(ctx.exception.code, 2)

        with tempfile.TemporaryDirectory() as tmp:
            txt = Path(tmp) / "lines.txt"
            txt.write_text("Lightning Bolt\nR 0107\nFDN • EN\n", encoding="utf-8")
            fake_proposal = {
                "proposals": [{
                    "name": "Lightning Bolt", "set": "fdn", "collector_number": "107",
                    "finish": "nonfoil", "language": "en", "how": "name and number",
                }],
                "message": "Read Lightning Bolt, FDN 107.",
            }
            buf = io.StringIO()
            with mock.patch.object(ocr, "propose", return_value=fake_proposal), redirect_stdout(buf):
                self.assertEqual(ocr_engines.main(["--text", str(txt)]), 0)
            self.assertIn("Lightning Bolt (FDN) 107 nonfoil en", buf.getvalue())

            fake_token = {
                "proposals": [{"front": "Rabbit", "set": "tblb", "collector_number": "4", "how": "name and number"}],
                "message": "Read Rabbit, TBLB 4.",
            }
            buf = io.StringIO()
            with mock.patch.object(ocr, "propose_tokens", return_value=fake_token), redirect_stdout(buf):
                self.assertEqual(ocr_engines.main(["--text", str(txt), "--tokens"]), 0)
            self.assertIn("Rabbit (TBLB) 4", buf.getvalue())

            buf = io.StringIO()
            with (
                mock.patch.object(ocr_engines, "ocr", side_effect=ocr.OcrUnavailable("bad", detail="fix")),
                redirect_stdout(buf),
            ):
                self.assertEqual(ocr_engines.main(["photo.png", "--json"]), 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload[0]["error"], "bad")
            self.assertEqual(payload[0]["detail"], "fix")

            err = io.StringIO()
            with mock.patch.object(ocr, "propose", side_effect=FileNotFoundError("no index")), redirect_stderr(err):
                self.assertEqual(ocr_engines.main(["--text", str(txt)]), 1)
            self.assertIn("no index", err.getvalue())

    def test_module_main_guard_sanity(self):
        self.assertIs(ocr.main, ocr_engines.main)
        self.assertEqual(sys.executable is not None, True)


class SetResolveTests(unittest.TestCase):
    def test_catalogue_row_infers_release_status_from_date(self):
        today = date.today()
        past = (today - timedelta(days=5)).isoformat()
        future = (today + timedelta(days=5)).isoformat()
        today_s = today.isoformat()

        row_past = set_resolve._catalogue_row("fdn", {"name": "Foundations", "released_at": past}, today_s)
        self.assertEqual(row_past["release_status"], "released")
        self.assertEqual(row_past["set_type"], "")

        row_future = set_resolve._catalogue_row(
            "fut", {"name": "Future Set", "released_at": future, "release_status": "announced"}, today_s
        )
        self.assertEqual(row_future["release_status"], "announced")

        row_kept = set_resolve._catalogue_row(
            "can", {"name": "Cancelled", "released_at": past, "release_status": "cancelled"}, today_s
        )
        self.assertEqual(row_kept["release_status"], "cancelled")

    def test_result_votes_sorting_and_local_index_exclusion(self):
        entries = {
            "bbb": {"name": "Beta Set"},
            "aaa": {"name": "Alpha Set"},
            "loc": {"name": "Local Only", "catalogue_source": "local_index"},
        }
        votes = {"code": ["bbb", "aaa", "loc", "missing"], "symbol": ["aaa", "aaa"]}
        out = set_resolve.result(entries, votes, {"code": "present"})
        self.assertEqual([r["code"] for r in out["catalogue"]], ["aaa", "bbb", "loc"])
        self.assertEqual(out["cues"], {"code": "present", "symbol": "unreadable"})
        # "aaa" has both cues so it ranks first; "loc" and "missing" are excluded.
        self.assertEqual(out["suggestions"], [
            {"code": "aaa", "reasons": ["code", "symbol"]},
            {"code": "bbb", "reasons": ["code"]},
        ])

    def test_result_unmarked_fallback_respects_code_and_footer_absence(self):
        entries = {
            "sym_only": {"name": "Sym Only", "symbol": {"can_be_absent": True}},
            "both": {
                "name": "Both Absent",
                "symbol": {"can_be_absent": True},
                "footer": {"can_be_absent": True},
            },
            "marked": {"name": "Marked", "symbol": {"can_be_absent": False}},
        }
        out_unreadable = set_resolve.result(entries, {}, {"symbol": "absent", "code": "unreadable"})
        self.assertEqual(
            [s["code"] for s in out_unreadable["suggestions"]],
            ["both", "sym_only"],
        )
        self.assertTrue(all(s["reasons"] == ["unmarked"] for s in out_unreadable["suggestions"]))

        out_both_absent = set_resolve.result(entries, {}, {"symbol": "absent", "code": "absent"})
        self.assertEqual(out_both_absent["suggestions"], [{"code": "both", "reasons": ["unmarked"]}])

        # Does not fire when code is present or any vote exists.
        self.assertEqual(set_resolve.result(entries, {}, {"symbol": "absent", "code": "present"})["suggestions"], [])
        self.assertEqual(
            set_resolve.result(entries, {"code": ["marked"]}, {"symbol": "absent"})["suggestions"],
            [{"code": "marked", "reasons": ["code"]}],
        )

    def test_result_observed_footer_code_and_uncertain_catalogue_matches(self):
        entries = {
            "unc": {"name": "Uncertain", "footer": {"status": "uncertain"}, "symbol": {"status": "uncertain"}},
            "ok": {"name": "Confirmed", "footer": {"status": "present"}, "symbol": {"status": "present"}},
            "voted": {"name": "Voted", "footer": {"status": "uncertain"}},
            "ftr": {"name": "Footer Only", "footer": {"status": "uncertain"}},
        }
        observed = {
            "code": {"label": "LBL", "catalogue_matches": ["unc", "ok", "voted"]},
            "symbol": {"label": "SYM", "catalogue_matches": ["unc"]},
        }
        out = set_resolve.result(
            entries, {"code": ["voted"]}, {"code": "present", "symbol": "present"},
            observed=observed, footer_code="ftr",
        )
        self.assertEqual(out["observed"], {"code": {"labels": ["LBL", "ftr"]}, "symbol": {"labels": ["SYM"]}})
        # "voted" excluded because already in suggestions; "ok" excluded because not uncertain.
        self.assertEqual(out["catalogue_matches"], [
            {"code": "ftr", "reasons": ["code"]},
            {"code": "unc", "reasons": ["code", "symbol"]},
        ])

        # footer_code appears in observed even when code state is not "present".
        out_absent = set_resolve.result(entries, {}, {"code": "absent"}, observed=observed, footer_code="ftr")
        self.assertEqual(out_absent["observed"], {"code": {"labels": ["ftr"]}})
        self.assertEqual(out_absent["catalogue_matches"], [{"code": "ftr", "reasons": ["code"]}])


if __name__ == "__main__":
    unittest.main()
