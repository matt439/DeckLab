"""E10-S33: public kit is readable, never writable; tests use only disposable stores."""
import json
import subprocess
import unittest
from unittest import mock

from decklab.lib import access, accessories, permissions, state
from decklab.lib.api import accessories as api_acc, guard
from decklab.lib.state import Actor
from decklab.lib.state.memory import MemoryStore
from decklab.tests.test_api_accessories import AccessoriesApiTestCase, SLEEVES, BLACK, image_version, sha
from decklab.tests.test_accessory_fetch import png
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


class PublicAccessoryTests(AccessoriesApiTestCase):
    def setUp(self):
        super().setUp()
        self.store = MemoryStore()
        self.addCleanup(state.use(self.store))
        self.hers = self.add({**SLEEVES, "colour": "pink"}, image=self.staged(png()))["changed_id"]
        self.add()
        self.assign("casual/hers", self.hers)
        self.assign("product/test-product", BLACK)
        self.public("home", True)

    def public(self, owner, on):
        self.store.visibility_set(owner, "accessories", on, Actor(owner, owner, "home"), "Fixture kit visibility")

    def test_reader_rows_are_public_but_token_and_choices_cover_only_writable_rows(self):
        self.add({**SLEEVES, "colour": "green", "owner": "user2"}, profile="user2")
        view = self.view("user2")
        theirs = next(i for i in view["items"] if i["id"] == self.hers)
        self.assertFalse(theirs["editable"])
        self.assertEqual(theirs["owner_name"], "Home collection")
        self.assertTrue(next(i for i in view["items"] if i["colour"] == "green")["editable"])
        self.assertNotIn("casual/hers", [h["id"] for h in view["holders_options"]])
        self.assertNotIn("owners", view)
        token = view["sha256"]
        self.save(sha256=self.view()["sha256"], action="edit", id=self.hers, row={"quantity": 101})
        self.assertEqual(self.view("user2")["sha256"], token)

    def test_outside_readers_get_hidden_holder_words_and_no_writer_lists(self):
        view = self.view("user2")
        # A member's own kit is theirs to change (E8-S25): User2 has no rows yet, so no token.
        self.assertEqual((view["sha256"], view["exists"], view["products"], view["holders_options"]),
                         (None, False, [], []))
        self.assertTrue(all(not i["editable"] for i in view["items"]))
        for item in view["items"]:
            for user in item["used_by"]:
                self.assertEqual((user["holder"], user["title"]), (None, "a home deck"))
        encoded = json.dumps(view)
        for hidden in ("casual/hers", "Her Deck", "test-product", "Lightning"):
            self.assertNotIn(hidden, encoded)
        with access.viewing("user2"), mock.patch.object(guard, "public_deck_spaces", return_value={"home"}):
            published = api_acc.accessories_view()
        hers = next(i for i in published["items"] if i["id"] == self.hers)
        self.assertEqual(hers["used_by"][0]["holder"], "casual/hers")
        self.assertEqual(next(i for i in published["items"] if i["id"] == BLACK)["used_by"][0]["holder"], None)

    def test_pictures_revoke_immediately_and_old_cache_addresses_no_longer_work(self):
        name, version = f"{self.hers}.png", image_version(png())
        self.assertNotEqual(version, sha(png())[:8])
        with access.viewing("user2"):
            self.assertEqual(api_acc.image_file(name, version), (png(), "image/png"))
            with self.assertRaises(api_acc.ApiError):
                api_acc.image_file(name, sha(png())[:8])
        self.public("home", False)
        with access.viewing("user2"), self.assertRaises(api_acc.ApiError) as caught:
            api_acc.image_file(name, version)
        self.assertEqual(caught.exception.status, 404)

    def test_public_reader_stays_out_of_save_fetch_and_staged_endpoints(self):
        # User2 has a kit of his own (E8-S25), so he may write, but never another owner's public rows.
        with access.viewing("user2"):
            token = api_acc.accessories_view()["sha256"]
        with mock.patch.object(api_acc.accessory_fetch, "fetch", side_effect=AssertionError("downloaded")):
            for function, fields in (
                (api_acc.save_accessory, {"sha256": token, "action": "edit", "id": self.hers,
                                          "row": {"quantity": 1}}),
                (api_acc.save_accessory, {"sha256": token, "action": "remove", "id": self.hers}),
                (api_acc.save_accessory, {"sha256": token, "action": "add",
                                          "row": {**SLEEVES, "owner": "home"}}),
                (api_acc.fetch_picture, {"id": self.hers, "url": "https://example.test/image.png"})):
                with self.subTest(function=function.__name__, fields=fields), access.viewing("user2"):
                    status = self.error(function, profile="user2", **fields).status
                    self.assertIn(status, (400, 403, 404, 409))
        with access.viewing("user1"):
            self.assertEqual(next(i for i in api_acc.accessories_view()["items"] if i["id"] == self.hers)["quantity"],
                             100)

    def test_reader_helpers_do_not_widen_write_helpers_even_for_an_admin(self):
        matt = {"id": "matt", "space": "home", "role": "admin", "collector": True}
        member = {"id": "user2", "space": "user2", "role": "member"}
        self.assertEqual(permissions.accessory_owners(matt), {"home"})
        self.assertEqual(permissions.accessory_readers(matt, public={"user2"}), {"home", "user2"})
        self.assertEqual(permissions.accessory_owners(member), {"user2"})
        self.assertEqual(permissions.accessory_readers(member, public={"home"}), {"home", "user2"})
        self.assertEqual(permissions.accessory_readers(None, public={"user2"}), {"user2"})
        self.assertTrue(permissions.can(member, "accessories.edit"))
        with access.viewing("user2"):
            self.assertTrue(guard.sees_kit("casual/hers"))
            self.assertFalse(guard.sees_kit("casual/hers", guard.accessory_owners()))


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PublicAccessoryUiTests(unittest.TestCase):
    def test_rows_group_by_kind_and_public_collections_stay_read_only(self):
        scenario = r"""
          clear(main); state.profile={id:'alex', space:'home'};
          state.may={accessories:true, see_accessories:true};
          const row={kind:'sleeves', owner:'home', owner_name:'Home', id:'mine', name:'Own', quantity:100, editable:true};
          const hers={...row, owner:'sam', owner_name:'Sam', id:'hers', name:'Public', editable:false};
          const data={items:[row,hers], holders_options:[], products:[], problems:[]};
          const view=drawAccessories(data,routeToken);
          same(view.lists.querySelectorAll('h2').map(h=>h.textContent), ['Sleeves (2)']);
          assert(view.root.querySelector('[data-id="mine"]').querySelector('.acc-mutate'));
          assert.equal(view.root.querySelector('[data-id="hers"]').querySelector('.acc-mutate'),null);
          assert(view.root.querySelector('[data-id="hers"]').textContent.includes('Sam’s collection'));
          same(kitRowsOf([row,hers]).sleeves.map(item=>item.id), ['mine']);
          editor=null; location.hash='#/accessories';
          const visits=[];
          showAccessories=()=>visits.push('open'); showNoAccessories=()=>visits.push('denied');
          route();
          state.may.see_accessories=false; route();
          same(visits,['open','denied']);
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
