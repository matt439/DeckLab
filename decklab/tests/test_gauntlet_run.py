"""Tests for the gauntlet's runs and command line (decklab/design/gauntlet.md section 6):
decklab.lib.forge.gauntlet's entries, plan, run (its own results folder, Stop) and view (the
groups' equal-weight averages, the spread, "one opponent, not a group" and the caveat), and
python -m decklab.lib.forge gauntlet's commands.

They reuse test_forge_field's small magic/ tree and its FakeField (no Forge process starts), with
one FakeField for each results folder, so the gauntlet's games are seen to stay out of the
default folder that Rankings and the Bradley-Terry data read. The catalogue and the sample
choice (decklab/lib/gauntlet) are stand-ins: a hand-written catalogue and the first N decks. No
test makes a network call.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_gauntlet_run
"""
import io
import json
import threading
from pathlib import Path
from unittest import mock

from decklab.lib.forge import cli, common, engine, field, gauntlet, lists, runner, saved, views
from decklab.tests.test_forge_field import FakeField, FieldTestCase


def _deck(slug, title, identity, style, tier, cards, playable=True, kind="constructed"):
    return {"id": f"gauntlet:forge/duels/{slug}", "title": title, "kind": kind, "card_sha": "c" * 64,
            "source": {"kind": "forge", "file": f"res/quest/duels/{slug}.dck", "fetched": None, "rank": None,
                       "decks": None},
            "tier": tier, "bracket": None, "identity": identity, "colours": identity,
            "style": {"primary": style, "tags": [], "themes": []}, "metrics": {}, "fixes": [],
            "problems": [] if playable else ["Forge can't play its cards"], "playable": playable,
            "cards": {"Commander": [], "Main": cards}}


CATALOGUE = {"format": 1, "kind": "constructed", "built": "2026-11-01T00:00:00+00:00", "card_data": None,
             "sha": "a" * 64, "decks": [
                 _deck("red-burn", "Red Burn", "R", "aggro", "medium", [[4, "Lightning Bolt"], [20, "Mountain"]]),
                 _deck("blue-draw", "Blue Draw", "U", "control", "hard", [[4, "Opt"], [20, "Island"]]),
                 _deck("izzet-spells", "Izzet Spells", "UR", "control", "medium",
                       [[4, "Opt"], [4, "Shock"], [10, "Island"], [10, "Mountain"]]),
                 _deck("green-ramp", "Green Ramp", "G", "ramp", "hard", [[4, "Llanowar Elves"], [20, "Forest"]]),
                 _deck("broken", "Broken", "B", "midrange", "medium", [[4, "Duress"], [20, "Swamp"]],
                       playable=False)]}
IDS = [d["id"] for d in CATALOGUE["decks"][:4]]


class GauntletCase(FieldTestCase):

    def setUp(self):
        super().setUp()
        self.gauntlet_dir = self.root / "gauntlet-results"
        self.fakes = {}
        self.samples = {}

        def fake(results_dir):
            folder = str(Path(results_dir)) if results_dir is not None else "default"
            return self.fakes.setdefault(folder, FakeField() if folder != str(self.results) else self.fake)
        self.fake_for = fake
        self.fake_for(self.results)

        def run(a, b, games, *, results_dir=None, **kwargs):
            return fake(results_dir).run(a, b, games, results_dir=results_dir, **kwargs)
        patches = [(runner, "run", run), (saved, "load", lambda key, results_dir=None: fake(results_dir).load(key)),
                   (saved, "_stored", lambda results_dir=None: fake(results_dir).stored()),
                   (lists, "matchup_key", FakeField.key), (gauntlet, "RESULTS_DIR", self.gauntlet_dir),
                   (gauntlet, "_load_catalogue", lambda fmt: CATALOGUE if fmt == "constructed" else None),
                   (gauntlet, "_choose", lambda decks, size, **kw: [d for d in decks if d["playable"]][:size]),
                   (gauntlet, "_sample_id", lambda sha, filters, size, seed, every=False, opponents=None:
                    f"sample:{'a' if every else ''}{size:0{11 if every else 12}d}"),
                   (gauntlet, "_save_sample", lambda fmt, found: self.samples.__setitem__(found["id"], found)),
                   (gauntlet, "_load_sample", lambda sample_id: self.samples.get(sample_id))]
        for target, name, value in patches:
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.alpha = self.entry("casual/alpha")
        self.sample = {"id": "sample:000000000004", "format": "constructed", "catalogue_sha": "a" * 64,
                       "filters": {"colours": None, "styles": None, "tiers": ["medium", "hard"]}, "size": 4,
                       "seed": "", "decks": list(IDS)}

    @property
    def gfake(self):
        return self.fake_for(self.gauntlet_dir)

    def opponent(self, deck_id):
        return next(e for e in gauntlet.entries("constructed", IDS) if e["id"] == deck_id)


class EntryTests(GauntletCase):

    def test_entry_from_cards(self):
        found = lists.entry_from_cards("gauntlet:x/y", "Y", "commander",
                                       {"Commander": [[1, "Giada, Font of Hope"]], "Main": [[2, "Plains"]]},
                                       {"gauntlet": {"kind": "edhrec"}})
        text, sha, count = lists._list_text(found["cards"], "commander")
        self.assertEqual((found["id"], found["version"], found["kind"], found["card_sha"], found["card_count"]),
                         ("gauntlet:x/y", "target", "commander", sha, 3))
        self.assertEqual(found["dck"], lists._dck(text, sha))
        self.assertTrue(found["dck"].startswith("[metadata]\n"))
        self.assertIn("[Commander]\n1 Giada, Font of Hope\n[Main]\n2 Plains", found["dck"])
        self.assertEqual(found["source"], {"gauntlet": {"kind": "edhrec"}})
        self.assertEqual(set(found["pilot"]), {"profile", "switches"})
        # The same lines in another order are the same list.
        again = lists.entry_from_cards("gauntlet:x/z", "Z", "commander",
                                       {"Main": [[2, "Plains"]], "Commander": [[1, "Giada, Font of Hope"]]})
        self.assertEqual(again["card_sha"], sha)

    def test_entries_and_their_problems(self):
        found = gauntlet.entries("constructed", IDS)
        self.assertEqual([e["id"] for e in found], IDS)
        self.assertEqual(found[0]["source"]["gauntlet"]["kind"], "forge")
        with self.assertRaisesRegex(common.ForgeError, "1 of the sample's decks"):
            gauntlet.entries("constructed", IDS + ["gauntlet:forge/duels/broken"])
        with self.assertRaisesRegex(common.ForgeError, "no commander gauntlet"):
            gauntlet.entries("commander", IDS)
        with self.assertRaises(ValueError):
            gauntlet.catalogue("pauper")
        commander_sample = dict(self.sample, format="commander")
        with self.assertRaisesRegex(ValueError, "commander decks"):
            gauntlet.plan(self.alpha, commander_sample)

    def test_draw_uses_the_default_tiers_and_saves(self):
        found = gauntlet.draw("constructed", size=3, colours="rwu", styles=["control", "aggro"])
        self.assertEqual(found["filters"], {"colours": "WUR", "styles": ["aggro", "control"],
                                            "tiers": ["hard", "medium"]})
        self.assertEqual(found["decks"], IDS[:3])
        self.assertEqual(self.samples[found["id"]], found)
        self.assertEqual(gauntlet.draw("constructed")["size"], 24)

    def test_the_standard_sample_is_the_default_draw(self):
        # E3-S33/E3-S38 (Matt, 2026-11-03): Commander's is 20 core and upgraded decks, 60-card's 24
        # medium and hard ones, seed "".
        self.assertEqual(gauntlet.DEFAULT_TIERS, {"commander": ("core", "upgraded"), "constructed": ("medium", "hard")})
        found = gauntlet.standard("constructed")
        self.assertEqual(found, gauntlet.draw("constructed", save=False))
        self.assertEqual((found["size"], found["seed"], found["filters"]),
                         (24, "", {"colours": None, "styles": None, "tiers": ["hard", "medium"]}))
        self.assertEqual(self.samples, {})                  # not saved unless asked
        gauntlet.standard("constructed", save=True)
        self.assertIn(found["id"], self.samples)
        # A catalogue already loaded is used as it is (the page's answer reads the file once).
        with mock.patch.object(gauntlet, "_load_catalogue", side_effect=AssertionError("read again")):
            self.assertEqual(gauntlet.standard("constructed", cat=CATALOGUE), found)
            self.assertEqual(gauntlet.view(self.alpha, found, cat=CATALOGUE)["sample"], found["id"])

    def test_all_is_every_playable_deck_of_the_filters(self):
        found = gauntlet.draw("constructed", size="all", save=False)
        self.assertEqual((sorted(found["decks"]), found["size"], found["all"]), (sorted(IDS), 4, True))
        self.assertEqual(found["id"], "sample:a00000000004")      # never a balanced sample's id
        self.assertNotIn("all", gauntlet.draw("constructed", size=4, save=False))
        self.assertEqual(gauntlet.draw("constructed", size="all", styles=["control"], save=False)["size"], 2)


class RunTests(GauntletCase):

    def test_a_reused_opponent_id_does_not_play_changed_cards_under_an_old_sample(self):
        old = CATALOGUE["decks"][0]
        changed = dict(old, card_sha="e" * 64, cards={"Commander": [], "Main": [[20, "Mountain"]]})
        rebuilt = dict(CATALOGUE, sha="b" * 64, decks=[changed, *CATALOGUE["decks"][1:]])
        with mock.patch.object(gauntlet, "_load_catalogue", return_value=rebuilt):
            with self.assertRaisesRegex(common.ForgeError, "opponent lists changed"):
                gauntlet.plan(self.alpha, self.sample)
            with self.assertRaisesRegex(common.ForgeError, "opponent lists changed"):
                gauntlet.run(self.alpha, self.sample, inflight=1, pool=object())
        self.assertEqual(self.gfake.calls, [])
        self.assertFalse(self.gauntlet_dir.exists())

    def test_saved_opponent_fingerprints_allow_an_unrelated_catalogue_rebuild(self):
        chosen = gauntlet.draw("constructed", size=1)
        self.assertEqual(chosen["opponent_card_shas"], {IDS[0]: "c" * 64})
        other = dict(CATALOGUE["decks"][1], card_sha="e" * 64)
        rebuilt = dict(CATALOGUE, sha="b" * 64, decks=[CATALOGUE["decks"][0], other, *CATALOGUE["decks"][2:]])
        with mock.patch.object(gauntlet, "_load_catalogue", return_value=rebuilt):
            self.assertEqual([pair["opponent"]["id"] for pair in gauntlet.plan(self.alpha, chosen)["pairs"]], IDS[:1])

    def test_a_historical_view_does_not_use_results_for_a_known_changed_opponent(self):
        chosen = gauntlet.draw("constructed", size=1)
        old = CATALOGUE["decks"][0]
        changed = dict(old, card_sha="e" * 64, cards={"Commander": [], "Main": [[20, "Mountain"]]})
        rebuilt = dict(CATALOGUE, sha="b" * 64, decks=[changed, *CATALOGUE["decks"][1:]])
        self.gfake.add_games(self.alpha, gauntlet._to_entry(changed), 40, rate=0.6)
        found = gauntlet.view(self.alpha, chosen, cat=rebuilt)
        self.assertEqual((found["opponents"], found["games"]), ([], 0))
        self.assertIn("1 of the sample's original lists", found["notes"][0])

    def test_a_queued_run_uses_its_verified_opponents_without_rereading_the_catalogue(self):
        chosen = gauntlet.standard("constructed")
        planned = gauntlet.plan(self.alpha, chosen, "fixed:1")
        opponents = [pair["opponent"] for pair in planned["pairs"]]
        with mock.patch.object(gauntlet, "_load_catalogue", side_effect=AssertionError("already resolved")):
            note = gauntlet.run(self.alpha, chosen, "fixed:1", inflight=1, pool=object(), opponent_entries=opponents)
        self.assertEqual(note["played"], 4)
        self.assertTrue(note["standard"])
        self.assertEqual(note["catalogue_sha"], chosen["catalogue_sha"])

    def test_all_failed_popular_matchups_report_failure_instead_of_success(self):
        self.gfake.fail = {deck_id: "Forge couldn't play this matchup." for deck_id in IDS}
        with self.assertRaises(common.ForgeError) as caught:
            gauntlet.run(self.alpha, self.sample, inflight=2, pool=object())
        error = "No new games could be played. Forge couldn't play this matchup."
        self.assertEqual(str(caught.exception), error)
        note = field.last_note(self.alpha, self.gauntlet_dir)
        self.assertEqual((note["played"], note["stopped"], note["error"]), (0, False, error))
        self.assertEqual(note["sample"], self.sample["id"])
        self.assertEqual(len(note["dropped"]), 4)
        self.assertEqual((self.fake.calls, self.fake.store), ([], {}))
        self.assertFalse((self.results / "field").exists())

    def test_plan_and_run_use_the_gauntlet_folder_only(self):
        planned = gauntlet.plan(self.alpha, self.sample)
        self.assertEqual((planned["sample"], planned["new_games"]), (self.sample["id"], 400))
        self.assertEqual([p["games"] for p in planned["pairs"]], [100] * 4)
        with mock.patch.object(engine, "is_current", lambda result: True):
            before = field._bt_data("Constructed", None)
        note = gauntlet.run(self.alpha, self.sample, inflight=2, pool=object())
        self.assertEqual((note["played"], note["planned"], note["stopped"], note["budget"]),
                         (400, 400, False, "fixed:100"))
        self.assertEqual(sorted(c[0] for c in self.gfake.calls), sorted(IDS))
        # Nothing reached the house folder: no house game, no house result, no ratings data.
        self.assertEqual((self.fake.calls, self.fake.store), ([], {}))
        self.assertEqual(self.fake_for(None).store, {})
        with mock.patch.object(engine, "is_current", lambda result: True):
            self.assertEqual(field._bt_data("Constructed", None), before)
            self.assertEqual(field._bt_data("Constructed", self.results), {})
        # The note is under the gauntlet's folder; the house field's note is untouched.
        self.assertTrue((self.gauntlet_dir / "field" / f"{self.alpha['card_sha']}-Constructed-home.json").exists())
        self.assertFalse((self.results / "field").exists())
        self.assertEqual(sum(o["games"] for o in field.view(self.alpha, self.results)["opponents"]), 0)
        # Planned again, there's nothing left to play.
        self.assertEqual(gauntlet.plan(self.alpha, self.sample)["new_games"], 0)

    def test_stop(self):
        stop = threading.Event()
        seen = []

        def progress(done, total, detail):
            seen.append(done)
            if done >= 50:
                stop.set()
        with self.assertRaises(common.Stopped) as caught:
            gauntlet.run(self.alpha, self.sample, progress=progress, stop=stop, inflight=1, pool=object())
        note = field.last_note(self.alpha, self.gauntlet_dir)
        self.assertTrue(note["stopped"])
        self.assertLess(note["played"], 400)
        self.assertEqual(caught.exception.saved_games, note["played"])


class ViewTests(GauntletCase):

    def test_one_seat_and_flagged_results_count_as_played_without_affecting_strength(self):
        one_seat = self.gfake.add_games(self.alpha, self.opponent(IDS[0]), 100)
        for game in one_seat["batches"][0]["games"]:
            game["first"] = 0
        found = gauntlet.view(self.alpha, self.sample)
        self.assertEqual((found["played"], found["games"]), (1, 100))
        self.assertIsNone(found["overall"]["rate"])
        self.assertEqual(found["overall"]["rate_unavailable"], "both_seats")
        flagged = self.gfake.add_games(self.alpha, self.opponent(IDS[1]), 100, rate=0.1)
        self.gfake.add_games(self.alpha, self.opponent(IDS[2]), 100, rate=0.8)
        with mock.patch.object(views, "_not_meaningful", side_effect=lambda result: result["key"] == flagged["key"]):
            found = gauntlet.view(self.alpha, self.sample)
        rates = {row["id"]: row["rate"] for row in found["opponents"]}
        self.assertEqual((found["played"], found["games"]), (3, 300))
        self.assertIsNone(rates[IDS[0]])
        self.assertIsNone(rates[IDS[1]])
        self.assertEqual(found["overall"]["rate"], rates[IDS[2]]["value"])
        self.assertNotIn("rate_unavailable", found["overall"])
        self.assertEqual((found["overall"]["rated_matchups"], found["overall"]["played_matchups"],
                          found["overall"]["rated_games"]), (1, 3, 100))

    def test_the_groups(self):
        rates = {IDS[0]: 0.8, IDS[1]: 0.3, IDS[2]: 0.5, IDS[3]: 0.6}
        for deck_id, rate in rates.items():
            self.gfake.add_games(self.alpha, self.opponent(deck_id), 100, rate=rate)
        found = gauntlet.view(self.alpha, self.sample)
        self.assertEqual(set(found), {"deck", "sample", "format", "opponents", "groups", "overall", "played", "of",
                                      "tally", "updated", "games", "note", "notes", "clock_label", "clock_note"})
        self.assertEqual((found["deck"], found["sample"], found["games"]), ("casual/alpha", self.sample["id"], 400))
        self.assertEqual(found["notes"], [])
        self.assertIn("these 4 sampled opponents only", found["note"])
        lows = [o["rate"]["low"] for o in found["opponents"]]
        self.assertEqual(lows, sorted(lows))
        self.assertEqual(found["opponents"][0]["id"], IDS[1])
        value = {o["id"]: o["rate"]["value"] for o in found["opponents"]}
        groups = {name: {g["key"]: g for g in rows} for name, rows in found["groups"].items()}
        self.assertEqual(set(groups), {"colour", "identity_size", "style", "tier"})
        self.assertEqual(list(groups["colour"]), ["U", "R", "G"])
        blue = groups["colour"]["U"]
        self.assertEqual((blue["opponents"], blue["games"]), (2, 200))
        self.assertAlmostEqual(blue["rate"], (value[IDS[1]] + value[IDS[2]]) / 2, places=3)
        self.assertLessEqual(blue["low"], blue["rate"])
        self.assertGreaterEqual(blue["high"], blue["rate"])
        self.assertEqual(blue["spread"], sorted([value[IDS[1]], value[IDS[2]]]))
        self.assertIn("overlapping", blue["note"])
        self.assertEqual(groups["colour"]["G"]["note"].split("; ")[0], gauntlet.ONE)
        self.assertEqual({k: g["opponents"] for k, g in groups["identity_size"].items()}, {"mono": 3, "two": 1})
        self.assertEqual(list(groups["style"]), ["aggro", "control", "ramp"])
        self.assertEqual(groups["style"]["control"]["opponents"], 2)
        self.assertTrue(groups["style"]["aggro"]["note"].startswith(gauntlet.ONE))
        self.assertTrue(groups["style"]["aggro"]["thin"])
        self.assertIn("3 opponents and 300 games", groups["style"]["aggro"]["note"])
        self.assertEqual({k: g["opponents"] for k, g in groups["tier"].items()}, {"medium": 2, "hard": 2})
        for rows in found["groups"].values():
            for g in rows:
                self.assertEqual(set(g), {"key", "label", "opponents", "games", "rate", "low", "high", "spread",
                                          "note", "clock"} | ({"thin"} if "thin" in g else set()))
                if "thin" in g:
                    self.assertTrue(g["thin"])
                    self.assertIn("Too few compared opponents/games", g["note"])
        json.dumps(found, allow_nan=False)

    def test_overall_tally_verdicts_and_dates(self):
        rates = {IDS[0]: 0.9, IDS[1]: 0.1, IDS[2]: 0.5}
        for deck_id, rate in rates.items():
            stored = self.gfake.add_games(self.alpha, self.opponent(deck_id), 400, rate=rate)
            stored["updated"] = f"2026-11-0{IDS.index(deck_id) + 1}T10:00:00+00:00"
        found = gauntlet.view(self.alpha, self.sample)
        self.assertEqual((found["played"], found["of"], found["updated"]), (3, 4, "2026-11-03T10:00:00+00:00"))
        by_id = {o["id"]: o for o in found["opponents"]}
        self.assertEqual(by_id[IDS[0]]["verdict"], gauntlet.verdict(by_id[IDS[0]]["lead"]))
        self.assertEqual((by_id[IDS[0]]["verdict"], by_id[IDS[1]]["verdict"]), ("ahead", "behind"))
        self.assertEqual(by_id[IDS[0]]["updated"], "2026-11-01T10:00:00+00:00")
        self.assertIsNone(by_id[IDS[3]]["verdict"])
        self.assertIsNone(by_id[IDS[3]]["updated"])
        expected = {"ahead": 0, "even": 0, "behind": 0, "unsettled": 0}
        for o in found["opponents"]:
            if o["verdict"]:
                expected[gauntlet.TALLY[o["verdict"]]] += 1
        self.assertEqual(found["tally"], expected)
        self.assertEqual((found["tally"]["ahead"], found["tally"]["behind"]), (1, 1))
        overall = found["overall"]
        self.assertEqual((overall["key"], overall["label"], overall["opponents"], overall["games"]),
                         ("all", "All these opponents", 4, 1200))
        values = [o["rate"]["value"] for o in found["opponents"] if o["rate"]]
        self.assertAlmostEqual(overall["rate"], sum(values) / 3, places=3)      # equal weight, of those with games
        self.assertLess(overall["low"], overall["rate"])
        self.assertGreater(overall["high"], overall["rate"])
        self.assertEqual(overall["spread"], [min(values), max(values)])
        self.assertIn("based on 3 of 4 opponents", overall["note"])

    def test_a_group_without_games_and_a_changed_catalogue(self):
        self.gfake.add_games(self.alpha, self.opponent(IDS[0]), 100, rate=0.6)
        changed = dict(self.sample, catalogue_sha="b" * 64, decks=IDS + ["gauntlet:forge/duels/broken"],
                       opponent_card_shas={deck["id"]: deck["card_sha"] for deck in CATALOGUE["decks"]})
        found = gauntlet.view(self.alpha, changed)
        self.assertEqual(len(found["notes"]), 2)
        self.assertEqual(len(found["opponents"]), 4)
        groups = {g["key"]: g for g in found["groups"]["colour"]}
        self.assertIsNone(groups["G"]["rate"])
        self.assertIsNone(groups["G"]["spread"])
        self.assertEqual(found["opponents"][-1]["rate"], None)
        # The house field's view never names a gauntlet deck.
        self.assertFalse(any(o["id"].startswith("gauntlet:") for o in field.view(self.alpha, self.results)["opponents"]))


class CliTests(GauntletCase):

    def run_cli(self, *argv):
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\n")
        err = io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = cli.main(["gauntlet", *argv])
            out.flush()
        return code, out.buffer.getvalue().decode("utf-8"), err.getvalue()

    def returned_run(self, *, short=0, **flags):
        """A native runner that saves games before returning an incomplete/failed run."""
        original = runner.run

        def run(a, b, games, **kwargs):
            played = max(0, games - short) if b["id"] == IDS[0] else games
            result = original(a, b, played, **kwargs)
            if b["id"] == IDS[0]:
                record = {"asked": games, "played": played, "failed": 0, "failure": None,
                          "error": None, "stopped": False, **flags}
                result["runs"][-1].update(record)
                with self.gfake.lock:
                    self.gfake.store[result["key"]]["runs"][-1].update(record)
            return result
        return mock.patch.object(runner, "run", run)

    def test_play_reports_a_returned_partial_run_and_resumes_only_missing_games(self):
        args = ("play", "casual/alpha", "--size", "4", "--budget", "fixed:100", "--json")
        with self.returned_run(short=12):
            code, out, err = self.run_cli(*args)
        self.assertEqual(code, 1, err)
        result = json.loads(out)
        self.assertEqual((result["note"]["played"], result["view"]["games"]), (388, 388))
        self.assertEqual(result["completion"]["remaining_games"], 12)
        self.assertFalse(result["completion"]["complete"])
        self.assertEqual(result["completion"]["incomplete_opponents"], [IDS[0]])
        self.assertIn("Completed games were saved", err)
        # The partial games and note remain real evidence, rather than being discarded.
        self.assertEqual(field.last_note(self.alpha, self.gauntlet_dir)["played"], 388)
        calls = len(self.gfake.calls)
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertTrue(result["completion"]["complete"])
        self.assertEqual(result["view"]["games"], 400)
        self.assertEqual([(c[0], c[1]) for c in self.gfake.calls[calls:]], [(IDS[0], 12)])

    def test_play_reports_current_native_failure_even_when_saved_budget_is_met(self):
        for flags in ({"failed": 1, "failure": "Forge stopped with an error"},
                      {"error": "The run failed"}, {"stopped": True}):
            with self.subTest(flags=flags):
                self.gfake.store.clear()
                with self.returned_run(**flags):
                    code, out, err = self.run_cli("play", "casual/alpha", "--size", "4",
                                                  "--budget", "100", "--json")
                self.assertEqual(code, 1, err)
                result = json.loads(out)
                self.assertEqual(result["view"]["games"], 400)
                self.assertFalse(result["completion"]["complete"])
                self.assertEqual(result["completion"]["remaining_games"], 0)
                self.assertEqual(len(result["completion"]["failed"]), 1)

    def test_shared_catalogue_keys_count_missing_games_once_and_accept_completed_noop(self):
        original = CATALOGUE["decks"][0]
        alias_id = original["id"] + "-alias"
        alias = dict(original, id=alias_id, title="The same list in another precon")
        cat = dict(CATALOGUE, decks=[original, alias])
        note = {"played": 0, "planned": 24, "wall_s": 0.1, "per_opponent": {},
                "dropped": {}, "error": None, "stopped": False}
        with mock.patch.object(gauntlet, "_load_catalogue", return_value=cat):
            opponent = gauntlet.entries("constructed", [IDS[0]])[0]
            self.gfake.add_games(self.alpha, opponent, 88)
            key = FakeField.key(self.alpha, opponent)
            # A recovered old failure must not make a later complete/no-op command fail.
            self.gfake.store[key]["failed"] = [{"error": "An earlier failed batch"}]
            with mock.patch.object(gauntlet, "run", return_value=note):
                code, out, err = self.run_cli("play", "casual/alpha", "--size", "2",
                                              "--budget", "100", "--json")
            self.assertEqual(code, 1, err)
            completion = json.loads(out)["completion"]
            self.assertEqual(completion["remaining_games"], 12)
            self.assertEqual(sorted(completion["incomplete_opponents"]), sorted([IDS[0], alias_id]))
            self.gfake.add_games(self.alpha, opponent, 12)
            calls = len(self.gfake.calls)
            code, out, err = self.run_cli("play", "casual/alpha", "--size", "2", "--budget", "100", "--json")
            self.assertEqual(code, 0, err)
            result = json.loads(out)
            self.assertEqual(result["view"]["games"], 100)
            self.assertEqual(result["view"]["overall"]["entry_games"], 200)
            self.assertTrue(result["completion"]["complete"])
            self.assertEqual(result["completion"]["remaining_games"], 0)
            self.assertEqual(len(self.gfake.calls), calls)

    def test_view_counts_distinct_games_and_keeps_each_entry_and_its_source(self):
        native = CATALOGUE["decks"][1]
        alias = dict(native, id="gauntlet:precon/shared", title="Same list in another source", tier="precon",
                     source={"kind": "mtgjson"})
        cat = dict(CATALOGUE, decks=[*CATALOGUE["decks"][:3], alias])
        for deck_id, games, rate in zip(IDS, (10, 20, 10), (0.9, 0.2, 0.5)):
            result = self.gfake.add_games(self.alpha, self.opponent(deck_id), games, rate=rate)
            for game in result["batches"][0]["games"]:
                game["rounds"] = 4 + IDS.index(deck_id) * 3
        single_sample = dict(self.sample, decks=IDS[:3], size=3)
        both_sources = dict(self.sample, decks=[*IDS[:3], alias["id"]])
        self.samples[both_sources["id"]] = both_sources
        cli_args = ("view", "casual/alpha", "--sample", both_sources["id"])
        with mock.patch.object(gauntlet.reliability, "MIN_GROUP_GAMES", 50):
            baseline = gauntlet.view(self.alpha, single_sample)
            with mock.patch.object(gauntlet, "_load_catalogue", return_value=cat):
                code, out, err = self.run_cli(*cli_args, "--json")
                self.assertEqual(code, 0, err)
                found = json.loads(out)
                code, words, err = self.run_cli(*cli_args)
        self.assertEqual(code, 0, err)
        self.assertEqual((found["played"], found["of"], found["games"]), (4, 4, 40))
        self.assertEqual(sum(row["games"] for row in found["opponents"]), 60)
        overall = found["overall"]
        self.assertEqual((overall["matchups"], overall["played_matchups"], overall["entry_games"]), (3, 3, 60))
        self.assertTrue(overall["thin"])
        for name in ("rate", "low", "high", "spread", "clock", "thin"):
            self.assertEqual(overall[name], baseline["overall"][name], name)
            self.assertEqual(found["groups"]["colour"][0][name], baseline["groups"]["colour"][0][name], name)
        self.assertEqual(found["tally"], baseline["tally"])
        tiers = {row["key"]: row for row in found["groups"]["tier"]}
        self.assertEqual((tiers["hard"]["games"], tiers["precon"]["games"]), (20, 20))
        by_id = {row["id"]: row for row in found["opponents"]}
        self.assertEqual(by_id[native["id"]]["key"], by_id[alias["id"]]["key"])
        self.assertEqual([by_id[deck["id"]]["source"]["kind"] for deck in (native, alias)], ["forge", "mtgjson"])
        self.assertIn("4 catalogue entries, 3 distinct matchups, 40 distinct games, 60 games across catalogue entries",
                      words)
        self.assertEqual(words.count("shared matchup " + by_id[alias["id"]]["key"][:12]), 2)
        self.assertIn("source: mtgjson", words)
        self.assertEqual(self.gfake.calls, [])

    def test_build_only_the_formats_its_sources_serve(self):
        from decklab.lib.gauntlet import catalogue as built
        calls = []

        def build(fmt, **options):
            calls.append((fmt, options["sources"]))
            if not built.applicable(fmt, options["sources"]):
                raise built.GauntletError(f"None is a source of the {fmt} gauntlet.")
            return {}
        with mock.patch.object(gauntlet, "_build_catalogue", build):
            self.assertEqual(self.run_cli("build", "--source", "edhrec")[0], 0)
            self.assertEqual(calls, [("commander", ("edhrec",))])
            calls.clear()
            self.assertEqual(self.run_cli("build", "--source", "forge", "--dry-run")[0], 0)
            self.assertEqual(calls, [("constructed", ("forge",))])
            calls.clear()
            self.assertEqual(self.run_cli("build")[0], 0)
            self.assertEqual([fmt for fmt, _ in calls], ["commander", "constructed"])
            code, _, err = self.run_cli("build", "--format", "commander", "--source", "forge")
            self.assertEqual(code, 1)
            self.assertIn("source of the commander gauntlet", err)
            code, _, err = self.run_cli("build", "--source", "moxfield")
            self.assertEqual(code, 1)

    def test_build_all_reports_a_format_that_failed(self):
        from decklab.lib.gauntlet import catalogue as built

        def build(fmt, **options):
            if fmt == "commander":
                raise built.GauntletError("edhrec gave no commander decks")
            return {}
        with mock.patch.object(gauntlet, "_build_catalogue", build):
            code, _, err = self.run_cli("build")
        self.assertEqual(code, 1)
        self.assertIn("edhrec gave no commander decks", err)

    def test_list_show_and_sample(self):
        code, out, err = self.run_cli("list", "--format", "constructed")
        self.assertEqual(code, 0, err)
        self.assertIn("4 decks", out)
        self.assertNotIn("Broken", out)
        code, out, _ = self.run_cli("list", "--format", "constructed", "--all", "--styles", "midrange")
        self.assertIn("can't be played", out)
        code, out, _ = self.run_cli("show", IDS[2])
        self.assertEqual(code, 0)
        self.assertIn("Izzet Spells", out)
        self.assertIn("4 Shock", out)
        code, _, err = self.run_cli("show", "gauntlet:nope")
        self.assertEqual(code, 1)
        code, out, _ = self.run_cli("sample", "--format", "constructed", "--size", "3", "--json")
        found = json.loads(out)
        self.assertEqual(found["decks"], IDS[:3])
        self.assertIn(found["id"], self.samples)
        code, _, err = self.run_cli("list", "--format", "commander")
        self.assertEqual(code, 1)
        self.assertIn("no commander gauntlet", err)

    def test_plan_play_and_view(self):
        code, out, err = self.run_cli("plan", "casual/alpha", "--size", "4", "--budget", "50")
        self.assertEqual(code, 0, err)
        self.assertIn("4 opponents, about 200 new games at fixed:50", out)
        self.assertEqual(self.gfake.calls, [])
        code, out, err = self.run_cli("play", "casual/alpha", "--sample", "sample:000000000004", "--budget", "fixed:50",
                                      "--inflight", "2")
        self.assertEqual(code, 0, err)
        self.assertIn("Played 200 games", out)
        self.assertIn("By colour:", out)
        self.assertIn(gauntlet.ONE, out)
        self.assertIn("sampled opponents only", out)
        self.assertEqual(self.fake.calls, [])
        code, out, _ = self.run_cli("view", "casual/alpha", "--size", "4", "--by", "style")
        self.assertIn("By style:", out)
        self.assertNotIn("By colour:", out)
        self.assertIn("Control: ", out)
        self.assertIn("2 opponents; 100 games", out)
        code, out, _ = self.run_cli("view", "casual/alpha", "--size", "4", "--json")
        self.assertEqual(json.loads(out)["games"], 200)
        code, _, err = self.run_cli("view", "casual/alpha", "--sample", "sample:nope")
        self.assertEqual(code, 1)
        self.assertIn("no saved gauntlet sample", err)

    def test_standard_and_all_on_the_command_line(self):
        code, out, err = self.run_cli("plan", "casual/alpha", "--standard", "--budget", "50", "--json")
        self.assertEqual(code, 0, err)
        standard = gauntlet.standard("constructed")
        self.assertEqual(json.loads(out)["sample"], standard["id"])
        self.assertIn(standard["id"], self.samples)          # saved, so the page sees the same set
        code, out, err = self.run_cli("play", "casual/alpha", "--standard", "--budget", "fixed:10", "--inflight", "2")
        self.assertEqual(code, 0, err)
        self.assertIn(f"against {standard['id']}", out)
        code, _, err = self.run_cli("view", "casual/alpha", "--standard", "--size", "4")
        self.assertEqual(code, 1)
        self.assertIn("leave out --size", err)
        code, out, err = self.run_cli("sample", "--format", "constructed", "--size", "all", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual((json.loads(out)["size"], json.loads(out)["all"]), (4, True))
