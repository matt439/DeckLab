"""Upgrade a populated 0032 schema inside a disposable PostgreSQL database."""
from unittest import mock

from decklab.db import conn as db, export, export_scope, migrate
from decklab.lib.inventory import pg_decks
from decklab.lib.state.pg import PgStore
from decklab.tests import db_support


HOME_DECK = "casual/blue"
MEMBER_DECK = "user2/casual/red"
OLD = ("# Blue\n\n- **Status:** built\n- **Played By**: wife. Keep this note in history.\n"
       "- **Sleeves:**   blue-sleeves\n- **Deck box:** box-2\n\n"
       "## Decklist\n\n```\nDeck\n5 Island\n```\n\n## Notes\n- **Played by:** prose\n")
NEW = OLD.replace("- **Played By**: wife. Keep this note in history.\n", "")


class HomeCollectionMigrationTests(db_support.DbTestCase):
    def setUp(self):
        db_support.reset(self.dbname, (*db_support.STATE_TABLES, *db_support.INVENTORY_TABLES, "profile_email", "profile", "space"))
        db_support.seed_membership(self.dbname)
        with self.connect("owner") as c:
            if c.execute("select 1 from schema_migration where version = 33").fetchone():
                db_support.roll_back_schema(c, 32)
            with db.change("test", "test", "Seed physical and profile-private fixtures", conn=c) as (cur, change):
                cur.execute("insert into inventory_revision (revision) values (8)")
                cur.execute("insert into decks_revision (revision) values (11)")
                cur.executemany("insert into collection_card (space_id, set_code, collector_number, finish, name, quantity) "
                                "values (%s, 'ori', '1', 'nonfoil', 'Island', %s)", [("home", 8), ("user2", 4)])
                cur.executemany("insert into accessory (id, owner, kind, quantity, image, notes) values (%s,%s,%s,%s,%s,%s)",
                                [("blue-sleeves", "user1", "sleeves", "120", "blue-sleeves.jpg", "first pack"),
                                 ("box-2", "matt", "deck_box", "2", "", "pair of boxes"),
                                 ("box-3", "shared", "deck_box", "1", "", "house note"),
                                 ("box-4", "", "deck_box", "0", "", "shared legacy note"),
                                 ("personal", "user2", "playmat", "1", "personal.jpg", "private")])
                cur.execute("insert into accessory_image (file_name, content, size, sha256) select name, data, "
                            "octet_length(data), encode(sha256(data), 'hex') from (values ('blue-sleeves.jpg', "
                            "'blue'::bytea), ('personal.jpg', 'red'::bytea)) as images(name,data)")
                member = "# Red\n\n- **Status:** idea\n\nMy own deck.\n"
                pg_decks.put_decks(cur, [(HOME_DECK, OLD, 1, 1, True), (MEMBER_DECK, member, 1, 0, True)])
                pg_decks._add_revisions(cur, [(i, 1, change, "test", "Seed a deck", "A", t, False)
                                              for i, t in ((HOME_DECK, OLD), (MEMBER_DECK, member))])
                cur.execute("insert into product_status (file,position,status,intact,sleeves,deck_box) "
                            "values ('sample.csv',1,'received','yes','blue-sleeves','box-3')")
                cur.execute("insert into wishlist_entry (profile_id,position,name,notes) values "
                            "('user1',1,'Island','private note')")
                cur.execute("insert into deck_draft (profile_id,deck_id,version,revision,saved_at,content) "
                            "values ('user1',%s,'target',2,now(),'{\"private\":true}')", (HOME_DECK,))
                cur.execute("insert into visibility (owner,thing,set_by_name) values "
                            "('shared','accessories','Old switch'),('user1','accessories','Old switch'),"
                            "('user2','collection','Member')")

    def rows(self, query, args=()):
        with self.connect("ro") as c:
            return c.execute(query, args).fetchall()

    def stable_records(self):
        return {t: self.rows(f"select to_jsonb(t) from {t} t order by 1") for t in
                ("collection_card", "inventory_revision", "deck_line", "product_status", "accessory_image",
                 "wishlist_entry", "deck_draft", "profile", "visibility")}

    def test_one_conversion_preserves_home_holdings_and_private_records(self):
        before = self.stable_records()
        old_audit = self.rows("select max(id) from audit.row_change")
        contents = self.rows("select to_jsonb(a) - 'owner' - 'notes' from accessory a order by id")
        self.assertEqual(migrate.apply(dbname=self.dbname), ["0033_home_collection.sql"])
        self.assertEqual(migrate.apply(dbname=self.dbname), [])
        notes = PgStore(self.dbname).original_kit_notes
        self.assertEqual(notes("user1"), [{"id": "blue-sleeves", "name": "", "notes": "first pack"}])
        self.assertEqual(notes("matt"), [{"id": "box-2", "name": "", "notes": "pair of boxes"}])
        self.assertEqual(notes("user2"), [])
        self.assertEqual(notes("shared"), [])
        self.assertEqual(self.stable_records(), before)
        self.assertEqual(self.rows("select legacy_kit_audit_through from schema_migration where version=33"), old_audit)
        self.assertEqual(self.rows("select to_jsonb(a) - 'owner' - 'notes' from accessory a order by id"), contents)
        self.assertEqual(dict(self.rows("select id, owner from accessory")),
                         {"blue-sleeves": "home", "box-2": "home", "box-3": "home", "box-4": "home", "personal": "user2"})
        self.assertEqual(dict(self.rows("select id, notes from accessory")),
                         {"blue-sleeves": "", "box-2": "", "box-3": "house note", "box-4": "shared legacy note",
                          "personal": "private"})
        recovered = self.rows("select r.before->>'owner', r.before->>'notes' from audit.row_change r join "
                              "audit.change_set c on c.id = r.change_set_id join schema_migration m on m.applied_at = c.at "
                              "where m.version = 33 and c.source = 'migration' and r.table_name = 'accessory' "
                              "and r.op = 'UPDATE' and r.after->>'owner' = 'home' and r.after->>'notes' = ''")
        self.assertEqual(dict(recovered), {"user1": "first pack", "matt": "pair of boxes"})
        self.assertEqual(self.rows("select revision,played_by,kit_version from deck where id=%s", (HOME_DECK,)),
                         [(2, "", 1)])
        self.assertEqual(self.rows("select text from deck_text where deck_id=%s", (HOME_DECK,)), [(NEW,)])
        self.assertEqual(self.rows("select text from deck_revision where deck_id=%s order by revision", (HOME_DECK,)),
                         [(OLD,), (NEW,)])
        self.assertEqual(self.rows("select revision from deck_revision where deck_id=%s", (MEMBER_DECK,)), [(1,)])
        self.assertEqual(self.rows("select revision from decks_revision"), [(12,)])
        self.assertEqual(self.rows("select actor,source from audit.change_set where source='migration'"),
                         [("system", "migration")])
        with self.connect("ro") as c:
            self.assertEqual(export_scope.home_owners(c), {"home"})
            scoped = export.table_csv(c, "public.accessory", ("id",), scope="home")
        self.assertIn(b"blue-sleeves.jpg", scoped)
        self.assertIn(b"house note", scoped)
        self.assertNotIn(b"first pack", scoped)
        self.assertNotIn(b"pair of boxes", scoped)
        self.assertNotIn(b"personal", scoped)

    def assert_unconverted(self):
        self.assertEqual(self.rows("select revision from decks_revision"), [(11,)])
        self.assertEqual(self.rows("select text from deck_revision where deck_id=%s", (HOME_DECK,)), [(OLD,)])
        self.assertEqual(self.rows("select text from deck_text where deck_id=%s", (HOME_DECK,)), [(OLD,)])
        self.assertEqual(self.rows("select owner, notes from accessory where id='blue-sleeves'"), [("user1", "first pack")])
        self.assertEqual(self.rows("select owner, notes from accessory where id='box-2'"), [("matt", "pair of boxes")])
        self.assertEqual(self.rows("select version from schema_migration where version=33"), [])
        self.assertEqual(self.rows("select id from audit.change_set where source='migration'"), [])

    def test_later_profile_reusing_the_id_has_no_access_to_original_notes(self):
        migrate.apply(dbname=self.dbname)
        with self.connect("owner") as c, db.change("test", "test", "Replace the synthetic home account", conn=c) as (cur, _):
            cur.execute("delete from profile where id='user1'")
            cur.execute("insert into profile (id,name,role,space_id,position) values "
                        "('user1','New profile','member','home',2)")
        self.assertEqual(PgStore(self.dbname).original_kit_notes("user1"), [])

    def test_late_failure_rolls_back_kit_decks_history_audit_and_receipt_then_retries(self):
        original = pg_decks._add_revisions
        def fail(cur, revisions):
            original(cur, revisions)
            raise RuntimeError("injected after history")
        with mock.patch.object(pg_decks, "_add_revisions", side_effect=fail), self.assertRaisesRegex(RuntimeError, "injected"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()
        self.assertEqual(migrate.apply(dbname=self.dbname), ["0033_home_collection.sql"])

    def test_unclassified_owner_refuses_without_claiming_unassigned_kit(self):
        with self.connect("owner") as c, db.change("test", "test", "Unclassified kit", conn=c) as (cur, _):
            cur.execute("insert into accessory (id,owner) values ('retained','unknown')")
        with self.assertRaisesRegex(migrate.MigrationError, "unclassified owner"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()

    def test_reused_personal_identifier_is_not_enough_to_assign_kit_to_home(self):
        with self.connect("owner") as c, db.change("test", "test", "Simulate a previous collection", conn=c) as (cur, _):
            cur.execute("insert into space values ('user1')")
            cur.execute("update profile set space_id='user1' where id='user1'")
            cur.execute("update profile set space_id='home' where id='user1'")
            cur.execute("delete from space where id='user1'")
        with self.assertRaisesRegex(migrate.MigrationError, "also a personal collection"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()
        with self.connect("owner") as c, db.change("test", "test", "Record subsequent kit grant", conn=c) as (cur, _):
            cur.execute("update accessory set owner='shared' where id='blue-sleeves'")
            cur.execute("update accessory set owner='user1' where id='blue-sleeves'")
        self.assertEqual(migrate.apply(dbname=self.dbname), ["0033_home_collection.sql"])
        self.assertEqual(self.rows("select owner from accessory where id='blue-sleeves'"), [("home",)])

    def test_personal_space_called_shared_refuses_ambiguous_kit(self):
        with self.connect("owner") as c, db.change("test", "test", "Shared is also a space", conn=c) as (cur, _):
            cur.execute("insert into space values ('shared')")
        with self.assertRaisesRegex(migrate.MigrationError, "cannot distinguish"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()
        with self.connect("owner") as c, db.change("test", "test", "Only the legacy publication remains", conn=c) as (cur, _):
            cur.execute("delete from accessory where owner='shared'")
        with self.assertRaisesRegex(migrate.MigrationError, "visibility choice"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()
        with self.connect("owner") as c, db.change("test", "test", "Remove space as in older sync", conn=c) as (cur, _):
            cur.execute("delete from space where id='shared'")
        with self.assertRaisesRegex(migrate.MigrationError, "visibility choice"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()

    def test_after_conversion_a_new_personal_collection_named_shared_is_excluded_from_home_exports(self):
        migrate.apply(dbname=self.dbname)
        with self.connect("owner") as c, db.change("test", "test", "Seed a new collection", conn=c) as (cur, _):
            cur.execute("insert into space values ('shared')")
            cur.execute("insert into profile (id,name,role,space_id,position) values "
                        "('shared','Member','member','shared',4)")
            cur.execute("insert into accessory (id,owner,kind,quantity,image) values "
                        "('new-mat','shared','playmat','1','new-mat.jpg')")
        with self.connect("ro") as c:
            self.assertNotIn("shared", export_scope.home_owners(c))
            self.assertNotIn(b"new-mat", export.table_csv(c, "public.accessory", ("id",), scope="home"))

    def test_existing_home_publication_cannot_publish_private_kit_by_migration(self):
        with self.connect("owner") as c, db.change("test", "test", "Unexpected legacy publication", conn=c) as (cur, _):
            cur.execute("insert into visibility (owner,thing,set_by_name) values ('home','accessories','fixture')")
        with self.assertRaisesRegex(migrate.MigrationError, "pre-existing Public"):
            migrate.apply(dbname=self.dbname)
        self.assert_unconverted()
