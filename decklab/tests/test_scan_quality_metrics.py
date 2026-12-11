"""Field decisions on real or simulated card presentations."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import scan_quality_metrics as metrics


class ScanQualityMetrics(unittest.TestCase):
    def test_name_error_rate_counts_every_wrong_entry_including_extra_captures(self):
        rows = [{"expected": {"name": "A"}, "accepted": {"name": name}}
                for name in ("A", "B")]
        rows += [{"expected": None, "accepted": {"name": "A"}},
                 {"expected": {"name": "C"}, "accepted": {}, "missed_capture": True}]
        result = metrics.evaluate(rows)["operational_name"]
        rate = result["false_discovery_rate"]
        self.assertEqual((rate["numerator"], rate["denominator"]), (2, 3))
        self.assertEqual(result["wrong_card_names"], 1)
        self.assertEqual(result["phantom_no_card_names"], 1)
        self.assertTrue(result["complete_labels"])
        self.assertEqual(result["precision"]["estimate"], 1 / 3)
        self.assertAlmostEqual(rate["upper_bound_95"], 1 - result["precision"]["lower_bound_95"])
        self.assertAlmostEqual(result["expected_errors_per_3000_automatic_names"], 2000)
        self.assertGreater(result["upper_95_errors_per_3000_automatic_names"], 2000)

    def test_unknown_name_acceptance_prevents_target_claim_and_empty_denominators_are_unknown(self):
        row = {"expected": {"name": "A"}, "accepted": {"name": "A"}}
        unknown = {"expected": {}, "accepted": {"name": "B"}}
        partial = metrics.evaluate([row, unknown])["operational_name"]
        self.assertEqual(partial["unlabelled_accepted"], 1)
        self.assertFalse(partial["complete_labels"])
        self.assertEqual(partial["false_discovery_rate"]["denominator"], 1)
        self.assertIsNone(partial["false_discovery_rate"]["point_meets_target"])
        self.assertIsNone(partial["precision"]["lower_bound_meets_target"])
        empty = metrics.evaluate([{"expected": {"name": "A"}, "accepted": {}}])["operational_name"]
        self.assertIsNone(empty["false_discovery_rate"]["upper_bound_95"])
        self.assertIsNone(empty["expected_errors_per_3000_automatic_names"])

    def test_zero_observed_wrong_names_needs_many_independent_acceptances(self):
        row = {"expected": {"name": "A"}, "accepted": {"name": "A"}}
        result = metrics.evaluate([row] * 3000)["operational_name"]
        rate = result["false_discovery_rate"]
        self.assertEqual(rate["target"], 1 / 300000)
        self.assertEqual(rate["estimate"], 0.)
        self.assertAlmostEqual(rate["upper_bound_95"], 1 - .05 ** (1 / 3000))
        self.assertTrue(rate["point_meets_target"])
        self.assertFalse(rate["upper_bound_meets_target"])
        self.assertEqual(result["precision"]["minimum_independent_all_correct"], 898719)

    def test_only_declared_complete_audits_measure_wrong_names_per_audit(self):
        def row(group):
            return {"audit_id": group, "expected": {"name": "A"}, "accepted": {"name": "A"}}
        rows = [row("first")] * 3000 + [row("second")] * 3000
        # The physical card is counted once. Mistaking a second view of it for an extra copy is a phantom.
        rows.append({"audit_id": "second", "expected": None, "accepted": {"name": "A"}})
        undeclared = metrics.evaluate(rows)["audit_name"]
        self.assertEqual(undeclared["completed_audits"], 0)
        self.assertIsNone(undeclared["zero_wrong_rate"]["estimate"])
        result = metrics.evaluate(rows, complete_audits=["first", "second"])["audit_name"]
        self.assertEqual(result["completed_audits"], 2)
        self.assertEqual(result["audits_with_wrong_names"], 1)
        self.assertEqual(result["phantom_no_card_names"], 1)
        self.assertEqual(result["zero_wrong_rate"]["estimate"], .5)
        self.assertEqual(result["zero_wrong_rate"]["target"], .99)
        self.assertEqual(result["zero_wrong_rate"]["minimum_independent_all_correct"], 299)
        for incomplete in (rows[:2999], rows[:2999] + [{"audit_id": "first", "expected": {}, "accepted": {}}]):
            with self.subTest(len=len(incomplete)), self.assertRaises(ValueError):
                metrics.evaluate(incomplete, complete_audits=["first"])

    def test_one_sided_exact_lower_bound_for_small_and_large_counts(self):
        self.assertIsNone(metrics._lower_bound_95(0, 0))
        self.assertEqual(metrics._lower_bound_95(0, 5), 0.)
        self.assertAlmostEqual(metrics._lower_bound_95(1, 1), .05)
        self.assertAlmostEqual(metrics._lower_bound_95(20, 20), .05 ** (1 / 20), places=14)
        # Inversions of the exact binomial upper tail (Beta(k, n-k+1) 5th percentiles).
        for k, n, expected in [(9, 10, .6058366975634952), (999999, 1000000, .9999952561443618),
                               (500000, 1000000, .4991770739494771), (25000, 100000, .24774806597739812)]:
            with self.subTest(k=k, n=n):
                self.assertAlmostEqual(metrics._lower_bound_95(k, n), expected, places=11)

    def test_missed_and_wrong_stay_in_sensitivity_and_challenges_use_only_designated_impostor(self):
        truth = {"name": "A", "set": "abc"}
        challenge = {"name": "B", "set": "xyz"}
        rows = [{"expected": truth, "impostor": challenge, "accepted": accepted}
                for accepted in (truth, {"name": "B"}, {"name": "C", "set": "xyz"})]
        rows += [{"expected": truth, "impostor": challenge, "accepted": {}, "missed_capture": True},
                 {"expected": {"name": "A"}, "accepted": {"set": "def"}},
                 {"expected": None, "accepted": {}}, {"expected": None, "accepted": {"name": "C"}}]
        result = metrics.evaluate(rows)
        self.assertEqual(result["missed_captures"], 1)
        self.assertEqual(result["no_card_with_any_acceptance"], 1)
        name = result["name"]
        self.assertEqual(name["sensitivity"]["estimate"], 1 / 5)
        self.assertEqual(name["sensitivity"]["wrong"], 2)
        self.assertEqual(name["sensitivity"]["abstained"], 2)
        self.assertEqual(name["specificity"]["estimate"], 3 / 4)
        for group in ("accepted_impostor", "accepted_correct_other", "accepted_wrong_other", "abstained"):
            self.assertEqual(name["specificity"][group], 1)
        self.assertEqual(name["specificity"]["no_challenge"], 1)
        self.assertEqual(name["no_card_specificity"]["estimate"], .5)
        sets = result["set"]["sensitivity"]
        self.assertEqual(sets["estimate"], .25)
        self.assertEqual(sets["accepted_on_unknown_truth"], 1)
        self.assertEqual(sets["unknown_truth"], 1)

    def test_foil_and_etched_are_holo_but_exact_finish_preserves_the_difference(self):
        observations = [("foil", "etched"), ("etched", None), ("foil", "nonfoil"),
                        ("nonfoil", "nonfoil"), ("nonfoil", None), ("nonfoil", "etched"), (None, "foil")]
        rows = [{"expected": {"finish": truth}, "accepted": {"finish": decision}}
                for truth, decision in observations]
        rows += [{"expected": None, "accepted": {"finish": "nonfoil"}}]
        holo = metrics.evaluate(rows)["holo"]
        self.assertEqual(holo["sensitivity"]["estimate"], 1 / 3)
        self.assertEqual(holo["sensitivity"]["wrong_nonfoil"], 1)
        self.assertEqual(holo["specificity"]["estimate"], 2 / 3)
        self.assertEqual(holo["specificity"]["abstained"], 1)
        self.assertEqual(holo["explicit_nonfoil"]["estimate"], 1 / 3)
        self.assertEqual(holo["exact_finish"]["estimate"], 1 / 6)
        self.assertEqual(holo["exact_finish_precision"]["estimate"], 1 / 5)
        self.assertEqual(holo["exact_finish_precision"]["no_card"], 1)
        self.assertNotIn("target", holo["sensitivity"])
        self.assertNotIn("target", holo["explicit_nonfoil"])
        self.assertEqual(holo["specificity"]["target"], .995)
        self.assertEqual(holo["finish_confusion"]["foil"]["etched"], 1)
        self.assertEqual(holo["no_card_specificity"]["estimate"], 0)
        self.assertEqual(holo["unknown_truth"], 1)

    def test_no_label_is_not_a_control_and_empty_denominators_have_no_estimate(self):
        result = metrics.evaluate([{"expected": {}, "accepted": {}}])
        self.assertEqual((result["cards"], result["no_card"]), (1, 0))
        for field in ("name", "set", "holo"):
            for rate in ("sensitivity", "specificity", "no_card_specificity"):
                self.assertEqual(result[field][rate]["denominator"], 0)
                self.assertIsNone(result[field][rate]["estimate"])
                self.assertIsNone(result[field][rate].get("point_meets_target"))
                self.assertIsNone(result[field][rate].get("lower_bound_meets_target"))
        self.assertEqual(result["name"]["specificity"]["minimum_independent_all_correct"], 2995)

    def test_printing_checks_and_finish_taps_measure_burden_separately_from_accuracy(self):
        truth = {"name": "One Card", "set": "xyz", "collector_number": "9a", "finish": "foil"}
        known = {"set": "xyz", "collector_number": "9a"}
        def row(review, accepted):
            return {"expected": truth, "accepted": accepted, "storage_review": review}
        rows = [row("automatic", truth), row("automatic", dict(truth, collector_number="10")),
                row("finish_only", known), row("finish_only", {"name": "One Card"}),
                row("printing_check", {})]
        rows += [{"expected": None, "accepted": known, "duplicate_capture": True}]
        s = metrics.evaluate(rows)["storage_first_pass"]
        self.assertEqual(s["presentations"], 5)
        self.assertEqual(s["review"]["finish_only"], 2)
        self.assertEqual(s["presentations_requiring_review"], 3)
        self.assertEqual(s["printing_checks_per_100"]["estimate"], 20)
        self.assertFalse(s["printing_checks_per_100"]["point_meets_target"])
        self.assertEqual(s["automatic_edition"]["correct"], 2)
        self.assertEqual(s["automatic_edition"]["withheld"], 2)
        self.assertEqual(s["automatic_edition"]["wrong"], 1)
        self.assertEqual((s["fully_automatic_correct"], s["fully_automatic_wrong"]), (1, 1))
        self.assertEqual((s["no_card_editions_accepted"], s["duplicate_captures"]), (1, 1))

    def test_incomplete_trials_do_not_give_free_printing_decisions(self):
        old = {"expected": {"set": "xyz"}, "accepted": {"set": "xyz"}}
        missed = {"expected": {"name": "Card"}, "accepted": {}, "missed_capture": True}
        open_question = dict(old, expected_edition="xyz/1", storage_edition=None, storage_review="finish_first")
        result = metrics.evaluate([old, missed, open_question])
        self.assertEqual(result["set"]["sensitivity"]["estimate"], 1)
        self.assertEqual(result["set"]["sensitivity"]["target"], .95)
        s = result["storage_first_pass"]
        self.assertEqual((s["review"]["unclassified"], s["review"]["missed"], s["review"]["finish_first"]), (1, 1, 1))
        self.assertEqual(s["automatic_edition"]["withheld"], 2)
        self.assertEqual(s["automatic_edition"]["unrecorded"], 1)
        self.assertIsNone(s["printing_checks_per_100"]["estimate"])
        self.assertIsNone(s["printing_checks_per_100"]["upper_bound_meets_target"])

    def test_photo_replay_uses_storage_decisions_and_requires_real_finish_labels(self):
        photo = {"expected": {"set": "xyz"}, "expected_edition": "xyz/1", "storage_edition": "xyz/1",
                 "accepted": {"set": "xyz", "finish": "foil"}, "storage_finish": "nonfoil", "storage_review": "automatic"}
        legacy = dict(photo)
        del legacy["storage_finish"], legacy["storage_review"]
        s = metrics.storage_first_pass([photo, legacy])
        self.assertEqual(s["automatic_finish"]["accepted_unknown_truth"], 1)
        self.assertEqual(s["automatic_finish"]["unrecorded"], 1)
        self.assertEqual(s["unknown_finish_labels"], 2)
        self.assertEqual(s["fully_automatic_correct"], 0)

    def test_partial_storage_reports_cannot_take_automatic_credit_from_intake(self):
        truth = {"set": "xyz", "collector_number": "1", "finish": "foil"}
        row = {"expected": truth, "accepted": truth}
        with self.assertRaisesRegex(ValueError, "printing and finish"):
            metrics.storage_first_pass([dict(row, storage_edition="xyz/1", storage_review="automatic")])
        with self.assertRaisesRegex(ValueError, "printing and finish"):
            metrics.storage_first_pass([dict(row, storage_finish="foil", storage_review="automatic")])
        result = metrics.storage_first_pass(iter([dict(row, storage_finish="foil"), row]))
        self.assertEqual(result["automatic_edition"]["unrecorded"], 1)
        self.assertEqual(result["automatic_edition"]["correct"], 1)
        self.assertEqual(result["automatic_finish"]["correct"], 2)

    def test_fewer_than_ten_means_nine_of_a_hundred_and_uncertainty_is_reported(self):
        row = {"expected": {}, "accepted": {}, "storage_review": "finish_only"}
        def checks(count):
            panel = [dict(row, storage_review="printing_check")] * count + [row] * (100-count)
            return metrics.storage_first_pass(panel)["printing_checks_per_100"]
        nine = checks(9)
        self.assertTrue(nine["point_meets_target"])
        self.assertFalse(nine["upper_bound_meets_target"])
        self.assertAlmostEqual(nine["upper_bound_95"], 100 * (1 - metrics._lower_bound_95(91, 100)))
        self.assertFalse(checks(10)["point_meets_target"])
        self.assertTrue(checks(0)["upper_bound_meets_target"])

    def test_refuses_invalid_or_ambiguous_trials(self):
        invalid = [{"accepted": {}}, {"expected": {}}, {"expected": [], "accepted": {}},
                   {"expected": {"finish": "shiny"}, "accepted": {}},
                   {"expected": {"name": "A"}, "accepted": {}, "impostor": {"name": " a "}},
                   {"expected": {}, "accepted": {}, "impostor": {"name": "B"}},
                   {"expected": None, "accepted": {}, "impostor": {"set": "abc"}},
                   {"expected": None, "accepted": {}, "missed_capture": True},
                   {"expected": None, "accepted": {"name": "B"}, "missed_capture": True},
                   {"expected": None, "accepted": {}, "missed_capture": "true"},
                   {"expected": {}, "accepted": {}, "duplicate_capture": True},
                   {"expected": {}, "accepted": {}, "expected_edition": "xy/  "},
                   {"expected": {}, "accepted": {}, "storage_edition": "xy//1"},
                   {"expected": {}, "accepted": {}, "storage_review": "printed"},
                   {"expected": {}, "accepted": {}, "storage_review": "automatic"},
                   {"expected": {}, "accepted": {}, "storage_finish": "shiny"},
                   {"expected": {}, "accepted": {}, "missed_capture": True, "storage_edition": "xyz/1"}]
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(ValueError):
                metrics.evaluate([row])

    def test_cli_reads_presentations_from_a_larger_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            input_path, output_path = folder / "in.json", folder / "out.json"
            input_path.write_text(json.dumps({"cases": [], "presentations": [
                {"expected": {"name": "A"}, "accepted": {"name": "a"}}]}), encoding="utf-8")
            metrics.main([str(input_path), "--out", str(output_path)])
            report = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(report["name"]["sensitivity"]["numerator"], 1)
            self.assertIs(report["name"]["sensitivity"]["point_meets_target"], True)
            self.assertIs(report["name"]["sensitivity"]["lower_bound_meets_target"], False)
            row = {"audit_id": "stock-check", "expected": {"name": "A"}, "accepted": {"name": "A"}}
            input_path.write_text(json.dumps({"complete_audits": ["stock-check"],
                                              "presentations": [row] * 3000}), encoding="utf-8")
            metrics.main([str(input_path), "--out", str(output_path)])
            report = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(report["audit_name"]["zero_wrong_rate"]["numerator"], 1)
