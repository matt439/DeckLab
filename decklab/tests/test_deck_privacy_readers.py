"""E10-S30, phase 2's half (b): a deck is seen only in its own space (guard.sees_deck, until
E10-S28's switches), and every reader that doesn't go through the library's _find_summary, every
write route and the Forge answers ask it, so a deck someone may not see answers exactly as a
missing one (404 "No deck <id>"), checked before any 403 or 409.

- RuleTests: guard.sees_deck's targets and deck_reader (test_deck_visibility.py has the pure rule).
- ReaderTests: history and revisions (a retired deck's too, by its former space), opponents, the
  rename and retirement previews and the variant tests of a hidden deck answer as a missing one.
- WriteOracleTests: save, cover, check, rename, retire, restore and the opponents
  save of a hidden deck, existing, retired or never there: the same 404 with nothing else, and
  without its revisions being read.
- ForgeFilterTests: GET /api/matchups (and ?running=1) and /api/matchup only with results and runs
  whose every side the viewer sees, names from other spaces as "someone", an admin's anonymous
  items, and a gauntlet run on the same cards in another space.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_deck_privacy_readers
"""
import json
import types
from unittest import mock

from decklab.lib import access, api, inventory, permissions, state
from decklab.lib.api import commits, cover, gauntlet_page, forge_runs, guard, history, opponents, rename, retirement
from decklab.lib.api import variant_page
from decklab.lib.inventory.files import FileInventory
from decklab.lib.state.memory import MemoryStore
from decklab.tests.test_api import GRUUL, _write
from decklab.tests.test_api_permissions import R_DECK, PermissionTestCase
from decklab.tests.test_collection_edit import ROLES
from decklab.tests.test_deck_history import WHEN, install, revision
from decklab.tests.test_matchups_api import GRUUL_ID, MatchupTestCase, body

MATT = {"id": "matt", "name": "Matt", "plays_as": "user", "role": "admin", "space": "home"}
USER1 = {"id": "user1", "name": "User1", "plays_as": "wife", "role": "member", "space": "home"}
USER2 = {"id": "user2", "name": "User2", "role": "member", "space": "user2"}
RETIRED = "casual/retired-test"
MISSING = "casual/never-was"
R_DECK_ID = "user2/casual/r-elves"


def _as(who):
    return access.using({"profile": who, "email": "", "remote": True})


class RuleTests(PermissionTestCase):

    def test_own_space_only_whatever_the_role(self):
        cases = ((MATT, "casual/gruul-test", True), (MATT, R_DECK_ID, False),     # no admin override
                 (USER1, "commander/elf-commander", True), (USER1, "product/fdc-test-precon", True),
                 (USER1, "pairing/cats+elves", True), (USER2, R_DECK_ID, True),
                 (USER2, "casual/gruul-test", False), (USER2, "product/fdc-test-precon", False),
                 (USER2, "pairing/cats+elves", False), (USER2, "user2/commander/gone", True),
                 (MATT, "not a deck id", False), (MATT, None, False))
        for profile, target, sees in cases:
            with self.subTest(profile=profile["id"], target=target):
                self.assertEqual(guard.sees_deck(target, profile), sees)
        # A deck (a library summary or a DeckFile) by its id's space, else its "space".
        self.assertTrue(guard.sees_deck({"id": "user2/casual/x", "space": "user2"}, USER2))
        self.assertTrue(guard.sees_deck({"space": "user2"}, USER2))
        self.assertFalse(guard.sees_deck({"id": "casual/x"}, USER2))
        self.assertTrue(guard.sees_deck(types.SimpleNamespace(space=None, deck_id=R_DECK_ID), USER2))
        # Naming nobody: a script sees every deck, anything else none.
        self.assertTrue(permissions.sees_deck(None, "user2", script=True))
        self.assertFalse(permissions.sees_deck(None, "home", script=False))

    def test_the_request_s_viewer(self):
        with _as("user2"):
            self.assertTrue(guard.sees_deck(R_DECK_ID))
            self.assertFalse(guard.sees_deck("casual/gruul-test"))
            sees = guard.deck_reader()
            self.assertEqual([sees(d) for d in (R_DECK_ID, "casual/gruul-test")], [True, False])
            self.assertTrue(guard.sees_deck("casual/gruul-test", MATT))     # for another profile
        with _as("nobody-set-up"):                  # a login config.json doesn't list sees none
            self.assertFalse(guard.sees_deck(R_DECK_ID))
        with access.using(None), access.viewing("matt"):
            self.assertFalse(guard.sees_deck(R_DECK_ID))
        self.assertTrue(guard.sees_deck(R_DECK_ID))         # a script (a test) sees every deck
        error = guard.no_deck("casual/x")
        self.assertEqual((error.status, error.message, error.extra), (404, "No deck 'casual/x'", {}))


class _Hidden(PermissionTestCase):
    """The sandbox with a retired home deck (its history kept) besides the live ones."""

    def setUp(self):
        super().setUp()
        text = GRUUL.replace("# Gruul Test", "# Retired Test")
        self.backend = install(self.box, {RETIRED: [
            revision(RETIRED, 1, text, op="A", actor="user1", message="Add it"),
            revision(RETIRED, 2, None, op="D", actor="user1", message="Retire it", at=WHEN)]})

    def error(self, who, call, *args):
        """(status, message with the deck id as <id>, extra) of call(*args) as who; None for no error."""
        with _as(who):
            try:
                call(*args)
            except api.ApiError as e:
                message = e.message
                for deck_id in sorted((a for a in args if isinstance(a, str) and "/" in a), key=len, reverse=True):
                    message = message.replace(deck_id, "<id>")
                return e.status, message, e.extra
        return None

    def same_as_missing(self, who, call, hidden, missing, *rest):
        got = self.error(who, call, hidden, *rest)
        self.assertEqual(got, (404, "No deck '<id>'", {}), (who, hidden))
        self.assertEqual(got, self.error(who, call, missing, *rest), (who, hidden, missing))


class ReaderTests(_Hidden):

    def setUp(self):
        super().setUp()
        # The sandbox has no variant tests (501); with them the deck is asked about before anything else.
        built = mock.patch.object(variant_page, "_forge", return_value=types.SimpleNamespace())
        built.start()
        self.addCleanup(built.stop)

    def readers(self):
        return ((history.deck_history,), (history.deck_revision, "1"), (history.deck_revision, "999"),
                (history.deck_revision, "1", "owned"), (history.retired_record,), (opponents.opponents_view,),
                (rename.rename_view,), (retirement.retirement_view,), (api.variant_tests,), (api.goldfish,),
                (gauntlet_page.gauntlet_view,), (cover.cover_cards,))

    def test_a_home_deck_is_a_missing_one_to_user2(self):
        for call, *rest in self.readers():
            for hidden in ("casual/gruul-test", RETIRED):
                if call in (history.retired_record,) and hidden != RETIRED:
                    continue
                with self.subTest(call=call.__name__, deck=hidden, rest=rest):
                    self.same_as_missing("user2", call, hidden, MISSING, *rest)

    def test_user2_s_deck_is_a_missing_one_to_matt_the_admin(self):
        for call, *rest in self.readers():
            if call is history.retired_record:
                continue
            with self.subTest(call=call.__name__, rest=rest):
                self.same_as_missing("matt", call, R_DECK_ID, "user2/casual/never-was", *rest)

    def test_who_may_see_it_still_reads_it(self):
        with _as("user1"):
            self.assertTrue(history.deck_history(RETIRED)["retired"])
            self.assertEqual(history.deck_revision(RETIRED, "1")["title"], "Retired Test")
            self.assertEqual(rename.rename_view("casual/gruul-test")["id"], "casual/gruul-test")
            self.assertEqual(retirement.retirement_view("casual/gruul-test")["id"], "casual/gruul-test")
            self.assertEqual(opponents.opponents_view("casual/gruul-test")["id"], "casual/gruul-test")
        with _as("user2"):
            self.assertEqual(history.deck_history(R_DECK_ID)["id"], R_DECK_ID)

    def test_the_revision_isnt_looked_up_for_a_deck_it_may_not_see(self):
        with mock.patch.object(inventory, "deck_revision", side_effect=AssertionError("looked up")), \
                mock.patch.object(inventory, "deck_revisions", side_effect=AssertionError("looked up")), \
                mock.patch.object(inventory, "deck_revisions_with_text", side_effect=AssertionError("looked up")):
            for number in ("1", "999", "a" * 40):
                self.same_as_missing("user2", history.deck_revision, RETIRED, MISSING, number)

    def test_a_hidden_variant_test_is_no_test(self):
        found = {"test": {"base": {"id": "casual/gruul-test"}, "against": {"id": R_DECK_ID}, "opponents": []}}
        seen = forge_runs._Seen(USER1)
        self.assertFalse(variant_page._sees_test(found["test"], seen))
        self.assertTrue(variant_page._sees_test(dict(found["test"], against="field:Constructed"), seen))
        self.assertTrue(variant_page._sees_test(dict(found["test"], against="field:Constructed",
                                                      opponents=[{"id": R_DECK_ID}]), seen))
        self.assertTrue(variant_page._sees_test(found["test"], forge_runs._Seen(None)))     # a script


class WriteOracleTests(_Hidden):

    def body(self, profile, **data):
        return json.dumps({"profile": profile, **data}).encode("utf-8")

    def writes(self, profile):
        sha = "0" * 64
        return (
            ("save", lambda d: api.save_deck(self.body(profile, id=d, sha256=sha))),
            ("cover", lambda d: cover.save_cover(self.body(profile, id=d, expect=sha, cover={"name": "Forest"}))),
            ("check", lambda d: api.check_draft(self.body(profile, id=d))),
            ("check with a sha", lambda d: api.check_draft(self.body(profile, id=d, sha256=sha))),
            ("rename", lambda d: rename.preview_rename(self.body(profile, id=d, title="New Name", sha256=sha,
                                                                 revision=1))),
            ("retire", lambda d: retirement.retire_deck(self.body(profile, id=d, sha256=sha, revision=1,
                                                                  reason="Done with it"))),
            ("restore", lambda d: retirement.restore_deck(self.body(profile, id=d, retired_revision=2))),
            ("opponents", lambda d: opponents.save_opponents(self.body(profile, id=d, sha256=sha, opponents=[]))),
        )

    def test_a_home_deck_is_a_missing_one_whatever_user2_writes(self):
        # Never a 403, a 409 or a title: and the deck's revisions (who changed it, when) aren't read.
        with mock.patch.object(commits, "_last_revision", side_effect=AssertionError("revisions read")), \
                mock.patch.object(inventory, "apply", side_effect=AssertionError("written")):
            for name, call in self.writes("user2"):
                for hidden in ("casual/gruul-test", "commander/elf-commander", RETIRED, MISSING):
                    with self.subTest(write=name, deck=hidden):
                        self.assertEqual(self.error("user2", call, hidden), (404, "No deck '<id>'", {}))

    def test_user2_s_deck_is_a_missing_one_to_matt(self):
        with mock.patch.object(inventory, "apply", side_effect=AssertionError("written")):
            for name, call in self.writes("matt"):
                with self.subTest(write=name):
                    self.assertEqual(self.error("matt", call, R_DECK_ID), (404, "No deck '<id>'", {}))

    def test_a_missing_deck_answers_the_same_to_who_sees_its_space(self):
        with mock.patch.object(inventory, "apply", side_effect=AssertionError("written")):
            for name, call in self.writes("user1"):
                with self.subTest(write=name):
                    self.assertEqual(self.error("user1", call, MISSING), (404, "No deck '<id>'", {}))

    def test_a_visible_deck_still_gets_its_403(self):
        with _as("user1"):
            self.assertApiError(403, api.save_deck, self.body("user1", id="casual/gruul-test", sha256="0" * 64))


class ForgeFilterTests(MatchupTestCase):
    """The coarse Forge filter (E10-S30), in test_matchups_api's sandbox with test_api_permissions'
    profiles (Matt an admin, User1 a home member, User2 with his own space and deck)."""

    def setUp(self):
        super().setUp()
        box = self.box
        _write(box.root / "config.json", json.dumps(ROLES))
        _write(box.magic / "people" / "user2" / "decks" / "casual" / "r-elves.md", R_DECK)
        _write(box.magic / "people" / "user2" / "collection.csv",
               "name,set,collector_number,finish,quantity,condition,language,notes\n")
        self.addCleanup(inventory.use(FileInventory(box.root)))
        box.state = MemoryStore(mode="everyone")
        self.addCleanup(state.use(box.state))

    def test_a_home_result_reaches_only_home(self):
        key = self.play(b="pairing/cats+elves", bv="target")["key"]
        self.finish()
        with _as("user1"):
            listed = api.matchups()
            self.assertEqual([r["key"] for r in listed["results"]], [key])
            self.assertEqual(listed["results"][0]["by"], "Matt")
            self.assertEqual(api.matchup(key=key)["key"], key)
        for who in ("user2",):
            with _as(who):
                self.assertEqual(api.matchups()["results"], [])
                self.assertApiError(404, api.matchup, None, None, None, None, key,
                                    contains=forge_runs.MATCHUP_NO_KEY)
                self.assertApiError(404, api.matchup, GRUUL_ID, "target", "pairing/cats+elves", "target",
                                    contains=f"No deck {GRUUL_ID!r}")

    def test_running_items_are_filtered_and_an_admin_s_are_anonymous(self):
        self.playing()
        key = self.play(R_DECK_ID, "target", R_DECK_ID, "target", profile="user2")["key"]
        self.assertTrue(self.forge.started.wait(5))
        with _as("user2"):
            mine = api.matchups(running=True)["running"]
        self.assertEqual([(r["key"], r["by"], r["sides"][0]["id"]) for r in mine], [(key, "User2", R_DECK_ID)])
        with _as("user1"):
            self.assertEqual(api.matchups(running=True)["running"], [])
            self.assertEqual(api.matchups()["running"], [])
        with _as("matt"):
            item, = api.matchups(running=True)["running"]
            handle = item["key"]
            self.assertRegex(handle, r"^stop:[0-9a-f]{32}$")
            self.assertEqual(item, {"key": handle, "kind": "matchup", "title": "A run of one of User2's decks", "by": "someone",
                                    "done": item["done"], "total": item["total"], "link": None,
                                    "status": item["status"], "ahead": item["ahead"], "sides": None, "hidden": True,
                                    "may_stop": True})
            self.assertNotIn(R_DECK_ID, json.dumps(item))
            self.assertNotIn(key, json.dumps(item))
        # Its own space may stop it; an admin may stop an anonymous system item too.
        with _as("user2"):
            self.assertTrue(api.matchups(running=True)["running"][0]["may_stop"])
        with _as("matt"):
            self.assertApiError(404, api.stop_matchup, body(profile="matt", key=key))
            answer = api.stop_matchup(body(profile="matt", key=handle))
        self.assertEqual(answer, {"key": handle, "stopped": True, "hidden": True})
        self.finish()
        with _as("user2"):            # who stopped it is in another space: "someone"
            notice = api.matchup(key=key)["notice"]
        self.assertIn("by someone", notice)
        self.assertNotIn("Matt", notice)

    def test_names_from_other_spaces_are_someone(self):
        with _as("user1"):
            seen = forge_runs._Seen()
        answer = {"by": "User2", "runs": [{"by": "Matt", "stopped_by": "User3"}], "job": {"cancelled_by": "User5"},
                  "title": "User2"}
        self.assertEqual(seen.mask(answer), {"by": "someone", "runs": [{"by": "Matt", "stopped_by": "someone"}],
                                             "job": {"cancelled_by": "someone"}, "title": "User2"})
        self.assertEqual(forge_runs._Seen(None).mask(answer), answer)       # a script is told every name

    def test_gauntlet_job_for_identical_cards_in_another_space_is_hidden(self):
        entry = {"id": GRUUL_ID, "card_sha": "a" * 64}
        other = {**entry, "id": R_DECK_ID}
        sample = "sample:0123456789ab"
        job = types.SimpleNamespace(key=gauntlet_page.job_key(entry, sample),
                                    fn=types.SimpleNamespace(entry=entry))
        self.assertNotEqual(job.key, gauntlet_page.job_key(other, sample))
        with mock.patch.object(forge_runs.COORD_JOBS, "active", return_value=[job]), \
                mock.patch.object(forge_runs.COORD_JOBS, "get", return_value=None), _as("user2"):
            self.assertEqual(gauntlet_page._find_job(other, sample, forge_runs._Seen()), (None, None))

    def test_a_matchup_played_by_a_hidden_coordinator_doesnt_name_it(self):
        via = {"kind": "gauntlet", "job": "gauntlet:home:example", "title": "Test of Gruul Test",
               "link": f"#/deck?id={GRUUL_ID}&tab=analysis&part=gauntlet", "by": "Matt"}
        found = {"pair": {"done": 2, "wins": 1, "other": 0, "total": 4}, "snap": {"seconds": 1}, "deck_sha": None,
                 "via": via}
        shown = forge_runs._coord_progress(found, "b" * 64)
        self.assertEqual((shown["via"], shown["by"]), (via, "Matt"))
        hidden = forge_runs._coord_progress(found, "b" * 64, shown=False)
        self.assertEqual((hidden["done"], hidden["wins"], hidden["by"]), (2, [1, 1], "someone"))
        self.assertEqual(hidden["via"], {"kind": None, "job": None, "title": None, "link": None, "by": "someone"})
        self.assertNotIn("Gruul", json.dumps(hidden))
