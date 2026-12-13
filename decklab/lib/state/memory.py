"""The in-memory store: the same interface and rules as pg.PgStore, kept in dicts, for the tests
(test_api's Sandbox installs one per test) and anything else that runs without PostgreSQL.

It keeps an audit trail too: one change set per write that changes something, each with rows
shaped exactly as audit.row_change records them (to_jsonb of the table rows of migration 0003:
wishlist_entry's set_code and collector_number None for no printing, and so on), so the
Activity page's filtering can be tested without a database. tests/test_state_contract.py runs
the same tests on both stores, including that the same writes give the same activity().

One lock makes it thread-safe. Set `down = True` to make every call raise state.Unavailable,
as PgStore does with PostgreSQL stopped (settings_cached() and simulation_mode_cached() still
answer, with what's saved: the last good values PgStore would keep).
"""
import copy
import json
import threading
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone

from . import Conflict, Invalid, Unavailable, rules, visibility

DOWN_MESSAGE = "the database isn't reachable (MemoryStore.down is set)"


def _copy(value):
    return copy.deepcopy(value)


def _jsonb(value):
    """value as jsonb would give it back (tuples as lists and so on)."""
    return json.loads(json.dumps(value, ensure_ascii=False))


@contextmanager
def _field_capture(locked, deck_id):
    """Keep body failures intact; never relay a provider's private diagnostics."""
    body_error = None
    try:
        with locked(deck_id) as capture:
            try:
                yield capture
            except BaseException as error:
                body_error = error
                raise
    except BaseException as error:
        if error is body_error or not isinstance(error, Exception):
            raise
        from .field_policy_source import UNAVAILABLE
        raise Unavailable(UNAVAILABLE) from None


def _entry_row(profile_id, position, entry):
    return {"profile_id": profile_id, "position": position, "name": entry["name"],
            "set_code": entry["set"] or None, "collector_number": entry["number"] or None,
            "notes": entry["notes"], "source": entry["source"]}


def _entry(row):
    return {"name": row["name"], "set": row["set_code"] or "", "number": row["collector_number"] or "",
            "notes": row["notes"], "source": row["source"]}


class MemoryStore:
    """The state store in memory (see the module docstring, and decklab.lib.state for the
    interface; pg.PgStore's docstrings say what each method does).

    mode: the simulations mode it starts with ("everyone" by default, which the tests want so
    any profile may start runs), set without a change set and by nobody (by and since None);
    None starts with none set, so the real default applies. field_source is an
    explicit fixture provider: locked(deck_id) yields a fresh raw deck capture
    while retaining its identity lock through a field-policy write. No provider
    ever falls back to configured inventory. drafts_missing starts it as a database without
    migrations 0018 and 0019 (deck_drafts_ready False): every draft call raises deck_drafts.MissingSchema."""

    def __init__(self, mode="everyone", *, field_source=None, drafts_missing=False):
        self._lock = threading.RLock()
        self.down = False
        self._wishlists = {}        # profile id -> [wishlist_entry rows] in position order
        self._checklists = {}       # (profile id, optional deck id) -> private working checklist and revision
        self._packing_checklists = {}  # (profile id, space id) -> private packing progress and revision
        self._settings = {}         # profile id -> {key: value}
        self._mode = None           # the simulation_mode row, or None
        self._seeded_mode = None    # MemoryStore(mode=...)'s, shown until a write replaces it
        self._play = {}             # (kind, id) -> play_record row
        self._packing = set()       # checked physical-task hashes, shared by the home
        self._commander_night = None  # singleton row, kept with a revision when notes are cleared
        self._pricing = None        # singleton row of the price settings (E11-S53), or None
        self.pricing_ready = True   # False: as before migration 0022
        self._space_storage = {}    # space id -> space_storage row (E8-S25)
        self.space_storage_ready = True   # False: as before migration 0028
        self._collection_audits = {}  # space id -> latest audit records by section id
        self.collection_audits_ready = True
        self._field_policies = {}   # format -> audited {format, revision, content: {v, rules}} row
        self._field_source = field_source
        self._deck_drafts = {}      # (profile, deck, version) -> deck_draft row (not audited, never batched)
        self._new_deck_drafts = {}  # (profile, space, source) -> new_deck_draft row, the same
        self.deck_drafts_ready = not drafts_missing   # False: as before migration 0018
        self._visibility = {}       # (owner, thing) -> Public row; no row means Private
        self._visibility_last = {}
        self._visibility_when = None
        self._clock = time.monotonic
        self._changes = []          # the audit trail, oldest first
        self._original_kit_notes = {}  # fixture copies of the notes archived by migration 0033
        self._batch = None          # the open batch()'s rows, or None
        if mode is not None:
            self._seeded_mode = {"mode": rules.mode(mode), "by": None, "by_id": None, "since": None}

    # ------------------------------------------------------------------ plumbing

    def reachable(self):
        return not self.down

    def _check(self):
        if self.down:
            raise Unavailable(DOWN_MESSAGE)

    def _log(self, actor, message, reason, rows):
        """Record one change set (rows: [(table, op, key columns, before, after)]), or add the
        rows to the open batch's."""
        actor_id, message, reason = rules.check_write(actor, message, reason)
        out = []
        for table, op, key_columns, before, after in rows:
            record = after if after is not None else before
            out.append({"table": table, "op": op, "key": {k: record[k] for k in key_columns},
                        "before": _copy(before), "after": _copy(after)})
        if self._batch is not None:
            self._batch.extend(out)
        else:
            self._append(actor, actor_id, message, reason, out)

    def _append(self, actor, actor_id, message, reason, rows):
        self._changes.append({"id": len(self._changes) + 1, "at": datetime.now(timezone.utc).isoformat(),
                              "actor": actor_id, "source": actor.source, "via": actor.via,
                              "message": message, "reason": reason, "rows": rows})

    @contextmanager
    def batch(self, actor, message, reason=None):
        """PgStore.batch(): one change set for every write in the with block, all kept or (when
        it raises) all undone; none when nothing changed. The store's lock is held throughout,
        so other threads wait."""
        actor_id, message, reason = rules.check_write(actor, message, reason)
        with self._lock:
            self._check()
            if self._batch is not None:
                raise ValueError("a batch is already open in this thread (batches don't nest)")
            saved = _copy((self._wishlists, self._settings, self._mode, self._seeded_mode, self._play,
                           self._packing, self._commander_night, self._pricing, self._space_storage, self._field_policies, self._visibility,
                           self._visibility_last, self._visibility_when))
            self._batch = rows = []
            try:
                yield self
            except BaseException:
                (self._wishlists, self._settings, self._mode, self._seeded_mode, self._play,
                 self._packing, self._commander_night, self._pricing, self._space_storage, self._field_policies, self._visibility,
                 self._visibility_last, self._visibility_when) = saved
                raise
            finally:
                self._batch = None
            if rows:
                self._append(actor, actor_id, message, reason, rows)

    def checklist(self, profile_id, *, deck_id=None):
        from . import upgrade_checklist
        key = upgrade_checklist.key(profile_id, deck_id)
        with self._lock:
            self._check()
            return _copy(self._checklists.get(key, upgrade_checklist.empty()))

    def checklist_put(self, profile_id, title, rows, expect, *, deck_id=None):
        from . import upgrade_checklist
        key = upgrade_checklist.key(profile_id, deck_id)
        title, rows = upgrade_checklist.normalize(title, rows, expect)
        with self._lock:
            self._check()
            if self._batch is not None:
                raise Invalid("Save the checklist separately from an inventory or deck change.")
            before = self._checklists.get(key, upgrade_checklist.empty())
            after = upgrade_checklist.transition(before, title, rows, expect)
            if after is not before:
                self._checklists[key] = after
            return _copy(after)

    # ------------------------------------------------------------------ wishlists

    def seed_wishlist(self, profile_id, entries):
        """Replace the profile's wishlist with entries (checked like added ones, names unique by
        casefold), without a change set: a test's starting data."""
        pid = rules.profile_id(profile_id)
        checked = [rules.entry(e) for e in entries]
        if len({e["name"].casefold() for e in checked}) != len(checked):
            raise Invalid("card names must be unique")
        if len(checked) > rules.MAX_ENTRIES:
            raise Invalid(rules.FULL_MESSAGE)
        with self._lock:
            self._wishlists[pid] = [_entry_row(pid, i, e) for i, e in enumerate(checked)]

    def _entries(self, pid):
        return [_entry(row) for row in self._wishlists.get(pid, [])]

    def wishlist(self, profile_id):
        pid = rules.profile_id(profile_id)
        with self._lock:
            self._check()
            return self._entries(pid)

    def wishlist_add(self, profile_id, entry, actor, message, *, at=None, allow_orphan=False):
        pid = rules.profile_id(profile_id)
        new = rules.entry(entry)
        rules.check_write(actor, message)
        rules.wishlist_orphan(allow_orphan, actor)
        rules.insert_slot([], at)           # at's form, before anything is read
        with self._lock:
            self._check()
            rows = self._wishlists.setdefault(pid, [])
            if rules.add_plan(self._entries(pid), new) == "exists":
                return False, self._entries(pid)
            position, moves = rules.insert_slot([r["position"] for r in rows], at)
            changes = []
            for old, moved in moves:
                i = next(i for i, r in enumerate(rows) if r["position"] == old)
                before = rows[i]
                rows[i] = dict(before, position=moved)
                changes.append(("wishlist_entry", "UPDATE", ("profile_id", "position"), before, rows[i]))
            row = _entry_row(pid, position, new)
            rows.append(row)
            rows.sort(key=lambda r: r["position"])
            changes.append(("wishlist_entry", "INSERT", ("profile_id", "position"), None, row))
            self._log(actor, message, None, changes)
            return True, self._entries(pid)

    def wishlist_remove(self, profile_id, name, actor, message, reason=None, *, allow_orphan=False, expect=None):
        pid = rules.profile_id(profile_id)
        rules.check_write(actor, message, reason)
        rules.wishlist_orphan(allow_orphan, actor)
        with self._lock:
            self._check()
            rows = self._wishlists.get(pid, [])
            entries = self._entries(pid)
            i = rules.find(entries, name)
            rules.check_wishlist_expect(entries[i] if i is not None else None, expect)
            if i is None:
                return False, entries
            row = rows.pop(i)
            self._log(actor, message, reason, [("wishlist_entry", "DELETE", ("profile_id", "position"), row, None)])
            return True, self._entries(pid)

    def wishlist_set(self, profile_id, name, actor, message, *, notes=None, source=None, set=None,
                     number=None, allow_orphan=False, expect=None):
        pid = rules.profile_id(profile_id)
        rules.check_write(actor, message)
        rules.wishlist_orphan(allow_orphan, actor)
        with self._lock:
            self._check()
            rows = self._wishlists.get(pid, [])
            entries = self._entries(pid)
            i = rules.find(entries, name)
            rules.check_wishlist_expect(entries[i] if i is not None else None, expect)
            if i is None:
                raise Invalid(f"{name} isn't on the wishlist")
            new = rules.edited(entries[i], notes=notes, source=source, set=set, number=number)
            if new == entries[i]:
                return False, entries
            before = rows[i]
            rows[i] = _entry_row(pid, before["position"], dict(new, name=before["name"]))
            self._log(actor, message, None, [("wishlist_entry", "UPDATE", ("profile_id", "position"),
                                              before, rows[i])])
            return True, self._entries(pid)

    # ------------------------------------------------------------------ settings

    def settings(self, profile_id):
        pid = rules.profile_id(profile_id)
        with self._lock:
            self._check()
            return dict(sorted(self._settings.get(pid, {}).items()))

    def settings_cached(self, profile_id):
        pid = rules.profile_id(profile_id)
        with self._lock:
            return dict(sorted(self._settings.get(pid, {}).items()))

    def settings_put(self, profile_id, values, actor, message):
        pid = rules.profile_id(profile_id)
        values = rules.setting_values(values)
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            saved = dict(self._settings.get(pid, {}))
            rows = []
            for key, value in values.items():
                row = {"profile_id": pid, "key": key}
                if value is None:
                    if key in saved:
                        rows.append(("profile_setting", "DELETE", ("profile_id", "key"),
                                     dict(row, value=saved.pop(key)), None))
                elif key not in saved:
                    saved[key] = value
                    rows.append(("profile_setting", "INSERT", ("profile_id", "key"), None, dict(row, value=value)))
                elif saved[key] != value:
                    rows.append(("profile_setting", "UPDATE", ("profile_id", "key"),
                                 dict(row, value=saved[key]), dict(row, value=value)))
                    saved[key] = value
            if rows:
                self._settings[pid] = saved
                self._log(actor, message, None, rows)
            return dict(sorted(saved.items()))

    def packing_checklist(self, profile, space):
        from . import packing_checklist
        with self._lock:
            self._check()
            return copy.deepcopy(self._packing_checklists.get((profile, space), packing_checklist.record()))

    def packing_checklist_put(self, profile, space, expect, content):
        from . import packing_checklist
        with self._lock:
            if self._batch is not None:
                raise Invalid(packing_checklist.INDEPENDENT)
            before = self.packing_checklist(profile, space)
            after = packing_checklist.transition(before, expect, content)
            if after is not before:
                self._packing_checklists[profile, space] = copy.deepcopy(after)
            return after

    # ------------------------------------------------------------------ historical shared packing progress

    def packing_ticks(self, ids):
        ids = rules.packing_ids(ids)
        with self._lock:
            self._check()
            return [key for key in ids if key in self._packing]

    def packing_activity(self, ids):
        """Latest recorded packing change in this scope, including cleared checks; no presence heartbeat."""
        ids = rules.packing_ids(ids)
        if not ids:
            return None
        wanted = set(ids)
        with self._lock:
            self._check()
            for change in reversed(self._changes):
                checks = sum(row["table"] == "packing_tick" and row["key"].get("id") in wanted
                             for row in change["rows"])
                if checks:
                    return {"actor": change["actor"], "at": change["at"], "checks": checks}
            return None

    def packing_ticks_put(self, changes, actor, message, *, ids=None):
        changes = rules.packing_changes(changes)
        ids = rules.packing_ids(list(changes) if ids is None else ids)
        if not set(changes) <= set(ids):
            raise Invalid("Packing changes must name tasks in the requested scope")
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            rows = []
            for key, done in changes.items():
                if done and key not in self._packing:
                    self._packing.add(key)
                    rows.append(("packing_tick", "INSERT", ("id",), None, {"id": key}))
                elif not done and key in self._packing:
                    self._packing.remove(key)
                    rows.append(("packing_tick", "DELETE", ("id",), {"id": key}, None))
            if rows:
                self._log(actor, message, None, rows)
            return [key for key in ids if key in self._packing]

    # ------------------------------------------------------------------ editor drafts kept for later

    def _drafts(self):
        self._check()
        if not self.deck_drafts_ready:
            from .deck_drafts import MIGRATE, MissingSchema
            raise MissingSchema(MIGRATE)

    def deck_draft(self, profile_id, deck_id, version):
        """PgStore.deck_draft(): the draft as deck_drafts.view gives it."""
        from . import deck_drafts
        return self._draft_get(self._deck_drafts, deck_drafts.key(profile_id, deck_id, version))

    def deck_draft_put(self, profile_id, deck_id, version, content, expected_revision, *, device=""):
        """PgStore.deck_draft_put(): save or discard after the revision check, with no change set."""
        from . import deck_drafts
        return self._draft_put(self._deck_drafts, deck_drafts.key(profile_id, deck_id, version), content,
                               expected_revision, device)

    def new_deck_draft(self, profile_id, space_id, source):
        """PgStore.new_deck_draft(): a new deck's draft, as deck_draft."""
        from . import deck_drafts
        return self._draft_get(self._new_deck_drafts, deck_drafts.new_key(profile_id, space_id, source))

    def new_deck_draft_put(self, profile_id, space_id, source, content, expected_revision, *, device=""):
        """PgStore.new_deck_draft_put(): as deck_draft_put."""
        from . import deck_drafts
        return self._draft_put(self._new_deck_drafts, deck_drafts.new_key(profile_id, space_id, source), content,
                               expected_revision, device)

    def _draft_get(self, table, key):
        from . import deck_drafts
        with self._lock:
            self._drafts()
            return deck_drafts.view(table.get(key))

    def _draft_put(self, table, key, content, expected_revision, device):
        from . import deck_drafts
        content = deck_drafts.content(content)
        expected = deck_drafts.expectation(expected_revision)
        device = deck_drafts.device(device)
        with self._lock:
            if self._batch is not None:
                raise Invalid(deck_drafts.INDEPENDENT)
            self._drafts()
            before = table.get(key)
            after = deck_drafts.transition(before, expected, content, device, deck_drafts.stamp())
            if after is None:
                return deck_drafts.view(before)
            table[key] = _jsonb(after)
            return deck_drafts.view(table[key])

    # ------------------------------------------------------------------ the household's Commander night

    def commander_night(self):
        """The optional household note and its revision, including a cleared tombstone."""
        with self._lock:
            self._check()
            row = self._commander_night
            return {"revision": row["revision"], "night": _copy(row["content"])} if row else {"revision": 0, "night": None}

    def commander_night_put(self, night, expected_revision, actor, message, *, reason=None):
        from . import commander_night as notes
        night, expected_revision = notes.normalize(night), notes.expectation(expected_revision)
        if night is None:
            reason = notes.clear_reason(reason)
        rules.check_write(actor, message, reason)
        with self._lock:
            self._check()
            before = self._commander_night
            revision = before["revision"] if before else 0
            if revision != expected_revision:
                raise Conflict(notes.CHANGED)
            if (before["content"] if before else None) == night:
                return self.commander_night()
            after = {"id": True, "revision": revision + 1, "content": _copy(night)}
            self._commander_night = after
            self._log(actor, message, reason, [("commander_night", "UPDATE" if before else "INSERT",
                                               ("id",), before, after)])
            return self.commander_night()

    # ------------------------------------------------------------------ the price settings (E11-S53)

    def pricing_setting(self, *, fresh=False):
        from . import pricing as rules_pricing
        with self._lock:
            self._check()
            if not self.pricing_ready:
                raise Unavailable(rules_pricing.MIGRATE)
            row = self._pricing
            view = ({"revision": row["revision"], "pricing": _copy(row["content"])} if row
                    else {"revision": 0, "pricing": dict(rules_pricing.EMPTY)})
            self._pricing_last = _copy(view)
            return view

    def pricing_setting_cached(self):
        """The view as last read or written, or None: never raises (PgStore's twin)."""
        return _copy(getattr(self, "_pricing_last", None))

    def pricing_setting_put(self, pricing, expected_revision, actor, message):
        from . import pricing as rules_pricing
        pricing = rules_pricing.normalize(pricing)
        expected_revision = rules_pricing.expectation(expected_revision)
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            if not self.pricing_ready:
                raise Unavailable(rules_pricing.MIGRATE)
            before = self._pricing
            if (before["revision"] if before else 0) != expected_revision:
                raise Conflict(rules_pricing.CHANGED)
            if (before["content"] if before else rules_pricing.EMPTY) == pricing:
                return self.pricing_setting()
            after = {"id": True, "revision": expected_revision + 1, "content": _copy(pricing)}
            self._pricing = after
            self._log(actor, message, None, [("pricing_setting", "UPDATE" if before else "INSERT", ("id",), before, after)])
            return self.pricing_setting()

    # ------------------------------------------------------------------ a space's storage (E8-S25)

    def space_storage(self, space):
        from . import space_storage as rules_storage
        space = rules_storage.space_id(space)
        with self._lock:
            self._check()
            if not self.space_storage_ready:
                return {"space": space, "revision": 0, "storage": None, "ready": False}
            row = self._space_storage.get(space)
            return {"space": space, "revision": row["revision"] if row else 0,
                    "storage": _copy(row["content"]) if row else None, "ready": True}

    def space_storage_put(self, space, storage, expected_revision, actor, message):
        from . import space_storage as rules_storage
        space = rules_storage.space_id(space)
        storage = rules_storage.normalize(storage)
        expected_revision = rules_storage.expectation(expected_revision)
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            if not self.space_storage_ready:
                raise Unavailable(rules_storage.MIGRATE)
            before = self._space_storage.get(space)
            if (before["revision"] if before else 0) != expected_revision:
                raise Conflict(rules_storage.CHANGED)
            if before and before["content"] == storage:
                return self.space_storage(space)
            after = {"space_id": space, "revision": expected_revision + 1, "content": _jsonb(storage)}
            self._space_storage[space] = after
            self._log(actor, message, None, [("space_storage", "UPDATE" if before else "INSERT", ("space_id",),
                                              before, after)])
            return self.space_storage(space)

    def collection_audits(self, space):
        from .space_storage import space_id
        space = space_id(space)
        with self._lock:
            self._check()
            sections = self._collection_audits.get(space, {}) if self.collection_audits_ready else {}
            return {"ready": self.collection_audits_ready,
                    "sections": {key: self._collection_audit_view(row) for key, row in sections.items()}}

    def collection_audit_record(self, space, section_id, expected_revision, review, actor, message,
                                *, reconcile=False, resolve_saved=False):
        from contextlib import ExitStack
        from decklab.lib import inventory, storage_setting
        from . import collection_audits as audit, space_storage

        space = space_storage.space_id(space)
        section_id = audit.section_key(section_id)
        expected_revision = audit.expectation(expected_revision)
        _, message, _ = rules.check_write(actor, message)
        if resolve_saved and not reconcile:
            raise Invalid(audit.INVALID)
        with self._lock, ExitStack() as stack:
            self._check()
            if self._batch is not None:
                raise Invalid(audit.INDEPENDENT)
            if not self.collection_audits_ready:
                raise audit.MissingSchema(audit.MIGRATE)
            before = self._collection_audits.get(space, {}).get(section_id)
            if (before["revision"] if before else 0) != expected_revision or (resolve_saved and not before):
                raise Conflict(audit.CHANGED)
            storage = storage_setting._view(space, self.space_storage(space), seed=False)
            backend = inventory.backend()
            if reconcile:
                previous = self._collection_audit_view(before) if before else None
                def reviewed(snapshot):
                    return audit.reconcile_inventory(space, snapshot, storage, previous, review, resolve_saved=resolve_saved)

                summary = stack.enter_context(backend.audit_holdings(reviewed, message))
            else:
                summary = review(backend.load(), storage)
                audit.validate(summary)
            audited_at = before["audited_at"] if resolve_saved else datetime.now(timezone.utc).isoformat()
            after = {"space_id": space, "section_id": section_id, "revision": expected_revision + 1,
                     "audited_at": audited_at, **_copy(summary)}
            reason = audit.RECONCILIATION_REASON if reconcile else None
            self._log(actor, message, reason, [("collection_section_audit", "UPDATE" if before else "INSERT",
                                               ("space_id", "section_id"), before, after)])
            self._collection_audits.setdefault(space, {})[section_id] = after
            return self._collection_audit_view(after)

    def collection_audit_delete(self, space, section_id, expected_revision, actor, message):
        from . import collection_audits as audit, space_storage

        space = space_storage.space_id(space)
        section_id = audit.section_key(section_id)
        expected_revision = audit.expectation(expected_revision)
        _, message, _ = rules.check_write(actor, message)
        with self._lock:
            self._check()
            if self._batch is not None:
                raise Invalid(audit.INDEPENDENT)
            if not self.collection_audits_ready:
                raise audit.MissingSchema(audit.MIGRATE)
            sections = self._collection_audits.get(space, {})
            before = sections.get(section_id)
            if before is None or before["revision"] != expected_revision:
                raise Conflict(audit.CHANGED)
            self._log(actor, message, None, [("collection_section_audit", "DELETE", ("space_id", "section_id"),
                                              before, None)])
            del sections[section_id]
            if not sections:
                self._collection_audits.pop(space, None)
            return self._collection_audit_view(before)

    @staticmethod
    def _collection_audit_view(row):
        return _copy({key: value for key, value in row.items() if key != "space_id"})

    # ------------------------------------------------------------------ HOME field policy

    def field_policy(self, fmt):
        """A detached canonical format policy; this explicit memory backend starts empty.

        Stored corruption is unavailable, never a successful-looking empty
        policy or a silent repair. Reads need no identity provider.
        """
        from . import field_policy as policy, field_policy_source as source
        initial = policy.empty(fmt)
        with self._lock:
            self._check()
            if fmt not in self._field_policies:
                return initial
            row = self._field_policies[fmt]
            try:
                if (type(row) is not dict or row.keys() != {"format", "revision", "content"}
                        or type(row["format"]) is not str or row["format"] != fmt
                        or type(row["revision"]) is not int or row["revision"] < 1
                        or type(row["content"]) is not dict or row["content"].keys() != {"v", "rules"}):
                    raise Invalid(policy.INVALID)
                raw = {"format": fmt, "revision": row["revision"], **row["content"]}
                checked = policy.normalize(raw)
                if checked != raw:
                    raise Invalid(policy.INVALID)
            except Invalid:
                raise Unavailable(source.UNAVAILABLE) from None
            return checked

    def field_policy_apply(self, fmt, expected_revision, expected_proof, rule, actor, message, reason=None):
        """One fixture-backed independent write with CAS and a fresh locked identity proof.

        Preflight releases the state lock before acquiring the source lock.
        Same-thread batches are refused before source acquisition, preventing
        a state/source lock inversion. A source is retained through validation,
        no-op confirmation and mutation; its exit also completes under the
        state lock, so a failing release rolls back both policy and audit.
        """
        from . import field_policy as policy, field_policy_source as source
        proof, desired = source.intent(expected_proof, rule, fmt)
        expected = policy.normalize({**policy.empty(fmt), "revision": expected_revision})["revision"]
        reason = source.exclusion_reason(reason, desired["mode"])
        rules.check_write(actor, message, reason)
        with self._lock:
            self._check()
            if self._batch is not None:
                raise Invalid("Field-policy writes require an independent transaction.")
        provider = self._field_source
        try:
            try:
                locked = getattr(provider, "locked", None)
            except Exception:
                raise Unavailable(source.UNAVAILABLE) from None
            if not callable(locked):
                raise Unavailable(source.UNAVAILABLE)
            with ExitStack() as acquiring:
                capture = acquiring.enter_context(_field_capture(locked, proof["receipt"]["deck_id"]))
                with self._lock:
                    self._check()
                    if self._batch is not None:
                        raise Invalid("Field-policy writes require an independent transaction.")
                    existed = fmt in self._field_policies
                    before = self._field_policies.get(fmt)
                    audit_count = len(self._changes)
                    result = None
                    try:
                        # Transfer cleanup inside the state lock without ever
                        # waiting for the source while holding that state lock.
                        with acquiring.pop_all():
                            current = self.field_policy(fmt)
                            plan = policy.transition(current, expected, desired)
                            source.recheck(capture, proof, desired, fmt)
                            if plan["changed"]:
                                saved = plan["snapshot"]
                                after = {"format": fmt, "revision": saved["revision"],
                                         "content": {"v": saved["v"], "rules": _copy(saved["rules"])}}
                                self._field_policies[fmt] = after
                                self._log(actor, message, reason, [("field_policy", "UPDATE" if before else "INSERT",
                                                                   ("format",), before, after)])
                            result = plan
                        if result is None:  # a fixture context must never swallow a failed check
                            raise Unavailable(source.UNAVAILABLE)
                        return _copy(result)
                    except BaseException:
                        if not existed:
                            self._field_policies.pop(fmt, None)
                        else:
                            self._field_policies[fmt] = before
                        del self._changes[audit_count:]
                        raise
        except (Invalid, Conflict, Unavailable):
            raise
        except Exception:
            raise Unavailable(source.UNAVAILABLE) from None

    def field_policy_review(self, fmt, deck_id, version):
        """The reviewed proof of one current list from the fixture provider; writes nothing.

        Like a write it reads only the explicit provider, never configured inventory,
        and relays none of its diagnostics.
        """
        from . import field_policy as policy, field_policy_source as source
        policy.empty(fmt)
        with self._lock:
            self._check()
            if self._batch is not None:
                raise Invalid("Field-policy reviews require an independent transaction.")
        try:
            try:
                locked = getattr(self._field_source, "locked", None)
            except Exception:
                raise Unavailable(source.UNAVAILABLE) from None
            if not callable(locked):
                raise Unavailable(source.UNAVAILABLE)
            with _field_capture(locked, deck_id) as capture:
                return source.qualify(capture, version, fmt)
        except (Invalid, Unavailable):
            raise
        except Exception:
            raise Unavailable(source.UNAVAILABLE) from None

    # ------------------------------------------------------------------ the simulations mode

    @staticmethod
    def _mode_view(row):
        return {"mode": row["mode"], "by": row["set_by_name"], "by_id": row["set_by"],
                "since": row["_since"].astimezone().isoformat(timespec="seconds")}

    def simulation_mode(self):
        with self._lock:
            self._check()
            if self._mode is not None:
                return self._mode_view(self._mode)
            return _copy(self._seeded_mode)

    def simulation_mode_cached(self):
        with self._lock:
            return self._mode_view(self._mode) if self._mode is not None else _copy(self._seeded_mode)

    def simulation_mode_set(self, mode, actor, message, *, since=None, by_name=None):
        mode = rules.mode(mode)
        rules.check_write(actor, message)
        when = rules.since(since) or datetime.now(timezone.utc)
        set_by, set_by_name = (None, rules.by_name(by_name)) if by_name is not None else (actor.id.strip(), actor.name)
        with self._lock:
            self._check()
            before = self._mode
            row = {"id": True, "mode": mode, "set_by": set_by, "set_by_name": set_by_name,
                   "since": rules.jsonb_time(when), "_since": when}
            self._mode = row
            public = lambda r: {k: v for k, v in r.items() if not k.startswith("_")} if r else None   # noqa: E731
            self._log(actor, message, None, [("simulation_mode", "UPDATE" if before else "INSERT", ("id",),
                                              public(before), public(row))])
            return self._mode_view(row)

    # ------------------------------------------------------------------ visibility switches

    def _visibility_view(self):
        return visibility.view((r["owner"], r["thing"], r["set_by"], r["set_by_name"],
                                r["_since"].astimezone().isoformat(timespec="seconds"))
                               for _, r in sorted(self._visibility.items()))

    def _visibility_keep(self):
        value = self._visibility_view()
        self._visibility_last = _copy(value)
        self._visibility_when = self._clock()
        return value

    def visibility(self):
        with self._lock:
            self._check()
            return self._visibility_keep()

    def visibility_cached(self):
        from .pg import CACHE_SECONDS
        with self._lock:
            if self._visibility_when is None or self._clock() - self._visibility_when >= CACHE_SECONDS:
                return {}
            return _copy(self._visibility_last)

    def visibility_set(self, owner, thing, on, actor, message):
        pair = visibility.switch(owner, thing, on)
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            before = self._visibility.get(pair)
            if bool(before) == on:
                return self._visibility_keep()
            when = datetime.now(timezone.utc)
            row = {"owner": owner, "thing": thing, "set_by": actor.id.strip(), "set_by_name": actor.name,
                   "since": rules.jsonb_time(when), "_since": when} if on else None
            if on:
                self._visibility[pair] = row
            else:
                del self._visibility[pair]
            public = lambda r: {k: v for k, v in r.items() if not k.startswith("_")} if r else None
            self._log(actor, message, None, [("visibility", "INSERT" if on else "DELETE", ("owner", "thing"),
                                              public(before), public(row))])
            return self._visibility_keep()

    # ------------------------------------------------------------------ play records

    @staticmethod
    def _record(row):
        return rules.rebuild({"version": 1, "id": row["id"], "kind": row["kind"], "revision": row["revision"],
                              "created_on": row["created_on"], "updated_on": row["updated_on"],
                              "updated_by": row["updated_by"]}, _copy(row["content"]))

    def play_get(self, kind, record_id):
        kind, record_id = rules.play_kind(kind), rules.play_id(record_id)
        with self._lock:
            self._check()
            row = self._play.get((kind, record_id))
            return self._record(row) if row else None

    def play_list(self, kind):
        kind = rules.play_kind(kind)
        with self._lock:
            self._check()
            return [self._record(self._play[key]) for key in sorted(k for k in self._play if k[0] == kind)]

    def play_history_snapshot(self):
        with self._lock:
            self._check()
            return self._visibility_view(), [self._record(self._play[key]) for key in sorted(self._play)]

    def play_put(self, kind, record, expected_sha, actor, message):
        kind = rules.play_kind(kind)
        header, content, deck_ids = rules.split_record(kind, record)
        rules.check_write(actor, message)
        with self._lock:
            self._check()
            key = (kind, header["id"])
            before = self._play.get(key)
            stored = rules.record_sha(self._record(before)) if before else None
            if stored != expected_sha:
                raise Conflict(rules.CHANGED_MESSAGE)
            row = {"kind": kind, "id": header["id"], "revision": header["revision"],
                   "created_on": header["created_on"], "updated_on": header["updated_on"],
                   "updated_by": header["updated_by"], "deck_ids": list(deck_ids), "content": _jsonb(content)}
            self._play[key] = row
            self._log(actor, message, None, [("play_record", "UPDATE" if before else "INSERT", ("kind", "id"),
                                              before, row)])
            return self._record(row)

    # ------------------------------------------------------------------ the audit trail

    def play_delete(self, kind, record_id, expected_sha, actor, message, reason):
        """One audited compare-and-swap removal; a missing or changed game cannot be removed."""
        kind, record_id = rules.play_kind(kind), rules.play_id(record_id)
        reason = rules.play_delete_reason(reason)
        rules.check_write(actor, message, reason)
        with self._lock:
            self._check()
            key = (kind, record_id)
            before = self._play.get(key)
            if before is None or rules.record_sha(self._record(before)) != expected_sha:
                raise Conflict(rules.CHANGED_MESSAGE)
            del self._play[key]
            self._log(actor, message, reason, [("play_record", "DELETE", ("kind", "id"), before, None)])
            return True

    def activity(self, before=None, limit=50, *, visible=None, inventory=None):
        before, limit = rules.page_args(before, limit)
        spec = rules.inventory_scope(inventory)

        def fetch(cursor, n):
            newer = [c for c in reversed(self._changes) if cursor is None or c["id"] < cursor]
            found = [_copy(c) for c in newer[:n]]
            return found if spec is None else [rules.inventory_rows(c, spec) for c in found]
        with self._lock:
            self._check()
            return rules.activity_page(fetch, before, limit, visible)

    def original_kit_notes(self, profile_id):
        with self._lock:
            self._check()
            return _copy(self._original_kit_notes.get(profile_id, []))

    def changes(self):
        """The whole audit trail, oldest first (copies): for tests."""
        with self._lock:
            return _copy(self._changes)
