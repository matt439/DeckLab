"""Tests for decklab.lib.precon_coverage and decklab.lib.api.precon_coverage (E1-S24): MTGJSON's
precons ranked by how much of each a space's free pool covers, one precon's missing cards with
their AUD estimates, and a new idea deck started from its list.

MTGJSON is never reached: test_precons' fixture lists are in the sandbox's cache, its deck
archive is a small tar.xz made here (_open_archive), and a refresh runs straight away instead of
in a thread (_start). Runs in test_collection_edit's sandbox (roles and the user2 and user3 spaces).

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_precon_coverage
"""
import contextlib
import io
import json
import tarfile
import time
import urllib.error
from collections import Counter
from unittest import mock

from decklab.lib import inventory, pool, precons
from decklab.lib import precon_coverage as coverage
from decklab.lib.api import precon_coverage as api
from decklab.lib.inventory import entry, paths
from decklab.tests.test_precons import DINOS, ELVES, PreconTestCase, card
from decklab.tests.test_public_collection_games import publish


def archive(decks):
    """A tar.xz like MTGJSON's AllDeckFiles: AllDeckFiles/<file>.json for each {file: data}."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:xz") as tar:
        for file, data in decks.items():
            raw = json.dumps(data).encode("utf-8")
            member = tarfile.TarInfo(f"AllDeckFiles/{file}.json")
            member.size = len(raw)
            tar.addfile(member, io.BytesIO(raw))
    return out.getvalue()


# The archive has the two finished decks (and a Secret Lair drop, never indexed); Unfinished_TST,
# released after it was built, is read on its own from the copy Add a precon cached.
ARCHIVE = archive({"TestDinos_TST": DINOS, "ElfTheme_TST": ELVES,
                   "SomeDrop_SLD": {"data": {"mainBoard": [{"name": "Sol Ring", "setCode": "SLD", "number": "1",
                                                            "count": 1}]}}})


class CoverageTestCase(PreconTestCase):

    def setUp(self):
        super().setUp()
        self.opened = mock.Mock(side_effect=lambda: io.BytesIO(ARCHIVE))
        for target, name, value in ((coverage, "_open_archive", self.opened), (coverage, "_start", lambda work: work()),
                                    (coverage, "_state", {"running": False, "failed": None, "error": None}),
                                    (coverage, "_kept", {}), (coverage, "_needs", {}), (coverage, "PAUSE", 0),
                                    (api.add, "_added_on", lambda: "2026-10-28")):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def ranked(self, space="user2", **params):
        return api.coverage_view(space, **params)

    def files(self, view):
        return [(d["file"], d["covered"], d["cards"]) for d in view["decks"]]


class RankingTests(CoverageTestCase):

    def test_best_covered_first(self):
        # User2 owns 2 Llanowar Elves: 2 of Test Dinos' 5 non-basic cards (its 20 Forests left out), 2 of
        # Elf Theme's 10, none of Unfinished's 2 (its unreadable Sol Ring and full-art Forests aren't counted).
        view = self.ranked()
        self.assertEqual(self.files(view), [("TestDinos_TST", 2, 5), ("ElfTheme_TST", 2, 10), ("Unfinished_TST", 0, 2)])
        dinos = view["decks"][0]
        self.assertEqual((dinos["share"], dinos["missing"], dinos["kind"], dinos["name"], dinos["set_name"]),
                         (0.4, 3, "commander", "Test Dinos", "Test Commander"))
        self.assertEqual((view["date"], view["total"], view["types"]), ("2026-10-08", 3, ["Commander Deck", "Theme Deck"]))
        self.assertEqual({k: view["status"][k] for k in ("listed", "indexed", "updating", "error")},
                         {"listed": 3, "indexed": 3, "updating": False, "error": None})
        self.assertTrue(view["may_start"])

    def test_partial_lists_do_not_rank_above_complete_lists_by_readable_share(self):
        entries = {
            "TestDinos_TST": {"cards": [["Llanowar Elves", 2]], "list_complete": True},
            "ElfTheme_TST": {"cards": [["Llanowar Elves", 3]], "list_complete": True},
            "Unfinished_TST": {"cards": [["Llanowar Elves", 1]], "list_complete": False},
        }
        build = coverage.cards.info()["built_at"]
        for entry in entries.values():
            entry["checked_build"] = build
        stock = pool.Pool(Counter({"Llanowar Elves": 1}), {}, [])
        with mock.patch.object(coverage, "_index", return_value={"decks": entries}):
            result = coverage.rank(stock, background=False)
        self.assertEqual(self.files(result), [
            ("TestDinos_TST", 1, 2), ("ElfTheme_TST", 1, 3), ("Unfinished_TST", 1, 1),
        ])
        self.assertFalse(result["decks"][-1]["list_complete"])

    def test_ranking_checks_the_published_printing_and_rechecks_against_new_card_data(self):
        file = "TestDinos_TST"
        data = {"data": {"mainBoard": [card("Sol Ring", "FDN", "227")]}}
        self.seed(f"decks/{file}.json", data)
        self.opened.side_effect = lambda: io.BytesIO(archive({file: data, "ElfTheme_TST": ELVES}))
        stock = pool.Pool(Counter({"Sol Ring": 1}), {}, [])
        with self.as_("user2"), mock.patch.object(api, "_pool", return_value=stock):
            ranking = self.ranked()
            row = next(row for row in ranking["decks"] if row["file"] == file)
            detail = api.coverage_deck(file, "user2")
            self.assertEqual(row["share"], detail["share"])
            self.assertFalse(detail["list_complete"])
            self.assertIs(row["list_complete"], False)
            self.assertEqual(ranking["decks"][0]["file"], "ElfTheme_TST")

            info = dict(coverage.cards.info(), built_at="new build")
            original = coverage.cards.printing

            def corrected_printing(code, number):
                printing = original(code, number)
                return {**printing, "name": "Sol Ring"} if (code, number) == ("fdn", "227") else printing

            with (mock.patch.object(coverage.cards, "info", return_value=info),
                  mock.patch.object(coverage.cards, "printing", side_effect=corrected_printing)):
                unchecked = coverage.rank(stock, background=False)
                self.assertIsNone(next(row["list_complete"] for row in unchecked["decks"] if row["file"] == file))
                checked = self.ranked()
            self.assertIs(next(row["list_complete"] for row in checked["decks"] if row["file"] == file), True)
            self.opened.assert_called_once()

    def test_old_counts_remain_available_while_exact_printings_are_refreshed(self):
        file = "TestDinos_TST"
        legacy = {"version": 1, "archive_at": time.time(), "decks": {
            file: {"at": time.time(), "cards": [["Llanowar Elves", 2]], "list_complete": True}}}
        self.seed(coverage.INDEX, legacy)
        with mock.patch.object(coverage, "_start") as start:
            old = self.ranked()
        start.assert_called_once()
        self.assertEqual(self.files(old), [(file, 2, 2)])
        self.assertIsNone(old["decks"][0]["list_complete"])

    def test_a_card_index_refresh_updates_names_for_an_unchanged_precon_entry(self):
        entry = {"at": 10, "cards": [["Older card name", 1]], "list_complete": True}
        index = {"decks": {"TestDinos_TST": entry}}
        with (mock.patch.object(coverage, "_index", return_value=index),
              mock.patch.object(coverage.cards, "info", side_effect=[{"built_at": "earlier"}, {"built_at": "later"}]),
              mock.patch.object(coverage.cards, "resolve", side_effect=["First name", "Current name"])):
            earlier = coverage.rank(pool.Pool(Counter({"First name": 1}), {}, []), background=False)
            later = coverage.rank(pool.Pool(Counter({"Current name": 1}), {}, []), background=False)
        self.assertEqual(self.files(earlier), [("TestDinos_TST", 1, 1)])
        self.assertEqual(self.files(later), [("TestDinos_TST", 1, 1)])

    def test_filtered_by_format_and_type(self):
        self.assertEqual([d["file"] for d in self.ranked(format="commander")["decks"]], ["TestDinos_TST", "Unfinished_TST"])
        casual = self.ranked(format="casual")
        self.assertEqual(([d["file"] for d in casual["decks"]], casual["types"]), (["ElfTheme_TST"], ["Theme Deck"]))
        self.assertEqual([d["file"] for d in self.ranked(type="Theme Deck")["decks"]], ["ElfTheme_TST"])
        self.assertEqual(self.ranked(limit="1")["total"], 3)
        self.assertEqual(len(self.ranked(limit="1")["decks"]), 1)
        for params in ({"format": "modern"}, {"type": "Secret Lair Drop"}, {"limit": "0"}, {"limit": "201"}):
            with self.subTest(params=params):
                self.assertApiError(400, self.ranked, **params)

    def test_copies_built_decks_hold_arent_free(self):
        # User3 adds Elf Theme as a built deck: the collection has all its cards, but none is free.
        with self.as_("user3"):
            self.add("ElfTheme_TST", "user3", profile="user3", title="Elves")
            view = self.ranked("user3")
        # Equal shares: the fewest cards to buy first among complete lists.
        self.assertEqual(self.files(view), [("TestDinos_TST", 0, 5), ("ElfTheme_TST", 0, 10), ("Unfinished_TST", 0, 2)])

    def test_the_lists_are_read_once_and_kept(self):
        self.ranked()
        self.ranked("home")
        self.opened.assert_called_once()
        index = json.loads((self.cache / coverage.INDEX).read_text(encoding="utf-8"))
        self.assertEqual(sorted(index["decks"]), ["ElfTheme_TST", "TestDinos_TST", "Unfinished_TST"])
        self.assertIn(["Llanowar Elves", 2], index["decks"]["TestDinos_TST"]["cards"])
        self.assertNotIn("SomeDrop_SLD", index["decks"])      # not a paper deck
        # An archive older than ARCHIVE_TTL is read again; a recent deck's list after precons.TTL.
        index["archive_at"] = time.time() - coverage.ARCHIVE_TTL - 60
        (self.cache / coverage.INDEX).write_text(json.dumps(index), encoding="utf-8")
        coverage._kept.clear()
        self.ranked()
        self.assertEqual(self.opened.call_count, 2)

    def test_a_failed_archive_falls_back_to_single_decks_and_rests(self):
        # MTGJSON's archive can't be had: each listed deck is read on its own (here the copies Add a
        # precon cached), the problem is kept for the page, and nothing is tried again for RETRY_AFTER.
        self.opened.side_effect = OSError("offline")
        view = self.ranked()
        self.assertEqual(len(view["decks"]), 3)
        self.assertIn("archive couldn't be read", view["status"]["error"])
        self.ranked()
        self.opened.assert_called_once()

    def test_a_prior_failed_file_does_not_keep_later_lists_out_of_the_refresh_batch(self):
        now = time.time()
        listed = [{"file": file, "released": "2000-01-01"} for file in ("Gone_TST", "Next_TST")]
        with coverage._lock:
            coverage._save({**coverage._empty(), "archive_at": now})
        gone = urllib.error.HTTPError("https://mtgjson.com/Gone_TST.json", 404, "Not Found", {}, None)
        indexed = {"at": now, "cards": [["Llanowar Elves", 1]], "list_complete": True}
        with (mock.patch.object(coverage, "SINGLES", 1),
              mock.patch.object(coverage, "_read_one", side_effect=[gone, indexed]) as read):
            self.assertEqual(len(coverage.refresh(listed, now=now)), 1)
            coverage._kept.clear()
            self.assertEqual(coverage.refresh(listed, now=now + coverage.RETRY_AFTER), [])
        self.assertEqual([call.args[0] for call in read.call_args_list], ["Gone_TST", "Next_TST"])
        self.assertEqual(coverage._index()["decks"], {"Next_TST": indexed})

    def test_a_failed_index_replace_keeps_new_data_readable_over_the_previous_file(self):
        from pathlib import Path

        previous = {**coverage._empty(), "archive_at": 10}
        refreshed = {**previous, "archive_at": 20}
        with coverage._lock:
            coverage._save(previous)
            with mock.patch.object(Path, "replace", side_effect=PermissionError("index is temporarily locked")):
                coverage._save(refreshed)
        self.assertEqual(coverage._index(), refreshed)
        self.assertEqual(json.loads(coverage._path().read_text(encoding="utf-8")), previous)

    def test_one_missing_deck_file_doesnt_stop_the_others(self):
        # A 404 for one deck's file is about that file: the other due decks are still read. A
        # connection failure or a server error means MTGJSON is down, and the rest wait.
        listed = [{"file": f} for f in ("Gone_TST", "Next_TST", "Last_TST")]

        def missing(file, now):
            if file == "Gone_TST":
                raise urllib.error.HTTPError(f"https://mtgjson.com/{file}.json", 404, "Not Found", {}, None)
            return {"at": now, "cards": []}

        for error, read in ((None, ["Gone_TST", "Next_TST", "Last_TST"]),
                            (urllib.error.HTTPError("u", 503, "Unavailable", {}, None), ["Gone_TST"]),
                            (urllib.error.URLError("offline"), ["Gone_TST"])):
            with self.subTest(error=error):
                calls = []

                def read_one(file, now, error=error):
                    calls.append(file)
                    if error is not None:
                        raise error
                    return missing(file, now)

                with mock.patch.object(coverage, "_archive_due", lambda index, now: False), \
                        mock.patch.object(coverage, "_read_one", read_one), \
                        mock.patch.object(coverage, "_index", lambda: {"decks": {}}):
                    problems = coverage.refresh(listed)
                self.assertEqual(calls, read)
                self.assertEqual(len(problems), 1)
                self.assertIn("Gone_TST couldn't be read", problems[0])

    def test_unread_decks_are_counted_while_the_lists_are_read(self):
        # In the background: the ranking shows what's read so far and says so.
        with mock.patch.object(coverage, "_start", lambda work: None):
            view = self.ranked()
        self.assertEqual((view["decks"], view["status"]["indexed"], view["status"]["updating"]), ([], 0, True))

    def test_no_copy_of_mtgjsons_lists_is_a_502(self):
        (self.cache / "DeckList.json").unlink()
        with mock.patch.object(precons, "_fetch", side_effect=OSError("offline")):
            self.assertApiError(502, self.ranked, contains="couldn't be fetched")

    def test_only_the_spaces_own_people_see_it(self):
        # As the Collection page: a space's own people only, the admin included (E10-S29), and a
        # missing space answers as a hidden one, naming no one.
        for profile, space in (("user2", "user3"), ("user2", "home"), ("matt", "user2"), ("matt", "nobody")):
            with self.subTest(profile=profile, space=space), self.as_(profile):
                for call in (lambda s=space: self.ranked(s), lambda s=space: api.coverage_deck("TestDinos_TST", s)):
                    error = self.assertApiError(403, call)
                    self.assertEqual((error.message, error.extra), ("That collection isn't public.", {}))
        self.opened.assert_not_called()                     # refused before anything was read
        with self.as_("user1"):
            self.assertFalse(self.ranked("home")["may_start"])


class DeckTests(CoverageTestCase):
    def test_stale_inventory_marks_coverage_as_incomplete(self):
        snapshot = self.box.inventory.load().replace(stale="Synthetic private cache marker")
        with inventory.pinned(snapshot):
            ranked = self.ranked()
            detail = api.coverage_deck("TestDinos_TST", "user2")
        self.assertTrue(ranked["collection_incomplete"])
        self.assertTrue(detail["collection_incomplete"])
        self.assertEqual(detail["space"], "user2")
        self.assertEqual(detail["covered"], 2)
        self.assertNotIn("Synthetic private cache marker", json.dumps([ranked, detail]))

    def test_unverified_boxes_and_overclaimed_copies_mark_coverage_as_incomplete(self):
        publish(self.box.state, "home", "collection")
        name = "Llanowar Elves"
        for provisional, held in ((True, 1), (False, 2), (False, 1)):
            holder = pool.InUse("casual/private", "Hidden holder", "built", Counter({name: held}),
                                provisional=provisional)
            stock = pool.Pool(Counter({name: 4}), {name: [("Private delivery", 3)]}, [holder])
            with mock.patch.object(api, "_pool", return_value=stock):
                for viewer, expected in (("matt", provisional or held > 1), ("user2", False)):
                    with self.subTest(provisional=provisional, held=held, viewer=viewer), self.as_(viewer):
                        results = (self.ranked("home"), api.coverage_deck("TestDinos_TST", "home"))
                        self.assertTrue(all(result["collection_incomplete"] is expected for result in results))
                        self.assertNotIn("Hidden holder", json.dumps(results))
                        self.assertNotIn("Private delivery", json.dumps(results))

    def test_detail_and_creation_report_the_same_published_list_problems(self):
        for source in ({}, {"mainBoard": [card("Sol Ring", "FDN", "227")]},
                       {"mainBoard": [card("Llanowar Elves", "FDN", "227")], "sideBoard": {}}):
            with self.subTest(source=source), self.as_("user2"):
                self.seed("decks/TestDinos_TST.json", {"data": source})
                detail = api.coverage_deck("TestDinos_TST", "user2")
                error = self.assertApiError(400, self.call, api.start_deck, "user2",
                                            space="user2", file="TestDinos_TST", title="Dinos")
                self.assertFalse(detail["list_complete"])
                self.assertEqual(detail["problems"], [row["message"] for row in error.extra["problems"]])
                self.assertEqual(self.writes_made(), 0)


    def test_collection_status_uses_the_readers_visible_sources(self):
        publish(self.box.state, "home", "collection")
        hidden_deck = "casual/private"
        hidden_order = f"{paths.ORDERS}/private.csv"
        cases = (
            ("deck warning", pool.Pool(Counter(), {}, [], warnings=["Private deck warning"],
                                       warning_decks={"Private deck warning": hidden_deck}), False),
            ("order warning", pool.Pool(Counter(), {}, [], warnings=["Private order warning"]), False),
            ("unknown card in hidden sources", pool.Pool(Counter(), {}, [],
                                                         unresolved={"Private card": {hidden_deck, hidden_order}}), False),
            ("unknown card in the collection", pool.Pool(Counter(), {}, [],
                                                         unresolved={"Recorded card": {paths.collection()}}), True),
        )
        for case, stock, public_incomplete in cases:
            with mock.patch.object(api, "_pool", return_value=stock):
                for viewer, expected in (("user2", public_incomplete), ("matt", True)):
                    with self.subTest(case=case, viewer=viewer), self.as_(viewer):
                        for answer in (self.ranked("home"), api.coverage_deck("TestDinos_TST", "home")):
                            self.assertIs(answer["collection_incomplete"], expected)

    def test_rank_and_detail_distinguish_physical_copies_from_arrivals(self):
        stock = pool.Pool(Counter({"Llanowar Elves": 1, "Sol Ring": 3}), {"Sol Ring": [("Fixture order", 3)]}, [])
        with mock.patch.object(api, "_pool", return_value=stock):
            rank = next(row for row in self.ranked("home")["decks"] if row["file"] == "TestDinos_TST")
            detail = api.coverage_deck("TestDinos_TST", "home")
        for row in (rank, detail):
            self.assertEqual((row["covered"], row["free_now"], row["on_the_way"]), (2, 1, 1))
        self.assertEqual(detail["incoming_cards"], [{"name": "Sol Ring", "quantity": 1}])
        self.assertNotIn("Fixture order", json.dumps(detail))
        self.assertFalse(detail["collection_incomplete"])
        stock.warnings.append("Private fixture record")
        with mock.patch.object(api, "_pool", return_value=stock):
            for answer in (self.ranked("home"), api.coverage_deck("TestDinos_TST", "home")):
                self.assertTrue(answer["collection_incomplete"])
                self.assertNotIn("Private fixture record", json.dumps(answer))

    def test_overclaimed_box_does_not_use_arrivals_or_hide_actually_held_copies(self):
        elves, ring = "Llanowar Elves", "Sol Ring"
        holder = pool.InUse("casual/private", "Hidden holder", "built", Counter({elves: 1, ring: 3}))
        stock = pool.Pool(Counter({elves: 2, ring: 3}), {ring: [("Private delivery", 3)]}, [holder])
        with self.as_("matt"), mock.patch.object(api, "_pool", return_value=stock):
            ranked = self.ranked("home")
            rank = next(row for row in ranked["decks"] if row["file"] == "TestDinos_TST")
            detail = api.coverage_deck("TestDinos_TST", "home")
        for row in (rank, detail):
            self.assertEqual((row["covered"], row["free_now"], row["on_the_way"]), (2, 1, 1))
        self.assertTrue(ranked["collection_incomplete"])
        self.assertEqual(detail["incoming_cards"], [{"name": ring, "quantity": 1}])
        self.assertEqual(detail["held_cards"], [{"name": elves, "quantity": 1}])
        self.assertNotIn("Hidden holder", json.dumps(detail))
        self.assertNotIn("Private delivery", json.dumps(detail))

    def test_missing_cards_with_their_estimates(self):
        view = api.coverage_deck("TestDinos_TST", "user2")
        self.assertEqual((view["kind"], view["title"], view["cards"], view["covered"], view["share"]),
                         ("commander", "Ghalta: Test Dinos", 5, 2, 0.4))
        self.assertEqual(sorted(r["name"] for r in view["missing"]), ["Elvish Mystic", "Ghalta, Primal Hunger", "Sol Ring"])
        self.assertNotIn("Llanowar Elves", [r["name"] for r in view["missing"]])
        self.assertEqual(view["totals"]["missing"], 3)
        self.assertIsNotNone(view["rate"])
        self.assertRegex(view["rate_date"], r"\d{4}-\d{2}-\d{2}")
        priced = [r for r in view["missing"] if r["aud_missing"] is not None]
        self.assertEqual(view["totals"]["aud_missing"], round(sum(r["aud_missing"] for r in priced), 2))
        # The dearest first, unpriced last; every row has its card for the page's picture.
        costs = [r["aud_missing"] for r in view["missing"]]
        self.assertEqual(costs, sorted(costs, key=lambda c: (c is None, -(c or 0))))
        self.assertEqual(view["missing"][0]["card"]["name"], view["missing"][0]["name"])
        # Nothing names the decks holding copies.
        self.assertNotIn("in_use_elsewhere", view["missing"][0])
        self.assertApiError(404, api.coverage_deck, "Nothing_TST", "user2")
        self.assertApiError(400, api.coverage_deck, "../escape", "user2")

    def test_start_a_deck_from_it(self):
        before = self.rows("user2")
        with self.as_("user2"):
            answer = self.call(api.start_deck, "user2", space="user2", file="TestDinos_TST", title="Ghalta Next")
        self.assertEqual(answer["id"], "user2/commander/ghalta-next")
        self.assertEqual(self.rows("user2"), before)          # nothing goes into the collection
        self.assertEqual(self.last_write(), ("new deck Ghalta Next", "User2"))
        text = (self.box.magic / "people" / "user2" / "decks" / "commander" / "ghalta-next.md").read_text(encoding="utf-8")
        self.assertIn("- **Status:** idea", text)
        self.assertIn("Commander\n1 Ghalta, Primal Hunger (RIX) 130 *F*\n", text)
        self.assertIn("\n20 Forest\n", text)
        self.assertIn("Started in Deck Lab on 2026-10-28 by User2 from the Test Dinos precon's list", text)
        needed = pool.owned_vs_needed(answer["id"], prices=False)
        self.assertEqual(next(row["missing"] for row in needed["rows"] if row["name"] == "Sol Ring"), 1)
        # The name is now taken: 409, naming the deck.
        with self.as_("user2"):
            error = self.assertApiError(409, self.call, api.start_deck, "user2", space="user2", file="TestDinos_TST",
                                        title="Ghalta Next")
        self.assertEqual(error.extra["conflict"]["id"], "user2/commander/ghalta-next")

    def test_starting_follows_deck_create(self):
        # deck.create on the space, as POST /api/decks: not in another's space, not the admin in a member's.
        for profile, space in (("user2", "user3"), ("user2", "home"), ("matt", "user2"), ("user1", "home")):
            with self.subTest(profile=profile, space=space), self.as_(profile):
                before = self.writes_made()
                error = self.assertApiError(403, self.call, api.start_deck, profile, space=space, file="ElfTheme_TST",
                                            title="Elves")
                self.assertEqual(error.extra, {})
                self.assertEqual(self.writes_made(), before)
        with self.as_("matt"):
            self.assertTrue(self.ranked("home")["may_start"])
            answer = self.call(api.start_deck, "matt", file="ElfTheme_TST", title="Elves")
        self.assertEqual(answer["id"], "casual/elves")
        self.assertNotIn("Played by", (self.box.magic / "decks" / "casual" / "elves.md").read_text(encoding="utf-8"))

    def test_a_list_that_cant_be_matched_starts_nothing(self):
        before = self.writes_made()
        error = self.assertApiError(400, self.call, api.start_deck, "user2", space="user2", file="Unfinished_TST",
                                    title="Unfinished")
        self.assertTrue(error.extra["problems"])
        self.assertEqual(self.writes_made(), before)


class CommandLineTests(CoverageTestCase):

    def test_prints_the_best_covered(self):
        out = io.StringIO()
        with mock.patch.object(entry, "command", contextlib.nullcontext), contextlib.redirect_stdout(out):
            self.assertEqual(coverage.main(["--space", "user2", "--format", "commander"]), 0)
        lines = out.getvalue().splitlines()
        self.assertIn("Reading MTGJSON's precon lists", lines[0])
        self.assertEqual(lines[1].split(), ["40%", "2/5", "Test", "Dinos", "(Test", "Commander,", "Commander", "Deck,", "2026)"])
        self.assertIn("Unfinished", lines[2])
        self.assertEqual(lines[3], "2 of 2 precons' lists read; MTGJSON's lists of 2026-10-08.")

    def test_a_limit_of_0_prints_all_and_a_negative_one_is_refused(self):
        out = io.StringIO()
        with mock.patch.object(entry, "command", contextlib.nullcontext), contextlib.redirect_stdout(out):
            self.assertEqual(coverage.main(["--space", "user2", "--limit", "1"]), 0)
            self.assertEqual(coverage.main(["--space", "user2", "--limit", "0"]), 0)
        printed = [line for line in out.getvalue().splitlines() if "%" in line]
        self.assertEqual(len(printed), 1 + 3)
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as refused:
            coverage.main(["--space", "user2", "--limit", "-1"])
        self.assertEqual(refused.exception.code, 2)
        self.assertIn("--limit can't be negative", err.getvalue())
