"""The unmarked picker uses ordinary catalog keys and uncertainty has separate accounting."""
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from decklab.lib import cards, scan_set_model
from decklab.lib.api import collection_edit
from scripts import eval_set_model_coverage as coverage


class UnmarkedPrintingCoverage(unittest.TestCase):
    def test_public_printings_picker_accepts_json_keys_and_flags_real_unmarked_editions(self):
        # Scryfall's persisted JSON index returns a list for each composite key.
        rows = {(code, str(i)): {"name": "Fixture", "set": code, "collector_number": str(i),
                                 "released_at": "", "finishes": ["nonfoil"], "digital": False, "games": ["paper"]}
                for i, code in enumerate(("lea", "leb", "2ed", "3ed", "m21"))}
        with (patch.object(collection_edit, "_require_cards"), patch.object(cards, "resolve", return_value="Fixture"),
              patch.object(cards, "named_printing_keys", return_value=[list(key) for key in rows]),
              patch.object(cards, "printing", side_effect=lambda *key: rows[key]),
              patch.object(scan_set_model, "catalogue", return_value={})):
            offered = collection_edit.printings_view("Fixture")["printings"]
        self.assertEqual({p["set"] for p in offered}, {"lea", "leb", "2ed", "3ed", "m21"})
        self.assertEqual({p["set"] for p in offered if p.get("unmarked_candidate")}, {"lea", "leb", "2ed", "3ed"})

    def test_unknown_label_and_unreadable_vote_never_count_as_clean_absence(self):
        truth = {"symbol_state": "present", "symbol_identity": "abc"}
        unseen = coverage.cue_observation("symbol", truth, {}, {"symbol": "unreadable"})
        self.assertFalse(unseen["false_absence"])
        false_blank = coverage.cue_observation("symbol", truth, {}, {"symbol": "absent"})
        self.assertTrue(false_blank["false_absence"])
        unknown = coverage.cue_observation("symbol", {}, {"symbol": ("abc",)}, {"symbol": "present"})
        self.assertFalse(unknown["wrong_identity"])
        self.assertFalse(unknown["correct_identity"])

    def test_visible_shape_is_scored_separately_from_a_tentative_catalogue_match(self):
        row = coverage.cue_observation(
            "symbol", {"symbol_state": "present", "symbol_identity": "j20"}, {}, {"symbol": "present"},
            [("e96a", .99)], {"e96a"}, {"symbol": {"label": "e96a", "catalogue_matches": ["pj21"]}}, "pj21")
        self.assertEqual(row["raw_rank"], 1)
        self.assertTrue(row["correct_identity"])
        self.assertFalse(row["contains_physical_set"])
        self.assertTrue(row["tentatively_contains_physical_set"])

    def test_source_label_blinding_and_integrity(self):
        row = {"set": "lea", "number": "1", "oracle_id": "fixture-family", "code_state": "absent",
               "symbol_state": "absent", "sha256": hashlib.sha256(b"original").hexdigest()}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "labels.jsonl"
            path.write_text(json.dumps(row), encoding="utf-8")
            self.assertEqual(coverage.load_truth(path)[("lea", "1")], row)
            path.write_text(json.dumps({**row, "oracle_id": sorted(coverage.DEVELOPMENT_FAMILIES)[0]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "development"):
                coverage.load_truth(path)

    def test_visual_reference_holdout_excludes_registry_exemplars_and_promo_development_families(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            bulk = root / "bulk.jsonl"
            bulk.write_text(json.dumps({"set": "abc", "collector_number": "7★", "oracle_id": "family"}) + "\n",
                            encoding="utf-8")
            registry = root / "catalogue.json"
            registry.write_text(json.dumps({"sets": {"abc": {
                "symbol": {"sources": ["https://scryfall.com/card/abc/7%E2%98%85/example"]},
                "footer": {"sources": ["https://scryfall.com/sets/abc"]}}}}), encoding="utf-8")
            promo = root / "promo.jsonl"
            promo.write_text(json.dumps({"set": "xyz", "oracle_id": "promo-family"}), encoding="utf-8")
            exemplars, families, development = coverage.development_sources(bulk, registry, promo)
            self.assertEqual(exemplars, {("abc", "7★")})
            self.assertEqual(families, {"family"})
            self.assertIn("promo-family", development)
            for key, oracle in ((("abc", "7★"), "family"), (("uvw", "8"), "promo-family")):
                with self.assertRaisesRegex(ValueError, "development family"):
                    coverage.sources(bulk, {}, {key: {"oracle_id": oracle}}, 2, 10,
                                     (exemplars, families, development))

    def test_identical_front_sibling_is_withheld_from_images_but_remains_a_possible_printing(self):
        keys = [("ced", "233"), ("cei", "233"), ("leb", "233")]
        paper = [{"set": s, "collector_number": n} for s, n in keys]
        with TemporaryDirectory() as folder:
            cache = {k: Path(folder) / (k[0] + ".jpg") for k in keys}
            for key, path in cache.items():
                path.write_bytes(b"other" if key[0] == "leb" else b"same")

            def review_query(photo, name):
                images, _, _ = coverage.review._references(paper, {}, [])
                self.assertEqual([r[:2] for r in images], [("leb", "233")])
                return {"compared": len(images), "unmarked_choices": paper, "proposals": []}

            with (patch.object(cards, "named_printing_keys", return_value=keys),
                  patch.object(coverage.review, "review", side_effect=review_query)):
                result = coverage.printing_workflow(b"same", {**paper[0], "name": "Fixture"}, cache,
                                                    Path(folder), None, hashlib.sha256(b"same").hexdigest())
            self.assertEqual(result["identical_reference_siblings_withheld"], [("cei", "233")])
            self.assertEqual(result["unmarked_sets"], ["ced", "cei", "leb"])
