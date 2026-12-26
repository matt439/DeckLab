"""Regression tests for Wave 5 Forge core, Java, pool, stats, slots, and overrides fixes."""
from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib.forge import (
    decisionlog,
    field,
    overrides,
    pods,
    seqstats_bt,
    simjar,
    simjar_prebuilt,
    slots,
)
from decklab.lib.forge.experiment import logs as exp_logs
from decklab.lib.forge.pool import models as pool_models, queue as pool_queue


class TestWave5ForgeCoreRegressions(unittest.TestCase):
    def test_seqstats_bt_objective_includes_starter_penalty_and_residual_flags_guard(self):
        # Starter-separated dataset where h diverges without ridge penalty
        data = {
            ("A", "B", True): [100, 100],
            ("A", "B", False): [0, 100],
            ("B", "C", True): [100, 100],
            ("B", "C", False): [0, 100],
            ("A", "C", True): [100, 100],
            ("A", "C", False): [0, 100],
        }
        cells = seqstats_bt._cells(data)
        idx = {"A": 0, "B": 1, "C": 2}
        theta = [0.0, 0.0, 0.0, 4.0]
        obj_h4 = seqstats_bt._objective(cells, idx, theta, 3.0)
        theta_zero = [0.0, 0.0, 0.0, 0.0]
        # Verify ridge penalty on h^2 / (2 * prior_sd^2) is included
        raw_total = sum(w * (4.0 if st else -4.0) - n * seqstats_bt._log1pexp(4.0 if st else -4.0)
                        for _i, _j, st, w, n in cells)
        self.assertAlmostEqual(obj_h4, raw_total - (4.0 ** 2) / (2 * 9.0), places=9)
        self.assertIsNotNone(seqstats_bt._objective(cells, idx, theta_zero, 3.0))

        fit = seqstats_bt.bt_fit(data)
        self.assertTrue(fit["converged"])
        bad_fit = dict(fit, converged=False)
        self.assertEqual(seqstats_bt.residual_flags(data, bad_fit, "A", {"B": (0.5, 0.1)}), [])

    def test_ticket_has_active_tees_uses_tee_writing_counter(self):
        with mock.patch("decklab.lib.forge.pool.launch", return_value=("k", {})):
            ticket = pool_models.Ticket(mock.Mock(), {"ranges": [[0, 1]], "setup": {}, "flip": 0}, 1)
        self.assertFalse(ticket.has_active_tees())
        ticket._tee_started()
        self.assertTrue(ticket.has_active_tees())
        ticket._tee_ended()
        self.assertFalse(ticket.has_active_tees())

    def test_pool_fail_ignores_reported_chunk_or_stopped_ticket(self):
        p = pool_queue.Pool.__new__(pool_queue.Pool)
        p._lock = threading.RLock()
        p._failure_log = mock.Mock()
        p._started = mock.Mock()
        p._report = mock.Mock()
        p._close_chunk = mock.Mock()
        p._done_if_over = mock.Mock()
        ticket = mock.Mock(stopped=True, failed=None, queued=[], playing=[])
        chunk = mock.Mock(ticket=ticket, reported=False)
        p._fail(chunk, "boom")
        p._report.assert_not_called()

        ticket.stopped = False
        chunk.reported = True
        p._fail(chunk, "boom")
        p._report.assert_not_called()

    def test_slots_set_limit_uses_unique_temp_and_want_release_is_locked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(slots, "folder", return_value=Path(tmp)):
                slots.set_limit(3)
                self.assertEqual(slots.limit(), 3)
                # Ensure no leftover .tmp files
                self.assertEqual(list(Path(tmp).glob("*.tmp")), [])
                want = slots.Want(Path(tmp) / "w.lock", None)
                want.path.write_text("", encoding="utf-8")
                want.release()
                self.assertIsNone(want.path)
                self.assertFalse((Path(tmp) / "w.lock").exists())

    def test_pods_turn_one_keeps_first_seat(self):
        reader = pods.PodReader(expected=1)
        reader.feed("Turn: Turn 1 (Ai(2)-DeckB)")
        reader.feed("Turn: Turn 1 (Ai(4)-DeckD)")
        self.assertEqual(reader._g["first"], 2)

    def test_field_dedup_pairs_eliminates_duplicate_keys(self):
        a = {"id": "d/a", "version": "1", "title": "A", "card_sha": "aaa", "kind": "constructed"}
        o1 = {"id": "d/o1", "version": "1", "title": "O1", "card_sha": "bbb", "kind": "constructed"}
        o2 = {"id": "d/o2", "version": "1", "title": "O2", "card_sha": "bbb", "kind": "constructed"}
        with mock.patch.object(field, "_pair_state", return_value={"key": "k1", "n": 0, "pi": None, "meaningful": True, "result": None}):
            pairs = field._dedup_pairs(a, [o1, o2], results_dir=None)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["opponent"]["id"], "d/o1")

    def test_decisionlog_and_experiment_logs_catch_zlib_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "0-1.log.gz"
            bad.write_bytes(b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03not-valid-deflate-stream!!")
            self.assertEqual(decisionlog.read_folder(tmp), {})
            self.assertEqual(exp_logs.read_logs(tmp, flip=False), {})

    def test_simjar_verify_prebuilt_rejects_unhashable_classes_element(self):
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / simjar.PREBUILT_JAR
            manifest = Path(tmp) / simjar.PREBUILT_MANIFEST
            jar.write_bytes(b"fake")
            manifest.write_text(
                '{"source_sha256":"abc","jar_sha256":"' + ("0" * 64) + '","classes":[{}]}',
                encoding="utf-8",
            )
            self.assertFalse(simjar_prebuilt._verify_prebuilt(jar, "abc", version="2.0.16"))

    def test_overrides_walk_files_propagates_oserror_and_failed_deploy_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / overrides.CUSTOM_CARDS).mkdir(parents=True)
            with mock.patch.object(os, "walk", side_effect=PermissionError("denied")):
                self.assertEqual(overrides.deployed_hash(root), overrides.UNREADABLE)

            overrides._ensured.clear()
            with (
                mock.patch.object(overrides, "manifest", return_value=None),
                mock.patch.object(overrides, "adopted", return_value=["s"]),
                mock.patch.object(overrides, "_stamp", return_value=("st",)),
                mock.patch.object(overrides, "_deploy", return_value={"ok": False}),
            ):
                overrides.ensure_deployed(root)
                self.assertNotIn(str(root), overrides._ensured)


if __name__ == "__main__":
    unittest.main()
