"""Catalogue coverage separates manual lookup, shared cues and an active absence gate."""
import gzip
import hashlib
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

from decklab.lib.api.scan_sets import result as resolver
from scripts import audit_set_coverage as audit


def entry(code, footer=(), glyph=(), *, symbol_status="own", footer_status="own", absent=False):
    return {"code": code, "name": code.upper(), "set_type": "expansion",
            "footer": {"status": footer_status, "families": list(footer)},
            "symbol": {"status": symbol_status, "families": list(glyph), "can_be_absent": absent}}


class SetCoverageTests(unittest.TestCase):
    def test_cli_cross_checks_immutable_sources_before_reporting_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api, bulk, output = root / "public.json", root / "bulk.jsonl.gz", root / "coverage.json"
            common = {"released_at": "2026-01-01", "digital": False}
            api.write_text(json.dumps({"has_more": False, "data": [common | {"code": "abc"}]}), encoding="utf8")
            with gzip.open(bulk, "wt", encoding="utf8") as file:
                file.write(json.dumps(common | {"set": "abc", "games": ["paper"], "name": "Fixture",
                                                "layout": "normal", "type_line": "Creature", "set_type": "core"}))
            digests = {name + "_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
                       for name, path in (("sets", api), ("bulk", bulk))}
            registry = {"schema": 1, "as_of": "2026-12-08", "sources": digests,
                        "sets": {"abc": entry("abc", ["abc"])}}
            path = root / "paper-set-catalogue.json"
            path.write_text(json.dumps(registry), encoding="utf8")
            meta = {"catalogue_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "sha256": hashlib.sha256(b"fixture").hexdigest(),
                    "labels": ["abc", "_unreadable"], "aliases": {"abc": ["abc"]},
                    "min_confidence": .8}
            for task in ("code", "symbol"):
                (root / f"{task}.onnx").write_bytes(b"fixture")
                (root / f"{task}.json").write_text(json.dumps(meta if task == "code" else
                                                  meta | {"labels": ["_unreadable"], "aliases": {}}), encoding="utf8")
            args = ["--models", str(root), "--public-sets", str(api), "--bulk", str(bulk), "--json", str(output)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(audit.main(args), 0)
                self.assertEqual(json.loads(output.read_bytes())["modes"], {"direct": 1})
                # Identical logical rows but different exact source bytes.
                api.write_bytes(api.read_bytes() + b"\n")
                self.assertEqual(audit.main(args), 1)
            self.assertIn("different public sets snapshot", json.loads(output.read_bytes())["issues"][0])

    def test_release_cutoff_preserves_bulk_and_registry_only_sets_and_card_scope(self):
        api_rows = [{"code": code, "released_at": released, "digital": digital}
                    for code, released, digital in (("reg", "2026-12-08", False), ("new", "2026-12-09", False),
                                                     ("net", "2022-01-01", True))]
        base = {"games": ["paper"], "released_at": "2024-01-01", "name": "Fixture",
                "type_line": "Creature", "layout": "normal", "set_type": "expansion"}
        rows = [base | values for values in ({"set": "blk"}, {"set": "tok", "set_type": "token",
                                                               "layout": "token", "type_line": "Token Creature"},
                                              {"set": "art", "layout": "art_series"},
                                              {"set": "net", "digital": True}, {"set": "net", "games": ["mtgo"]},
                                              {"set": "new", "released_at": "2026-12-09"})]
        api, counts, flows = audit.independent_sources(api_rows, rows, "2026-12-08")
        self.assertEqual(api, {"reg"})
        self.assertEqual(counts, {"blk": 1, "tok": 1, "art": 1})
        self.assertEqual(flows, {"blk": {"card"}, "tok": {"token"}, "art": {"other_insert"}})

    def test_all_manual_routes_and_calibrated_aliases_are_counted_separately(self):
        sets = {"abc": entry("abc", ["abc"], ["abc"]),
                "prm": entry("prm", ["abc"], ["abc"], footer_status="inherited", symbol_status="inherited"),
                "old": entry("old", absent=True, symbol_status="unmarked"),
                "unk": entry("unk", [], [], symbol_status="uncertain", footer_status="uncertain")}
        registry = {"sets": sets, "as_of": "2026-12-08", "symbol_assets": {"abc": {"label": "e000"}}}
        code = {"labels": ["abc", "prm", "old", "unk", "_unreadable"], "aliases": {"abc": ["abc", "prm"]},
                "catalogue_matches": {"old": ["old"], "unk": ["unk"]},
                "catalogue_sha256": "synthetic", "min_confidence": .8}
        symbol = {"labels": ["e000", "_absent", "_unreadable"], "aliases": {"e000": ["abc", "prm"]},
                  "min_confidence": .9, "min_absence_confidence": .95}
        counts = Counter(dict.fromkeys(sets, 2))
        def measure(s=symbol, route=resolver):
            return audit.coverage(registry, set(sets), counts, {}, code, s, route)
        result = measure()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["modes"], dict.fromkeys(
            ("direct", "shared_or_reproduced", "absence_group_only", "manual_only"), 1))
        self.assertEqual(result["sets"]["old"]["trained_code_labels"], [])
        self.assertEqual(result["sets"]["prm"]["trained_code_labels"], ["abc"])
        self.assertEqual(result["sets_with_unshared_positive_label"], 0)
        self.assertEqual(result["output_labels"]["code"]["reported_observed"], 4)
        self.assertEqual(result["sets"]["old"]["tentative_code_labels"], [])
        self.assertEqual(result["sets"]["unk"]["tentative_code_labels"], ["unk"])
        self.assertEqual(result["manual_only_with_tentative_match"], 1)
        disabled = measure(symbol | {"min_absence_confidence": 1})
        self.assertEqual(disabled["blank_symbol_group"], [])
        self.assertEqual(disabled["sets"]["old"]["mode"], "manual_only")
        def missing_row(entries, votes, states, observed):
            return resolver({k: v for k, v in entries.items() if k != "prm"}, votes, states, observed)
        missing = measure(route=missing_row)
        self.assertEqual(missing["missing_runtime"], ["prm"])
        self.assertTrue(any("declared catalogue aliases" in issue for issue in missing["issues"]))
        symbol_missing = measure(symbol | {"aliases": {}})
        self.assertTrue(any("runtime symbol votes differ" in issue for issue in symbol_missing["issues"]))

    def test_missing_physical_mark_labels_outside_catalogue_identifiers_fail_audit(self):
        sets = {"abc": entry("abc", ["prm"], ["physical"])}
        registry = {"sets": sets, "as_of": "2026-12-08", "symbol_assets": {"physical": {"label": "e000"}}}
        code = {"labels": ["abc", "_unreadable"], "min_confidence": .8, "catalogue_sha256": "fixture"}
        symbol = {"labels": ["_unreadable"], "min_confidence": .8}
        result = audit.coverage(registry, set(sets), Counter({"abc": 1}), {}, code, symbol, resolver)
        self.assertTrue(any("prm" in issue for issue in result["issues"]))
        self.assertTrue(any("e000" in issue for issue in result["issues"]))
