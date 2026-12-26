"""Regression tests for Wave 6 Forge CLI, Variants, Experiment, and Soak fixes."""
from __future__ import annotations

import contextlib
import io
import json
import math
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decklab.lib import config
from decklab.lib.forge import engine_ids, experiment, lists, overrides, variants
from decklab.lib.forge.cli import (
    commands as cli_commands,
    controls as cli_controls,
    engine_cmd as cli_engine_cmd,
    gauntlet as cli_gauntlet,
    output as cli_output,
    soak as cli_soak,
)
from decklab.lib.forge.common import ForgeError
from decklab.lib.forge.experiment import spec as exp_spec
from decklab.lib.forge.variants import dck as variants_dck


class TestWave6ForgeRegressions(unittest.TestCase):
    def test_unsorted_dck_placebo_no_change_and_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "unsorted.dck"
            deck_path.write_text(
                "[metadata]\nName=Unsorted\n[Main]\n2 Mountain\n2 Lightning Bolt\n2 Island\n",
                encoding="utf-8",
            )
            base = lists.entry_from_dck(deck_path)
            # Placebo preserves both dck text and file-order card_sha
            placebo = variants_dck.variant_entry(base, base["cards"], placebo=True)
            self.assertEqual(placebo["dck"], base["dck"])
            self.assertEqual(placebo["card_sha"], base["card_sha"])
            # Same cards without placebo raises NO_CHANGE
            with self.assertRaisesRegex(ValueError, variants.NO_CHANGE):
                variants_dck.aligned_dck(base, base["cards"], placebo=False)
            # Real swap preserves file order for unchanged cards
            swapped = {
                "Commander": [],
                "Main": [[2, "Mountain"], [2, "Shock"], [2, "Island"]],
            }
            text, changes = variants_dck.aligned_dck(base, swapped)
            main_lines = [line for line in text.splitlines() if line and line[0].isdigit()]
            self.assertEqual(main_lines, ["2 Mountain", "2 Shock", "2 Island"])
            self.assertEqual(changes["remove"], [[2, "Lightning Bolt"]])
            self.assertEqual(changes["add"], [[2, "Shock"]])

    def test_mirror_side_index_respects_pilots(self):
        a = {"id": "a", "card_sha": "same", "pilot": {"profile": "Reckless", "switches": []}}
        b = {"id": "b", "card_sha": "same", "pilot": {"profile": "Default", "switches": []}}
        base_result = {
            "sides": [
                {"card_sha": "same", "pilot": {"profile": "Default", "switches": []}},
                {"card_sha": "same", "pilot": {"profile": "Reckless", "switches": []}},
            ]
        }
        self.assertEqual(variants._side_index_of(base_result, a, b), 1)
        self.assertEqual(variants._side_index_of(base_result, b, a), 0)

    def test_play_pair_retries_overlapping_vkey_value_error(self):
        base_entry = {"id": "b", "version": "1", "title": "Base", "card_sha": "a" * 64, "kind": "constructed", "pilot": {"profile": "Default", "switches": []}}
        opp = {"id": "o", "version": "1", "title": "Opp", "card_sha": "b" * 64, "kind": "constructed", "pilot": {"profile": "Default", "switches": []}}
        var = {
            "id": "variant:b",
            "version": "1",
            "title": "Var",
            "card_sha": "c" * 64,
            "dck_sha": "d" * 64,
            "aligned_to": "a" * 64,
            "changes": {"remove": [], "add": []},
            "kind": "constructed",
            "pilot": {"profile": "Default", "switches": []},
        }
        base_res = {
            "key": "k" * 64,
            "engine": {"deck_order": True},
            "seeds": {"base": 1, "stream": "s", "flip": 0},
            "sides": [{"card_sha": "a" * 64}, {"card_sha": "b" * 64}],
            "batches": [{"games": [{"g": 0, "w": 0}, {"g": 1, "w": 1}]}],
        }
        paired_partial = {
            "batches": [{"games": [{"g": 0, "w": 0}]}],
        }
        calls = []

        def fake_run(*args, **kwargs):
            calls.append(kwargs.get("numbers"))
            if len(calls) == 1:
                raise ValueError("The result already holds game 0")
            return {"key": kwargs["key"], "engine": {"deck_order": True}}

        state = {
            "base": base_entry,
            "variant": var,
            "kw": {"results_dir": None, "pool": None, "local": False, "by": "test"},
            "progress": variants._Progress(None, 2, "ahead", threading.Event()),
        }
        record = {}
        with (
            mock.patch.object(variants, "_base_key", return_value="k" * 64),
            mock.patch.object(variants.saved, "load", return_value=base_res),
            mock.patch.object(variants, "_deck_order", return_value=True),
            mock.patch.object(variants, "load_paired", side_effect=[None, paired_partial]),
            mock.patch.object(variants.runner, "run", side_effect=fake_run),
        ):
            variants._play_pair(state, record, opp, 2)
        self.assertEqual(calls, [[0, 1], [1]])

    def test_check_arm_folder_compares_relevant_hash_not_deployed_hash(self):
        entry = {"cards": {"Commander": [], "Main": [[4, "Lightning Bolt"]]}}
        deployed = {"hash": "deployed-all-files", "cards": {"lightning bolt": "abc"}}
        expected = engine_ids._matchup_overrides({"deployed": deployed, "overrides": deployed["hash"]}, [entry])
        item = {"sets": ["s1"], "entries": [entry], "arm": "arm1", "pair": ["a", "b"], "key": "k" * 64}
        found = {"engine": {"overrides": expected}}
        with (
            mock.patch.object(experiment.overrides, "user_dir_for", return_value=Path(".")),
            mock.patch.object(experiment.overrides, "ensure_deployed", return_value=deployed),
            mock.patch.object(experiment.common, "_settings", return_value={"forge_performance_mode": True}),
        ):
            # Must not raise ARM_FILES_CHANGED even though deployed["hash"] != relevant_hash
            experiment._check_arm_folder(item, found, {"results": Path(".")})
            with self.assertRaises(ForgeError):
                experiment._check_arm_folder(item, {"engine": {"overrides": "stale-hash"}}, {"results": Path(".")})
        self.assertNotEqual(expected, deployed["hash"])
        self.assertIsNotNone(overrides.relevant_hash(deployed, {"lightning bolt"}))

    def test_experiment_layout_skips_missing_parent_control(self):
        spec = {
            "name": "exp",
            "games": 10,
            "control": {"results_dir": None, "logs_dir": None},
            "pairs": [["a", "b"], ["c", "d"]],
            "arms": {"k": {"overrides": None, "replace_adopted": False, "pilots": None, "sides": None, "seeds": None, "config": {"x": 1}}},
            "measures": ["matchup"],
        }
        good_key = "1" * 64
        given = {"a|b": {"key": good_key, "dir": "d", "logs": None, "source": "control"}}
        entries = {x: {"id": x, "kind": "constructed", "card_sha": x * 64, "cards": {"Commander": [], "Main": []}, "pilot": {"profile": "Default", "switches": []}} for x in "abcd"}
        with (
            mock.patch.object(experiment, "_given_controls", return_value=given),
            mock.patch.object(experiment, "_adopted", return_value=[]),
            mock.patch.object(experiment.engine, "today", return_value={"complete": True}),
            mock.patch.object(experiment.engine, "key", side_effect=lambda x, y, _e: "k" + x["id"] + y["id"]),
            mock.patch.object(experiment.saved, "load", return_value={"batches": []}),
            mock.patch.object(experiment.overrides, "ensure_deployed"),
        ):
            lay = experiment._layout(spec, entries=entries)
        self.assertIsNotNone(lay["controls"][("a", "b")]["result"])
        self.assertIsNone(lay["controls"][("c", "d")]["result"])
        self.assertEqual(lay["controls"][("c", "d")]["missing"], 10)

    def test_spec_audit_cards_and_gauntlet_accept_dck_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck_dir = Path(tmp) / "dir@1"
            deck_dir.mkdir()
            deck_path = deck_dir / "deck.dck"
            deck_path.write_text("[metadata]\nName=AtDeck\n[Main]\n4 Lightning Bolt\n", encoding="utf-8")
            loaded = exp_spec._entry_read(f"file:{deck_path}")
            self.assertEqual(loaded["title"], "AtDeck")
            self.assertEqual(loaded["card_count"], 4)

            # _cmd_audit
            out = io.StringIO()
            with (
                mock.patch.object(cli_commands.shared, "ai_limits", return_value={"cannot_play": [], "unknown": [], "commander_unplayable": False, "pilot": None, "team_pump": None, "problem": None, "games": 0}),
                contextlib.redirect_stdout(out),
            ):
                rc = cli_commands._cmd_audit(SimpleNamespace(deck_id=str(deck_path), json=True))
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["games"], 0)

            # _cmd_cards (must NOT crash with DecklistError and must pass card_sha)
            out = io.StringIO()
            with (
                mock.patch.object(cli_commands.shared.cardstats, "list_cards", return_value=None) as list_cards,
                contextlib.redirect_stdout(out),
            ):
                rc = cli_commands._cmd_cards(SimpleNamespace(deck_id=str(deck_path), owned=False, results_dir=None, json=False))
            self.assertEqual(rc, 0)
            self.assertEqual(list_cards.call_args.kwargs["card_sha"], loaded["card_sha"])
            self.assertEqual(list_cards.call_args.args[0]["Deck"][0].name, "Lightning Bolt")

            # gauntlet._deck
            g_entry = cli_gauntlet._deck(SimpleNamespace(deck=str(deck_path), owned=False))
            self.assertEqual(g_entry["card_sha"], loaded["card_sha"])

    def test_controls_preserves_gauntlet_on_same_size_swap(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "swap.dck"
            deck_path.write_text("[metadata]\nName=Swap\n[Main]\n4 Lightning Bolt\n4 Mountain\n", encoding="utf-8")
            args = SimpleNamespace(
                placebo=False,
                size_change=True,
                noise_floor=False,
                more=False,
                until=None,
                games=100,
                quick=False,
                remove=["1 Lightning Bolt"],
                add=["1 Shock"],
                list_file=None,
                against="gauntlet:sample:0123456789ab",
                gauntlet=None,
                results_dir=None,
                deck=str(deck_path),
                owned=False,
            )
            seen = {}

            def fake_cmd_variant(passed):
                seen["gauntlet"] = passed.gauntlet
                seen["against"] = passed.against
                seen["size_change"] = passed.size_change
                return 0

            with mock.patch("decklab.lib.forge.cli.evaluate._cmd_variant", side_effect=fake_cmd_variant):
                rc = cli_controls.variant_control(args)
            self.assertEqual(rc, 0)
            self.assertEqual(seen, {"gauntlet": "sample:0123456789ab", "against": None, "size_change": False})

    def test_engine_check_rejects_negative_seed_and_invalid_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.json"
            args = SimpleNamespace(old=tmp, new=None, games=1, commander_games=0, pair=None, switch=None, game_patches="on", seed=-1, json=str(report_path))
            with contextlib.redirect_stderr(io.StringIO()):
                rc = cli_engine_cmd._engine_check(args)
            self.assertEqual(rc, cli_engine_cmd.COULDNT_RUN)
            self.assertIn("--seed", json.loads(report_path.read_text(encoding="utf-8"))["problem"])

            args.seed = 0
            with (
                mock.patch.object(cli_engine_cmd.shared.common, "_settings", side_effect=config.InvalidConfig("bad cfg")),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = cli_engine_cmd._engine_check(args)
            self.assertEqual(rc, cli_engine_cmd.COULDNT_RUN)
            self.assertIn("bad cfg", json.loads(report_path.read_text(encoding="utf-8"))["problem"])

    def test_output_formatters_handle_non_finite_none_and_empty_runs(self):
        self.assertEqual(cli_output._pct(math.nan), "-")
        self.assertEqual(cli_output._pct(math.inf), "-")
        self.assertIsNone(cli_output._noise_words(math.nan, 100))
        self.assertEqual(cli_output._range({"value": None, "low": 0.1, "high": 0.9}), "-")
        self.assertEqual(cli_output._diff({"diff": {"value": math.nan, "low": 0.0, "high": 0.1}}), "-")
        self.assertIn("only this run's 0 games", cli_output.not_saved_line({"runs": []}))
        out = io.StringIO()
        v = {
            "winrate": {"value": None, "low": None, "high": None, "balanced": False},
            "games": 0,
            "wins": [0, 0],
            "draws": 0,
            "timeouts": 0,
            "errors": 0,
            "raw": {"value": None},
            "on_play": {"value": None, "games": 0},
            "on_draw": {"value": None, "games": 0},
            "starter": None,
            "lead": None,
            "not_meaningful": False,
            "ai_timeouts": 0,
            "noise_points": math.nan,
        }
        with (
            mock.patch.object(cli_output, "_trust_lines", return_value=[]),
            mock.patch.object(cli_output, "_engine_lines", return_value=[]),
            contextlib.redirect_stdout(out),
        ):
            cli_output._print_play({"title": "A", "card_sha": "a"}, {"title": "B"}, {"key": "k", "runs": []}, v)
        self.assertIn("of 0 games", out.getvalue())

    def test_soak_probe_joins_workers_before_cleanup(self):
        events = []

        def fake_fresh(setup, own, result, g):
            events.append("worker_start")
            time.sleep(0.05)
            events.append("worker_end")
            return "Game Result: draw"

        picked = [{"key": "a" * 64, "result": {"format": "Constructed"}, "path": Path("x"), "first": 0}]
        args = SimpleNamespace(results_dir=["r"], logs_dir=["l"], server_port=8644, constructed=1, commander=0, seed=0, out=None, ledger=None, json=True)
        with (
            mock.patch.object(cli_soak, "_soak_server_live", return_value=True),
            mock.patch.object(cli_soak, "_soak_logs", return_value=[]),
            mock.patch.object(cli_soak, "_soak_sample", return_value=[(picked[0], 0)]),
            mock.patch.object(cli_soak, "_soak_game_text", return_value="Game Result: draw"),
            mock.patch.object(cli_soak, "_soak_fresh", side_effect=fake_fresh),
            mock.patch.object(cli_soak.shared, "_setup", return_value={"java": "j", "forge_dir": "f", "jar": "r", "version": "1", "user_dir": "u"}),
            mock.patch.object(cli_soak.shared.simjar, "card_log", return_value={"ready": True}),
            mock.patch.object(cli_soak.shared.slots, "claim", side_effect=lambda *a, **kw: contextlib.nullcontext()),
            mock.patch.object(cli_soak.shared.shutil, "rmtree", side_effect=lambda *a, **kw: events.append("cleanup")),
            mock.patch.object(cli_soak.shared.runner, "_tidy_user_dir"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            rc = cli_soak._cmd_soak_probe(args)
        self.assertEqual(rc, 0)
        self.assertEqual(events, ["worker_start", "worker_end", "cleanup"])
        self.assertIsNotNone(threading.current_thread())


if __name__ == "__main__":
    unittest.main()
