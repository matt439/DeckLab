"""Accessory visibility and inventory-reader permission cases.
PermissionTestCase, its fixture globals and patch owners remain in test_api_permissions.
Only the concrete reader groups live here, without re-exporting them from their support module.
"""
from decklab.tests import test_api_permissions as permission_tests


class AccessoryVisibilityTests(permission_tests.PermissionTestCase):
    """Both sleeves belong to the home collection after conversion, irrespective of legacy deck headers."""

    SEE = {"matt", "local", "script"}           # direct no-viewer script fixtures see all
    SEE_SHARED = SEE
    STATUS = "built"

    def setUp(self):
        super().setUp()
        from decklab.tests.test_accessory_fetch import png
        images = self.box.magic / "accessories" / "images"
        for name, value in (("PATH", self.box.magic / "accessories.csv"), ("IMAGES", images)):
            patcher = permission_tests.mock.patch.object(permission_tests.lib_accessories, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # One sleeve for a deck of three cards: too few, so User1's draft check warns about it.
        permission_tests._write(self.box.magic / "accessories.csv", ",".join(permission_tests.lib_accessories.FIELDS) + "\n"
               "black-sleeves,sleeves,home,Dragon Shield,Matte,black,1,,black-sleeves.png,,,,\n"
               "grey-sleeves,sleeves,home,KMC,Hyper Matte,grey,100,,grey-sleeves.png,,,,\n")
        images.mkdir(parents=True, exist_ok=True)
        (images / "black-sleeves.png").write_bytes(png())
        (images / "grey-sleeves.png").write_bytes(png())
        gruul = self.box.magic / "decks" / "casual" / "gruul-test.md"
        permission_tests._write(gruul, gruul.read_text(encoding="utf-8").replace(
            "- **Status:** building\n",
            f"- **Status:** {self.STATUS}\n" + ("- **Built version:** target\n" if self.STATUS == "built" else "")
            + "- **Sleeves:** grey-sleeves\n"))
        path = self.box.magic / "decks" / "commander" / "elf-commander.md"
        permission_tests._write(path, path.read_text(encoding="utf-8").replace(
            "- **Status:** idea\n", f"- **Status:** {self.STATUS}\n- **Sleeves:** black-sleeves\n- **Deck box:** blue box\n"))

    def answer(self, who, call):
        identity = None if who in permission_tests.HOME_WRITERS else {"profile": who, "email": "", "remote": True}
        with permission_tests.access.using(identity):
            return call()

    def test_the_collector_can_find_both_pictures_and_assignments(self):
        from decklab.tests.test_accessory_fetch import png
        from decklab.tests.test_api_accessories import image_version
        version = image_version(png())
        with permission_tests.access.viewing("matt"):
            view = permission_tests.accessories.accessories_view()
            self.assertEqual({r["id"] for r in view["items"]}, {"grey-sleeves", "black-sleeves"})
            targets = {r["id"]: [h["holder"] for h in r["used_by"]] for r in view["items"]}
            self.assertEqual(targets, {"grey-sleeves": ["casual/gruul-test"],
                                       "black-sleeves": ["commander/elf-commander"]})
            for rid in targets:
                self.assertEqual(permission_tests.accessories.image_file(rid + ".png", version)[1], "image/png")
        with permission_tests.access.viewing("user1"):
            self.assertApiError(403, permission_tests.accessories.accessories_view)
            self.assertApiError(403, permission_tests.accessories.image_file, "black-sleeves.png", version)
        with permission_tests.access.viewing("user2"):
            view = permission_tests.accessories.accessories_view()
            self.assertEqual((view["items"], view["products"]), ([], []))
            self.assertApiError(404, permission_tests.accessories.image_file, "black-sleeves.png", version)
            for hidden in ("grey-sleeves", "black-sleeves", "Gruul", "Elf Commander"):
                self.assertNotIn(hidden, permission_tests.json.dumps(view))

    def test_a_shared_deck_shows_its_kit_to_every_home_profile(self):
        for who in permission_tests.WHO:
            sees = who in self.SEE_SHARED
            index = self.answer(who, permission_tests.api.decks_index)
            if who == "user2":        # a home deck isn't his to see: not listed, its page a missing deck's (E10-S30)
                self.assertNotIn("casual/gruul-test", [d["id"] for d in index["decks"]])
                self.assertNotIn("grey-sleeves", permission_tests.json.dumps(index))
                with permission_tests.access.using({"profile": who, "email": "", "remote": True}):
                    self.assertApiError(404, permission_tests.api.deck_view, "casual/gruul-test")
                continue
            gruul = next(d for d in index["decks"] if d["id"] == "casual/gruul-test")
            self.assertEqual(gruul["sleeves"], "grey-sleeves" if sees else None, who)
            self.assertEqual(gruul["kit"] is not None, sees, who)
            page = self.answer(who, lambda: permission_tests.api.deck_view("casual/gruul-test"))
            self.assertEqual(page["summary"]["kit"] is not None, sees, who)

    def test_the_library_and_deck_page(self):
        for who in permission_tests.WHO:
            sees = who in self.SEE
            index = self.answer(who, permission_tests.api.decks_index)
            if who == "user2":        # a home deck isn't his to see at all (E10-S30)
                self.assertNotIn("commander/elf-commander", [d["id"] for d in index["decks"]])
                self.assertNotIn("black-sleeves", permission_tests.json.dumps(index))
                with permission_tests.access.using({"profile": who, "email": "", "remote": True}):
                    self.assertApiError(404, permission_tests.api.deck_view, "commander/elf-commander")
                continue
            elf = next(d for d in index["decks"] if d["id"] == "commander/elf-commander")
            self.assertEqual(elf["sleeves"], "black-sleeves" if sees else None, who)
            self.assertEqual(elf["deck_box"], "blue box" if sees else None, who)
            self.assertEqual(elf["kit"] is not None, sees, who)
            page = self.answer(who, lambda: permission_tests.api.deck_view("commander/elf-commander"))
            s = page["summary"]
            self.assertEqual((s["kit"] is not None, s["holder_sha256"] is not None, s["sleeves"] is not None),
                             (sees, sees, sees), who)
            self.assertEqual(any("sleeve" in w.lower() for w in page["warnings"]), sees, who)
            if not sees:
                self.assertNotIn("black-sleeves", permission_tests.json.dumps(page))
                self.assertNotIn("black-sleeves", permission_tests.json.dumps(index))

    def test_the_editor_and_a_draft_check(self):
        for who in permission_tests.WHO:
            sees = who in self.SEE
            if who == "user2":        # a home deck is hidden from him: as a missing one (E10-S30)
                with permission_tests.access.using({"profile": who, "email": "", "remote": True}):
                    self.assertApiError(404, permission_tests.api.edit_view, "commander/elf-commander")
                    self.assertApiError(404, permission_tests.api.check_draft, self.body(who, id="commander/elf-commander"))
                continue
            view = self.answer(who, lambda: permission_tests.api.edit_view("commander/elf-commander"))
            self.assertEqual(view["fields"]["sleeves"], "black-sleeves" if sees else None, who)
            self.assertEqual(view["field_text"]["Deck box"], "blue box" if sees else None, who)
            self.assertEqual("sleeves" in view["editable_fields"], sees, who)
            self.assertEqual(bool(view["accessories"]["sleeves"]), sees, who)
            if not sees:
                self.assertNotIn("black-sleeves", permission_tests.json.dumps(view))
            check = self.answer(who, lambda: permission_tests.api.check_draft(self.body(
                permission_tests.HOME_WRITERS.get(who, who), id="commander/elf-commander")))
            self.assertEqual(any("sleeve" in w["text"].lower() if isinstance(w, dict) else "sleeve" in w.lower()
                                 for w in check["warnings"]), sees, who)

    def test_old_revision_kit_and_its_message_stay_with_the_original_player(self):
        from decklab.tests.test_deck_history import install, revision as saved
        deck = "commander/elf-commander"
        text = (self.box.magic / "decks" / "commander" / "elf-commander.md").read_text(encoding="utf-8")
        install(self.box, {deck: [saved(deck, 1, text, op="A", actor="user1", kit=True,
                                        message="Sleeve it in black-sleeves")]})
        for who in ("matt", "user1"):
            with permission_tests.access.viewing(who):
                history = permission_tests.history.deck_history(deck)
                revision = permission_tests.history.deck_revision(deck, "1")
            self.assertEqual(history["revisions"][0]["subject"], "Sleeve it in black-sleeves" if who == "user1" else None)
            self.assertEqual(revision["fields"]["Sleeves"], "black-sleeves" if who == "user1" else None)

    def test_packing_uses_the_collections_entire_kit_or_refuses_a_secondary_account(self):
        deck = "commander/elf-commander"
        for who in ("matt", "user1"):
            with permission_tests.access.viewing(who):
                if who == "user1":
                    self.assertApiError(403, permission_tests.assembly.assembly_view, deck)
                    self.assertApiError(403, permission_tests.assembly.assembly_preview,
                                        self.body(who, decks=[{"id": deck, "version": "target"}]))
                else:
                    self.assertIsNotNone(permission_tests.assembly.assembly_view(deck)["decks"][0]["kit"])
                    plan = permission_tests.assembly.assembly_preview(
                        self.body(who, decks=[{"id": deck, "version": "target"}]))
                    self.assertIsNotNone(plan["decks"][0]["kit"])

    def test_a_home_deck_takes_only_sleeves_from_the_home_collection(self):
        path = self.box.magic / "accessories.csv"
        permission_tests._write(path, path.read_text(encoding="utf-8")
                                 + "white-sleeves,sleeves,user2,KMC,Hyper Matte,white,100,,,,,,\n")
        deck = "commander/elf-commander"
        with permission_tests.access.viewing("matt"):
            self.assertApiError(400, permission_tests.api.save_deck, self.body(
                "matt", id=deck, sha256=self.sha(deck), fields={"sleeves": "white-sleeves"}))
            answer = permission_tests.api.save_deck(self.body(
                "matt", id=deck, sha256=self.sha(deck), fields={"sleeves": "grey-sleeves"}))
            self.assertTrue(answer["saved"])

    def test_a_members_own_deck_shows_him_its_kit(self):
        # A Sleeves line in User2's own deck is his own kit (E8-S25): shown to him, and his save keeps it.
        path = self.box.magic / "people" / "user2" / "decks" / "casual" / "r-elves.md"
        permission_tests._write(path, path.read_text(encoding="utf-8").replace(
            "- **Status:** idea\n", "- **Status:** built\n- **Sleeves:** red\n"))
        with permission_tests.access.using({"profile": "user2", "email": "", "remote": True}):
            view = permission_tests.api.edit_view("user2/casual/r-elves")
            self.assertEqual(view["fields"]["sleeves"], "red")
            self.assertIn("sleeves", view["editable_fields"])
            # Its pickers offer only his own rows: never home's, the shared ones included.
            self.assertEqual(view["accessories"], {"sleeves": [], "deck_box": []})
            answer = permission_tests.api.save_deck(self.body("user2", id="user2/casual/r-elves", sha256=view["sha256"],
                                             fields={"archetype": "Elves"}))
        self.assertTrue(answer["saved"])
        text = path.read_text(encoding="utf-8")
        self.assertIn("- **Sleeves:** red", text)
        self.assertIn("- **Archetype:** Elves", text)


class BuildingAccessoryVisibilityTests(AccessoryVisibilityTests):
    """The same owner rules for decks being built that hold kit: no status widens who sees it."""
    STATUS = "building"

class InventoryReadTests(permission_tests.PermissionTestCase):
    """Who may read the inventory (permissions.sees_inventory, guard.require_sees_inventory): home's
    collection and tokens, shopping list and receipts only the home profiles; User2's
    collection and tokens only User2 (E10-S29: an admin's role opens no other space). Each route
    is asked as Matt (admin), User1 (a home member) and User2 (his own space) through the tunnel, a tunnel login that isn't set up, the home
    network naming nobody (everything, as for accessories; a body naming User1) and the home network naming
    User1 or User2 (the chooser's viewer, whose reads and changes follow that profile, E10-S03)."""

    READERS = ("matt", "user1", "user2", "stranger", "local", "local:user1", "local:user2")
    HOME = {"matt", "user1", "local", "local:user1"}
    USER2 = {"user2", "local", "local:user2"}

    def as_(self, who):
        """(the context the request runs in, the profile a body names) for who."""
        stack = permission_tests.contextlib.ExitStack()
        if who.startswith("local"):
            named = who.partition(":")[2] or None
            stack.enter_context(permission_tests.access.using(None))
            stack.enter_context(permission_tests.access.viewing(named))
            return stack, named or "user1"
        stack.enter_context(permission_tests.access.using({"profile": who, "email": "", "remote": True}))
        return stack, who

    def read_status(self, who, call):
        context, profile = self.as_(who)
        with context:
            try:
                call(profile)
            except permission_tests.api.ApiError as e:
                return e.status
        return 200

    def readable(self, call, allowed):
        """call(profile) is refused (403) exactly for the readers not in allowed."""
        got = {who: self.read_status(who, call) != 403 for who in self.READERS}
        self.assertEqual(got, {who: who in allowed for who in self.READERS})

    def test_shopping_is_homes(self):
        self.readable(lambda p: permission_tests.shopping.shopping_overview(), self.HOME)

    def test_receipts_are_homes(self):
        self.readable(lambda p: permission_tests.receipts.receipt_view("2026-10-01-x"), self.HOME)
        full = {"order": "x", "fingerprint": "0", "received_on": "2026-10-01", "components": []}
        # The previews and applies are an admin's too, by role on the home network as well (E10-S03).
        admins = {"matt"}
        self.readable(lambda p: permission_tests.receipts.preview_receipt(self.body(p, **full)), admins)
        self.readable(lambda p: permission_tests.receipts.apply_receipt(self.body(p, preview="0")), admins)
        check = {"order": "x", "component": "cards", "check": "Look at it"}
        self.readable(lambda p: permission_tests.shopping.resolve_check(self.body(p, **check)), admins)
        change = {"row": 1, "state": "long_term", "expect": permission_tests.inventory.current().revision}
        self.readable(lambda p: permission_tests.shopping_queue.save_queue_state(self.body(p, **change)), admins)
        self.readable(lambda p: permission_tests.shopping_orders.preview_order(self.body(
            p, expect="stale", record={"id": "x"})), admins)
        self.readable(lambda p: permission_tests.shopping_orders.apply_order(self.body(p, preview="0")), admins)
        self.readable(lambda p: permission_tests.shopping_order_changes.preview_order_change(self.body(
            p, expect="stale", order="x", action="record", values={"seller": "Shop"})), admins)
        self.readable(lambda p: permission_tests.shopping_order_changes.apply_order_change(self.body(p, preview="0")), admins)
        context, _ = self.as_("user2")
        with context:
            self.assertApiError(403, permission_tests.receipts.receipt_view, "2026-10-01-x", contains="are private")
            with self.assertRaises(permission_tests.api.ApiError) as hidden:
                permission_tests.receipts.receipt_view("2026-10-01-x")
            self.assertEqual(hidden.exception.message, permission_tests.guard.INVENTORY_HIDDEN)
            self.assertNotIn("home", hidden.exception.message)          # it names no space (E10-S38)

    def test_the_collection_and_its_rows(self):
        for space, allowed in (("home", self.HOME), ("user2", self.USER2)):
            self.readable(lambda p: permission_tests.collection.collection_view(space=space), allowed)
            self.readable(lambda p: permission_tests.collection_edit.rows_view(space), allowed)
        # No space is home's.
        self.readable(lambda p: permission_tests.collection_edit.rows_view(), self.HOME)
        # The 403 names no one, and is the same for a space that doesn't exist (E10-S29).
        for who in ("user1", "matt", "local:user1"):
            context, _ = self.as_(who)
            with context:
                for space in ("user2", "nobody"):
                    error = self.assertApiError(403, permission_tests.collection_edit.rows_view, space)
                    self.assertEqual((error.message, error.extra), ("That collection isn't public.", {}), who)

    def test_the_tokens(self):
        for space, allowed in (("home", self.HOME), ("user2", self.USER2)):
            self.readable(lambda p: permission_tests.api_tokens.tokens_view(space), allowed)
        self.readable(lambda p: permission_tests.api_tokens.tokens_view(), self.HOME)

    def test_packing_opens_only_the_viewers_own_collection(self):
        for who in self.READERS:
            context, profile = self.as_(who)
            with self.subTest(who=who), context:
                open_plan = permission_tests.assembly.assembly_view
                preview = permission_tests.assembly.assembly_preview
                if who in ("stranger", "user1", "local:user1"):
                    self.assertApiError(403, open_plan)
                    self.assertApiError(403, preview, self.body(profile, decks=[]))
                    continue
                space = "user2" if profile == "user2" else "home"
                view = open_plan()
                self.assertEqual(view["space"], space)
                choices = {item["id"] for item in view["choices"]}
                self.assertIn("user2/casual/r-elves" if space == "user2" else "casual/gruul-test", choices)
                self.assertEqual({permission_tests.spaces.space_of(deck_id) for deck_id in choices}, {space})
                if who == "local":   # GET runs as a script; the POST names the retired home writer
                    self.assertApiError(403, preview, self.body(profile, decks=[]))
                else:
                    self.assertEqual(preview(self.body(profile, decks=[]))["space"], space)

    def test_a_precons_preview(self):
        # Only where it may add one (collection.edit, E10-S29): Matt is refused User2's before any deck
        # id there is looked up. A secondary home reader cannot add a precon either.
        for space, allowed in (("home", {"matt", "local"}), ("user2", self.USER2)):
            self.readable(lambda p: permission_tests.precons.precon_preview(file="nothing.json", space=space), allowed)

    def test_the_collections_spaces_are_only_those_it_sees(self):
        everyone = ["home", "user2", "user3"]
        for who, ids in (("matt", ["home"]), ("user1", ["home"]), ("user2", ["user2"]), ("stranger", []),
                         ("local", everyone), ("local:user1", ["home"]), ("local:user2", ["user2"])):
            context, _ = self.as_(who)
            with context:
                self.assertEqual([s["id"] for s in permission_tests.collection.space_choices()], ids, who)

    def test_the_printing_pickers_counts(self):
        # Home's pool for whoever sees it, else the viewer's own space's, else none.
        for who, space in (("matt", "home"), ("user1", "home"), ("user2", "user2"), ("stranger", None),
                           ("local", "home"), ("local:user1", "home"), ("local:user2", "user2")):
            context, _ = self.as_(who)
            with context, permission_tests.mock.patch.object(permission_tests.pool, "printing_counts",
                                            side_effect=lambda space="home": {space: True}) as counts:
                self.assertEqual(permission_tests.card_lookup._pool_counts(), {space: True} if space else {}, who)
                self.assertEqual(counts.called, space is not None, who)

    def test_paste_a_list_defaults_from_the_same_pool_as_the_picker(self):
        # "Paste a list" picks a line's printing from card_lookup._pool_counts, as search and the
        # printing picker do: never home's counts for someone outside the home.
        for who, space in (("matt", "home"), ("user2", "user2"), ("local:user2", "user2"),
                           ("local:user1", "home")):
            context, profile = self.as_(who)
            with context, permission_tests.mock.patch.object(permission_tests.pool, "printing_counts",
                                            side_effect=lambda space="home": {}) as counts:
                permission_tests.api.parse_list(self.body(profile, text="1 Llanowar Elves"))
            self.assertEqual([c.args[0] if c.args else "home" for c in counts.call_args_list], [space], who)

    def test_a_drafts_counts_come_only_from_a_pool_it_sees(self):
        # "Try a change" compares the page's own list with a pool: only one the visitor may see,
        # else owned and availability are None (no counting another space's cards by pasting).
        cases = ((dict(id="casual/gruul-test"), self.HOME), (dict(kind="casual", space="home"), self.HOME),
                 (dict(id="user2/casual/r-elves"), self.USER2),
                 (dict(kind="casual", space="user2"), self.USER2))
        for data, allowed in cases:
            for who in ("matt", "user1", "user2", "local", "local:user1", "local:user2"):
                context, profile = self.as_(who)
                with context:
                    try:
                        answer = permission_tests.api.check_draft(self.body(profile, **data))
                    except permission_tests.api.ApiError as e:
                        if "id" in data:            # a saved deck of a space the writer isn't in: 404
                            # as a missing one (E10-S30), Matt the admin included
                            self.assertEqual(e.status, 404, (data, who))
                            self.assertNotEqual(permission_tests.spaces.space_of(data["id"]),
                                                "user2" if profile == "user2" else "home", (data, who))
                            continue
                        # a new deck in a space it may not make one in
                        self.assertEqual(e.status, 403, (data, who))
                        self.assertNotIn(who, allowed, (data, who))
                        continue
                seen = who in allowed
                self.assertEqual(answer["owned"] is not None, seen, (data, who))
                self.assertEqual(answer["availability"]["target"] is not None, seen, (data, who))

    def test_user2_picked_at_home_is_refused_homes_writes_with_nothing_of_homes(self):
        # At this lower-level API boundary, a named User2 cannot write home's data. The HTTP home
        # listener separately refuses non-home profile selection (E10-S35). A refusal carries only
        # the reason, never a list, conflict or rows, even when the submitted sha256 is stale.
        with permission_tests.access.using(None):
            sha = permission_tests.api_tokens.tokens_view()["sha256"]
            deck_sha = self.sha("casual/gruul-test")
        context, profile = self.as_("local:user2")
        row = {"front": "Treasure", "back": "", "quantity": 1, "notes": "single-sided verified"}
        card = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "nonfoil",
                "quantity": 1}
        full = {"order": "x", "fingerprint": "0", "received_on": "2026-10-01", "components": []}
        calls = (
            lambda: permission_tests.api_tokens.save_token(self.body(profile, space="home", action="add", sha256="0" * 64, row=row)),
            lambda: permission_tests.api_tokens.save_token(self.body(profile, space="home", action="add", sha256=sha, row=row)),
            lambda: permission_tests.collection_edit.save_card(self.body(profile, space="home", action="add", sha256="0" * 64,
                                                        row=card)),
            lambda: permission_tests.collection_edit.import_preview(self.body(profile, space="home", filename="x.csv", text="")),
            lambda: permission_tests.precons.add_precon(self.body(profile, space="home", file="x.json", title="X",
                                                 sha256="0" * 64)),
            lambda: permission_tests.receipts.preview_receipt(self.body(profile, **full)),
            lambda: permission_tests.receipts.apply_receipt(self.body(profile, preview="0")),
            lambda: permission_tests.shopping.resolve_check(self.body(profile, order="x", component="cards", check="Look")),
            lambda: permission_tests.shopping_queue.save_queue_state(self.body(profile, row=1, state="long_term", expect="stale")),
        )
        decks = (       # a home deck is hidden from him: 404 as a missing one, before any 403 or 409 (E10-S30)
            lambda: permission_tests.api.save_deck(self.body(profile, id="casual/gruul-test", sha256="0" * 64)),
            lambda: permission_tests.api.save_deck(self.body(profile, id="casual/gruul-test", sha256=deck_sha)),
        )
        names = permission_tests.mock.patch.object(permission_tests.lib_tokens, "check_names", lambda row: (row, []))   # no token names here
        with context, names:
            for i, call in enumerate(calls):
                with self.subTest(call=i), self.assertRaises(permission_tests.api.ApiError) as caught:
                    call()
                self.assertEqual((caught.exception.status, caught.exception.extra), (403, {}), i)
            for i, call in enumerate(decks):
                with self.subTest(deck_call=i), self.assertRaises(permission_tests.api.ApiError) as caught:
                    call()
                self.assertEqual((caught.exception.status, caught.exception.message, caught.exception.extra),
                                 (404, "No deck 'casual/gruul-test'", {}), i)
            self.assertApiError(403, permission_tests.api_tokens.tokens_view, "home")
        with permission_tests.access.using(None):
            self.assertEqual(permission_tests.api_tokens.tokens_view()["sha256"], sha)        # nothing was saved

    def test_a_write_names_the_same_profile_as_the_viewer_header(self):
        # The home page names its viewer in X-Deck-Lab-Viewer and the writer in the body: they must agree,
        # as a login and its body must through the tunnel. A script sending no header names itself.
        with permission_tests.access.using(None):
            with permission_tests.access.viewing("user1"):
                self.assertApiError(403, permission_tests.api.parse_list, self.body("matt", text="1 Opt"),
                                    contains="only make changes as yourself")
                with permission_tests.mock.patch.object(permission_tests.pool, "printing_counts", side_effect=lambda space="home": {}):
                    permission_tests.api.parse_list(self.body("user1", text="1 Llanowar Elves"))
            with permission_tests.mock.patch.object(permission_tests.pool, "printing_counts", side_effect=lambda space="home": {}):
                permission_tests.api.parse_list(self.body("matt", text="1 Llanowar Elves"))

    def test_me_says_which_spaces_it_sees(self):
        for who, seen in (("matt", ["home"]), ("user1", ["home"]), ("user2", ["user2"])):
            may = permission_tests.access.me({"profile": who, "email": "", "remote": True})["may"]
            self.assertEqual(may["see_inventory"], seen, who)
        self.assertIsNone(permission_tests.access.me(None)["may"]["see_inventory"])

    def test_the_rule(self):
        matt, user1 = {"id": "matt", "role": "admin", "space": "home"}, {"id": "user1", "role": "member"}
        user2 = {"id": "user2", "role": "member", "space": "user2"}
        for profile, local, home, user2s in ((matt, False, True, False), (matt, True, True, False),
                                               (user1, False, True, False),
                                               (user2, False, False, True), (user1, True, True, False),
                                               (user2, True, False, True), (None, True, True, True),
                                               (None, False, False, False)):
            self.assertEqual((permission_tests.permissions.sees_inventory(profile, "home", script=local),
                              permission_tests.permissions.sees_inventory(profile, "user2", script=local)),
                             (home, user2s), (profile, local))
