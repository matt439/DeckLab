"""Evaluation reads unchanged public fronts, isolates families and compares identical evidence."""
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from decklab.lib import scan_set_model
from scripts import eval_set_model_references as evaluate


def public_row(code, number, family):
    return {"id": f"{code}-{number}", "oracle_id": family, "set": code, "collector_number": number,
            "name": "Example card", "lang": "en", "games": ["paper"], "layout": "normal",
            "set_type": "expansion", "frame": "2015", "image_status": "highres_scan",
            "border_color": "black", "rarity": "common"}


class OriginalSetModelReferenceEval(unittest.TestCase):
    def test_cache_identity_and_oracle_group_holdout(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            rows = [public_row("con", "123★", "oracle-d"), public_row("abc", "11", "oracle-d"),
                    public_row("fdn", "12", "oracle-d"), public_row("fdn", "13", "oracle-a")]
            for size in ("normal", "large"):
                for code, number in (("con_", "123_2605"), ("abc", "11"), ("fdn", "12"), ("fdn", "13")):
                    directory = root / size / code
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / (number + ".jpg")).touch()
            bulk = root / "bulk.jsonl"
            bulk.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            cache = evaluate.cached_fronts(root, bulk)
            self.assertEqual(cache["con", "123★"], root / "large/con_/123_2605.jpg")
            holdout = evaluate.select_sources(cache, "holdout", 1, 48, bulk)
            development = evaluate.select_sources(cache, "development", 1, 48, bulk)
            self.assertEqual([row["oracle_id"] for row in holdout], ["oracle-d"])
            self.assertNotEqual(holdout[0]["set"], "fdn")
            self.assertEqual([row["id"] for row in development], ["fdn-13"])

    def test_exact_source_bytes_and_identical_ocr_with_and_without_models(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "public-front.jpg"
            # Invalid image on purpose. Decoders are mocked: the evaluator must
            # deliver these exact bytes to each scanner without re-encoding.
            data = b"fixture public JPEG bytes"
            path.write_bytes(data)
            row = public_row("abc", "15", "oracle-d")
            key = ("abc", "15")
            sibling = ("cde", "17")
            candidates = {key: row, sibling: public_row(*sibling, "oracle-d")}
            gallery = [(*key, path), (*sibling, path)]
            meta = {"code": {"labels": ["abc", "cde", "_unreadable"]}, "symbol": {"aliases": {}}}
            with (patch.object(evaluate, "known_candidates", return_value=(candidates, set(candidates), gallery)),
                  patch.object(evaluate.scan_visual, "identify", return_value=None) as art,
                  patch.object(evaluate.scan_printing_footer, "evidence", return_value={"set": "abc"}) as ocr,
                  patch.object(evaluate.scan_printing_match, "rank",
                               side_effect=lambda photo, refs, corners: ([r[:2] for r in refs], len(refs))),
                  patch.object(scan_set_model, "predict", return_value={"code": [("abc", 1.)]}) as predict,
                  patch.object(scan_set_model, "evidence", return_value={"code": ("abc",)}) as evidence):
                result = evaluate.measure(row, {key: path}, Path(folder), meta, with_ocr=True)
            self.assertEqual(result["image_sha256"], hashlib.sha256(data).hexdigest())
            art.assert_called_once_with(data)
            ocr.assert_called_once()
            self.assertEqual(ocr.call_args.args[0], data)
            for model in (predict, evidence):
                self.assertEqual([call.args[0] for call in model.call_args_list], [data, data])
                self.assertIsNone(model.call_args_list[-1].args[1])  # allow the production guide fallback
            withheld = result["view"]["ranking"]["withheld"]
            self.assertIsNone(withheld["baseline"]["set"])
            self.assertEqual(withheld["baseline_with_ocr"]["set"], 1)
            self.assertEqual(withheld["fused_with_ocr"]["set"], 1)
