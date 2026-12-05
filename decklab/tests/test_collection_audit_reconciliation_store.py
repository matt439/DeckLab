"""A storage reconciliation saves the selected holding changes and original count together."""
import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from decklab.db import conn as db
from decklab.lib import inventory
from decklab.lib.inventory import files, paths, rules
from decklab.lib.inventory.files import FileInventory
from decklab.lib.state import Actor, Conflict, Invalid, collection_audits, pg, pg_collection_audits
from decklab.lib.state.memory import MemoryStore
from decklab.tests import db_support


SPACE = "user2"
SECTION = "storage-box"
ACTOR = Actor("test", "Test", source="cli")
MESSAGE = "Reconcile storage count"
CARD = {"name": "Savannah Lions", "set": "dmr", "collector_number": "23", "finish": "nonfoil"}
OBSERVED = {"digest": "b" * 64, "expected": 4, "observed": 3, "missing": 1, "surplus": 0, "extra": 0,
            "mismatch_rows": 1, "differences": [{**CARD, "key": "dmr|23|nonfoil", "expected": 4, "observed": 3}]}
UNIDENTIFIED = {"key": "unidentified", "name": "Unidentified copies", "set": "", "collector_number": "",
                "finish": "", "expected": 0, "observed": 3, "choice": "current"}


def choice(value):
    return {**OBSERVED, "differences": [{**OBSERVED["differences"][0], "choice": value}]}


def reduce_loose_copy(snapshot, _setup, _previous):
    # One copy is held outside this section. A physical count of three leaves four owned.
    row, = snapshot.collection(SPACE).rows
    return choice("scanned"), snapshot.with_collection(SPACE, [{**row.as_dict(), "quantity": str(row.qty - 1)}])


class ReconciliationFileStoreTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / paths.collection(SPACE)
        path.parent.mkdir(parents=True)
        path.write_text(",".join(rules.FIELDS) + "\nSavannah Lions,dmr,23,nonfoil,5,NM,en,check\n", encoding="utf-8")
        self.backend = FileInventory(root)
        self.enterContext(inventory.use(self.backend))
        self.store = MemoryStore()

    def save(self, review, revision=0, *, resolve_saved=False):
        return self.store.collection_audit_record(SPACE, SECTION, revision, review, ACTOR, MESSAGE,
                                                  reconcile=True, resolve_saved=resolve_saved)

    def test_review_reads_inventory_under_claim_and_retry_cannot_apply_a_second_delta(self):
        def attempt_lock():
            if not self.backend._lock.acquire(blocking=False):
                return False
            self.backend._lock.release()
            return True

        def review(snapshot, setup, previous):
            self.assertIsNone(previous)
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertFalse(pool.submit(attempt_lock).result(timeout=5))
            return reduce_loose_copy(snapshot, setup, previous)

        saved = self.save(review)
        self.assertEqual(saved["differences"], choice("scanned")["differences"])
        self.assertEqual(self.store.changes()[-1]["reason"], collection_audits.RECONCILIATION_REASON)
        self.assertEqual(saved["revision"], 1)
        with self.assertRaises(Conflict):
            self.save(reduce_loose_copy)
        row, = self.backend.load().collection(SPACE).rows
        self.assertEqual((row.qty, row.condition, row.language, row.notes), (4, "NM", "en", "check"))
        self.assertEqual(self.store.collection_audits(SPACE)["sections"][SECTION], saved)

    def test_invalid_choice_and_out_of_space_change_leave_files_and_evidence_untouched(self):
        def change_other_space(snapshot, _setup, _previous):
            return choice("scanned"), snapshot.with_collection("home", [{**CARD, "quantity": "1"}])

        def invalid_choice(snapshot, setup, previous):
            _, changed = reduce_loose_copy(snapshot, setup, previous)
            return choice("later"), changed

        for review in (invalid_choice, change_other_space):
            with self.subTest(review=review.__name__), self.assertRaises(Invalid):
                self.save(review)
            self.assertEqual(self.store.collection_audits(SPACE)["sections"], {})
            self.assertEqual(self.backend.load().collection(SPACE).rows[0].qty, 5)
            self.assertFalse(self.backend.load().collection("home").rows)

    def test_recorded_observation_can_be_resolved_while_preserving_original_counts(self):
        historical = copy.deepcopy(OBSERVED)
        del historical["differences"][0]["key"]
        original = self.store.collection_audit_record(SPACE, SECTION, 0, lambda *_: historical, ACTOR, "Count section")

        def keep(snapshot, _setup, previous):
            self.assertEqual(previous, original)
            return choice("current"), snapshot

        def tamper(snapshot, setup, previous):
            summary, changed = reduce_loose_copy(snapshot, setup, previous)
            # Internally consistent replacement evidence must still match the saved count.
            summary.update(observed=2, missing=2)
            summary["differences"][0]["observed"] = 2
            return summary, changed

        with self.assertRaises(Invalid):
            self.save(tamper, revision=1, resolve_saved=True)
        self.assertEqual(self.store.collection_audits(SPACE)["sections"][SECTION], original)
        saved = self.save(keep, revision=1, resolve_saved=True)
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["audited_at"], original["audited_at"])
        self.assertEqual((saved["expected"], saved["observed"], saved["differences"]), (4, 3, choice("current")["differences"]))
        self.assertEqual(self.backend.load().collection(SPACE).rows[0].qty, 5)

    def test_second_file_failure_restores_first_and_leaves_previous_evidence(self):
        original = self.store.collection_audit_record(SPACE, SECTION, 0, lambda *_: copy.deepcopy(OBSERVED),
                                                      ACTOR, "Count section")
        snapshot = self.backend.load()
        before_bytes = (self.backend.root / paths.collection(SPACE)).read_bytes()

        def review(snapshot, setup, previous):
            summary, changed = reduce_loose_copy(snapshot, setup, previous)
            return summary, changed.with_locations(SPACE, {("dmr", "23", "nonfoil"): "Card box"})

        write = files.atomic_write
        saved = []

        def write_until_second(path, data):
            saved.append(path.name)
            if len(saved) == 2:
                raise OSError("Storage write failed")
            return write(path, data)

        with patch.object(files, "atomic_write", side_effect=write_until_second), self.assertRaises(OSError):
            self.save(review, revision=1, resolve_saved=True)
        self.assertEqual(saved, ["collection.csv", "locations.csv", "collection.csv"])
        self.assertEqual((self.backend.root / paths.collection(SPACE)).read_bytes(), before_bytes)
        self.assertEqual(self.backend.load().revision, snapshot.revision)
        self.assertEqual(self.store.collection_audits(SPACE)["sections"][SECTION], original)

    def test_legacy_differences_have_no_implicit_decision(self):
        collection_audits.validate(OBSERVED)
        for value in ("current", "scanned"):
            collection_audits.validate(choice(value))
        for value in (None, "", "4", True):
            with self.subTest(value=value), self.assertRaises(Invalid):
                collection_audits.validate(choice(value))

    def test_unidentified_decision_must_explain_the_remaining_extra_count(self):
        named = {**CARD, "key": "dmr|23|foil", "finish": "foil", "expected": 0, "observed": 2}
        rows = [*OBSERVED["differences"], named]
        summary = {**OBSERVED, "observed": 8, "extra": 5, "mismatch_rows": 3, "differences": [*rows, UNIDENTIFIED]}
        collection_audits.validate(summary)
        self.assertEqual(collection_audits.identified_extra(summary["differences"]), 2)
        for replacement in ([{**UNIDENTIFIED, "choice": "scanned"}], [{**UNIDENTIFIED, "observed": 5}],
                            [{**UNIDENTIFIED, "observed": 2}], [UNIDENTIFIED, UNIDENTIFIED]):
            with self.subTest(replacement=replacement), self.assertRaises(Invalid):
                collection_audits.validate({**summary, "differences": [*rows, *replacement],
                                            "mismatch_rows": len(rows) + len(replacement)})
        # The named foil copies account for all extras. An unidentified row has no place here.
        with self.assertRaises(Invalid):
            collection_audits.validate({**summary, "observed": 5, "extra": 2})

    def test_resolving_historical_unknown_extras_retains_original_differences_and_extra(self):
        historical = copy.deepcopy(OBSERVED)
        del historical["differences"][0]["key"]
        historical.update(observed=6, extra=3)
        original = self.store.collection_audit_record(SPACE, SECTION, 0, lambda *_: historical, ACTOR, "Count section")

        def resolve(snapshot, _setup, previous):
            self.assertEqual(previous, original)
            return {**historical, "mismatch_rows": 2, "differences": [
                {**historical["differences"][0], "key": "dmr|23|nonfoil", "choice": "current"},
                dict(UNIDENTIFIED)]}, snapshot

        saved = self.save(resolve, revision=1, resolve_saved=True)
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["audited_at"], original["audited_at"])
        self.assertEqual({key: saved[key] for key in ("expected", "observed", "missing", "surplus", "extra")},
                         {key: original[key] for key in ("expected", "observed", "missing", "surplus", "extra")})
        before_row, = original["differences"]
        first, unknown = saved["differences"]
        self.assertEqual(first, {**before_row, "key": "dmr|23|nonfoil", "choice": "current"})
        self.assertEqual(unknown, UNIDENTIFIED)
        self.assertEqual(self.backend.load().collection(SPACE).rows[0].qty, 5)


class ReconciliationDbTests(db_support.DbTestCase):
    def setUp(self):
        db_support.reset(self.dbname, db_support.STATE_TABLES + db_support.INVENTORY_TABLES)
        db_support.seed_membership(self.dbname)
        self.store = pg.PgStore(dbname=self.dbname, breaker=pg.Breaker())
        with self.connect("owner") as c, db.change("test", "test", "Prepare audit", conn=c) as (cur, _):
            cur.execute("insert into inventory_revision (revision) values (1)")
            cur.execute("insert into collection_card (space_id, set_code, collector_number, finish, name, quantity) "
                        "values (%s, 'dmr', '23', 'nonfoil', 'Savannah Lions', 5)", (SPACE,))

    def save(self, review):
        return self.store.collection_audit_record(SPACE, SECTION, 0, review, ACTOR, MESSAGE, reconcile=True)

    def test_inventory_is_exclusively_locked_and_audited_in_same_change_as_decisions(self):
        def review(snapshot, storage, previous):
            with self.connect("app") as contender:
                shared = contender.execute("select pg_try_advisory_xact_lock_shared(hashtext('inventory'))").fetchone()
                self.assertEqual(shared, (False,))
            return reduce_loose_copy(snapshot, storage, previous)

        saved = self.save(review)
        self.assertEqual(saved, self.store.collection_audits(SPACE)["sections"][SECTION])
        with self.assertRaises(Conflict):
            self.save(review)
        with self.connect("ro") as c:
            self.assertEqual(c.execute("select quantity from collection_card where space_id = %s", (SPACE,)).fetchone(), (4,))
            self.assertEqual(c.execute("select revision from inventory_revision").fetchone(), (2,))
            changed = c.execute("select sr.change_set_id, sr.table_name from audit.row_change sr "
                                "join audit.change_set sc on sc.id = sr.change_set_id where sc.message = %s "
                                "and sr.table_name in ('collection_card', 'collection_section_audit')", (MESSAGE,)).fetchall()
            self.assertCountEqual([table for _, table in changed], ["collection_card", "collection_section_audit"])
            self.assertEqual(len({change_id for change_id, _ in changed}), 1)
            change_id = changed[0][0]
            self.assertEqual(c.execute("select reason from audit.change_set where id = %s", (change_id,)).fetchone(),
                             (collection_audits.RECONCILIATION_REASON,))

    def test_failed_evidence_readback_rolls_back_inventory_revision_and_audit(self):
        with patch.object(pg_collection_audits, "_record", side_effect=Invalid("Bad evidence")), self.assertRaises(Invalid):
            self.save(reduce_loose_copy)
        self.assertEqual(self.store.collection_audits(SPACE)["sections"], {})
        with self.connect("ro") as c:
            self.assertEqual(c.execute("select quantity from collection_card where space_id = %s", (SPACE,)).fetchone(), (5,))
            self.assertEqual(c.execute("select revision from inventory_revision").fetchone(), (1,))
            self.assertEqual(c.execute("select count(*) from audit.change_set where message = %s", (MESSAGE,)).fetchone(), (0,))
