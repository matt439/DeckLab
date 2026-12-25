"""Offline unit tests for core Forge helper modules.

Covers:
- decklab.lib.forge.engine_ids
- decklab.lib.forge.field_view
- decklab.lib.forge.development_data
- decklab.lib.forge.experiment.measures
- decklab.lib.forge.reliability
"""
import importlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib.forge import (
    common,
    development_data,
    engine,
    engine_ids,
    field_view,
    pilots,
    reliability,
    saved,
    seqstats,
    views,
)
from decklab.lib.forge.common import ForgeError

exp_measures = importlib.import_module("decklab.lib.forge.experiment.measures")


def _make_eng(kind=engine.KIND_DECKLAB, **extra):
    eng = {
        "id_version": engine.ID_VERSION,
        "run_version": 2,
        "kind": kind,
        "forge": "2.0.15",
        "clock_s": 120,
        "seeds": "game" if kind == engine.KIND_DECKLAB else engine.PLAIN_SEEDS,
        "performance_mode": True,
        "game_patches": [engine.DECK_ORDER] if kind == engine.KIND_DECKLAB else [],
        "overrides": engine.NO_OVERRIDES,
        "ai_sha": {"Default": "d" * 64, "Reckless": "r" * 64},
        "complete": True,
        "deployed": {"user_dir": "u", "index": {}, "hash": "ov" * 32},
    }
    eng.update(extra)
    return eng


def _make_entry(card_sha="a" * 64, kind="constructed", pilot=None, ai=None, cards=None, dck=None, **extra):
    out = {"card_sha": card_sha, "kind": kind}
    if pilot is not None:
        out["pilot"] = pilot
    if ai is not None:
        out["ai"] = ai
    if cards is not None:
        out["cards"] = cards
    if dck is not None:
        out["dck"] = dck
    out.update(extra)
    return out


def _valid_dev_record(games=2, bad=0, rounds=None):
    if rounds is None:
        rounds = [
            {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"0": 1, "1": 1}}},
            {"1": {"n": 2, "lands": {"0": 1, "1": 1}, "drawn": {"1": 2}}},
        ]
    return {"v": development_data.VERSION, "games": games, "bad": bad, "rounds": rounds}


def _valid_echo(eng, **extra):
    ordered = engine.DECK_ORDER in eng["game_patches"]
    deployed = eng.get("deployed")
    ov_hash = deployed["hash"] if isinstance(deployed, dict) else eng["overrides"]
    echo = {
        "perf": "true" if eng["performance_mode"] else "false",
        "seeds": "game",
        "gamepatches": "on" if eng["game_patches"] else "off",
        "gamepatchids": ",".join(eng["game_patches"]),
        "cardlog": "on",
        "deckorder": "1,1" if ordered else "0,0",
        "loadseed": "1" if ordered else "0",
        "overrides": ov_hash,
    }
    echo.update(extra)
    return echo


class EngineIdsTests(unittest.TestCase):
    def test_pilot_and_profile_resolution(self):
        e_pilot = _make_entry(pilot={"profile": "Reckless", "switches": ["z-sw", "a-sw"]})
        self.assertEqual(engine_ids._pilot(e_pilot), {"profile": "Reckless", "switches": ["a-sw", "z-sw"]})
        self.assertEqual(engine_ids._profile(e_pilot), "Reckless")
        self.assertEqual(engine_ids._pilot(_make_entry(ai="Aggressive")), {"profile": "Aggressive", "switches": []})
        with mock.patch.object(pilots, "default_pilot", return_value={"profile": "Default", "switches": []}):
            self.assertEqual(engine_ids._pilot(_make_entry()), {"profile": "Default", "switches": []})

    def test_profile_sha_and_side_list(self):
        eng_dl = _make_eng(engine.KIND_DECKLAB)
        eng_pl = _make_eng(engine.KIND_PLAIN)
        self.assertEqual(engine_ids._profile_sha("Default", eng_dl), "d" * 64)
        with mock.patch.object(pilots, "profile_sha", return_value="p" * 64), \
                mock.patch.object(pilots, "deck_lab_profiles", return_value={"CustomDL"}):
            self.assertEqual(engine_ids._profile_sha("CustomDL", eng_dl), "p" * 64)
            self.assertIsNone(engine_ids._profile_sha("CustomDL", eng_pl))
            dl_entry = _make_entry(pilot={"profile": "CustomDL", "switches": ["b", "a"]})
            self.assertEqual(engine_ids.side_list(dl_entry, eng_dl), ["a" * 64, "CustomDL", "p" * 64, ["a", "b"]])
            self.assertEqual(engine_ids.side_list(dl_entry, eng_pl), ["a" * 64, common.AI_PROFILES[0], "d" * 64])
            self.assertEqual(engine_ids.played_pilot(dl_entry, eng_pl), {"profile": common.AI_PROFILES[0], "switches": []})
            self.assertEqual(engine_ids.played_pilot(dl_entry, eng_dl), {"profile": "CustomDL", "switches": ["a", "b"]})

        # Deck Lab profile present in eng["ai_sha"] is kept on plain engine (without switches).
        eng_pl_has = _make_eng(engine.KIND_PLAIN, ai_sha={"Default": "d" * 64, "CustomDL": "c" * 64})
        with mock.patch.object(pilots, "deck_lab_profiles", return_value={"CustomDL"}):
            dl_entry = _make_entry(pilot={"profile": "CustomDL", "switches": ["s"]})
            self.assertEqual(engine_ids.side_list(dl_entry, eng_pl_has), ["a" * 64, "CustomDL", "c" * 64])

    def test_side_order_handles_none_sha_and_switches(self):
        s_none = ["a", "Default", None]
        s_sha = ["a", "Default", "0" * 64]
        s_sw = ["a", "Default", "0" * 64, ["x"]]
        s_other = ["b", "Default", None]
        ordered = engine_ids.side_order([s_other, s_sw, s_sha, s_none])
        self.assertEqual(ordered, [s_none, s_sha, s_sw, s_other])

    def test_names_from_cards_dict_and_dck_text(self):
        e_cards = _make_entry(cards={"Commander": [(1, "Atraxa // Back")], "Main": [(4, "Lightning Bolt")]})
        self.assertEqual(engine_ids._names(e_cards), {"Atraxa", "Lightning Bolt"})
        dck = "\n".join([
            "[commander]",
            "1 Sol Ring|C21",
            "[Main]",
            "4 Opt|DOM",
            "badline",
            "[Sideboard]",
            "2 Negate|M20",
        ])
        self.assertEqual(engine_ids._names(_make_entry(dck=dck)), {"Sol Ring", "Opt"})

    def test_matchup_overrides_and_describe_and_key_symmetry(self):
        eng_no_dep = _make_eng(deployed=None, overrides="legacy")
        self.assertEqual(engine_ids._matchup_overrides(eng_no_dep, [_make_entry()]), "legacy")
        eng_bad = _make_eng(deployed={"hash": engine.UNREADABLE_OVERRIDES})
        self.assertEqual(engine_ids._matchup_overrides(eng_bad, [_make_entry()]), engine.UNREADABLE_OVERRIDES)

        eng = _make_eng()
        e1 = _make_entry(card_sha="1" * 64, cards={"Main": [(4, "Card A")]})
        e2 = _make_entry(card_sha="2" * 64, cards={"Main": [(4, "Card B")]})
        with mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="relhash") as rel:
            k1 = engine_ids.key(e1, e2, eng)
            k2 = engine_ids.key(e2, e1, eng)
            self.assertEqual(k1, k2)
            self.assertEqual(len(k1), 64)
            self.assertEqual(rel.call_args.args[1], {"Card A", "Card B"})

        desc = engine_ids.describe(eng, "Constructed", [["b", "Default", "1"], ["a", "Default", "1"]])
        self.assertEqual(desc["overrides"], eng["overrides"])
        self.assertEqual([s[0] for s in desc["sides"]], ["a", "b"])

    def test_entry_side_id_matchup_key_dck_text_and_side_ids(self):
        eng_dl = _make_eng(engine.KIND_DECKLAB)
        eng_pl = _make_eng(engine.KIND_PLAIN)
        e1 = _make_entry(card_sha="1" * 64, cards={"Main": [(1, "Bolt")]})
        e2 = _make_entry(card_sha="2" * 64, cards={"Main": [(1, "Island")]})
        with mock.patch.object(engine_ids.runtime, "today", side_effect=lambda kind=None: eng_pl if kind == engine.KIND_PLAIN else eng_dl), \
                mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="r" * 64):
            self.assertEqual(engine_ids.matchup_key(e1, e2), engine_ids.key(e1, e2, eng_dl))
            self.assertEqual(engine_ids.entry_side_id(e1), engine_ids.entry_side_id(e1, "Constructed", eng_dl))
            ids = engine_ids.side_ids("1" * 64, "constructed", cards={"Main": [(1, "Bolt")]})
            self.assertEqual(set(ids), {engine.KIND_DECKLAB, engine.KIND_PLAIN})
            self.assertNotEqual(ids[engine.KIND_DECKLAB], ids[engine.KIND_PLAIN])

        with tempfile.TemporaryDirectory() as tmp:
            decks_dir = Path(tmp)
            (decks_dir / "abc.dck").write_text("[Main]\n4 Bolt\n", encoding="utf-8")
            with mock.patch.object(common, "_decks_dir", return_value=decks_dir):
                self.assertEqual(engine_ids._dck_text("abc"), "[Main]\n4 Bolt\n")
                self.assertIsNone(engine_ids._dck_text("missing"))

        with mock.patch.object(engine_ids, "_dck_text", return_value="[Main]\n4 Bolt\n"), \
                mock.patch.object(engine_ids.runtime, "today", side_effect=lambda kind=None: eng_pl if kind == engine.KIND_PLAIN else eng_dl), \
                mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="r" * 64) as rel:
            engine_ids.side_ids("abc", "constructed")
            self.assertEqual(rel.call_args.args[1], {"Bolt"})

    def test_result_fields_auto_profile_and_side_fields(self):
        eng = _make_eng()
        e1 = _make_entry(cards={"Main": [(1, "Bolt")]})
        rf_plain = engine_ids.result_fields(eng)
        self.assertEqual(set(rf_plain["engine"]), set(engine.ENGINE_FIELDS))
        with mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="mh"):
            rf_with = engine_ids.result_fields(eng, [e1, e1])
        self.assertEqual(rf_with["engine"]["overrides"], "mh")

        self.assertIsNone(engine_ids._auto_profile({}))
        self.assertEqual(engine_ids._auto_profile({"autoprofile": "1", "avgcmc": "3"}), {"flag": True, "avg_cmc": 3})
        self.assertEqual(engine_ids._auto_profile({"autoprofile": "0", "avgcmc": "x"}), {"flag": False, "avg_cmc": None})
        self.assertIs(engine_ids.auto_profile_flag({"auto_profile": {"flag": True}}), True)
        self.assertIs(engine_ids.auto_profile_flag({"auto_profile": {"flag": False}}), False)
        self.assertIsNone(engine_ids.auto_profile_flag({"auto_profile": {"flag": "yes"}}))
        self.assertIsNone(engine_ids.auto_profile_flag({}))

        with mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="sh"):
            sf = engine_ids.side_fields(eng, e1, {"autoprofile": "1", "avgcmc": "2", "deckorder": "1"})
        self.assertEqual(sf["ai"], "Default")
        self.assertEqual(sf["ai_sha"], "d" * 64)
        self.assertEqual(sf["auto_profile"], {"flag": True, "avg_cmc": 2})
        self.assertIs(sf["deckorder"], True)
        with mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="sh"):
            sf_empty = engine_ids.side_fields(eng, e1, {})
        self.assertNotIn("auto_profile", sf_empty)
        self.assertNotIn("deckorder", sf_empty)

    def test_seat_words_and_check_echo(self):
        self.assertEqual(
            engine_ids._seat_words([{"profile": "Default", "switches": []}, {"profile": "Reckless", "switches": ["b", "a"]}]),
            ("Default,Reckless", "-,a+b"),
        )
        eng_pl = _make_eng(engine.KIND_PLAIN)
        self.assertIsNone(engine_ids.check_echo(eng_pl, {}))

        eng = _make_eng()
        seats = [{"profile": "Default", "switches": []}, {"profile": "Reckless", "switches": ["s1"]}]
        echo = _valid_echo(eng, ai="Default,Reckless", pilots="-,s1")
        self.assertIsNone(engine_ids.check_echo(eng, echo, seats))
        self.assertIn("no DLENGINE line", engine_ids.check_echo(eng, {}))
        self.assertIn("PERFORMANCE_MODE", engine_ids.check_echo(eng, {**echo, "perf": "false"}))
        self.assertIn("seed each", engine_ids.check_echo(eng, {**echo, "seeds": "batch"}))
        self.assertIn("game patches were off", engine_ids.check_echo(eng, {**echo, "gamepatches": "off"}))
        self.assertIn("other game patches", engine_ids.check_echo(eng, {**echo, "gamepatchids": "other"}))
        self.assertIn("card log was off", engine_ids.check_echo(eng, {**echo, "cardlog": "off"}))
        self.assertIn("deck files' order", engine_ids.check_echo(eng, {**echo, "deckorder": "0,0"}))
        self.assertIn("another seed", engine_ids.check_echo(eng, {**echo, "loadseed": "0"}))
        self.assertIn("other profiles", engine_ids.check_echo(eng, {**echo, "ai": "Reckless,Default"}, seats))
        self.assertIn("other switches", engine_ids.check_echo(eng, {**echo, "pilots": "-,-"}, seats))
        self.assertIn("overrides changed", engine_ids.check_echo(eng, {**echo, "overrides": "wrong"}))

        eng_nopatch = _make_eng(game_patches=[])
        echo_off = _valid_echo(eng_nopatch, gamepatches="off", gamepatchids="ignored-in-jar")
        self.assertIsNone(engine_ids.check_echo(eng_nopatch, echo_off))
        self.assertIn("doesn't play", engine_ids.check_echo(eng_nopatch, {**echo_off, "deckorder": "1,1"}))

    def test_launch_fields_kind_of_is_current_and_words(self):
        eng = _make_eng()
        setup = {"user_dir": Path("/tmp/u"), "aiprofiles": Path("/tmp/prof/abc123def456"),
                 "game_patches": False, "decision_log": ["Zed", "Alpha"]}
        lf = engine_ids.launch_fields(setup, eng)
        self.assertEqual(lf["aiprofiles"], "abc123def456")
        self.assertIs(lf["game_patches"], False)
        self.assertEqual(lf["decision_log"], ["Alpha", "Zed"])
        self.assertEqual(lf["overrides"], eng["deployed"]["hash"])
        lf_min = engine_ids.launch_fields({"user_dir": "u"}, _make_eng(deployed=None, overrides="ov0"))
        self.assertIsNone(lf_min["aiprofiles"])
        self.assertIs(lf_min["game_patches"], True)
        self.assertIsNone(lf_min["decision_log"])
        self.assertEqual(lf_min["overrides"], "ov0")

        self.assertEqual(engine_ids.kind_of({"run_version": 1, "engine": {"kind": "decklab"}}), engine.KIND_V1)
        self.assertEqual(engine_ids.kind_of({"run_version": 2, "engine": {"kind": "weird"}}), engine.KIND_V1)
        self.assertEqual(engine_ids.kind_of({"run_version": 2, "engine": {"kind": engine.KIND_PLAIN}}), engine.KIND_PLAIN)

        v1 = {"run_version": 1}
        self.assertIs(engine_ids.is_current(v1), False)
        self.assertEqual(engine_ids.words(v1), engine.V1_WORDS)

        res_plain = {"run_version": 2, "engine": {**{f: eng[f] for f in engine.ENGINE_FIELDS}, "kind": engine.KIND_PLAIN},
                     "sides": [_make_entry(ai="Default", ai_sha="d" * 64), _make_entry(card_sha="b" * 64, ai="Default", ai_sha="d" * 64)],
                     "key": "k"}
        self.assertEqual(engine_ids.words(res_plain, current=True), engine.PLAIN_WORDS)
        with mock.patch.object(engine_ids.runtime, "is_current", return_value=None):
            self.assertIsNone(engine_ids.words(res_plain, current=None))

        res_dl = {
            "run_version": 2,
            "engine": {"id_version": 1, "run_version": 2, "kind": engine.KIND_DECKLAB, "forge": "2.0.14",
                       "clock_s": 60, "seeds": "game", "performance_mode": True, "game_patches": [], "overrides": "bad"},
            "sides": [_make_entry(ai="Default", ai_sha="x" * 64), _make_entry(card_sha="b" * 64, ai="Default", ai_sha="x" * 64)],
            "key": "mismatch",
        }
        with mock.patch.object(engine_ids.runtime, "today", return_value=eng), \
                mock.patch.object(engine_ids.overrides, "relevant_hash", return_value="good"):
            self.assertIs(engine_ids.is_current(res_dl), False)
            w = engine_ids.words(res_dl)
            for needle in ("Forge 2.0.14, not 2.0.15", "60-second time limit", "other Deck Lab changes",
                           "other card overrides", "older version of Deck Lab's engine", "another version of Forge's AI profile"):
                self.assertIn(needle, w)

        with mock.patch.object(engine_ids.runtime, "today", return_value=_make_eng(complete=False)):
            self.assertIsNone(engine_ids.is_current(res_dl))


class FieldViewTests(unittest.TestCase):
    def test_given_and_round_helper(self):
        sentinel = object()
        with field_view._given(sentinel) as got:
            self.assertIs(got, sentinel)
        self.assertIsNone(field_view._r(None))
        self.assertEqual(field_view._r(0.123456), 0.1235)

    def test_side_id_fallback_on_not_implemented(self):
        eng = _make_eng()
        e = _make_entry()
        with mock.patch.object(engine, "entry_side_id", side_effect=NotImplementedError), \
                mock.patch.object(engine, "_triple", return_value=["a", "b", "c"], create=True), \
                mock.patch.object(engine, "side_id", return_value="fallback-id"):
            self.assertEqual(field_view._side_id(e, eng), "fallback-id")

    def test_bt_data_filters_and_aggregates(self):
        eng_dl = _make_eng(engine.KIND_DECKLAB)
        eng_pl = _make_eng(engine.KIND_PLAIN)
        self.assertEqual(field_view._bt_data("Constructed", "/r", current_engine=eng_pl), {})
        self.assertEqual(field_view._bt_data("Constructed", "/r", current_engine={**eng_dl, "complete": False}), {})

        def mk(key, sides, games, fmt="Constructed", kind=None, engine_kind=engine.KIND_DECKLAB):
            return {"key": key, "format": fmt, "kind": kind, "run_version": 2,
                    "engine": {"kind": engine_kind}, "sides": sides, "batches": [{"games": games}]}

        good = mk("k-good", [{"engine_id": "s1"}, {"engine_id": "s2"}], [
            {"w": 0, "first": 0}, {"w": 1, "first": 0}, {"w": 0, "first": 1}, {"w": None, "first": 0},
        ])
        bad_fmt = mk("k-fmt", [{"engine_id": "s1"}, {"engine_id": "s2"}], [{"w": 0, "first": 0}], fmt="Commander")
        bad_kind = mk("k-exp", [{"engine_id": "s1"}, {"engine_id": "s2"}], [{"w": 0, "first": 0}], kind="experiment")
        bad_plain = mk("k-pl", [{"engine_id": "s1"}, {"engine_id": "s2"}], [{"w": 0, "first": 0}], engine_kind=engine.KIND_PLAIN)
        mirror = mk("k-mir", [{"engine_id": "s1"}, {"engine_id": "s1"}], [{"w": 0, "first": 0}])
        bad_id = mk("k-id", [{"engine_id": None}, {"engine_id": "s2"}], [{"w": 0, "first": 0}])
        drop_keep = mk("k-drop", [{"engine_id": "s1"}, {"engine_id": "s2"}], [{"w": 0, "first": 0}])
        not_mean = mk("k-nm", [{"engine_id": "s3"}, {"engine_id": "s4"}], [{"w": 0, "first": 0}])
        boom = mk("k-boom", [{"engine_id": "s5"}, {"engine_id": "s6"}], [{"w": 0, "first": 0}])

        all_res = [good, bad_fmt, bad_kind, bad_plain, mirror, bad_id, drop_keep, not_mean, boom]

        def fake_key(res, _eng):
            if res["key"] == "k-boom":
                raise RuntimeError("corrupt")
            return res["key"]

        with mock.patch.object(engine, "held"), \
                mock.patch.object(saved, "_stored", return_value=all_res), \
                mock.patch.object(views, "_not_meaningful", side_effect=lambda r: r["key"] == "k-nm"), \
                mock.patch.object(engine, "stored_key", side_effect=fake_key):
            data = field_view._bt_data("Constructed", "/r", current_engine=eng_dl,
                                       keep=lambda r: r["key"] != "k-drop")
        self.assertEqual(data, {("s1", "s2", True): [1, 2], ("s1", "s2", False): [1, 1]})

    def test_rating_happy_and_error_paths(self):
        entry = _make_entry(card_sha="c0", id="d0", version="v1", title="Hero")
        o1 = _make_entry(card_sha="c1", id="d1", version="v1", title="Villain")
        o2 = _make_entry(card_sha="c2", id="d2", version="v1", title="Island")
        side_map = {"c0": "s0", "c1": "s1", "c2": "s2"}
        rows = [
            {"opponent": o1, "key": "k1", "numbers": {"pi": 0.6, "se": 0.05}, "not_meaningful": False},
            {"opponent": o2, "key": "k2", "numbers": None, "not_meaningful": False},
        ]
        notes = []
        bt_raw = {("s0", "s1", True): [6, 10], ("s1", "s2", True): [1, 2]}
        with mock.patch.object(engine, "today", return_value=_make_eng()), \
                mock.patch.object(field_view, "_side_id", side_effect=lambda e, _: side_map[e["card_sha"]]), \
                mock.patch.object(field_view, "_bt_data", return_value=bt_raw), \
                mock.patch.object(seqstats, "bt_component", return_value={"s0", "s1"}), \
                mock.patch.object(seqstats, "bt_fit", return_value={"phi": 1.1}), \
                mock.patch.object(seqstats, "bt_rating", return_value={
                    "value": 0.6, "low": 0.5, "high": 0.7, "rank": 1, "rank_low": 1, "rank_high": 2, "of": 2, "h_points": 1,
                }), \
                mock.patch.object(seqstats, "bt_predict", return_value=0.58), \
                mock.patch.object(seqstats, "residual_flags", return_value=[
                    {"opponent": "s1", "r": 0.02, "z": 0.4, "p": 0.68, "flag": False},
                ]):
            rating, per = field_view._rating(entry, [o1, o2], rows, "/r", notes, keep=lambda _: True)
        self.assertEqual(rating["connected"], 2)
        self.assertEqual(rating["dispersion"], 1.1)
        self.assertEqual(per["k1"][0], 0.58)
        self.assertEqual(per["k1"][1]["flag"], False)
        self.assertTrue(any("Island" in n for n in notes))

        # Fewer than 2 nodes in component
        notes2 = []
        with mock.patch.object(engine, "today", return_value=_make_eng()), \
                mock.patch.object(field_view, "_side_id", side_effect=lambda e, _: side_map[e["card_sha"]]), \
                mock.patch.object(field_view, "_bt_data", return_value={}), \
                mock.patch.object(seqstats, "bt_component", return_value={"s0"}):
            self.assertEqual(field_view._rating(entry, [o1], rows[:1], "/r", notes2), (None, {}))
        self.assertIn("no games link", notes2[0])

        # NotImplementedError and unexpected exception
        notes3 = []
        with mock.patch.object(engine, "today", side_effect=NotImplementedError):
            self.assertEqual(field_view._rating(entry, [o1], rows[:1], "/r", notes3), (None, {}))
        self.assertIn("isn't worked out yet", notes3[0])
        notes4 = []
        with mock.patch.object(engine, "today", side_effect=ValueError("boom")), \
                mock.patch.object(common, "_log"):
            self.assertEqual(field_view._rating(entry, [o1], rows[:1], "/r", notes4), (None, {}))
        self.assertIn("ValueError", notes4[0])

    def test_rows_average_view_and_averages(self):
        entry = _make_entry(card_sha="c0", id="d0", version="v1", title="Hero")
        o1 = _make_entry(card_sha="c1", id="d1", version="v1", title="Zeta")
        o2 = _make_entry(card_sha="c2", id="d2", version="v1", title="Alpha")
        games = [{"w": 0, "first": 0, "r": "win"}, {"w": 1, "first": 1, "r": "timeout"}]
        res1 = {"sides": [{"card_sha": "c0"}, {"card_sha": "c1"}], "batches": [{"games": games}], "updated": "2026-02-01"}

        def pair_state(_e, o, _r, keep=None):
            if o["id"] == "d2":
                raise ForgeError("missing file")
            return {"key": "k1", "n": 2, "pi": 0.5, "meaningful": True, "result": res1}

        with mock.patch.object(field_view, "_pair_state", side_effect=pair_state), \
                mock.patch.object(seqstats, "field_row", side_effect=NotImplementedError):
            rows = field_view._rows(entry, [o1, o2], "/r", None)
        self.assertEqual(rows[0]["numbers"]["n"], 2)
        self.assertEqual(rows[0]["numbers"]["value"], 0.5)
        self.assertEqual(rows[1]["problem"], "missing file")
        self.assertIsNone(rows[1]["numbers"])

        with mock.patch.object(seqstats, "field_average", return_value={
            "value": 0.5, "low": 0.3, "high": 0.7, "counted": 1, "of": 2, "partial": True, "extra": 9,
        }):
            avg = field_view._average(rows)
        self.assertNotIn("extra", avg)
        with mock.patch.object(seqstats, "field_average", side_effect=NotImplementedError):
            self.assertIsNone(field_view._average(rows))

        with mock.patch.object(field_view, "_field", return_value=([entry, o1, o2], ["note"])), \
                mock.patch.object(field_view, "_opponents", return_value=[o1, o2]), \
                mock.patch.object(field_view, "_pair_state", side_effect=pair_state), \
                mock.patch.object(seqstats, "field_row", return_value={"n": 2, "value": 0.55556, "low": 0.4, "high": 0.7}), \
                mock.patch.object(seqstats, "field_average", return_value={"value": 0.55, "low": 0.4, "high": 0.7, "counted": 1, "of": 2, "partial": True}), \
                mock.patch.object(field_view, "_rating", return_value=({"value": 0.55}, {"k1": [0.51234, None]})), \
                mock.patch.object(field_view, "last_note", return_value={"ok": True}):
            out = field_view.view(entry, "/r")
        self.assertEqual([o["title"] for o in out["opponents"]], ["Zeta", "Alpha"])
        self.assertEqual(out["opponents"][0]["rate"]["value"], 0.5556)
        self.assertEqual(out["opponents"][0]["pred"], 0.5123)
        self.assertIn("stalled", out["opponents"][0])  # 1/2 = 50% > 10%
        self.assertIsNone(out["rating"]["manual_excluded"])
        self.assertEqual(out["coverage"]["of"], 2)

        with mock.patch.object(field_view, "_field", return_value=([entry], [])), \
                mock.patch.object(field_view, "_opponents", return_value=[o1]), \
                mock.patch.object(field_view, "_pair_state", side_effect=pair_state), \
                mock.patch.object(seqstats, "field_row", return_value={"n": 2, "value": 0.5, "low": 0.3, "high": 0.7}), \
                mock.patch.object(seqstats, "field_average", return_value={"value": 0.5, "low": 0.3, "high": 0.7, "counted": 1, "of": 1, "partial": False}):
            avgs = field_view.averages("Constructed", "/r")
        self.assertEqual(avgs["d0"]["games"], 2)
        self.assertEqual(avgs["d0"]["tested"], "2026-02-01")


class DevelopmentDataTests(unittest.TestCase):
    def test_valid_accepts_and_rejects_bad_shapes(self):
        self.assertTrue(development_data.valid(development_data.empty()))
        rec = _valid_dev_record()
        self.assertTrue(development_data.valid(rec, games=2))
        self.assertFalse(development_data.valid(rec, games=1))
        self.assertFalse(development_data.valid("not-a-dict"))
        self.assertFalse(development_data.valid({**rec, "extra": 1}))
        self.assertFalse(development_data.valid({**rec, "v": True}))
        self.assertFalse(development_data.valid({**rec, "v": 2}))
        self.assertFalse(development_data.valid({**rec, "games": -1}))
        self.assertFalse(development_data.valid({**rec, "bad": False}))
        self.assertFalse(development_data.valid({**rec, "rounds": [{}]}))

        # Round gaps, non-monotonic counts, invalid bins, mismatched sides
        gap = _valid_dev_record(rounds=[
            {"2": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}},
            {"2": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}},
        ])
        self.assertFalse(development_data.valid(gap))
        inc = _valid_dev_record(games=2, rounds=[
            {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}, "2": {"n": 3, "lands": {"1": 3}, "drawn": {"1": 3}}},
            {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}, "2": {"n": 3, "lands": {"1": 3}, "drawn": {"1": 3}}},
        ])
        self.assertFalse(development_data.valid(inc))
        for bad_bin in ({"01": 2}, {"-1": 2}, {"100001": 2}, {"1": 0}, {"1": True}, {"1": 1}):
            bad_rec = _valid_dev_record(rounds=[
                {"1": {"n": 2, "lands": bad_bin, "drawn": {"1": 2}}},
                {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}},
            ])
            self.assertFalse(development_data.valid(bad_rec), f"expected invalid for {bad_bin}")
        mismatch_n = _valid_dev_record(rounds=[
            {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"1": 2}}},
            {"1": {"n": 1, "lands": {"1": 1}, "drawn": {"1": 1}}},
        ])
        self.assertFalse(development_data.valid(mismatch_n))

    def test_merge_and_less(self):
        r1 = _valid_dev_record(games=2, bad=1, rounds=[
            {"1": {"n": 2, "lands": {"1": 2}, "drawn": {"0": 1, "1": 1}}},
            {"1": {"n": 2, "lands": {"0": 1, "1": 1}, "drawn": {"1": 2}}},
        ])
        r2 = _valid_dev_record(games=1, bad=0, rounds=[
            {"1": {"n": 1, "lands": {"2": 1}, "drawn": {"1": 1}}},
            {"1": {"n": 1, "lands": {"1": 1}, "drawn": {"2": 1}}},
        ])
        self.assertIsNone(development_data.merge(None, {"bad": True}))
        merged = development_data.merge(None, r1)
        merged = development_data.merge(merged, r2)
        self.assertEqual(merged["games"], 3)
        self.assertEqual(merged["bad"], 1)
        self.assertEqual(development_data.less(merged, r1), r2)
        self.assertEqual(development_data.less(r1, "invalid"), r1)
        self.assertIsNone(development_data.less("invalid", r1))
        self.assertIsNone(development_data.less(r1, merged))

    def test_game_add_side_middle_and_summary(self):
        g = development_data.game({1: {1: (1, 0), 2: (2, 1)}, 2: {1: (0, 1), 2: (1, 2)}}, lambda s: s - 1)
        self.assertTrue(development_data.valid(g))
        self.assertEqual(g["rounds"][0]["2"]["lands"], {"2": 1})
        self.assertIsNone(development_data.game({1: {1: (1, 0)}}, lambda s: s - 1))
        self.assertIsNone(development_data.game({1: {1: (1, 0)}, 2: {2: (0, 1)}}, lambda s: s - 1))
        self.assertIsNone(development_data.game({1: {2: (1, 0)}, 2: {2: (0, 1)}}, lambda s: s - 1))
        self.assertIsNone(development_data.game({1: {1: (True, 0)}, 2: {1: (0, 1)}}, lambda s: s - 1))
        self.assertIsNone(development_data.game({1: {1: (1, 0)}, 2: {1: (0, 1)}}, lambda _: 0))

        pool = development_data.pooled()
        development_data.add_side(pool, "invalid", 0, 3)
        self.assertEqual(pool["untallied"], 3)
        development_data.add_side(pool, _valid_dev_record(games=2, bad=1), 0, 4)
        self.assertEqual((pool["games"], pool["bad"], pool["untallied"]), (2, 1, 4))

        self.assertEqual(development_data._middle({"10": 1, "2": 2}, 3), 2.0)
        self.assertEqual(development_data._middle({"10": 1, "2": 1}, 2), 6.0)
        with self.assertRaises(ValueError):
            development_data._middle({"1": 1}, 3)

        summ = development_data.summary(pool)
        self.assertEqual(len(summ["rounds"]), development_data.ROUNDS)
        self.assertEqual(summ["rounds"][0]["lands"], {"median": 1.0, "low": 1, "high": 1})
        self.assertIsNone(summ["rounds"][1]["lands"])


class ExperimentMeasuresTests(unittest.TestCase):
    def test_logs_for_caches_and_handles_missing(self):
        self.assertEqual(exp_measures._logs_for(None, "k", 0, ["A"], {}, (0, 1)), {})
        self.assertEqual(exp_measures._logs_for("/logs", "k", 0, ["A"], {}, None), {})
        cache = {}
        with mock.patch.object(exp_measures, "read_logs", return_value={0: {"errors": []}}) as rl:
            r1 = exp_measures._logs_for("/logs", "k", 1, ["A"], cache, (0, 1))
            r2 = exp_measures._logs_for("/logs", "k", 1, ["A"], cache, (0, 1))
        self.assertEqual(r1, r2)
        self.assertEqual(rl.call_count, 1)

    def test_card_numbers_and_pair_measures(self):
        e0 = _make_entry(card_sha="s0")
        e1 = _make_entry(card_sha="s1")
        item = {"arm": "a1", "pair": ["d0", "d1"], "key": "ak", "control": "ck", "seed_control": "ck",
                "perspective": 0, "entries": [e0, e1], "changes": ["pilot"], "skipped": None}
        c_res = {"key": "ck", "seeds": {"flip": 0}, "sides": [{"card_sha": "s0"}, {"card_sha": "s1"}],
                 "batches": [{"games": [{"g": 0, "w": 0, "first": 0, "r": "win", "ms": 100}]}]}
        a_res = {"key": "ak", "seeds": {"flip": 1}, "sides": [{"card_sha": "s0"}, {"card_sha": "s1"}],
                 "batches": [{"games": [{"g": 0, "w": 1, "first": 0, "r": "error", "ms": 120}]}]}
        lay = {
            "eng": _make_eng(),
            "results": Path("/res"),
            "logs": Path("/logs"),
            "controls": {"ck": {"key": "ck", "result": c_res, "numbers": [0], "logs": Path("/clogs"), "source": "control_dir"}},
        }
        a_logs = {0: {"errors": ["unsupported card X", "boom"], "cards": [{}, {"bolt": [1] * 10}], "lost": [{}, {"bolt": [2, 1]}]}}
        c_logs = {0: {"errors": ["boom"], "cards": [{"bolt": [0] * 10}, {}], "lost": [{"bolt": [0, 0]}, {}]}}

        def fake_logs(folder, key, flip, names, cache, span):
            if folder == Path("/clogs"):
                return {}
            return a_logs if key == "ak" else c_logs

        with mock.patch.object(saved, "load", return_value=a_res), \
                mock.patch.object(exp_measures, "_arm_sides", return_value=[1, 0]), \
                mock.patch.object(exp_measures, "_stored_side", side_effect=lambda _r, _e, i, g: g), \
                mock.patch.object(exp_measures, "_control_side", side_effect=lambda _r, _e, i: i), \
                mock.patch.object(exp_measures, "_paired", return_value={"delta": 0.1}), \
                mock.patch.object(exp_measures, "_logs_for", side_effect=fake_logs), \
                mock.patch.object(exp_measures, "_blocking_error", side_effect=lambda e, _c: "unsupported" in e), \
                mock.patch.object(exp_measures, "_list_cards", side_effect=lambda e: {"bolt"} if e["card_sha"] == "s0" else set()):
            row = exp_measures._pair_measures(item, lay, ["Bolt"], ["Bolt"], {})
        self.assertEqual(row["games"], {"arm": 1, "control": 1, "paired": 1, "logged": 1})
        self.assertEqual(row["errors"]["new"], ["unsupported card X"])
        self.assertEqual(row["errors"]["new_blocking"], ["unsupported card X"])
        self.assertEqual(row["errors"]["arm_error_games"], 1)
        self.assertEqual(row["cards"]["Bolt"][0]["arm_side"], 1)
        self.assertEqual(row["cards"]["Bolt"][0]["control_side"], 0)
        self.assertEqual(row["cards"]["Bolt"][0]["games"][0]["arm"], [1] * 10)

        # Missing saved arm result returns empty row
        with mock.patch.object(saved, "load", return_value=None):
            empty = exp_measures._pair_measures(item, lay, ["Bolt"], ["Bolt"], {})
        self.assertEqual(empty["games"]["arm"], 0)
        self.assertIsNone(empty["matchup"])

    def test_measures_handles_only_and_skipped_items(self):
        spec = {"name": "exp1", "games": 10, "pairs": [["a", "b"]], "arms": {"arm1": {}, "arm2": {}}, "measures": ["matchup"]}
        checked = {**spec, "arms": {"arm1": {"overrides": None}, "arm2": {"overrides": ["s"]}}}
        lay = {"games": 10, "results": Path("/res"), "adopted": [], "items": [
            {"arm": "arm1", "pair": ["a", "b"], "skipped": "no change"},
            {"arm": "arm2", "pair": ["a", "b"], "skipped": None},
        ]}
        with mock.patch.object(exp_measures, "_spec", return_value=checked), \
                mock.patch.object(exp_measures, "_layout", return_value=lay), \
                mock.patch.object(exp_measures, "_arm_cards", return_value=([], {})), \
                mock.patch.object(exp_measures, "_pair_measures", return_value={"pair": ["a", "b"]}) as pm, \
                mock.patch.object(exp_measures, "_arm_measures", return_value={"ok": True}):
            out = exp_measures.measures(spec)
        self.assertEqual(out["skipped"], [{"arm": "arm1", "pair": ["a", "b"], "why": "no change"}])
        self.assertEqual(set(out["arms"]), {"arm1", "arm2"})
        self.assertIs(pm.call_args.args[5], True)  # needs_logs True for override arm


class ReliabilityTests(unittest.TestCase):
    def test_stalled_constants_thresholds_and_words(self):
        self.assertEqual(reliability.STALL_SHARE, 0.10)
        self.assertEqual(reliability.MIN_GROUP_OPPONENTS, 3)
        self.assertEqual(reliability.MIN_GROUP_GAMES, 300)

        empty = reliability.stalled([])
        self.assertIsNone(empty["share"])
        self.assertIs(empty["caution"], False)
        self.assertIsNone(empty["words"])

        # Exactly 10% is not above the caution threshold.
        exact = [{"r": "win", "first": 0}] * 9 + [{"r": "draw", "first": 1}]
        found_exact = reliability.stalled(exact, perspective=0)
        self.assertAlmostEqual(found_exact["share"], 0.10)
        self.assertIs(found_exact["caution"], False)
        self.assertIsNone(found_exact["words"])

        # Above 10% triggers caution; unknown starter included only when present.
        over = [
            {"r": "win", "first": 0},
            {"r": "timeout", "first": 0},
            {"r": "error", "first": 1},
            {"r": "draw", "first": None},
        ]
        found = reliability.stalled(over, perspective=1)
        self.assertEqual(found["stalled"], 3)
        self.assertEqual((found["draw"], found["timeout"], found["error"]), (1, 1, 1))
        self.assertEqual(found["on_play"], {"games": 1, "stalled": 1})
        self.assertEqual(found["on_draw"], {"games": 2, "stalled": 1})
        self.assertEqual(found["unknown"], {"games": 1, "stalled": 1})
        self.assertIs(found["caution"], True)
        self.assertIn("unknown starter 1/1", found["words"])

        no_unknown = reliability.stalled([{"r": "timeout", "first": 0}, {"r": "win", "first": 1}])
        self.assertNotIn("unknown starter", no_unknown["words"])

    def test_merge_stalled_aggregates_and_ignores_missing(self):
        self.assertIsNone(reliability.merge_stalled([{}, {"stalled_all": None}])["share"])
        r1 = {"stalled_all": reliability.stalled([{"r": "win", "first": 0}] * 9 + [{"r": "draw", "first": 0}])}
        r2 = {"stalled_all": reliability.stalled([{"r": "timeout", "first": 1}, {"r": "error", "first": None}])}
        merged = reliability.merge_stalled([r1, {}, r2])
        self.assertEqual(merged["games"], 12)
        self.assertEqual(merged["stalled"], 3)
        self.assertEqual((merged["draw"], merged["timeout"], merged["error"]), (1, 1, 1))
        self.assertIs(merged["caution"], True)
        self.assertIn("Stalled games: 3/12 (25.0%)", merged["words"])


if __name__ == "__main__":
    unittest.main()
