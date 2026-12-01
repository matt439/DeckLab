"""Retired simulation routes refuse stale clients without reading or changing any record."""
from decklab.tests.test_server import ServerTestCase


class RetiredSimulationRoutesTests(ServerTestCase):
    def test_old_household_rankings_and_opponent_controls_are_gone(self):
        for path in ("field", "field/membership", "field/group", "rankings", "library/forge", "gauntlet/board"):
            with self.subTest(path=path):
                self.assertError("/api/" + path, 404)

    def test_old_starts_and_field_choices_cannot_submit_work(self):
        for path in ("field/run", "field/stop", "field/group/run", "field/group/stop",
                     "field/policy", "field/policy/preview", "matchup/run"):
            with self.subTest(path=path):
                self.assertError("/api/" + path, 404, "POST", b'{"profile":"matt"}')
        self.assertEqual(self.box.forge.runs, [])
