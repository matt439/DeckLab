"""Offline unit tests for decklab.lib.forge.cli.engine_cmd and servecheck_compare."""
import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decklab.lib.forge import cardlog, decisionlog, engine, seeds, servecheck
from decklab.lib.forge import servecheck_compare as sc
from decklab.lib.forge.cli import checks, engine_cmd, shared
from decklab.lib.forge.common import ForgeError

HEADER = "Ai(1)-alpha [Default] vs Ai(2)-beta [Default] - 2 games of Constructed seed 1"
CMD_HEADER = "Ai(1)-alpha [Default] vs Ai(2)-beta [Default] - 2 games of Commander seed 1"


def _game_lines(ordinal=1, winner=1, turns=5, starter=1, extra=(), ms=120):
    s_name = "alpha" if starter == 1 else "beta"
    w_name = "alpha" if winner == 1 else "beta"
    return list(extra) + [f"Turn: Turn {t} (Ai({starter})-{s_name})" for t in range(1, turns + 1)] + [
        f"Game Outcome: Turn {turns}",
        f"Game Outcome: Ai({winner})-{w_name} has won because all opponents have lost.",
        f"Game Result: Game {ordinal} ended in {ms} ms. Ai({winner})-{w_name} has won!",
    ]


def _log_text(games, header=HEADER):
    return "\n".join([header] + [line for g in games for line in g]) + "\n"


def _make_copy(fmt, games, *, engine_line="DLENGINE|v=2", limits=None, cut=False, header=HEADER):
    copy = servecheck._Copy(fmt)
    copy.engine, copy.header, copy.cut = engine_line, header, cut
    copy.games = [list(g) for g in games]
    copy.limits = list(limits) if limits is not None else [False] * len(games)
    return copy


def _fake_eng(**overrides):
    base = {
        "id_version": 3, "run_version": 2, "kind": "decklab", "forge": "2.0.15",
        "clock_s": 60, "seeds": "per-game-v2", "performance_mode": True,
        "game_patches": ["attack-requirements-in-order-1"], "overrides": "none",
        "ai_sha": {"Default": "abc123"},
    }
    base.update(overrides)
    return base


def _fake_install(root, version="2.0.15-b1", forge="2.0.15", game_patches=("p1",), pilot_switches=("sw-a", "sw-b")):
    setup = {"java": "java", "forge_dir": str(root), "jar": str(Path(root) / "forge.jar"),
             "version": version, "user_dir": Path(root) / "user"}
    log = {"ready": True, "game_patches": list(game_patches), "pilot_switches": list(pilot_switches)}
    return {"dir": Path(root), "setup": setup, "log": log, "eng": _fake_eng(forge=forge, game_patches=list(game_patches))}


def _check_args(**overrides):
    base = {"old": "old-forge", "new": None, "games": 1, "commander_games": 0, "pair": None,
            "switch": None, "game_patches": "on", "seed": checks.CHECK_SEED, "json": None}
    base.update(overrides)
    return SimpleNamespace(**base)


def _dck_entry(sha, fmt="constructed", text="[metadata]\nName=deck\n[Main]\n60 Forest\n"):
    return {"card_sha": sha, "kind": fmt, "dck": text}


class EngineCmdHelpersTests(unittest.TestCase):
    def test_words_formats_lists_and_scalars(self):
        self.assertEqual(engine_cmd._words(["a", "b"]), "a,b")
        self.assertEqual(engine_cmd._words([1, 2]), "1,2")
        self.assertEqual(engine_cmd._words([]), "none")
        self.assertEqual(engine_cmd._words(60), "60")
        self.assertEqual(engine_cmd._words(True), "True")

    def test_key_fields_and_differences(self):
        old = _fake_eng(extra_ignored="x")
        fields = engine_cmd._key_fields(old)
        self.assertEqual(set(fields), set(engine.ENGINE_FIELDS) | {"ai_sha"})
        self.assertNotIn("extra_ignored", fields)
        self.assertEqual(engine_cmd._key_differences(old, dict(old)), [])
        new = _fake_eng(forge="2.0.16", game_patches=[], clock_s=90, ai_sha={"Default": "zzz999"})
        self.assertEqual(engine_cmd._key_differences(old, new), [
            "the AI profiles", "clock_s 60 -> 90", "forge 2.0.15 -> 2.0.16",
            "game_patches attack-requirements-in-order-1 -> none",
        ])

    def test_pair_ref_and_describe(self):
        self.assertEqual(engine_cmd._pair_ref("path/to/deck.dck"), ("path/to/deck.dck", False))
        self.assertEqual(engine_cmd._pair_ref("my-deck"), ("my-deck", False))
        self.assertEqual(engine_cmd._pair_ref("my-deck@target"), ("my-deck", False))
        with self.assertRaisesRegex(engine_cmd._Refused, "isn't a current deck list"):
            engine_cmd._pair_ref("my-deck@old")
        found = {"setup": {"version": "2.0.15"}, "eng": {"forge": "2.0.15+res.abc"}, "log": {"game_patches": ["p1"]}}
        desc = engine_cmd._describe(found)
        self.assertEqual(desc, {"build": "2.0.15", "forge": "2.0.15+res.abc", "game_patches": ["p1"]})
        desc["game_patches"].append("mutated")
        self.assertEqual(found["log"]["game_patches"], ["p1"])
        found["log"]["game_patches"] = None
        self.assertEqual(engine_cmd._describe(found)["game_patches"], [])

    def test_games_parser_and_engine_check_args(self):
        self.assertEqual(engine_cmd._games("0"), 0)
        self.assertEqual(engine_cmd._games(str(checks.CHECK_MAX_GAMES)), checks.CHECK_MAX_GAMES)
        for bad in ("-1", "abc", str(checks.CHECK_MAX_GAMES + 1), "1.5"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                engine_cmd._games(bad)
        parser = argparse.ArgumentParser()
        engine_cmd._engine_check_args(parser.add_subparsers(dest="cmd"))
        args = parser.parse_args(["engine-check", "--old", "dirA"])
        self.assertEqual((args.old, args.new, args.games, args.commander_games, args.game_patches, args.seed),
                         ("dirA", None, engine_cmd.ENGINE_CHECK_GAMES, engine_cmd.ENGINE_CHECK_COMMANDER_GAMES, "on", checks.CHECK_SEED))
        custom = parser.parse_args([
            "engine-check", "--old", "a", "--new", "b", "--games", "5", "--commander-games", "0",
            "--pair", "x.dck", "y.dck", "--pair", "p.dck", "q.dck", "--switch", "sw-1", "--switch", "sw-2",
            "--game-patches", "off", "--seed", "7", "--json", "out.json",
        ])
        self.assertEqual((custom.new, custom.games, custom.commander_games, custom.game_patches, custom.seed, custom.json),
                         ("b", 5, 0, "off", 7, "out.json"))
        self.assertEqual(custom.pair, [["x.dck", "y.dck"], ["p.dck", "q.dck"]])
        self.assertEqual(custom.switch, ["sw-1", "sw-2"])


class EngineCmdInstallTests(unittest.TestCase):
    def test_install_success_patches_on_and_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            setup = {"java": "java", "forge_dir": tmp, "jar": "f.jar", "version": "2.0", "game_patches": False}
            log = {"ready": True, "game_patches": ["p1"], "pilot_switches": ["sw-a", "sw-b"]}
            seen = {}

            def fake_current(s, _lg, remember=True):
                seen["has_gp"], seen["remember"] = "game_patches" in s, remember
                return _fake_eng()

            with (
                mock.patch.object(shared.install, "_setup", return_value=dict(setup)) as m_setup,
                mock.patch.object(shared.simjar, "card_log", return_value=log) as m_log,
                mock.patch.object(shared.engine, "current", side_effect=fake_current),
            ):
                res_on = engine_cmd._install(tmp, True, ["sw-a"])
                self.assertNotIn("game_patches", res_on["setup"])
                self.assertEqual(seen, {"has_gp": False, "remember": False})
                m_setup.assert_called_once_with(forge_dir=tmp, remember=False)
                m_log.assert_called_once_with("java", tmp, "f.jar", "2.0", checking=True)
                self.assertIs(engine_cmd._install(tmp, False, [])["setup"]["game_patches"], False)

    def test_install_refusal_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(shared.install, "_setup", side_effect=ForgeError("missing jar")):
                with self.assertRaisesRegex(engine_cmd._Refused, "missing jar"):
                    engine_cmd._install(tmp, True, [])
            setup = {"java": "java", "forge_dir": tmp, "jar": "f.jar", "version": "2.0"}
            with (
                mock.patch.object(shared.install, "_setup", return_value=dict(setup)),
                mock.patch.object(shared.simjar, "card_log", return_value={"ready": False, "problem": "not a fork"}),
            ):
                with self.assertRaisesRegex(engine_cmd._Refused, "not a fork"):
                    engine_cmd._install(tmp, True, [])
            with (
                mock.patch.object(shared.install, "_setup", return_value=dict(setup)),
                mock.patch.object(shared.simjar, "card_log", return_value={"ready": True, "pilot_switches": None}),
                mock.patch.object(shared.engine, "current", side_effect=ForgeError("bad profile")),
            ):
                with self.assertRaisesRegex(engine_cmd._Refused, "bad profile"):
                    engine_cmd._install(tmp, True, [])
            with (
                mock.patch.object(shared.install, "_setup", return_value=dict(setup)),
                mock.patch.object(shared.simjar, "card_log", return_value={"ready": True, "pilot_switches": ["sw-a"]}),
                mock.patch.object(shared.engine, "current", return_value=_fake_eng()),
            ):
                with self.assertRaisesRegex(engine_cmd._Refused, r"doesn't have the switch sw-x\."):
                    engine_cmd._install(tmp, True, ["sw-x"])
                with self.assertRaisesRegex(engine_cmd._Refused, r"doesn't have the switches sw-x, sw-y\."):
                    engine_cmd._install(tmp, True, ["sw-a", "sw-x", "sw-y"])


class EngineCmdPairsAndCompareTests(unittest.TestCase):
    def test_pairs_writes_dcks_orders_by_sha_and_handles_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = SimpleNamespace(games=2, commander_games=0, pair=[["b@target", "a.dck"]])
            entries = {
                "b": _dck_entry("ffff", "constructed", "[metadata]\nName=B\n[Main]\n60 Mountain\n"),
                "a.dck": _dck_entry("0000", "constructed", "[metadata]\nName=A\n[Main]\n60 Forest\n"),
            }
            legs = [
                ("Constructed", {"deck1": ([], ["60 Forest"]), "deck2": ([], ["60 Island"])}, 2),
                ("Commander", {"cmd1": (["1 Krenko"], ["99 Mountain"]), "cmd2": (["1 Isamaru"], ["99 Plains"])}, 0),
            ]
            with (
                mock.patch.object(checks, "_check_legs", return_value=legs),
                mock.patch.object(checks, "_check_sides", return_value=(["deck1", "deck2"], 101)),
                mock.patch.object(shared, "_cli_entry", side_effect=lambda ref, _owned: entries[ref]),
            ):
                pairs = engine_cmd._pairs(args, folder)
            self.assertEqual(len(pairs), 2)
            self.assertEqual((pairs[0][0], pairs[0][2], pairs[0][3]), ("Constructed", 2, "deck1 v deck2"))
            self.assertTrue((folder / "deck1.dck").is_file())
            self.assertFalse((folder / "cmd1.dck").exists())
            # pair1-a holds ref_a (b@target, sha ffff), pair1-b holds ref_b (a.dck, sha 0000); sorted by sha puts pair1-b first
            self.assertEqual((pairs[1][1], pairs[1][3]), (["pair1-b", "pair1-a"], "b@target v a.dck"))
            self.assertIn("60 Mountain", (folder / "pair1-a.dck").read_text(encoding="utf-8"))
            self.assertIn("60 Forest", (folder / "pair1-b.dck").read_text(encoding="utf-8"))

            cmd_legs = [("Commander", {"c1": (["1 Krenko"], ["99 Mountain"]), "c2": (["1 Isamaru"], ["99 Plains"])}, 1)]
            cmd_args = SimpleNamespace(games=0, commander_games=1, pair=[["x.dck", "y.dck"]])
            same_fmt = {"x.dck": _dck_entry("1111", "constructed"), "y.dck": _dck_entry("2222", "constructed")}
            with (
                mock.patch.object(checks, "_check_legs", return_value=cmd_legs),
                mock.patch.object(checks, "_check_sides", return_value=(["c1", "c2"], 202)),
                mock.patch.object(shared, "_cli_entry", side_effect=lambda ref, _owned: same_fmt[ref]),
            ):
                self.assertEqual(len(engine_cmd._pairs(cmd_args, folder)), 1)
            self.assertIn("[Commander]\n1 Krenko\n", (folder / "c1.dck").read_text(encoding="utf-8"))

            with (
                mock.patch.object(checks, "_check_legs", return_value=[]),
                mock.patch.object(shared, "_cli_entry", side_effect=shared._CliError("no deck")),
            ):
                with self.assertRaisesRegex(engine_cmd._Refused, "no deck"):
                    engine_cmd._pairs(args, folder)
            mixed = {"x.dck": _dck_entry("1111", "constructed"), "y.dck": _dck_entry("2222", "commander")}
            with (
                mock.patch.object(checks, "_check_legs", return_value=[]),
                mock.patch.object(shared, "_cli_entry", side_effect=lambda ref, _owned: mixed[ref]),
            ):
                with self.assertRaisesRegex(engine_cmd._Refused, "aren't lists of one format"):
                    engine_cmd._pairs(cmd_args, folder)

    def test_compare_pair_covers_identical_diffs_limits_and_commander(self):
        dl_line = f"{decisionlog.PREFIX}1|1|1|MAIN1|1|WillPlay|Draw|Opt"
        dl_line2 = f"{decisionlog.PREFIX}1|1|1|MAIN1|1|Removal|Draw|Opt"
        old = _log_text([_game_lines(1, extra=["DL|log|ok", dl_line])])
        new = _log_text([_game_lines(1, extra=["DL|log|ok", dl_line2], ms=999)])
        same = engine_cmd._compare_pair("Constructed", old, new)
        self.assertEqual((same["verdict"], same["games"], same["identical"], same["first_difference"]),
                         (engine_cmd.IDENTICAL, 1, 1, None))

        diff = engine_cmd._compare_pair("Constructed", _log_text([_game_lines(1, extra=["Cast Bolt"])]),
                                        _log_text([_game_lines(1, extra=["Cast Shock"])]))
        self.assertEqual(diff["verdict"], engine_cmd.DIFFERENT)
        self.assertIn("game 1, line 1", diff["first_difference"])
        self.assertIn("Cast Bolt", diff["first_difference"])

        cnt = engine_cmd._compare_pair("Constructed", _log_text([_game_lines(1)]),
                                       _log_text([_game_lines(1), _game_lines(2)]))
        self.assertEqual((cnt["verdict"], cnt["games"]), (engine_cmd.DIFFERENT, 2))
        self.assertIn("the old build played 1 games, the new 2", cnt["first_difference"])

        tl = engine_cmd._compare_pair("Constructed", _log_text([_game_lines(1, extra=[shared.SLOW_STOP, "A"])]),
                                      _log_text([_game_lines(1, extra=["B"])]))
        self.assertEqual(tl["verdict"], engine_cmd.UNSURE)

        cmd_old = _log_text([_game_lines(1, winner=1, turns=7, extra=["A"])], header=CMD_HEADER)
        cmd_same = _log_text([_game_lines(1, winner=1, turns=7, extra=["B"])], header=CMD_HEADER)
        cmd_diff = _log_text([_game_lines(1, winner=2, turns=9, extra=["B"])], header=CMD_HEADER)
        self.assertEqual(engine_cmd._compare_pair("Commander", cmd_old, cmd_same)["verdict"], engine_cmd.UNSURE)
        self.assertEqual(engine_cmd._compare_pair("Commander", cmd_old, cmd_diff)["verdict"], engine_cmd.DIFFERENT)

        mixed_a = _log_text([_game_lines(1, winner=1, turns=5, extra=["A"]), _game_lines(2, winner=1, turns=6)], header=CMD_HEADER)
        mixed_b = _log_text([_game_lines(1, winner=1, turns=5, extra=["B"]), _game_lines(2, winner=2, turns=6)], header=CMD_HEADER)
        self.assertEqual(engine_cmd._compare_pair("Commander", mixed_a, mixed_b)["verdict"], engine_cmd.DIFFERENT)

        short_diff = engine_cmd._compare_pair("Constructed", _log_text([_game_lines(1, extra=["A", "B"])]),
                                              _log_text([_game_lines(1, extra=["A"])]))
        self.assertIn("game 1, line 2", short_diff["first_difference"])


class EngineCmdRunTests(unittest.TestCase):
    def _run_check(self, args, old_inst, new_inst=None, outputs=None, play_side_effect=None):
        def fake_install(forge_dir, _gp, _sw):
            return old_inst if Path(forge_dir) == Path(args.old) else new_inst

        default_out = [(_log_text([_game_lines(1)]), _log_text([_game_lines(1)]))]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(engine_cmd, "_install", side_effect=fake_install) as m_install,
            mock.patch.object(engine_cmd, "_pairs", return_value=[("Constructed", ["d1", "d2"], 1, "d1 v d2", 42)]),
            mock.patch.object(shared.common, "_settings", return_value={"forge_dir": str((new_inst or old_inst)["dir"])}),
            mock.patch.object(shared.runner, "_tidy_user_dir") as m_tidy,
            mock.patch("decklab.lib.forge.variants.controls.noise_receipts", return_value=[{"ok": True}]),
            mock.patch.object(engine_cmd, "_play", side_effect=play_side_effect,
                              return_value=outputs if outputs is not None else default_out),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = engine_cmd._cmd_engine_check(args)
        return code, stdout.getvalue(), stderr.getvalue(), m_install, m_tidy

    def test_refuses_invalid_switches_and_writes_error_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "report.json"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = engine_cmd._engine_check(_check_args(switch=["sw-a"], game_patches="off", json=str(jpath)))
            self.assertEqual(code, engine_cmd.COULDNT_RUN)
            self.assertIn("engine-check can't run:", stderr.getvalue())
            data = json.loads(jpath.read_text(encoding="utf-8"))
            self.assertEqual(data["verdict"], "couldn't run")
            self.assertIn("problem", data)

            stderr2 = io.StringIO()
            with contextlib.redirect_stderr(stderr2):
                code2 = engine_cmd._engine_check(_check_args(switch=["BAD SWITCH!"]))
            self.assertEqual(code2, engine_cmd.COULDNT_RUN)
            self.assertIn("isn't a switch's id", stderr2.getvalue())

    def test_same_install_and_two_install_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = _fake_install(Path(tmp) / "f")
            jpath = Path(tmp) / "out.json"
            code, out, _err, m_install, m_tidy = self._run_check(_check_args(old=str(inst["dir"]), json=str(jpath)), inst)
            self.assertEqual((code, m_install.call_count), (0, 1))
            m_tidy.assert_called_once_with(inst["setup"]["user_dir"])
            self.assertIn(engine_cmd.SAME_INSTALL, out)
            report = json.loads(jpath.read_text(encoding="utf-8"))
            self.assertTrue(report["same_install"] and report["same_key"])
            self.assertEqual((report["verdict"], report["noise_floors"]), (engine_cmd.IDENTICAL, [{"ok": True}]))

            old_inst = _fake_install(Path(tmp) / "old", version="2.0.15-b1")
            new_inst = _fake_install(Path(tmp) / "new", version="2.0.15-b2")
            diff_out = [(_log_text([_game_lines(1, extra=["X"])]), _log_text([_game_lines(1, extra=["Y"])]))]
            code2, out2, _err2, m_inst2, _ = self._run_check(
                _check_args(old=str(old_inst["dir"]), new=str(new_inst["dir"]), switch=["sw-a"]),
                old_inst, new_inst, outputs=diff_out,
            )
            self.assertEqual((code2, m_inst2.call_count), (1, 2))
            self.assertIn("switches sw-a on both seats", out2)
            self.assertIn(engine_cmd.SAME_KEY, out2)
            self.assertIn(engine_cmd.DONT_INSTALL, out2)

            other_inst = _fake_install(Path(tmp) / "other", forge="2.0.16")
            tl_out = [(_log_text([_game_lines(1, extra=[shared.SLOW_STOP, "A"])]), _log_text([_game_lines(1, extra=["B"])]))]
            code3, out3, _err3, _, _ = self._run_check(
                _check_args(old=str(old_inst["dir"]), new=str(other_inst["dir"])),
                old_inst, other_inst, outputs=tl_out,
            )
            self.assertEqual(code3, 3)
            self.assertIn("Different engine key (forge 2.0.15 -> 2.0.16)", out3)
            self.assertNotIn(engine_cmd.DONT_INSTALL, out3)
            self.assertIn("Some games differ in a way that says nothing about the builds", out3)

    def test_empty_pairs_cli_error_and_json_write_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = _fake_install(Path(tmp) / "f")
            args = _check_args(old=str(inst["dir"]), new=str(inst["dir"]))
            stderr = io.StringIO()
            with (
                mock.patch.object(engine_cmd, "_install", return_value=inst),
                mock.patch.object(engine_cmd, "_pairs", return_value=[]),
                mock.patch.object(shared.runner, "_tidy_user_dir") as m_tidy,
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(engine_cmd._engine_check(args), engine_cmd.COULDNT_RUN)
            self.assertIn("every list has 0 games", stderr.getvalue())
            m_tidy.assert_called_once()

            code, _out, err, _, _ = self._run_check(args, inst, play_side_effect=shared._CliError("java crashed"))
            self.assertEqual(code, engine_cmd.COULDNT_RUN)
            self.assertIn("couldn't play its games: java crashed", err)

        stderr2 = io.StringIO()
        with (
            mock.patch.object(Path, "write_text", side_effect=OSError(13, "denied")),
            contextlib.redirect_stderr(stderr2),
        ):
            engine_cmd._write_json(SimpleNamespace(json="out.json"), {"verdict": "identical"})
        self.assertIn("couldn't be written to out.json", stderr2.getvalue())

    def test_play_builds_runs_touches_markers_and_handles_touch_oserror(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_inst, new_inst = _fake_install(Path(tmp) / "old"), _fake_install(Path(tmp) / "new")
            markers = {old_inst["setup"]["user_dir"]: Path(tmp) / "m-old",
                       new_inst["setup"]["user_dir"]: Path(tmp) / "m-new"}
            pairs = [("Constructed", ["d1", "d2"], 2, "d1 v d2", 99)]
            captured = {}

            def fake_play_runs(setup, _folder, env, runs, first_use):
                captured.update(setup=setup, env=env, runs=runs, first_use=first_use)
                return {(0, "old"): ("OLD", None, 0.1), (0, "new"): ("NEW", None, 0.2)}

            stderr = io.StringIO()
            with (
                mock.patch.object(shared, "_prepare_user_dir", side_effect=lambda u: {"U": str(u)}),
                mock.patch.object(shared.runner, "_first_use_marker", side_effect=lambda u, _v: markers[u]),
                mock.patch.object(checks, "_play_check_runs", side_effect=fake_play_runs),
                contextlib.redirect_stderr(stderr),
            ):
                res = engine_cmd._play(_check_args(), old_inst, new_inst, False, Path(tmp), pairs, ["sw-a"], True)
            self.assertEqual(res, [("OLD", "NEW")])
            self.assertTrue(captured["first_use"])
            self.assertTrue(all(m.exists() for m in markers.values()))
            self.assertIn("two installs", stderr.getvalue())
            self.assertEqual(captured["runs"][(0, "old")][5], {"stream": seeds.stream_hex(99), "first": 0})
            self.assertEqual(captured["runs"][(0, "old")][7]["pilots"],
                             [{"profile": shared.pilots.DEFAULT_PROFILE, "switches": ["sw-a"]}] * 2)

            with (
                mock.patch.object(shared, "_prepare_user_dir", side_effect=lambda u: {"U": str(u)}),
                mock.patch.object(shared.runner, "_first_use_marker", return_value=Path(tmp) / "missing-dir" / "m"),
                mock.patch.object(checks, "_play_check_runs", side_effect=fake_play_runs),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                res2 = engine_cmd._play(_check_args(), old_inst, old_inst, True, Path(tmp), pairs, [], False)
            self.assertEqual(res2, [("OLD", "NEW")])
            self.assertIsNone(captured["runs"][(0, "new")][7]["pilots"])


class DecisionsCliTests(unittest.TestCase):
    def test_decisions_json_empty_and_text_output(self):
        parser = argparse.ArgumentParser()
        engine_cmd._decisions_args(parser.add_subparsers(dest="cmd"))
        args = parser.parse_args(["decisions", "logs/arm", "--card", "Opt", "--card", "Bolt", "--json"])
        self.assertEqual((args.folder, args.card, args.json), ("logs/arm", ["Opt", "Bolt"], True))

        stdout = io.StringIO()
        simple_totals = {"Opt": {"games": 2, "opportunities": 3, "taken": 1, "declined": {}, "by_phase": {}, "by_seat": {}}}
        with (
            mock.patch.object(decisionlog, "read_folder", return_value=[{}, {}]) as m_read,
            mock.patch.object(decisionlog, "summary", return_value=simple_totals),
            contextlib.redirect_stdout(stdout),
        ):
            self.assertEqual(engine_cmd._cmd_decisions(args), 0)
        m_read.assert_called_once_with("logs/arm", ["Opt", "Bolt"])
        self.assertEqual(json.loads(stdout.getvalue()), {"games": 2, "cards": simple_totals})

        text_args = SimpleNamespace(folder="logs/empty", card=None, json=False)
        empty_out = io.StringIO()
        with (
            mock.patch.object(decisionlog, "read_folder", return_value=[{}, {}]),
            mock.patch.object(decisionlog, "summary", return_value={}),
            contextlib.redirect_stdout(empty_out),
        ):
            self.assertEqual(engine_cmd._cmd_decisions(text_args), 0)
        self.assertIn("No decision-log lines in 2 games in logs/empty", empty_out.getvalue())

        rich_out = io.StringIO()
        totals = {
            "Bolt": {
                "games": 3, "opportunities": 5, "taken": 2,
                "declined": {"NoTarget": 2, "CantPlayAi": 2, "BadTime": 1},
                "by_phase": {"MAIN1": {"opportunities": 3, "taken": 2}, "COMBAT": {"opportunities": 2, "taken": 0}},
                "by_seat": {"1": {"opportunities": 4, "taken": 2}, "2": {"opportunities": 1, "taken": 0}},
            },
            "Opt": {"games": 1, "opportunities": 1, "taken": 1, "declined": {}, "by_phase": {}, "by_seat": {}},
        }
        with (
            mock.patch.object(decisionlog, "read_folder", return_value=[{}, {}, {}]),
            mock.patch.object(decisionlog, "summary", return_value=totals),
            contextlib.redirect_stdout(rich_out),
        ):
            self.assertEqual(engine_cmd._cmd_decisions(text_args), 0)
        self.assertEqual(rich_out.getvalue().splitlines(), [
            "3 games in logs/empty",
            "Bolt: an opportunity in 3 games; 5 opportunities, 2 taken",
            "  declined: CantPlayAi 2, NoTarget 2, BadTime 1",
            "  by phase: MAIN1 2/3, COMBAT 0/2",
            "  by seat: 1 2/4, 2 0/1",
            "Opt: an opportunity in 1 games; 1 opportunities, 1 taken",
        ])


class ServecheckRequestBuilderTests(unittest.TestCase):
    def test_warm_decks_and_write_decks(self):
        patch = servecheck.ATTACK_ORDER
        self.assertEqual(sc.warm_decks({}, {"game_patches": [patch]}), servecheck.WARM_DECKS)
        self.assertEqual(sc.warm_decks({"game_patches": True}, {"game_patches": [patch]}), servecheck.WARM_DECKS)
        self.assertEqual(sc.warm_decks({"game_patches": False}, {"game_patches": [patch]}), {})
        self.assertEqual(sc.warm_decks({}, {"game_patches": []}), {})
        self.assertEqual(sc.warm_decks({}, {}), {})
        with tempfile.TemporaryDirectory() as tmp:
            sc.write_decks(tmp, {"alpha": ([], ["4 Lightning Bolt", "56 Mountain"]),
                                 "beta": (["1 Krenko, Mob Boss"], ["99 Mountain"])})
            self.assertEqual((Path(tmp) / "alpha.dck").read_bytes(),
                             b"[metadata]\nName=alpha\n[Main]\n4 Lightning Bolt\n56 Mountain\n")
            self.assertEqual((Path(tmp) / "beta.dck").read_bytes(),
                             b"[metadata]\nName=beta\n[Commander]\n1 Krenko, Mob Boss\n[Main]\n99 Mountain\n")

    def test_cuts_and_check_requests_v2_and_v1(self):
        self.assertEqual(sc._cuts(0, 0), [])
        block = seeds.SEAT_BLOCK
        cuts = sc._cuts(block - 4, 10)
        self.assertEqual(cuts, [(block - 4, 3), (block - 1, 1), (block, 2), (block + 2, 4)])
        self.assertEqual(sum(n for _, n in cuts), 10)
        with tempfile.TemporaryDirectory() as tmp:
            legs = [("Constructed", {"a": ([], ["60 Forest"]), "b": ([], ["60 Mountain"])}, 8)]
            v2_reqs = sc.check_requests(tmp, legs, base=10, v1=False)
            self.assertEqual(sum(r[3] for r in v2_reqs), 8)
            self.assertTrue(all(r[4] == 10 and isinstance(r[5], dict) for r in v2_reqs))
            self.assertEqual({(r[1], r[2]) for r in v2_reqs}, {("a.dck", "b.dck"), ("b.dck", "a.dck")})
            v1_reqs = sc.check_requests(tmp, legs, base=50, v1=True)
            self.assertEqual([r[4] for r in v1_reqs], [50 + k for k in range(len(v1_reqs))])
            self.assertTrue(all(r[5] is None for r in v1_reqs))

    def test_order_label_and_game_name(self):
        reqs = [
            ("Constructed", "a.dck", "b.dck", 2, 1, None), ("Constructed", "b.dck", "a.dck", 3, 1, None),
            ("Commander", "c.dck", "d.dck", 1, 1, None), ("Commander", "d.dck", "c.dck", 2, 1, None),
        ]
        self.assertEqual(sc._order(reqs), [1, 3, 0, 2, 1])
        self.assertEqual(sc._order([]), [])
        self.assertEqual(sc._order(reqs[:2]), [1, 0, 1])
        self.assertEqual(sc._label(("Constructed", "d/a.dck", "d/b.dck", 1, 3, {"first": 19})),
                         "a v b, Constructed game 19")
        self.assertEqual(sc._label(("Constructed", "d/a.dck", "d/b.dck", 3, 3, {"first": 19})),
                         "a v b, Constructed games 19-21")
        self.assertEqual(sc._label(("Commander", "a.dck", "b.dck", 1, 7, None)), "a v b, Commander seed 7 (1 game)")
        self.assertEqual(sc._label(("Commander", "a.dck", "b.dck", 4, 7, None)), "a v b, Commander seed 7 (4 games)")
        self.assertEqual(sc._game_name(("Constructed", "a.dck", "b.dck", 2, 1, {"first": 10}), 1), "game 11")
        self.assertEqual(sc._game_name(("Constructed", "a.dck", "b.dck", 2, 1, None), 1), "game 2")


class ServecheckCompareTests(unittest.TestCase):
    def test_first_difference_outcomes_and_card_log_findings(self):
        self.assertEqual(sc._first_difference(["a", "b"], ["a", "c"]), "line 2 is 'b' fresh and 'c' warm")
        self.assertEqual(sc._first_difference(["a"], ["a", "b"]), "the fresh copy has 1 lines and the warm one 2")
        self.assertEqual(sc._outcome(None), "a game whose result can't be read")
        self.assertEqual(sc._outcome(("win", 0, 1, 6)), "a win for Ai(1) on turn 6 (Ai(2) first)")
        good_game = _game_lines(1, winner=2, turns=8, starter=1)
        self.assertEqual(sc._outcomes(_make_copy("Constructed", [["Garbage"], good_game])), [None, ("win", 1, 0, 8)])
        req = ("Constructed", "a.dck", "b.dck", 1, 1, {"first": 0})
        with mock.patch.object(checks, "_card_log_problems", return_value=["missing DL|log"]):
            self.assertEqual(sc._card_log_findings(req, _make_copy("Constructed", [_game_lines(1)]), "warm"),
                             [("failed", "a v b, Constructed game 0, played warm: missing DL|log")])

    def test_compare_engine_mismatch_and_commander(self):
        req = ("Constructed", "a.dck", "b.dck", 1, 1, {"first": 0})
        g = _game_lines(1, extra=["Cast Bolt"])
        self.assertEqual(sc._compare(req, _make_copy("Constructed", [g]), _make_copy("Constructed", [g]), 1, 2, lambda _i: g), [])
        bad = sc._compare(req, _make_copy("Constructed", [g], engine_line="DLENGINE|a"),
                          _make_copy("Constructed", [g], engine_line="DLENGINE|b"), 1, 2, lambda _i: g)
        self.assertEqual(bad[0][0], "failed")
        self.assertIn("DLENGINE line", bad[0][1])

        cmd_req = ("Commander", "a.dck", "b.dck", 1, 1, {"first": 0})
        fresh = _make_copy("Commander", [_game_lines(1, winner=1, turns=6, extra=["A"])], header=CMD_HEADER)
        same_out = _make_copy("Commander", [_game_lines(1, winner=1, turns=6, extra=["B"])], header=CMD_HEADER)
        self.assertEqual(sc._compare(cmd_req, fresh, same_out, 1, 1, lambda _i: None), [])
        diff_out = _make_copy("Commander", [_game_lines(1, winner=2, turns=7, extra=["B"])], header=CMD_HEADER)
        found = sc._compare(cmd_req, fresh, diff_out, 1, 1, lambda _i: None)
        self.assertEqual(found[0][0], "unsure")
        self.assertIn("plain Forge itself doesn't play a Commander game", found[0][1])
        diff_tl = _make_copy("Commander", [_game_lines(1, winner=2, turns=7)], limits=[True], header=CMD_HEADER)
        found_tl = sc._compare(cmd_req, fresh, diff_tl, 1, 1, lambda _i: None)
        self.assertEqual(found_tl[0][0], "unsure")
        self.assertIn("time limit", found_tl[0][1])

    def test_compare_constructed_limits_outcome_cardlog_and_replay(self):
        req = ("Constructed", "a.dck", "b.dck", 2, 1, {"first": 5})
        g1, g2_a, g2_b = _game_lines(1, extra=["Cast A"]), _game_lines(2, extra=["Cast X"]), _game_lines(2, extra=["Cast Y"])
        found_tl = sc._compare(req, _make_copy("Constructed", [g1, g2_a], limits=[True, False]),
                               _make_copy("Constructed", [g1, g2_b]), 1, 1, lambda _i: g2_b)
        self.assertEqual(found_tl[0][0], "unsure")
        self.assertIn("game 6", found_tl[0][1])

        replayed = []
        found_early = sc._compare(req, _make_copy("Constructed", [g1, g2_a]),
                                  _make_copy("Constructed", [g1, g2_b], limits=[True, False]),
                                  1, 1, lambda i: (replayed.append(i), g2_b)[1])
        self.assertEqual((found_early[0][0], replayed), ("failed", [1]))

        single = ("Constructed", "a.dck", "b.dck", 1, 1, {"first": 0})
        no_replay = lambda _i: self.fail("replay should not run")
        found_out = sc._compare(single, _make_copy("Constructed", [_game_lines(1, winner=1, turns=5)]),
                                _make_copy("Constructed", [_game_lines(1, winner=2, turns=6)]), 1, 1, no_replay)
        self.assertEqual(found_out[0][0], "failed")
        self.assertIn("fresh and", found_out[0][1])

        found_cl = sc._compare(single, _make_copy("Constructed", [_game_lines(1, extra=[f"{cardlog.PREFIX}log|1"])]),
                               _make_copy("Constructed", [_game_lines(1, extra=[f"{cardlog.PREFIX}log|2"])]), 1, 1, no_replay)
        self.assertEqual(found_cl[0][0], "failed")
        self.assertIn("only the card log's lines differ", found_cl[0][1])

        f_one, w_one = _make_copy("Constructed", [g2_a]), _make_copy("Constructed", [g2_b])
        self.assertEqual(sc._compare(single, f_one, w_one, 1, 1, lambda _i: None)[0][0], "unsure")
        found_gone = sc._compare(single, f_one, w_one, 1, 1, lambda _i: f_one.masked(0))
        self.assertEqual(found_gone[0][0], "unsure")
        self.assertIn("didn't come back", found_gone[0][1])
        found_again = sc._compare(single, f_one, w_one, 1, 1, lambda _i: _game_lines(1, extra=["Cast Z"]))
        self.assertEqual(found_again[0][0], "failed")
        self.assertIn("differed again", found_again[0][1])

    def test_compare_cut_count_mismatch_and_verdict(self):
        req = ("Constructed", "a.dck", "b.dck", 2, 1, None)
        g1, g2 = _game_lines(1), _game_lines(2)
        cut_found = sc._compare(req, _make_copy("Constructed", [g1, g2]),
                                _make_copy("Constructed", [g1], cut=True), 1, 2, lambda _i: g1)
        self.assertEqual(cut_found[0][0], "unsure")
        self.assertIn("worker was replaced after 1 of its 2 games", cut_found[0][1])
        short_found = sc._compare(req, _make_copy("Constructed", [g1, g2]),
                                  _make_copy("Constructed", [g1], cut=False), 1, 2, lambda _i: g1)
        self.assertEqual(short_found[0][0], "failed")
        self.assertIn("played 1 games, the fresh process 2", short_found[0][1])

        self.assertIsNone(sc._verdict([], "2.0.15"))
        k1, l1 = sc._verdict([("unsure", "hit a time limit")], "2.0.15")
        self.assertEqual(k1, "unsure")
        self.assertIn("with Forge 2.0.15:", l1[0])
        self.assertIn("when the computer is less busy.", l1[-1])
        k2, l2 = sc._verdict([("unsure", "didn't come back")], None)
        self.assertEqual(k2, "unsure")
        self.assertTrue(l2[0].endswith("processes:") and l2[-1].endswith("Run it again."))
        k3, l3 = sc._verdict([("unsure", "maybe"), ("failed", "bad")], "2.0.15")
        self.assertEqual((k3, len(l3)), ("failed", 3))


if __name__ == "__main__":
    unittest.main()
