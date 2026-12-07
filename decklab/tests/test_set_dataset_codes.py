"""The vocabulary includes observed printed codes and excludes catalog-only marks."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.set_dataset_codes import code_vocabulary


class TestSetCodeVocabulary(unittest.TestCase):
    def test_different_product_and_frame_styles_may_print_a_code(self):
        base = {"set_type": "draft_innovation", "frame": "2015", "layout": "normal",
                "lang": "en", "games": ["paper"], "released_at": "2024-01-01"}
        # These public source fronts display the catalog string in the footer.
        rows = [{"set": s, "collector_number": n} for s, n in
                (("jmp", "8"), ("j22", "368"), ("j25", "57"), ("clu", "57"))]
        rows.extend((
            {"set": "ddn", "set_type": "duel_deck", "collector_number": "56"},
            {"set": "tle", "set_type": "eternal", "collector_number": "157"},
            {"set": "hoc", "set_type": "eternal", "collector_number": "13", "border_color": "borderless",
             "frame_effects": ["enchantment", "inverted"]},
            {"set": "mar", "set_type": "masterpiece", "collector_number": "80", "border_color": "borderless",
             "frame_effects": ["inverted"]},
            {"set": "sld", "set_type": "box", "collector_number": "2120"},
            {"set": "plst", "set_type": "masters", "collector_number": "FDN-37"},
            {"set": "mbc"}, {"set": "mb2", "set_type": "masters"},
            {"set": "unk", "set_type": "funny", "collector_number": "CU06"},
            {"set": "brr", "set_type": "masterpiece", "frame": "1997", "collector_number": "125"},
            {"set": "tsx", "set_type": "token"}, {"set": "dgt", "digital": True},
        ))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cards.jsonl"
            path.write_text("".join(json.dumps(base | row) + "\n" for row in rows), encoding="utf-8")
            self.assertEqual(code_vocabulary(path),
                             {"CLU", "DDN", "HOC", "J22", "J25", "JMP", "MAR", "SLD", "TLE"})
