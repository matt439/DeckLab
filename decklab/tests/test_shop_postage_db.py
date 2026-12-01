"""Earlier postage settings remain covered by exports, backups and the nightly database check.

A database integration test: it skips under the default fixture guards (scripts/test_fixtures.py).
"""
import csv
import io
import json
import shutil
import tempfile
from pathlib import Path

from decklab.db import backup, check, conn as db, export
from decklab.tests import db_support

SAVED = {"v": 1, "shops": {"mtgmate": {"postage_aud": "8.50", "free_over_aud": "100.00"}}}


class ShopPostageDbTests(db_support.DbTestCase):

    def setUp(self):
        db_support.reset(self.dbname)

    def invariant(self):
        with self.connect("ro") as c:
            return check._shop_postage(c)()

    def seed_saved(self, content):
        from psycopg.types.json import Jsonb
        with self.connect("owner") as c:
            with db.change("test", "test", "Seed historical postage settings", conn=c) as (cur, _):
                cur.execute("insert into shop_postage(id, revision, content) values (true, 1, %s)", (Jsonb(content),))

    def test_export_and_backup_digest_cover_the_record(self):
        self.seed_saved(SAVED)
        folder = Path(tempfile.mkdtemp(prefix="decklab-postage-export-"))
        self.addCleanup(shutil.rmtree, folder)
        export.write_tables(folder, dbname=self.dbname)
        row, = list(csv.DictReader(io.StringIO((folder / "tables/public.shop_postage.csv").read_text(encoding="utf-8"))))
        self.assertEqual((row["id"], row["revision"], json.loads(row["content"])), ("true", "1", SAVED))
        with self.connect("ro") as c:
            self.assertEqual(backup.count_rows(c)["public.shop_postage"], 1)

    def test_invariant_rejects_a_record_not_in_its_saved_form(self):
        self.seed_saved({"v": 1, "shops": {"mtgmate": {"postage_aud": "8.5"}}})
        ok, warning, detail = self.invariant()
        self.assertFalse(ok)
        self.assertIn("complete saved form", detail)
