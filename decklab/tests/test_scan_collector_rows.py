"""A collector number must be physically paired with literal catalogue text."""
import unittest
from io import BytesIO
from unittest.mock import patch

from decklab.lib import scan, scan_capture_printing, scan_collector_rows as rows


GUIDE = [[0, 0], [1, 0], [1, 1], [0, 1]]
WORDS = [("r", 60, 155, 12, 13), ("0321", 84, 156, 50, 14)]
PAPER = {("tst", "321"): {}, ("two", "321"): {}}


class CollectorRowTests(unittest.TestCase):
    def test_compact_rows_require_the_physical_number_and_matching_code_twice(self):
        from PIL import Image
        photo = BytesIO()
        Image.new("L", (400, 560), "gray").save(photo, "PNG")
        first = ["R 0321", "TST★EN"]
        for observations, result in (
                ([first, ["R 0321", "TST•EN"]], {"set": "tst", "language": "en"}),
                ([first, ["R 0321", "TST•ES"]], {"set": "tst", "language_conflict": True}),
                ([first, ["R 0321", "NEW EN"]], {}),
                ([first, ["R 0322", "TST EN"]], {}),
                ([first, ["R 0321", "rules text", "TST EN"]], {}),
                ([["TST EN"]], {})):
            with self.subTest(observations=observations), patch.object(rows.scan_printing_footer, "_lines",
                                                                      side_effect=observations):
                self.assertEqual(rows.compact_code(photo.getvalue(), GUIDE, "321"), result)

    def test_compact_ocr_needs_a_literal_catalogue_code_for_the_number(self):
        previous = {"number": "321"}
        with patch.object(rows, "rectified_code", return_value={}), patch.object(rows, "compact_code") as compact:
            for code, expected in (("two", {"number": "321", "set": "two", "language": "en"}),
                                   ("tw0", previous)):
                compact.return_value = {"set": code, "language": "en"}
                with self.subTest(code=code):
                    self.assertEqual(scan_capture_printing._recover_panel_code(b"photo", GUIDE, previous, PAPER, {}),
                                     expected)
            compact.reset_mock()
            for mark in ("foil", "nonfoil", "foil_conflict", "language_conflict"):
                disputed = dict(previous, **{mark: True})
                self.assertIs(scan_capture_printing._recover_panel_code(b"photo", GUIDE, disputed, PAPER, {}), disputed)
            compact.assert_not_called()

    def test_word_boxes_require_one_rarity_and_number_on_the_same_baseline(self):
        self.assertEqual(rows._number_row(WORDS), tuple(WORDS))
        for other in (
            [WORDS[1]], [("R", 60, 140, 12, 13), WORDS[1]],
            [("R", 15, 155, 12, 13), WORDS[1]], [WORDS[0], ("3/4", 84, 156, 50, 14)],
            WORDS + [("L", 61, 190, 12, 12), ("0123", 83, 191, 50, 13)],
        ):
            with self.subTest(words=other):
                self.assertIsNone(rows._number_row(other))

    def test_second_line_must_literally_identify_a_known_printing_and_language(self):
        from PIL import Image
        photo = BytesIO()
        Image.new("RGB", (950, 1328), "gray").save(photo, "JPEG")

        def recognize(path, *, positions=None, single_line=False):
            with Image.open(path) as panel:
                if positions is not None:
                    positions.extend(WORDS)
                    self.assertGreater(panel.width, 380)
                    return ["R 0321", "TST EN"]
                self.assertTrue(single_line)
                self.assertLess(panel.width, 160)
                return [literal]

        with patch.object(scan, "_powershell", return_value=None), \
                patch.object(rows.scan_printing_footer, "_lines", side_effect=recognize) as ocr:
            for literal, expected in (
                ("TST * EN", {"number": "321", "set": "tst", "language": "en"}),
                ("ZZZ * EN", {}), ("TST", {}), ("artist credit", {}),
            ):
                with self.subTest(line=literal):
                    self.assertEqual(rows.recover(photo.getvalue(), GUIDE, PAPER, {}), expected)
            literal = "TST EN"
            self.assertEqual(rows.recover(photo.getvalue(), GUIDE, {("tst", "322"): {}}, {}), {})
            for inset in ([[.3, .1], [1, .1], [1, 1], [.3, 1]],
                          [[-.097, 0], [.86, 0], [1.01, 1], [.053, 1]]):
                # On the tilted card, only the bottom-left of the text crop crosses the edge.
                ocr.reset_mock()
                self.assertEqual(rows.recover(photo.getvalue(), inset, PAPER, {}), {})
                self.assertEqual(ocr.call_count, 1)

    def test_disputed_prior_fields_and_marks_survive_new_number(self):
        def recovered(*args):
            return {"set": "tst", "number": "321", "language": "en"}
        with patch.object(rows, "recover", side_effect=recovered):
            for prior, expected in (
                ({"set": "two"}, {"conflict": True}),
                ({"set": "tst", "language": "de", "pixel_dot": True, "nonfoil": True}, {"language_conflict": True}),
                ({"set": "tst", "language": "en", "nonfoil": True, "pixel_dot": True}, {"finish_mark_near_number": True}),
                ({"set": "tst", "language": "en", "foil": True}, {"foil": True}),
            ):
                with self.subTest(prior=prior):
                    result = scan_capture_printing._complete_number(b"photo", GUIDE, prior, PAPER, {})
                    for key, value in expected.items():
                        self.assertEqual(result[key], value)
                    if "finish_mark_near_number" not in expected:
                        self.assertNotIn("finish_mark_near_number", result)
                    if expected.get("language_conflict"):
                        self.assertNotIn("nonfoil", result)
