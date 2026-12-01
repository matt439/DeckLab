"""Recover an original home profile's private accessory notes from migration 0033."""
from decklab.db.migration_home_collection import MESSAGE


def read(conn, profile_id):
    # The receipt and migration change set share one transaction timestamp. Select only the
    # note fields from its before-images. A deleted/recreated or reassigned profile cannot
    # inherit the original person's notes even if its id is later reused in home.
    rows = conn.execute("""
        select r.before->>'id', r.before->>'name', r.before->>'notes'
        from public.schema_migration m
        join audit.change_set c on c.at = m.applied_at
        join audit.row_change r on r.change_set_id = c.id
        join public.profile p on p.id = r.before->>'owner' and p.space_id = 'home'
        where m.version = 33 and m.name = 'home_collection'
          and c.actor = 'system' and c.source = 'migration' and c.message = %s
          and r.table_name = 'accessory' and r.op = 'UPDATE'
          and p.id = %s and p.id not in ('home', 'shared')
          and r.after->>'owner' = 'home' and r.after->>'notes' = '' and r.before->>'notes' <> ''
          and not exists (
              select 1 from audit.row_change later
              where later.table_name = 'profile' and later.id > r.id
                and (later.before->>'id' = p.id or later.after->>'id' = p.id)
                and (later.op <> 'UPDATE' or later.before->>'space_id' <> later.after->>'space_id'
                     or later.before->>'id' <> later.after->>'id'))
        order by r.before->>'id'
    """, (MESSAGE, profile_id))
    return [{"id": key, "name": name, "notes": notes} for key, name, notes in rows]
