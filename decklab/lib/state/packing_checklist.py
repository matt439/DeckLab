"""One private packing checklist per collector and collection (migration 0032)."""
import copy

from . import Conflict, Invalid, Unavailable

MAX_REVISION = 2 ** 53 - 1
CHANGED = "This packing checklist changed on another device. Reopen it before saving."
INDEPENDENT = "Save packing progress separately from inventory changes."
MIGRATE = "Saving a packing checklist needs database migration 0032."


class MissingSchema(Unavailable):
    pass


def record(revision=0, checklist=None):
    return {"revision": revision, "checklist": copy.deepcopy(checklist)}


def transition(before, expect, content):
    if type(expect) is not int or not 0 <= expect <= MAX_REVISION:
        raise Invalid("expect must be the last packing checklist revision.")
    if before["revision"] != expect:
        raise Conflict(CHANGED)
    if before["checklist"] == content:
        return before
    if expect == MAX_REVISION:
        raise Invalid("This packing checklist cannot be saved again.")
    return record(expect + 1, content)


def _read(cur, profile, space):
    if not cur.execute("select to_regclass('public.packing_checklist') is not null").fetchone()[0]:
        raise MissingSchema(MIGRATE)
    found = cur.execute("select revision, content from public.packing_checklist "
                        "where profile_id = %s and space_id = %s", (profile, space)).fetchone()
    return record(*found) if found else record()


def pg_get(store, profile, space):
    def work(c):
        with c.cursor() as cur:
            return _read(cur, profile, space)
    return store._call(work)


def pg_put(store, profile, space, expect, content):
    from decklab.db import space_members
    if store._batch() is not None:
        raise Invalid(INDEPENDENT)

    def work(c):
        from psycopg.types.json import Jsonb
        with c.transaction(), c.cursor() as cur:
            space_members.admit(cur, profile_ids=(profile,), space_ids=(space,))
            if not cur.execute("select 1 from public.profile where id = %s and space_id = %s for share",
                               (profile, space)).fetchone():
                raise Conflict("The packing checklist's collection changed. Reopen it before saving.")
            store._lock(cur, f"packing-checklist:{profile}\n{space}")
            before = _read(cur, profile, space)
            after = transition(before, expect, content)
            if after is not before:
                cur.execute("insert into public.packing_checklist as checklist "
                            "(profile_id, space_id, revision, content) values (%s, %s, %s, %s) "
                            "on conflict (profile_id, space_id) do update set revision = excluded.revision, "
                            "content = excluded.content where checklist.revision = %s",
                            (profile, space, after["revision"], Jsonb(content) if content is not None else None,
                             expect))
                if cur.rowcount != 1:
                    raise Conflict(CHANGED)
            return after
    return store._call(work)
