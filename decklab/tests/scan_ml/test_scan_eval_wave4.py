"""Regression tests for Wave 4 Scanner ML runtime, OCR eval, and set-model pipeline fixes."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib.scan import bundle
from decklab.lib.scan.eval import (
    collector_line_match,
    field_reader,
    ocr,
    ocr_engines,
    ocr_lines,
    ocr_tokens,
    printing_footer,
)
from scripts.set_models import audit_set_coverage, eval_set_model_coverage, set_model_oov
from scripts.set_models.lib import set_catalogue_codes, set_dataset_symbols, set_symbol_exceptions

ROOT = Path(__file__).resolve().parents[3]
NODE = shutil.which("node")


class TestWave4ScannerMlRegressions(unittest.TestCase):
    def test_bundle_status_distinguishes_missing_from_corrupt_and_catches_eof(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(bundle.bundle_status(root), (None, None))

            rev = "a" * 64
            rev_dir = root / rev
            rev_dir.mkdir()
            (root / "current").write_text(rev + "\n", encoding="ascii", newline="\n")
            (rev_dir / bundle.MANIFEST).write_text("{corrupt", encoding="utf-8")
            verified, err = bundle.bundle_status(root)
            self.assertIsNone(verified)
            self.assertIsNotNone(err)
            self.assertIn("incomplete", err)

            with mock.patch.object(bundle, "install", side_effect=EOFError("truncated stream")):
                rc = bundle.main(["install", str(root / "missing.zip")])
            self.assertEqual(rc, 1)

    def test_printing_footer_attested_printing_normalizes_unique_variant(self):
        registry = {
            "fdn": {"footer": {"families": ["fdn"]}},
            "fon": {"footer": {"families": ["fon"]}},
        }
        paper = [{"set": "fdn", "collector_number": "227"}]
        with mock.patch.object(ocr.cards, "has_set", return_value=False):
            # f0n -> fdn uniquely matches paper
            self.assertEqual(printing_footer._attested_printing({"set": "f0n", "number": "227"}, paper, registry), "fdn")
            # Ambiguous when both fdn and fon are in candidate printings
            both = [{"set": "fdn", "collector_number": "227"}, {"set": "fon", "collector_number": "227"}]
            self.assertIsNone(printing_footer._attested_printing({"set": "f0n", "number": "227"}, both, registry))
            # Unknown set with no match
            self.assertIsNone(printing_footer._attested_printing({"set": "zzz", "number": "999"}, paper, registry))

    def test_ocr_lines_print_year_and_trailing_suffixes(self):
        read = ocr_lines.read_lines(["2025", "FDN • EN"])
        self.assertEqual(read["numbers"], [])
        read_with_real = ocr_lines.read_lines(["C 0227", "FDN • EN", "2025"])
        self.assertEqual(read_with_real["numbers"], ["227"])

        # Trailing o/i/l suffixes must not turn into digits 0/1
        self.assertEqual(ocr_lines._number("0012o"), "12o")
        self.assertEqual(ocr_lines._number("0012i"), "12i")
        self.assertEqual(ocr_lines._number("1002l"), "1002l")

    def test_collector_line_match_rejects_english_words_and_keeps_rarity_years(self):
        registry = {code: {"footer": {"families": [code]}} for code in ("hop", "rav", "all", "dom", "vis", "one", "fdn")}
        paper = {("fdn", "227"): {"set": "fdn", "collector_number": "227"}}
        for noise in ("HOPES", "RAVEN", "ALLEN", "DOMES", "VISIT", "CHOOSE ONE. IT"):
            with self.subTest(noise=noise):
                res = collector_line_match.parse_views([["C 0227", "FDN • EN"], [noise]], paper, registry)
                self.assertEqual(res, {"set": "fdn", "number": "227", "language": "en"})

        # Rarity-qualified collector numbers in 1990-2099 survive
        self.assertEqual(collector_line_match._numbers("R 2024"), {"2024"})
        self.assertEqual(collector_line_match._numbers("1999 M"), {"1999"})
        # Bare 4-digit year is still rejected
        self.assertEqual(collector_line_match._numbers("2025"), set())

        # Rarity-prefixed split code normalization runs before _collector_prefix
        with mock.patch.object(ocr.cards, "has_set", return_value=False):
            self.assertEqual(
                collector_line_match.normalize_footer_line("C 15A EN", {"c15"}, registry),
                "C15 EN",
            )

    def test_field_reader_and_pwa_parse_greedy_fields_parity(self):
        cases = (
            ("FDNJP", "P 0042", ("fdn", "42")),
            ("PLSTEN", "T 0007", ("plst", "7")),
            ("C 17 • EN", "R 0227", ("c17", "227")),
            ("PM21EN", "M 0001", ("pm21", "1")),
            ("FDN • EN", "C19 EN", ("fdn", "")),
        )
        for code_txt, num_txt, (exp_code, exp_num) in cases:
            with self.subTest(code=code_txt, num=num_txt):
                self.assertEqual(field_reader.literal_value("code", code_txt), exp_code)
                self.assertEqual(field_reader.literal_value("number", num_txt), exp_num)
        if NODE:
            worker_url = (ROOT / "decklab" / "scanner_pwa" / "worker.js").resolve().as_uri()
            pairs_json = json.dumps([[c, n, ec, en] for c, n, (ec, en) in cases])
            script = f"""
            import assert from "node:assert/strict";
            import {{ parseGreedyFields }} from {json.dumps(worker_url)};
            for (const [c, n, ec, en] of {pairs_json}) {{
              assert.deepEqual(parseGreedyFields(c, n), {{ code: ec, number: en }});
            }}
            """
            proc = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}")

    def test_tsv_lines_merges_split_faint_footer_before_filtering(self):
        tsv = "\n".join([
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
            "5\t1\t1\t1\t1\t1\t10\t100\t40\t18\t0\tFDN",
            "5\t1\t2\t1\t1\t1\t60\t100\t28\t18\t0\tEN",
        ])
        lines = ocr_engines._tsv_lines(tsv)
        self.assertEqual(lines, ["FDN EN"])

    def test_shared_footer_choices_keeps_number_how_when_name_is_none(self):
        proposals = [{
            "set": "fdn", "collector_number": "227", "canonical_name": None,
            "how": "number", "set_name": "Foundations",
        }]
        read = {"sets": ["fdn"], "numbers": ["227"]}
        registry = {"fdn": {"footer": {"families": ["other"]}}}
        with mock.patch("decklab.lib.scan.set_model.catalogue", return_value=registry):
            out = ocr._shared_footer_choices(proposals, read, exact_title=None)
        self.assertEqual(out[0]["how"], "number")

    def test_propose_tokens_respects_known_set_code_guard(self):
        with (
            mock.patch.object(ocr_tokens, "known_set_code", return_value=True),
            mock.patch.object(ocr_tokens, "_set_variants", return_value=["tfd", "tfdn", "pfdn"]),
            mock.patch.object(ocr_tokens, "_token_printing", return_value=(None, [])) as tp,
        ):
            ocr_tokens.propose_tokens(["TFD • EN", "T 0001"])
        # Should stop after checking literal "tfd" without querying variants
        self.assertEqual([c.args[0] for c in tp.call_args_list], ["tfd"])

    def test_set_symbol_exceptions_and_catalogue_codes_mixed_frames(self):
        for code in (*set_symbol_exceptions.PUBLISHER_MARKS, *set_symbol_exceptions.PARENT_FRONT):
            rule = set_symbol_exceptions.footer_exception(code)
            self.assertIsNotNone(rule, code)
            self.assertFalse(rule["can_be_absent"], f"{code} footer must not be marked absent")
        for shadowed in ("eos", "sds", "sld"):
            self.assertNotIn(shadowed, set_catalogue_codes.VISIBLE_EXAMPLES)

        ody = set_catalogue_codes.footer_info(
            {"code": "ody", "set_type": "expansion", "released_at": "2001-10-01"},
            {"paper_printings": 353, "modern_normal": 0, "frames": {"1997": 352, "2015": 1}},
            None,
        )
        self.assertEqual((ody["status"], ody["can_be_absent"]), ("unmarked", True))
        ala = set_catalogue_codes.footer_info(
            {"code": "ala", "set_type": "expansion", "released_at": "2008-10-03"},
            {"paper_printings": 250, "modern_normal": 1, "frames": {"2003": 249, "2015": 1}},
            None,
        )
        self.assertEqual((ala["status"], ala["can_be_absent"], ala["families"]), ("conditional", True, ["ala"]))

    def test_set_dataset_symbols_rim_stays_outside_ink_crop(self):
        rng = random.Random(42)
        for _ in range(100):
            patch = set_dataset_symbols.render_symbol(None, Path("unused"), rng, "train")
            interior = patch.crop((0, 8, 160, 88))
            extrema = interior.getextrema()
            for lo, hi in extrema:
                self.assertEqual(lo, hi, "rim line spilled into _ink() interior (0, 8, 160, 88)")

    def test_set_model_oov_excludes_confusables_and_eval_coverage_checks(self):
        rng = random.Random(7)
        # Visual twin of M1O (0<->O) must never be emitted
        for _, ids in set_model_oov.code_identities({"m10"}, "holdout", 5, rng):
            for code in ids:
                self.assertNotEqual(code.translate(set_model_oov._CONFUSABLES), "M1O")

        # wrong_identity must be True when non-absent accepted_label is outside empty visible set
        obs = eval_set_model_coverage.cue_observation(
            "symbol",
            {"symbol_state": "present"},
            {"symbol": ("fdn",)},
            {"symbol": "present"},
            visible=(),
            observed={"symbol": {"label": "sym_fdn"}},
            source_set="zzz",
        )
        self.assertTrue(obs["wrong_identity"])

        # audit_set_coverage consults parent /sets released_at cutoff
        public_sets = [{"code": "fut", "released_at": "2099-01-01", "digital": False}]
        printings = [{
            "set": "fut", "released_at": "2020-01-01", "digital": False, "games": ["paper"],
            "type_line": "Instant", "layout": "normal",
        }]
        _, counts, _ = audit_set_coverage.independent_sources(public_sets, printings, "2026-01-01")
        self.assertNotIn("fut", counts)


if __name__ == "__main__":
    unittest.main()
