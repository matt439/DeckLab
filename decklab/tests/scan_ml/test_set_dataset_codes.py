"""Synthetic class names cover the paper catalogue independently of visible card layout."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.set_models.set_dataset_codes import code_vocabulary


class TestSetCodeVocabulary(unittest.TestCase):
    def test_paper_words_include_catalogue_ids_across_eras_product_types_and_languages(self):
        rows = [
            {"set": "LEA", "lang": "en", "frame": "1993", "released_at": "1993-08-05"},
            {"set": "con", "frame": "2003"}, {"set": "pmPs06", "lang": "ja", "promo": True},
            {"set": "plst", "set_type": "masters", "collector_number": "FDN-37"},
            {"set": "tafR", "set_type": "token", "layout": "token"},
            {"set": "TUST", "lang": "de", "oversized": True}, {"set": "ab"},
            {"set": "PMPS06"}, {"set": "pabc1", "games": ["arena", "paper"]},
            {"set": "dgt", "digital": True}, {"set": "mtg", "games": ["arena", "mtgo"]},
            {"set": "non", "games": None},
        ]
        rows.extend({"set": code} for code in ("", "a", "toolong", "AB-C", "éAB", "ßx", None, 22))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cards.jsonl"
            path.write_text("".join(json.dumps({"games": ["paper"]} | row) + "\n" for row in rows),
                            encoding="utf-8")
            self.assertEqual(code_vocabulary(path),
                             {"LEA", "CON", "PMPS06", "PLST", "TAFR", "TUST", "AB", "PABC1"})
