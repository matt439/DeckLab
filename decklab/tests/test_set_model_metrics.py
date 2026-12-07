"""Synthetic tuning, abstention and held-out metrics for the optional set classifiers."""
import json
import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from scripts import set_model_metrics as metrics


@unittest.skipUnless(np is not None, "optional NumPy training dependency unavailable")
class SetModelMetricsTests(unittest.TestCase):
    def test_halves_are_stratified_seeded_and_exhaustive(self):
        rows = [{"label": label, "condition": condition}
                for label in ("a", "b") for condition in ("clean", "partial") for _ in range(5)]
        rows.extend([{"label": "single", "condition": "only"}, {"label": "other", "condition": "only"}])
        tune, held = metrics.partition_validation(rows, 7)
        self.assertEqual(set(tune) | set(held), set(range(len(rows))))
        self.assertFalse(set(tune) & set(held))
        self.assertEqual(len(tune), len(held))
        for label in ("a", "b"):
            for condition in ("clean", "partial"):
                self.assertIn(sum(rows[i] == {"label": label, "condition": condition} for i in tune), (2, 3))
        self.assertEqual(list(tune), list(metrics.partition_validation(rows, 7)[0]))
        self.assertNotEqual(list(tune), list(metrics.partition_validation(rows, 8)[0]))
        self.assertEqual(tuple(map(len, metrics.partition_validation(rows[-2:], 2))), (1, 1))

    def test_threshold_accepts_whole_tied_groups_and_keeps_unreadable_out(self):
        labels = ["a", "b", "_unreadable"]
        x = np.array([[10, 0, 0]] * 180 + [[4, 2, 0]] * 30 + [[0, 0, 20]] * 3)
        y = [0] * 205 + [1] * 5 + [2] * 3
        temp, cutoff = metrics.calibrate(x, y, labels)
        self.assertGreater(temp, 0)
        self.assertLess(cutoff, 1)
        report = metrics.evaluate(x, y, labels, ["clean"] * len(y), temp, cutoff)
        self.assertEqual(report["accepted_count"], 180)
        self.assertEqual(report["accepted_precision"], 1)
        self.assertEqual(report["unreadable_recall"], 1)
        self.assertEqual(report["by_condition"]["clean"]["count"], 213)
        json.dumps(report, allow_nan=False)

    def test_variants_stay_together_and_both_splits_cover_negative_kinds(self):
        rows = [{"label": "_unreadable", "condition": condition, "negative_kind": kind,
                 "unsupported_identity": f"{kind}-{identity}"} for kind in ("glyph", "lookalike")
                for identity in range(6) for condition in ("clean", "blur", "grain")]
        rows.extend({"label": "_unreadable", "condition": "clean", "negative_kind": "empty"} for _ in range(6))
        tune, hold = metrics.partition_validation(rows, 17)
        self.assertEqual(len(tune), len(hold))
        for indices in (tune, hold):
            self.assertEqual({rows[i]["negative_kind"] for i in indices}, {"glyph", "lookalike", "empty"})
        def identities(indices):
            return {rows[i]["unsupported_identity"] for i in indices if "unsupported_identity" in rows[i]}
        self.assertFalse(identities(tune) & identities(hold))
        with self.assertRaisesRegex(ValueError, "independent"):
            metrics.partition_validation(rows[:3], 17)

    def test_false_vote_limit_can_raise_threshold_despite_high_overall_precision(self):
        labels = ["fdn", "m21", "_unreadable"]
        x = [[10, 0, 0]] * 500 + [[3, 0, 0]] * 206 + [[0, 0, 8]] * 194
        y = ["fdn"] * 700 + ["_unreadable"] * 200
        groups = [""] * 700 + ["neighbour"] * 100 + ["fragment"] * 100
        temp, permissive = metrics.calibrate(x, y, labels)
        _, cutoff = metrics.calibrate(x, y, labels, unknown_groups=groups)
        self.assertLess(permissive, cutoff)
        self.assertLess(cutoff, 1)
        before = metrics.unknown_report(x, y, labels, groups, temp, permissive)
        after = metrics.unknown_report(x, y, labels, groups, temp, cutoff)
        self.assertEqual(before["neighbour"]["false_votes"], 6)
        self.assertEqual(before["fragment"]["false_votes"], 0)
        self.assertEqual(after["neighbour"]["false_votes"], 0)
        self.assertLess(after["neighbour"]["false_vote_upper95"], 0.05)
        self.assertGreater(before["neighbour"]["false_vote_upper95"], 0.05)
        json.dumps(after, allow_nan=False)

    def test_unknown_group_needs_enough_support_even_with_zero_errors(self):
        labels = ["fdn", "_unreadable"]
        y = ["fdn"] * 200 + ["_unreadable"] * 52
        x = [[8, 0]] * 200 + [[0, 8]] * 52
        groups = ["known-ignored"] * 200 + ["unknown"] * 52
        temp, cutoff = metrics.calibrate(x, y, labels, unknown_groups=groups)
        self.assertLess(cutoff, 1)
        self.assertEqual(set(metrics.unknown_report(x, y, labels, groups, temp, cutoff)), {"unknown"})
        self.assertEqual(metrics.calibrate(x[:-1], y[:-1], labels, unknown_groups=groups[:-1])[1], 1)
        self.assertEqual(metrics.calibrate(x, y, labels, unknown_groups=[""] * len(y))[1], 1)

    def test_disabled_threshold_handles_saturation_and_missing_subgroups(self):
        labels = ["fdn", "_unreadable"]
        x = [[10000, -10000], [10000, -10000]]
        y = ["fdn", "fdn"]
        temp, cutoff = metrics.calibrate(x, y, labels)
        self.assertEqual(cutoff, 1)
        result = metrics.evaluate(x, y, labels, ["clean", "partial"], temp, cutoff)
        self.assertEqual(result["accepted_count"], 0)
        self.assertIsNone(result["accepted_precision"])
        self.assertIsNone(result["unreadable_recall"])
        self.assertEqual(result["class_support"], {"represented": 1, "total": 2, "min": 0, "max": 2})
        self.assertEqual(result["top3"], 1)
        self.assertEqual(result["nll"], 0)

    def test_incorrect_confident_votes_include_unreadable_truth(self):
        labels = ["fdn", "m21", "_unreadable", "m20"]
        x = [[4, 1, 0, -1], [4, 1, 0, -1], [1, 0, 7, 2]]
        report = metrics.evaluate(x, ["m20", "_unreadable", "_unreadable"], labels,
                                  ["partial", "blank", "blank"], 1, 0.5)
        self.assertEqual(report["known_top3"], 0)
        self.assertEqual(report["top3"], 2 / 3)
        self.assertEqual(report["accepted_wrong"], 2)
        self.assertEqual(report["unreadable_accepted"], 1)
        self.assertEqual(report["by_condition"]["blank"]["accepted_precision"], 0)
        self.assertEqual(report["wrong_coverage"], 2 / 3)
        self.assertEqual(report["unreadable_recall"], 0.5)
        json.dumps(report, allow_nan=False)
