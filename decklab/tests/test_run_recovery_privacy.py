"""Run recovery checks visibility and ownership for current and retired workflows."""
from unittest import mock

from decklab.lib import api, state
from decklab.lib.api import gauntlet_page, run_recovery as recovery
from decklab.lib.forge import run_journal
from decklab.tests.test_gauntlet_api import GRUUL, R_ELVES, WAIT, GauntletApiTestCase, body


class RecoveryPrivacyTests(GauntletApiTestCase):
    def test_revoked_public_participant_hides_the_whole_offer_before_engine_or_request_preview(self):
        actor = state.Actor("test", "Fixture", source="test")
        self.box.state.visibility_set("user2", "decks", True, actor, "Publish fixture")
        self.g.gate.clear()
        with self.as_("matt"):
            gauntlet_page.run_gauntlet(body("matt", id=R_ELVES, budget="fixed:200"))
        self.assertTrue(self.g.started.wait(WAIT))
        runner = api.forge_runs.COORD_JOBS
        job = runner.active()[0]
        runner.stop()
        self.assertTrue(job.wait(WAIT))
        record, = run_journal.store().records("matt")
        with self.as_("matt"):
            self.assertTrue(recovery.view()["unfinished"][0]["may_resume"])
        self.box.state.visibility_set("user2", "decks", False, actor, "Unpublish fixture")
        with self.as_("matt"), mock.patch.object(recovery, "_preview", side_effect=AssertionError("No hidden preview")):
            self.assertEqual(recovery.view(), {"available": True, "unfinished": []})
            for function in (recovery.resume, recovery.dismiss):
                with self.assertRaises(api.ApiError) as denied:
                    function(body("matt", id=record["id"]))
                self.assertEqual(denied.exception.status, 404)
        with self.as_("user2"):
            self.assertEqual(recovery.view(), {"available": True, "unfinished": []})
            with self.assertRaises(api.ApiError) as denied:
                recovery.resume(body("user2", id=record["id"]))
            self.assertEqual(denied.exception.status, 404)
        self.assertEqual(runner.active(), [])

    def test_retired_runs_can_only_be_dismissed_by_their_starter_with_visible_participants(self):
        journal = run_journal.store()
        actor = state.Actor("test", "Fixture", source="test")
        base = {"id": GRUUL, "version": "target"}
        manifest = {"base": base, "refs": [base, {"id": R_ELVES, "version": "target"}]}
        for kind in ("field", "group"):
            with self.subTest(kind=kind):
                record = journal.create("user1", kind, {"profile": "user1", "id": GRUUL}, manifest)
                journal.transition("user1", record["id"], "interrupted")
                self.box.state.visibility_set("user2", "decks", False, actor, "Private fixture")
                with self.as_("user1"):
                    self.assertEqual(recovery.view()["unfinished"], [])
                    for function in (recovery.resume, recovery.dismiss):
                        with self.assertRaises(api.ApiError) as denied:
                            function(body("user1", id=record["id"]))
                        self.assertEqual(denied.exception.status, 404)

                self.box.state.visibility_set("user2", "decks", True, actor, "Publish fixture")
                with self.as_("matt"):
                    self.assertEqual(recovery.view()["unfinished"], [])
                    with self.assertRaises(api.ApiError) as denied:
                        recovery.dismiss(body("matt", id=record["id"]))
                    self.assertEqual(denied.exception.status, 404)

                with self.as_("user1"), mock.patch.object(api.forge_runs.COORD_JOBS, "submit",
                                                           side_effect=AssertionError("No retired work")), \
                        mock.patch.object(self.forge.engine, "read_only_today", side_effect=AssertionError("No planning")):
                    offer, = recovery.view()["unfinished"]
                    self.assertEqual(offer["id"], record["id"])
                    self.assertFalse(offer["may_resume"])
                    self.assertTrue(offer["why_not"])
                    with self.assertRaises(api.ApiError) as denied:
                        recovery.resume(body("user1", id=record["id"]))
                    self.assertEqual(denied.exception.status, 409)
                    self.assertEqual(recovery.dismiss(body("user1", id=record["id"])), {"dismissed": True})
                self.assertEqual(journal.records("user1"), [])
