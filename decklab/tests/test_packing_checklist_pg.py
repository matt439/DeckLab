"""Private packing progress in disposable PostgreSQL databases."""
from concurrent.futures import ThreadPoolExecutor
import threading

from decklab.db import conn as db, migrate
from decklab.lib.state import Conflict, packing_checklist, pg
from decklab.tests import db_support


def checklist(deck):
    return {"decks": [{"id": deck, "version": "target"}], "ticks": ["pull-1"], "plan_key": "a" * 64}


class PackingChecklistPgTests(db_support.DbTestCase):
    def setUp(self):
        db_support.reset(self.dbname)
        db_support.seed_membership(self.dbname)
        self.store = pg.PgStore(dbname=self.dbname, breaker=pg.Breaker())

    def test_collectors_resume_independently_and_clearing_retains_a_revision(self):
        matt = checklist("casual/first")
        member = checklist("user2/casual/second")
        for profile, space, content in (("matt", "home", matt), ("user1", "home", checklist("casual/other")),
                                        ("user2", "user2", member)):
            self.store.packing_checklist_put(profile, space, 0, content)
            self.assertEqual(self.store.packing_checklist_put(profile, space, 1, content),
                             {"revision": 1, "checklist": content})

        empty = {"revision": 2, "checklist": None}
        self.assertEqual(self.store.packing_checklist_put("matt", "home", 1, None), empty)
        with self.assertRaises(Conflict):
            self.store.packing_checklist_put("matt", "home", 0, matt)
        self.assertEqual(self.store.packing_checklist("matt", "home"), empty)
        self.assertEqual(self.store.packing_checklist("user1", "home")["checklist"], checklist("casual/other"))
        self.assertEqual(self.store.packing_checklist("user2", "user2")["checklist"], member)
        with self.assertRaises(Conflict):
            self.store.packing_checklist_put("user2", "home", 0, matt)
        with self.connect("ro") as c:
            self.assertEqual(c.execute("select count(*) from audit.row_change").fetchone(), (0,))
            self.assertEqual(c.execute("select count(*) from audit.change_set").fetchone(), (0,))

    def test_only_one_concurrent_first_or_subsequent_save_wins(self):
        for revision in (0, 1):
            with self.subTest(revision=revision):
                ready = threading.Barrier(2)

                def save(deck):
                    content = checklist(deck)
                    ready.wait(timeout=15)
                    try:
                        return self.store.packing_checklist_put("user2", "user2", revision, content)
                    except Conflict:
                        return None

                with ThreadPoolExecutor(max_workers=2) as pool:
                    saved = list(pool.map(save, (f"user2/casual/first-{revision}", f"user2/casual/second-{revision}")))
                winner, = [entry for entry in saved if entry is not None]
                self.assertEqual(winner["revision"], revision + 1)
                self.assertEqual(self.store.packing_checklist("user2", "user2"), winner)

    def test_upgrading_existing_members_preserves_old_ticks_and_starts_private_progress_empty(self):
        tick = "f" * 64
        with self.connect("owner") as c:
            db_support.roll_back_schema(c, 31)
            with db.change("test", "test", "Seed a historical shared tick", conn=c) as (cur, _):
                cur.execute("insert into packing_tick (id) values (%s)", (tick,))
        with self.assertRaises(packing_checklist.MissingSchema):
            self.store.packing_checklist("matt", "home")
        with self.assertRaises(packing_checklist.MissingSchema):
            self.store.packing_checklist_put("user2", "user2", 0, checklist("user2/casual/second"))
        migrate.apply(dbname=self.dbname)
        for profile, space in (("matt", "home"), ("user1", "home"), ("user2", "user2")):
            self.assertEqual(self.store.packing_checklist(profile, space), {"revision": 0, "checklist": None})
        with self.connect("ro") as c:
            self.assertEqual(c.execute("select id from packing_tick").fetchall(), [(tick,)])
        saved = self.store.packing_checklist_put("user2", "user2", 0, checklist("user2/casual/second"))
        self.assertEqual(saved["revision"], 1)
