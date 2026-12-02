"""Download the same fixture history through the home and signed tunnel listeners."""
import json
import threading
from unittest import mock

from decklab.lib import access, server_http, state
from decklab.lib.state import rules
from decklab.tests import test_server_access as listeners
from decklab.tests.test_access import AUD, NOW, TEAM, Fetcher, claims, token
from decklab.tests.test_api import ApiTestCase
from decklab.tests.test_collection_edit import ROLES
from decklab.tests.game_history_fixtures import MixedFixture, details, snapshot


DOWNLOAD = "/api/play/download"
BUCKETS = ("games", "pods", "sideboards")
ACTOR = state.Actor("test", "Fixture")


class GameHistoryDownloadTests(MixedFixture, ApiTestCase):
    request = listeners.TwoListenersTests.request

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(server_http, "log"))
        profiles = [{**row, "emails": [row["id"] + "@example.com"]} for row in ROLES["profiles"]]
        verifier = access.Verifier(TEAM, AUD, fetch=Fetcher(), clock=lambda: NOW, profiles=lambda: profiles)
        self.local = self.listen()
        self.tunnel = self.listen(verifier)
        self.member_headers = {
            profile["id"]: {"Host": listeners.HOSTS[0],
                            "Cf-Access-Jwt-Assertion": token(claims(email=profile["emails"][0]))}
            for profile in profiles if profile["space"] != "home"
        }

    def listen(self, verifier=None):
        httpd = server_http.make_server("127.0.0.1", 0, web_dir=self.box.web, access=verifier,
                                        tunnel_hosts=listeners.HOSTS)
        thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd

    def fetch(self, who=None, path=DOWNLOAD, method="GET", expected=200):
        if who in self.member_headers:
            httpd, headers = self.tunnel, self.member_headers[who]
        else:
            httpd = self.local
            headers = {"X-Deck-Lab-Viewer": who} if who else {}
        code, response_headers, body = self.request(httpd, method, path, headers=headers)
        self.assertEqual(code, expected, body[:350])
        self.assertEqual(response_headers["Cache-Control"], "no-store")
        if method == "HEAD":
            self.assertGreater(int(response_headers["Content-Length"]), 0)
            self.assertEqual(body, b"")
            return
        return json.loads(body)

    def downloaded(self, who):
        download = self.fetch(who)
        self.assertEqual(set(download), {"version", *BUCKETS, "warnings"})
        self.assertEqual(download["version"], 1)
        self.assertEqual(download["warnings"], [])
        return {bucket: {record["id"]: record for record in download[bucket]} for bucket in BUCKETS}

    def publish(self, thing, value):
        self.box.state.visibility_set("home", thing, value, ACTOR, "Set fixture visibility")

    def mixed_game_with_plan(self):
        """A historical mixed duel played with the member's private plan applied."""
        record = self.box.state.play_get("games", self.mixed)
        previous = rules.record_sha(record)
        plan = self.box.state.play_get("sideboards", self.user2_plan)
        side = record["sides"][0]
        side.update(sections=plan["after"], base_sha256=side["sha256"],
                    plan_id=plan["id"], plan_sha256=rules.record_sha(plan))
        side["sha256"] = rules.record_sha({key: side[key] for key in ("id", "version", "sections")})
        record.update(revision=record["revision"] + 1, counter=details())
        self.box.state.play_put("games", record, previous, ACTOR, "Apply a fixture plan")
        return plan

    def test_participants_retrieve_their_sides_and_private_plans(self):
        plan = self.mixed_game_with_plan()
        before = self.box.state.changes()
        home = self.downloaded("matt")
        member = self.downloaded("user2")

        self.assertEqual(set(home["games"]), {self.home, self.mixed})
        self.assertEqual(set(member["games"]), {self.mixed, self.members_game})
        self.assertEqual(set(home["sideboards"]), {self.home_plan})
        self.assertEqual(set(member["sideboards"]), {self.user2_plan})
        home_view = home["games"][self.mixed]
        member_view = member["games"][self.mixed]
        self.assertEqual(home_view["counter"], details())
        self.assertEqual(home_view["notes"], "A private note.")
        self.assertTrue(home_view["sides"][0]["hidden"])
        self.assertNotIn("sections", home_view["sides"][0])
        self.assertNotIn(self.user2_plan, json.dumps(home))
        self.assertNotIn("counter", member_view)
        self.assertEqual(member_view["notes"], "")
        self.assertEqual(member_view["sides"][0]["sections"], plan["after"])
        self.assertEqual(member_view["sides"][0]["plan_sha256"], rules.record_sha(plan))
        self.assertTrue(member_view["sides"][1]["hidden"])
        self.assertNotIn("casual/gruul-test", json.dumps(member))
        downloaded_plan = member["sideboards"][self.user2_plan]
        self.assertEqual(downloaded_plan["notes"], plan["notes"])
        self.assertEqual(downloaded_plan["after"], plan["after"])
        self.assertTrue(downloaded_plan["opponent"]["hidden"])
        self.assertEqual(self.box.state.changes(), before)

        self.box.state.visibility_set("user2", "decks", True, ACTOR, "Publish the fixture deck")
        public_side = self.downloaded("matt")["games"][self.mixed]["sides"][0]
        self.assertEqual(public_side["sections"], plan["after"])
        self.assertNotIn("plan_id", public_side)
        self.assertNotIn("plan_sha256", public_side)

    def test_public_games_can_be_withdrawn_and_keep_pod_labels_private(self):
        pod_id = self.put("games", {
            "date": "2026-10-08", "mode": "pod", "game_version": 2, "space": "home",
            "result": "s2", "notes": "Private pod notes", "counter": details(("s1", "s2", "s3")),
            "seats": [{"seat_id": "s1", "type": "deck", "player": "Fixture host",
                       "deck": snapshot("commander/elf-commander")},
                      {"seat_id": "s2", "type": "external", "player": "Fixture guest", "commander": "Secret leader"},
                      {"seat_id": "s3", "type": "external", "player": "Third guest", "commander": ""}]})
        own = self.downloaded("matt")["pods"][pod_id]
        self.assertEqual(own, self.box.state.play_get("games", pod_id))
        self.publish("games", True)
        for who in ("user3", None):
            with self.subTest(who=who):
                published = self.downloaded(who)
                self.assertIn(self.mixed, published["games"])
                self.assertNotIn(self.home_plan, published["sideboards"])
                pod = published["pods"][pod_id]
                self.assertEqual(pod["result"], "s2")
                self.assertEqual([s["player"] for s in pod["seats"]], ["Player 1", "Player 2", "Player 3"])
                self.assertTrue(pod["seats"][0]["deck"]["hidden"])
                for hidden in ("Secret leader", "Fixture guest", "Private pod notes", "counter", "commander/elf-commander"):
                    self.assertNotIn(hidden, json.dumps(pod))
        self.publish("decks", True)
        pod = self.downloaded("user3")["pods"][pod_id]
        self.assertEqual(pod["seats"][0]["deck"], own["seats"][0]["deck"])
        self.assertEqual(pod["seats"][1]["commander"], "")
        self.publish("games", False)
        unrelated = self.downloaded("user3")
        self.assertEqual(set(unrelated["games"]), {self.members_game})
        self.assertEqual(unrelated["pods"], {})
        self.assertEqual(self.downloaded(None), {bucket: {} for bucket in BUCKETS})
        self.assertIn(pod_id, self.downloaded("matt")["pods"])

    def test_read_only_route_and_record_store_failure(self):
        before = self.box.state.changes()
        self.fetch("matt", method="HEAD")
        self.fetch("user2", path=DOWNLOAD + "?space=home", expected=400)
        self.fetch("matt", method="POST", expected=405)
        self.assertEqual(self.box.state.changes(), before)
        self.publish("games", True)
        self.assertIn(self.home, {game["id"] for game in self.fetch()["games"]})
        with mock.patch.object(self.box.state, "play_history_snapshot", side_effect=state.Unavailable("Fixture outage")):
            error = self.fetch(expected=503)
        self.assertEqual(error.get("reason"), "database")
        self.assertNotIn(self.home, json.dumps(error))

    def test_duels_saved_before_recording_spaces_keep_their_original_note_visibility(self):
        mixed_id = self.stored_game("user2/casual/r-elves", "casual/gruul-test")
        members_id = self.stored_game("user2/casual/r-elves", "user3/casual/m-elves")
        self.assertEqual(self.downloaded("matt")["games"][mixed_id]["notes"], "A private note.")
        user2 = self.downloaded("user2")["games"]
        self.assertEqual(user2[mixed_id]["notes"], "")
        self.assertEqual(user2[members_id]["notes"], "A private note.")
        self.assertEqual(self.downloaded("user3")["games"][members_id]["notes"], "")

    def test_damaged_record_is_omitted_and_warns_only_its_readers(self):
        self.box.state._play[("games", self.members_game)]["content"]["sides"][0]["sha256"] = "0" * 64
        for who, warns in (("matt", False), ("user2", True), (None, False)):
            with self.subTest(who=who):
                answer = self.fetch(who)
                self.assertEqual(len(answer["warnings"]), int(warns))
                self.assertNotIn(self.members_game, json.dumps(answer))

    def test_download_keeps_played_lists_when_the_current_list_changes_and_card_data_is_offline(self):
        played = self.box.state.play_get("games", self.home)
        plan = self.box.state.play_get("sideboards", self.home_plan)
        self.deckfile.write_text(self.deckfile.read_text(encoding="utf-8").replace("52 Forest", "52 Island"),
                                 encoding="utf-8")
        with self.box.no_index():
            answer = self.fetch("matt")
        self.assertIn(played, answer["games"])
        self.assertIn(plan, answer["sideboards"])
        self.assertEqual(answer["warnings"], [])

    def test_download_orders_equal_play_dates_and_saved_plans_by_instant(self):
        ids = {}
        hours = ("11:30:00+02:00", "10:00:00", "10:20:00Z")
        stamps = [f"2026-10-08T{hour}" for hour in hours]
        for kind, sample in (("games", self.home), ("sideboards", self.home_plan)):
            record = self.box.state.play_get(kind, sample)
            record.pop("id")
            ids[kind] = [self.put(kind, {**record, "created_on": stamp, "updated_on": stamp}) for stamp in stamps]

        answer = self.fetch("matt")
        for kind, expected in ids.items():
            with self.subTest(kind=kind):
                shown = [record for record in answer[kind] if record["id"] in expected]
                self.assertEqual([record["id"] for record in shown], expected[::-1])
                self.assertEqual([record["updated_on"] for record in shown], stamps[::-1])

    def test_archives_keep_visible_lists_after_an_opponents_space_leaves_config(self):
        plan_id = self.stored_plan("casual/gruul-test", "user2/casual/r-elves")
        duel = self.box.state.play_get("games", self.mixed)
        plan = self.box.state.play_get("sideboards", plan_id)
        self.box.state.visibility_set("user2", "decks", True, ACTOR, "Publish the fixture deck")
        self.box.state.visibility_set("user2", "games", True, ACTOR, "Publish the fixture games")
        profiles = [profile for profile in ROLES["profiles"] if profile["space"] != "user2"]
        (self.box.root / "config.json").write_text(json.dumps({**ROLES, "profiles": profiles}), encoding="utf-8")

        answer = self.downloaded("matt")
        shown = answer["games"][self.mixed]
        self.assertEqual(shown["sides"][1], duel["sides"][1])
        self.assertEqual(shown["sides"][0]["title"], "a deck")
        self.assertTrue(shown["sides"][0]["hidden"])
        shown_plan = answer["sideboards"][plan_id]
        self.assertEqual(shown_plan["after"], plan["after"])
        self.assertEqual(shown_plan["opponent"], {"hidden": True, "title": "a deck"})
        self.assertNotIn(self.members_game, answer["games"])
        self.assertNotIn(self.user2_plan, answer["sideboards"])
        for private in ("user2/casual/r-elves", "User2 Elves"):
            self.assertNotIn(private, json.dumps(answer))
