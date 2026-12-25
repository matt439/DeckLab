"""Python<->JS parity tests for unmarked-edition (_absent) classification in Deck Lab Scanner PWA."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest import mock

from decklab.lib.scan import set_model


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerAbsenceParityTests(unittest.TestCase):
    def _run_node(self, script: str) -> dict:
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=str(PWA_DIR),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Node failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
        return json.loads(proc.stdout)

    def test_constants_and_may_reproduce_front_parity(self):
        cases = [
            ("mb1", "10"),
            ("fmb1", "1"),
            ("mb2", "1"),
            ("mb2", "264"),
            ("mb2", "265"),
            ("mb2", "999"),
            ("mb2", "1a"),
            ("mbc", "12"),
            ("lea", "161"),
            ("plst", "LEA-161"),
        ]
        py_repro = [set_model.may_reproduce_front(c) for c in cases]
        out = self._run_node(
            f"""
            import {{ EARLY_NAMES, STAMPED_REPRINTS, mayReproduceFront }} from "./worker/absence.js";
            const cases = {json.dumps(cases)};
            console.log(JSON.stringify({{
              early: EARLY_NAMES,
              stamped: Array.from(STAMPED_REPRINTS).sort(),
              repro: cases.map(([s, n]) => mayReproduceFront(s, n)),
            }}));
            """
        )
        self.assertEqual(out["early"], set_model.EARLY_NAMES)
        self.assertEqual(out["stamped"], sorted(set_model.STAMPED_REPRINTS))
        self.assertEqual(out["repro"], py_repro)

    def test_classify_set_scores_absence_parity(self):
        metas = {
            "code": {
                "labels": ["_unreadable", "_absent", "fdn"],
                "min_confidence": 0.70,
                "min_absence_confidence": 0.80,
                "aliases": {"fdn": ["fdn"]},
                "catalogue_sha256": "abc",
                "catalogue_matches": {},
            },
            "symbol": {
                "labels": ["_unreadable", "_absent", "sym_fdn"],
                "min_confidence": 0.70,
                "min_absence_confidence": 0.85,
                "aliases": {"sym_fdn": ["fdn"]},
                "catalogue_sha256": "abc",
                "catalogue_matches": {},
            },
        }
        py_models = {k: (None, v) for k, v in metas.items()}
        scenarios = [
            # 1. Direct absence meeting threshold on both tasks.
            ("direct_absent", {"code": [["_absent", 0.88]], "symbol": [["_absent", 0.90]]}, ["code", "symbol"]),
            # 2. Below-threshold absence rejected on code, so no corroboration for symbol either.
            ("below_thresh", {"code": [["_absent", 0.72]], "symbol": [["_absent", 0.60]]}, ["code", "symbol"]),
            # 3. Secondary corroboration: symbol unreadable + code absent -> symbol becomes absent with basis.
            ("corroborated", {"code": [["_absent", 0.92]], "symbol": [["_unreadable", 0.80]]}, ["code", "symbol"]),
            # 4. Secondary corroboration with low-confidence positive symbol label.
            ("corroborated_weak_sym", {"code": [["_absent", 0.92]], "symbol": [["sym_fdn", 0.40]]}, ["code", "symbol"]),
            # 5. High-confidence positive symbol label is NEVER overridden by legacy footer absence.
            ("positive_sym_kept", {"code": [["_absent", 0.92]], "symbol": [["sym_fdn", 0.95]]}, ["code", "symbol"]),
            # 6. Omitted absenceCapable preserves legacy vote behavior.
            ("no_absence_capable", {"code": [["fdn", 0.90]], "symbol": [["sym_fdn", 0.91]]}, []),
            # 7. Absence-capable task ignores positive vote label.
            ("absent_task_no_vote", {"code": [["fdn", 0.99]], "symbol": [["sym_fdn", 0.95]]}, ["code"]),
        ]
        py_results = {}
        for name, scores, capable in scenarios:
            py_scores = {k: [tuple(x) for x in v] for k, v in scores.items()}
            votes, states, observed = set_model.classify_scores(py_scores, py_models, set(capable))
            py_results[name] = {
                "votes": {k: list(v) for k, v in votes.items()},
                "states": states,
                "observed": observed,
            }

        out = self._run_node(
            f"""
            import {{ classifySetScores }} from "./worker/ctc.js";
            const metas = {json.dumps(metas)};
            const scenarios = {json.dumps(scenarios)};
            const results = {{}};
            for (const [name, scores, capable] of scenarios) {{
              results[name] = capable.length
                ? classifySetScores(scores, metas, new Set(capable))
                : classifySetScores(scores, metas);
            }}
            console.log(JSON.stringify(results));
            """
        )
        for name, _, _ in scenarios:
            self.assertEqual(out[name], py_results[name], f"Mismatch in scenario {name}")

    def test_unmarked_printings_and_ranker_tie_review_parity(self):
        registry = {
            "lea": {"name": "Limited Edition Alpha", "symbol": {"status": "absent", "can_be_absent": True}, "footer": {"status": "absent", "families": []}},
            "leb": {"name": "Limited Edition Beta", "symbol": {"status": "absent", "can_be_absent": True}, "footer": {"status": "absent", "families": []}},
            "2ed": {"name": "Unlimited Edition", "symbol": {"status": "absent", "can_be_absent": True}, "footer": {"status": "absent", "families": []}},
            "5ed": {"name": "Fifth Edition", "symbol": {"status": "absent", "can_be_absent": True}, "footer": {"status": "absent", "families": []}},
            "cstm": {"name": "Custom Unmarked", "symbol": {"status": "mixed", "can_be_absent": True}, "footer": {"status": "absent", "families": []}},
            "fdn": {"name": "Foundations", "symbol": {"status": "own", "can_be_absent": False}, "footer": {"status": "own", "families": ["fdn"]}},
            "mb2": {"name": "Mystery Booster 2", "symbol": {"status": "mixed"}, "footer": {"status": "mixed", "families": ["mb2"]}},
            "mb1": {"name": "Mystery Booster", "symbol": {"status": "mixed"}, "footer": {"status": "mixed", "families": ["mb1"]}},
            "plst": {"name": "The List", "symbol": {"status": "mixed"}, "footer": {"status": "mixed", "families": []}},
        }
        items = [
            {"name": "Lightning Bolt", "set": "lea", "collector_number": "161", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "leb", "collector_number": "161", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "2ed", "collector_number": "161", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "5ed", "collector_number": "161", "lang": "zhs", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "5ed", "collector_number": "162", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "cstm", "collector_number": "1", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "fdn", "collector_number": "1", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "mb2", "collector_number": "100", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "mb2", "collector_number": "300", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "mb1", "collector_number": "50", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
            {"name": "Lightning Bolt", "set": "plst", "collector_number": "LEA-161", "lang": "en", "illustration_id": "art-bolt", "finishes": ["nonfoil"]},
        ]
        by_key = {(r["set"], r["collector_number"]): r for r in items}
        with mock.patch.object(set_model, "catalogue", return_value=registry):
            py_unmarked = sorted(f"{s}:{n}" for s, n in set_model.unmarked_printings(by_key, {"illustration_id": "art-bolt"}))

        out = self._run_node(
            f"""
            import {{ unmarkedPrintingKeys }} from "./worker/absence.js";
            import {{ rankCandidatePrintings }} from "./worker/ranker.js";
            const items = {json.dumps(items)};
            const registry = {json.dumps(registry)};
            const jsUnmarked = Array.from(unmarkedPrintingKeys(items, "art-bolt", registry)).sort();

            const buildDb = (rowsIn) => {{
              const names = ["Lightning Bolt"], illustrations = ["art-bolt"];
              const sets = Object.fromEntries(Object.entries(registry).map(([k, v]) => [k, v.name]));
              const rows = rowsIn.map((r) => [0, r.set, r.collector_number, 1, `${{r.set}}-${{r.collector_number}}`, 0, "", "common", r.lang]);
              const by_name = {{ "lightning bolt": rows.map((_, i) => i) }};
              const by_illustration = [rows.map((_, i) => i)];
              return {{ db: {{ names, illustrations, sets, rows, by_name, by_illustration }}, illusIndex: new Map([["art-bolt", 0]]) }};
            }};
            // Alpha vs Beta tie with symbol absent -> both get +20 sym-absent, confidence must be "review".
            const ab = buildDb([items[0], items[1], items[6]]);
            const tied = rankCandidatePrintings({{
              artCandidates: [{{ name: "Lightning Bolt", illustration_id: "art-bolt", score: 0.92 }}],
              titleMatchName: "Lightning Bolt",
              ctcResult: null, greedyCode: "", greedyNumber: "",
              setVotes: {{}}, setObserved: {{}}, setStates: {{ symbol: "absent", code: "absent" }},
              foilResult: {{ finish: "unknown" }},
              printingsDb: ab.db, illusIndex: ab.illusIndex, registry,
            }});
            // Positive symbol vote suppresses sym-absent fallback boost.
            const voted = rankCandidatePrintings({{
              artCandidates: [{{ name: "Lightning Bolt", illustration_id: "art-bolt", score: 0.92 }}],
              titleMatchName: "Lightning Bolt",
              ctcResult: null, greedyCode: "", greedyNumber: "",
              setVotes: {{ symbol: ["fdn"] }}, setObserved: {{}}, setStates: {{ symbol: "absent", code: "absent" }},
              foilResult: {{ finish: "unknown" }},
              printingsDb: ab.db, illusIndex: ab.illusIndex, registry,
            }});
            console.log(JSON.stringify({{ jsUnmarked, tied, voted }}));
            """
        )
        self.assertEqual(out["jsUnmarked"], py_unmarked)
        self.assertIn("lea:161", out["jsUnmarked"])
        self.assertIn("leb:161", out["jsUnmarked"])
        self.assertIn("2ed:161", out["jsUnmarked"])
        self.assertIn("5ed:162", out["jsUnmarked"])
        self.assertNotIn("5ed:161", out["jsUnmarked"])  # 5ed zhs excluded
        self.assertIn("cstm:1", out["jsUnmarked"])
        self.assertNotIn("fdn:1", out["jsUnmarked"])
        self.assertNotIn("mb2:100", out["jsUnmarked"])  # MB2 1..264 excluded
        self.assertIn("mb2:300", out["jsUnmarked"])
        self.assertIn("mb1:50", out["jsUnmarked"])
        self.assertIn("plst:LEA-161", out["jsUnmarked"])

        # Tied Alpha/Beta must stay "review" with sym-absent boost.
        self.assertEqual(out["tied"]["confidence"], "review")
        self.assertIn("sym-absent", out["tied"]["reasons"])
        self.assertEqual(out["tied"]["candidates"][0]["score"], out["tied"]["candidates"][1]["score"])
        self.assertNotIn("sym-absent", out["tied"]["candidates"][2]["reasons"])

        # Positive vote suppresses sym-absent and picks FDN.
        self.assertEqual(out["voted"]["set"], "fdn")
        self.assertIn("sym-cnn", out["voted"]["reasons"])
        self.assertNotIn("sym-absent", out["voted"]["reasons"])

    def test_detect_legacy_footer_and_unmarked_symbol_patch_guards(self):
        out = self._run_node(
            """
            import { computeHomography } from "./geometry.js";
            import { detectLegacyFooterPatch, detectUnmarkedSymbolPatch } from "./worker/absence.js";

            const W = 1000, H = 1395;
            const makeCard = (borderRgb, bodyRgb, drawCredit, drawSlotNoise) => {
              const rgba = new Uint8Array(W * H * 4);
              for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
                const p = (y * W + x) * 4;
                const isBorder = y >= 1340 || y < 50 || x < 45 || x >= 955;
                const c = isBorder ? borderRgb : bodyRgb;
                rgba[p] = c[0]; rgba[p + 1] = c[1]; rgba[p + 2] = c[2]; rgba[p + 3] = 255;
              }
              if (drawCredit) {
                for (let k = 0; k < 8; k++) {
                  const x0 = 200 + k * 25;
                  for (let y = 1285; y < 1300; y++) for (let x = x0; x < x0 + 8; x++) {
                    const p = (y * W + x) * 4;
                    rgba[p] = 240; rgba[p + 1] = 240; rgba[p + 2] = 240;
                  }
                }
              }
              if (drawSlotNoise) {
                for (let k = 0; k < 4; k++) {
                  const x0 = 56 + k * 18;
                  for (let y = 1320; y < 1336; y++) for (let x = x0; x < x0 + 6; x++) {
                    const p = (y * W + x) * 4;
                    rgba[p] = 245; rgba[p + 1] = 245; rgba[p + 2] = 245;
                  }
                }
              } else {
                // Subtle vintage halftone variation (>= 3 p90-p10, smooth after blur).
                for (let y = 1315; y < 1340; y++) for (let x = 40; x < 160; x++) {
                  const p = (y * W + x) * 4;
                  const bump = (x % 2 === 0) ? 6 : -6;
                  rgba[p] = Math.max(0, Math.min(255, rgba[p] + bump));
                  rgba[p + 1] = Math.max(0, Math.min(255, rgba[p + 1] + bump));
                  rgba[p + 2] = Math.max(0, Math.min(255, rgba[p + 2] + bump));
                }
              }
              return rgba;
            };
            const cardToSrc = computeHomography([[0, 0], [1000, 0], [1000, 1395], [0, 1395]], [[0, 0], [W, 0], [W, H], [0, H]]);
            // Use slightly inset source canvas so native corners satisfy >= 1 and < srcW - 1.
            const SW = 1040, SH = 1435;
            const embed = (card) => {
              const out = new Uint8Array(SW * SH * 4);
              for (let y = 0; y < H; y++) out.set(card.subarray(y * W * 4, (y + 1) * W * 4), ((y + 20) * SW + 20) * 4);
              return out;
            };
            const h = computeHomography([[0, 0], [1000, 0], [1000, 1395], [0, 1395]], [[20, 20], [1020, 20], [1020, 1415], [20, 1415]]);
            const pos = detectLegacyFooterPatch(embed(makeCard([18, 18, 20], [120, 80, 60], true, false)), SW, SH, h);
            const badBorder = detectLegacyFooterPatch(embed(makeCard([128, 128, 128], [120, 80, 60], true, false)), SW, SH, h);
            const noCredit = detectLegacyFooterPatch(embed(makeCard([18, 18, 20], [120, 80, 60], false, false)), SW, SH, h);
            const noisySlot = detectLegacyFooterPatch(embed(makeCard([18, 18, 20], [120, 80, 60], true, true)), SW, SH, h);
            const blankSym = detectUnmarkedSymbolPatch(embed(makeCard([18, 18, 20], [120, 120, 120], false, false)), SW, SH, h);
            console.log(JSON.stringify({
              posLen: pos ? pos.length : 0,
              badBorder,
              noCredit,
              noisySlot,
              blankSym,
            }));
            """
        )
        self.assertEqual(out["posLen"], 128 * 48 * 4)
        self.assertIsNone(out["badBorder"])
        self.assertIsNone(out["noCredit"])
        self.assertIsNone(out["noisySlot"])
        self.assertIsNone(out["blankSym"])


if __name__ == "__main__":
    unittest.main()
