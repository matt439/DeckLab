"""Identify an accessory audit row's collection across the home conversion and profile reuse."""
from dataclasses import dataclass


@dataclass
class KitHistory:
    cutoff: int | None
    accounts: dict
    shared_ambiguous: bool

    def scope(self, owner, row_id):
        """(space, owner) when the historical reader can still be identified."""
        if not isinstance(owner, str) or type(row_id) != int or row_id < 1:
            return None
        legacy = self.cutoff is None or row_id <= self.cutoff
        if legacy and owner == "shared":
            return None if self.shared_ambiguous else ("home", "shared")
        if owner == "home":
            return None if legacy else ("home", "home")
        space, since = self.accounts.get(owner, (None, None))
        if since is not None and since < row_id and (space == owner or legacy and space == "home"):
            return space, owner
        return None


def read(c, owners):
    """Use the migration's locked row watermark and each current identity's latest membership boundary."""
    cutoff = c.execute("select (to_jsonb(m)->>'legacy_kit_audit_through')::bigint "
                       "from schema_migration m where version=33 and name='home_collection'").fetchone()
    cutoff = cutoff[0] if cutoff else None
    personal = sorted({owner for owner in owners if isinstance(owner, str) and owner != "home"})
    accounts = {}
    if personal:
        rows = c.execute("""
            select p.id, p.space_id, last.id from profile p
            join lateral (
                select r.id, r.after from audit.row_change r where r.table_name='profile'
                and (r.before->>'id'=p.id or r.after->>'id'=p.id)
                and (r.op <> 'UPDATE' or r.before->>'id' is distinct from r.after->>'id'
                     or r.before->>'space_id' is distinct from r.after->>'space_id')
                order by r.id desc limit 1
            ) last on last.after->>'id'=p.id and last.after->>'space_id'=p.space_id
            where p.id=any(%s)""", (personal,))
        accounts = {owner: (space, since) for owner, space, since in rows}
    ambiguous = "shared" in personal and c.execute("""
        with shared_history as (
            select id from audit.row_change where
                (table_name='profile' and (before->>'space_id'='shared' or after->>'space_id'='shared'))
                or (table_name='space' and row_key->>'id'='shared'))
        select exists(select 1 from shared_history where %s::bigint is null or id<=%s)
            or (exists(select 1 from space where id='shared') and not exists(select 1 from shared_history))
        """, (cutoff, cutoff)).fetchone()[0]
    return KitHistory(cutoff, accounts, ambiguous)


def activity_rows(c, found):
    """Batch the identity proof for a page of raw audit rows before Activity projects its fields."""
    owners = {part["owner"] for _, _, table, _, _, old, new in found if table in ("accessory", "visibility")
              for part in (old, new) if part and (table == "accessory" or part.get("thing") == "accessories")
              and isinstance(part.get("owner"), str)}
    history = read(c, owners) if owners else None
    merged = {}
    for rid, set_id, table, op, key, old, new in found:
        row = {"table": table, "op": op, "key": key, "before": old, "after": new}
        if table == "accessory" or table == "visibility" and (new or old or {}).get("thing") == "accessories":
            row["_kit_scopes"] = [history.scope(part.get("owner"), rid) if history else None
                                  for part in (old, new) if part]
        merged.setdefault(set_id, []).append((rid, row))
    return merged
