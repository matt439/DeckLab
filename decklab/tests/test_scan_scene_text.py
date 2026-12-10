"""A differently sized view may suggest an unread name but cannot confirm a copy."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from decklab.lib import cards, scan, scan_partial_title, scan_scene_text


class ReducedSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from PIL import Image
        except ImportError:
            raise unittest.SkipTest("Pillow is unavailable")
        cls.image = Image
        fixture = Path(__file__).parent / "fixtures"
        built = cards.build_index(fixture / "default_cards.jsonl", fixture / "oracle_tags.jsonl", {},
                                  log=lambda _: None)
        cls.enterClassContext(patch.object(cards, "_index", cards._prepare(built)))

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "card.jpg"
        with self.image.new("RGB", (1024, 800), (26, 30, 42)) as source:
            source.paste((154, 147, 131), (90, 250, 775, 520))
            source.save(self.path)

    def test_single_complete_name_in_scene_needs_review(self):
        def read(path):
            with self.image.open(path) as prepared:
                self.assertEqual(("L", (576, 450)), (prepared.mode, prepared.size))
            return ["Llanowar Elves"]

        lines, answer = scan_scene_text.suggest(self.path, read)
        self.assertEqual(lines, ["Llanowar Elves"])
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertFalse(answer["read"]["name_exact"])
        self.assertFalse(answer["read"]["sets"] or answer["read"]["numbers"] or answer["read"]["language"])
        self.assertEqual({p["how"] for p in answer["proposals"]}, {"name"})

    def test_rejects_rules_text_typo_and_competing_names(self):
        for lines in ([], ["Llanowar Elvs"], ["Search your library for Llanowar Elves."],
                      ["Llanowar Elves", "Forest"], ["Llanowar Elves", "FDN • EN"]):
            with self.subTest(lines=lines):
                self.assertIsNone(scan_scene_text.suggest(self.path, lambda _: lines))

    def test_flat_frame_skips_ocr_and_failed_retry_returns_no_suggestion(self):
        self.assertIsNone(scan_scene_text.suggest(self.path, Mock(side_effect=scan.OcrUnavailable("unread"))))
        with self.image.new("L", (1024, 800), 18) as flat:
            flat.save(self.path)
        reader = Mock()
        self.assertIsNone(scan_scene_text.suggest(self.path, reader))
        reader.assert_not_called()

    def test_partial_title_mask_requires_one_matching_name_and_leaves_out_art(self):
        try:
            import cv2  # noqa: F401
        except (ImportError, OSError):
            self.skipTest("OpenCV is unavailable")
        # The top edge and left/right sides are visible. The lower card is off-screen.
        with self.image.new("L", (850, 850), 155) as source:
            source.paste(25, (95, 300, 765, 850))
            source.paste(205, (115, 327, 745, 850))
            for x in range(132, 726, 20):
                source.paste(70 if (x // 20) % 2 else 122, (x, 404, x + 9, 850))
            source.save(self.path)

        def one_name(path):
            with self.image.open(path) as masked:
                # Background and the bottom of the illustrated area were erased.
                self.assertEqual(masked.getpixel((1, 1)), 235)
                self.assertEqual(masked.getpixel((300, masked.height - 4)), 235)
            return ["Llanowar Elves"]

        self.assertTrue(scan_partial_title.matches(self.path, one_name, "Llanowar Elves"))
        self.assertFalse(scan_partial_title.matches(self.path, lambda _: ["Elvish Mystic"], "Llanowar Elves"))
        self.assertFalse(scan_partial_title.matches(self.path, lambda _: ["Elvish Mystic", "Llanowar Elves"],
                                                 "Llanowar Elves"))
