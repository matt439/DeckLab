"""Cached standard-opponent figures, historical results and deck visibility for the library."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib.api import forge_runs, gauntlet_board, gauntlet_page, guard, library_gauntlet
from decklab.lib.forge import gauntlet as real_gauntlet       # before any sandbox stands in for forge
from decklab.tests.test_api import GRUUL as GRUUL_TEXT, _write
from decklab.tests.test_gauntlet_api import (ELVES, GRUUL, POPULAR, R_ELVES, SAMPLE, FakeGauntlet,
                                             GauntletApiTestCase)

IDS = [p[0] for p in POPULAR]
TWO = "casual/gruul-two"
class BoardGauntlet(FakeGauntlet):
    """FakeGauntlet whose view gives each list (card_sha) the games in self.per {card_sha: {opponent id:
    rate}} (100 games each), counting views; stamps follow self.per, has_notes self.notes, noted
    self.orphans; older gives self.older_answer to the lists in self.notes without games."""

    def __init__(self, forge, results):
        super().__init__(forge, results)
        self.per, self.notes, self.orphans, self.viewed, self.older_answer = {}, set(), {}, [], None

    def plan(self, *args, **kwargs):
        raise AssertionError("the board never plans")

    def view(self, entry, chosen, keep=None, cat=None):
        self.viewed.append(entry["id"])
        rates = self.per.get(entry["card_sha"], {})
        opponents = [{"id": d, "title": d.rsplit("/", 1)[1], "tier": "medium", "style": "aggro",
                      "games": 100 if d in rates else 0, "verdict": "behind",
                      "updated": "2026-11-03T10:00:00" if d in rates else None,
                      "rate": {"value": rates[d], "low": rates[d] - 0.1, "high": rates[d] + 0.1} if d in rates else None,
                      "source": {"kind": "forge", "url": None, "file": "C:/secret.dck"}}
                     for d in chosen["decks"]]
        opponents.sort(key=lambda o: (o["rate"] is None, (o["rate"] or {}).get("low") or 0))
        played = [o for o in opponents if o["games"]]
        overall = None
        if played:
            mean = round(sum(o["rate"]["value"] for o in played) / len(played), 4)
            overall = {"key": "all", "rate": mean, "low": round(mean - 0.1, 4), "high": round(mean + 0.1, 4),
                       "spread": [0.1, 0.9], "note": ""}
        return {"opponents": opponents, "groups": {}, "overall": overall, "played": len(played),
                "of": len(opponents), "tally": None, "updated": "2026-11-03T10:00:00" if played else None,
                "games": 100 * len(played), "note": "These sampled opponents only.", "notes": []}

    def stamps(self, entry, chosen, cat, space):
        return (tuple(sorted(self.per.get(entry["card_sha"], {}).items())), entry["card_sha"] in self.notes)

    def has_notes(self, entry, space):
        return entry["card_sha"] in self.notes

    def noted(self, fmt, space):
        return dict(self.orphans.get(space, {}))

    def older(self, entry, chosen, keep=None, cat=None, today_keys=(), space="home", limit=300, played=()):
        return self.older_answer if entry["card_sha"] in self.notes and not played else None


class BoardTestCase(GauntletApiTestCase):

    def setUp(self):
        super().setUp()
        gauntlet_board.clear_cache()
        self.addCleanup(gauntlet_board.clear_cache)
        _write(self.box.magic / "decks" / "casual" / "gruul-two.md",
               GRUUL_TEXT.replace("# Gruul Test", "# Gruul Two").replace("9 Forest", "8 Forest"))
        self.g = BoardGauntlet(self.forge, self.g.results)
        self.forge.gauntlet = self.g

        def never(*args, **kwargs):
            raise AssertionError("the board never estimates")
        self.forge.estimate.minutes = never

    def board(self, who="matt", fmt="constructed"):
        with self.as_(who):
            _, rows, notes = gauntlet_board.standing(fmt, self.forge, self.g, forge_runs._Seen())
        return {"rows": rows, "notes": notes}

    def sha(self, deck_id):
        with self.as_("matt"):
            return gauntlet_page.field_page._field_entry(self.forge, deck_id, "target")[1]["card_sha"]

    def saved_game(self):
        """A game saved in the results folder (it moves the answer's stamp, as a real one does)."""
        self.saves = getattr(self, "saves", 0) + 1
        (self.g.results / f"game-{self.saves}.json").write_text("{}" * self.saves, encoding="utf-8")

    def ids(self, answer):
        return [row["deck"]["id"] for row in answer["rows"]]


class BoardEvidenceTests(BoardTestCase):

    def test_played_but_flagged_coverage_reaches_the_board_and_library(self):
        members = [
            (
                {"id": f"gauntlet:fixture/{i}", "title": f"Fixture {i}"},
                {"key": str(i), "n": 100, "numbers": {"value": 0.5, "low": 0.4, "high": 0.6},
                 "lead": "even", "not_meaningful": True, "problem": None},
            )
            for i in range(20)
        ]
        sha = self.sha(GRUUL)
        with mock.patch.object(self.g, "view", side_effect=real_gauntlet.view), \
                mock.patch.object(real_gauntlet, "_members", side_effect=lambda entry, *_: (
                    [], members if entry["card_sha"] == sha else []
                )):
            rows = {row["deck"]["id"]: row for row in self.board()["rows"]}
            library = self.call("matt", library_gauntlet.library_gauntlet_view)["decks"]

        for row in (rows[GRUUL], library[GRUUL]):
            self.assertEqual((row["state"], row["played"], row["of"], row["games"]), ("done", 20, 20, 2000))
            self.assertEqual(row["overall"], {"rate": None, "low": None, "high": None,
                                              "rate_unavailable": "not_meaningful"})
        self.assertEqual((rows[TWO]["state"], rows[TWO]["games"], rows[TWO]["overall"]), ("untested", 0, None))


class BoardPrivacyTests(BoardTestCase):

    def test_each_viewer_sees_only_their_own_decks(self):
        home, member = self.board("matt"), self.board("user2")
        self.assertIn(GRUUL, self.ids(home))
        self.assertNotIn(R_ELVES, self.ids(home))
        self.assertEqual(self.ids(member), [R_ELVES])
        text = json.dumps(member)
        for title in ("Gruul Test", "Elf Commander", "Test Precon", "Beginner Box", "gruul"):
            self.assertNotIn(title, text)
        self.assertNotIn("R Elves", json.dumps(self.board("user1")))

    def test_a_hidden_deck_is_never_read(self):
        read = []
        real = gauntlet_board.decks.load_deck
        with mock.patch.object(gauntlet_board.decks, "load_deck", side_effect=lambda i, v: read.append(i) or real(i, v)):
            self.board("user2")
        self.assertEqual(read, [R_ELVES])

    def test_a_public_space_shows_its_decks(self):
        with mock.patch.object(guard, "public_deck_spaces", return_value=frozenset({"user2"})):
            found = self.board("matt")
        self.assertIn(R_ELVES, self.ids(found))
        self.assertNotIn(R_ELVES, self.ids(self.board("matt")))     # not from the other viewer's answer

    def test_halves_and_the_other_format_are_left_out(self):
        found = self.ids(self.board("matt"))
        self.assertFalse(any(i.startswith("product/fdn-beginner-box/") for i in found))
        self.assertNotIn(ELVES, found)
        self.assertEqual(self.board("matt", "commander")["rows"], [])     # the fake has no Commander decks

class BoardRowTests(BoardTestCase):

    def test_untested_partial_and_complete_results(self):
        sha = self.sha(GRUUL)
        found = self.board("matt")
        row = next(r for r in found["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual((row["state"], row["played"], row["of"], row["overall"]), ("untested", 0, 3, None))
        self.g.per = {sha: {IDS[0]: 0.4}}
        self.saved_game()
        row = next(r for r in self.board("matt")["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual((row["state"], row["played"], row["games"]), ("partial", 1, 100))
        self.assertEqual(row["overall"], {"rate": 0.4, "low": 0.3, "high": 0.5})
        self.g.per = {sha: {i: 0.6 for i in IDS}}
        self.saved_game()
        found = self.board("matt")
        row = next(row for row in found["rows"] if row["deck"]["id"] == GRUUL)
        self.assertEqual((row["state"], row["deck"]["card_sha"]), ("done", sha))

    def test_an_unreadable_list_says_so(self):
        with mock.patch.object(self.forge, "entry", side_effect=self.forge.ForgeError("no")):
            found = self.board("matt")
        row = next(r for r in found["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual((row["state"], row["problem"], row["deck"]["card_sha"]),
                         ("unreadable", "Forge can't read this list.", None))

    def test_older_results_only_for_a_list_with_notes(self):
        sha = self.sha(GRUUL)
        self.g.notes = {sha}
        self.g.older_answer = {"reason": "forge", "opponents": 2, "of": 3, "updated": "2026-10-01T10:00:00",
                               "overall": {"rate": 0.45, "low": 0.3, "high": 0.6, "spread": [0, 1]}}
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "_earlier",
                               side_effect=AssertionError("no history walk")):
            row = next(r for r in self.board("matt")["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual(row["state"], "stale_older")
        self.assertEqual(row["older"], {"reason": "forge", "opponents": 2, "of": 3,
                                        "overall": {"rate": 0.45, "low": 0.3, "high": 0.6},
                                        "updated": "2026-10-01T10:00:00", "earlier": False})

    def test_a_list_with_notes_but_no_games_is_still_walked(self):
        # A run stopped or failed before its first game leaves the list's notes: the deck page still walks.
        self.g.notes = {self.sha(GRUUL)}
        self.g.orphans = {"home": {"d" * 64: (1, 2)}}
        before = {"rate": 0.55, "low": 0.45, "high": 0.65, "played": 3, "of": 3, "games": 300,
                  "updated": "2026-10-20T10:00:00"}
        fields = {"before": before, "compare": None, "older": None, "notes": [], "rows": {}}
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields", return_value=fields) as walked:
            row = next(r for r in self.board("matt")["rows"] if r["deck"]["id"] == GRUUL)
        self.assertTrue(walked.called)
        self.assertEqual(row["state"], "stale_list")

    def test_an_unread_history_says_so_and_is_not_kept(self):
        self.g.orphans = {"home": {"d" * 64: (1, 2)}}
        no_history = gauntlet_board.gauntlet_page.gauntlet_before.NO_HISTORY
        unread = {"before": None, "compare": None, "older": None, "notes": [no_history], "rows": {}}
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields", return_value=unread) as walked:
            found = self.board("matt")
            row = next(r for r in found["rows"] if r["deck"]["id"] == GRUUL)
            self.assertEqual((row["state"], row["notes"]), ("untested", [no_history]))
            calls = walked.call_count
            self.board("matt")                      # neither the row nor the answer was kept
            self.assertGreater(walked.call_count, calls)
        before = {"rate": 0.55, "low": 0.45, "high": 0.65, "played": 3, "of": 3, "games": 300,
                  "updated": "2026-10-20T10:00:00"}
        back = {"before": before, "compare": None, "older": None, "notes": [], "rows": {}}
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields", return_value=back):
            row = next(r for r in self.board("matt")["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual((row["state"], row["notes"]), ("stale_list", []))

    def test_a_hidden_decks_list_is_not_an_orphan(self):
        # The same space's decks the viewer doesn't see still say which noted lists are some deck's today, so
        # the walks don't depend on the viewer (and never name the hidden deck).
        two = self.sha(TWO)
        self.g.orphans = {"home": {two: (1, 2)}}
        real = guard.visible_decks
        with mock.patch.object(guard, "visible_decks", side_effect=lambda s, *a: [d for d in real(s, *a) if
                                                                                    (d if isinstance(d, str) else d["id"]) != TWO]), \
                mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields") as walked:
            found = self.board("matt")
        self.assertFalse(walked.called)
        self.assertNotIn(TWO, self.ids(found))
        self.assertNotIn("Gruul Two", json.dumps(found))

    def test_no_history_walk_without_orphan_notes(self):
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "_earlier",
                               side_effect=AssertionError("no history walk")):
            found = self.board("matt")
        self.assertTrue(all(r["state"] in ("untested", "unreadable") for r in found["rows"]))
        self.assertEqual(found["notes"], [])

    def test_a_stale_list_from_the_history_walk(self):
        self.g.orphans = {"home": {"d" * 64: (1, 2)}}
        overall = {"rate": 0.55, "low": 0.45, "high": 0.65, "rated_matchups": 2,
                   "played_matchups": 3, "rated_games": 200, "ignored": "out of scope"}
        counts = {"played": 3, "of": 4, "games": 300, "updated": "2026-10-20T10:00:00"}
        before = gauntlet_board.gauntlet_page.gauntlet_before._before(dict(counts, overall=overall))
        fields = {"before": before, "compare": None, "older": None, "notes": [], "rows": {}}
        with mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields", return_value=fields) as walked:
            row = next(r for r in self.board("matt")["rows"] if r["deck"]["id"] == GRUUL)
        self.assertTrue(walked.called)
        self.assertEqual(row["state"], "stale_list")
        self.assertEqual(row["before"], {**counts, **{k: v for k, v in overall.items() if k != "ignored"}})

    def test_the_history_walks_are_bounded(self):
        self.g.orphans = {"home": {"d" * 64: (1, 2)}}
        empty = {"before": None, "compare": None, "older": None, "notes": [], "rows": {}}
        with mock.patch.object(gauntlet_board, "MAX_WALKS", 1), \
                mock.patch.object(gauntlet_board.gauntlet_page.gauntlet_before, "fields", return_value=empty) as walked:
            found = self.board("matt")
            walkable = sum(1 for r in found["rows"] if r["state"] == "untested")
            self.assertGreater(walkable, 1)          # the sandbox has more than one untested home list
            self.assertEqual(walked.call_count, 1)
            self.assertEqual(found["notes"], ["Some lists' earlier results are still being looked at."])
            again = self.board("matt")              # the rest are filled in on later reads
            self.assertEqual(walked.call_count, 2)
            while again["notes"]:
                again = self.board("matt")
            self.assertEqual(walked.call_count, walkable)
            self.board("matt")
            self.assertEqual(walked.call_count, walkable)     # kept now

    def test_it_never_plans_estimates_saves_or_plays(self):
        self.g.per = {self.sha(GRUUL): {i: 0.5 for i in IDS}}
        self.board("matt")
        self.assertEqual((self.g.saved, self.g.runs, self.g.plans), ({}, [], []))


class BoardCacheTests(BoardTestCase):

    def test_a_second_read_is_kept(self):
        self.board("matt")
        views = len(self.g.viewed)
        self.board("matt")
        self.assertEqual(len(self.g.viewed), views)

    def test_only_the_changed_row_is_worked_out_again(self):
        self.board("matt")
        first = list(self.g.viewed)
        self.assertIn(GRUUL, first)
        self.g.per = {self.sha(GRUUL): {IDS[0]: 0.4}}
        self.saved_game()
        found = self.board("matt")
        self.assertEqual(self.g.viewed[len(first):], [GRUUL])
        row = next(r for r in found["rows"] if r["deck"]["id"] == GRUUL)
        self.assertEqual(row["state"], "partial")

    def test_rows_are_shared_but_answers_are_per_viewer(self):
        self.board("matt")
        views = len(self.g.viewed)
        self.board("user1")                         # another viewer of home: its rows are kept
        self.assertEqual(len(self.g.viewed), views)
        self.assertEqual(self.ids(self.board("user2")), [R_ELVES])


class StampsTests(unittest.TestCase):
    """forge.gauntlet.stamps and noted over a results folder of their own (matchup keys stubbed)."""

    def setUp(self):
        real = self.real = real_gauntlet
        tmp = tempfile.TemporaryDirectory(prefix="decklab-gauntlet-stamps-")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        patcher = mock.patch.object(real, "RESULTS_DIR", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _entry(self, sha="a" * 64):
        return {"id": GRUUL, "version": "target", "title": "Gruul Test", "kind": "constructed", "card_sha": sha}

    def test_stamps_are_the_keys_field_reads(self):
        cat = {"sha": "a" * 64, "decks": [{"id": i, "title": t, "kind": "constructed", "cards": [], "playable": True}
                                          for i, t, *_ in POPULAR]}
        entries = {d["id"]: {"id": d["id"], "kind": "constructed", "card_sha": str(n) * 64}
                   for n, d in enumerate(cat["decks"], 1)}
        keys = {i: f"{n:064x}" for n, i in enumerate(IDS, 1)}
        with mock.patch.object(self.real, "_to_entry", side_effect=lambda d: entries[d["id"]]), \
                mock.patch.object(self.real.lists, "matchup_key", side_effect=lambda a, b: keys[b["id"]]):
            chosen = {"catalogue_sha": cat["sha"], "decks": IDS + ["gauntlet:gone"]}
            first = self.real.stamps(self._entry(), chosen, cat)
            self.assertEqual([k for k, _ in first[:-1]], [keys[i] for i in IDS])     # the gone deck left out
            self.assertTrue(all(stat is None for _, stat in first))
            (self.folder / f"{keys[IDS[1]]}.json").write_text("{}", encoding="utf-8")
            second = self.real.stamps(self._entry(), chosen, cat)
            self.assertIsNotNone(second[1][1])
            self.assertNotEqual(first, second)
            # field._pair_state reads exactly these keys' files.
            loaded = []
            with mock.patch.object(self.real.field.saved, "load", side_effect=lambda k, d: loaded.append(k)):
                for opponent in entries.values():
                    self.real.field._pair_state(self._entry(), opponent, self.folder)
            self.assertEqual(loaded, [k for k, _ in second[:-1]])

    def test_noted_lists_only_the_spaces_format_notes(self):
        notes = self.folder / "field"
        notes.mkdir()
        for name in (f"{'a' * 64}-Constructed-home.json", f"{'b' * 64}-Constructed-user2.json",
                     f"{'c' * 64}-Commander-home.json", f"{'d' * 64}-Constructed.json", "junk-Constructed-home.json"):
            (notes / name).write_text("{}", encoding="utf-8")
        self.assertEqual(set(self.real.noted("constructed", "home")), {"a" * 64})
        self.assertEqual(set(self.real.noted("commander", "home")), {"c" * 64})
        self.assertEqual(set(self.real.noted("constructed", "user2")), {"b" * 64})


if __name__ == "__main__":
    unittest.main()
