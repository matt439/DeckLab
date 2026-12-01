"""Migration 0033. Consolidate only the household's physical records."""
from decklab.db.migrate import MigrationError
from decklab.lib.decks.deckfile import header_bullets, without_player_header
from decklab.lib.inventory import pg_decks


MESSAGE = "Move household kit and decks to the home collection"


def _unconfirmed_home_ownership(cur, owners):
    """If a home account ID used to name a personal space, prove each grant to home."""
    if not owners:
        return False
    return bool(cur.execute("""
        select 1 from accessory a where a.owner = any(%s)
        and exists (select 1 from audit.row_change s where s.table_name='space' and s.row_key->>'id'=a.owner)
        and not exists (
            select 1 from lateral (
                select p.id, p.after from audit.row_change p where p.table_name='profile'
                and p.row_key->>'id'=a.owner and (p.op <> 'UPDATE'
                    or p.before->>'space_id' is distinct from p.after->>'space_id')
                order by p.id desc limit 1
            ) membership join audit.row_change grant_row on grant_row.id > membership.id
            where membership.after->>'space_id'='home' and grant_row.table_name='accessory'
            and grant_row.row_key->>'id'=a.id and grant_row.after->>'owner'=a.owner
            and grant_row.before->>'owner' is distinct from grant_row.after->>'owner'
        ) limit 1
    """, (owners,)).fetchone())


def convert(cur):
    """Run under the migration's exclusive inventory lock and transaction."""
    cur.execute("update public.schema_migration set legacy_kit_audit_through = "
                "(select coalesce(max(id), 0) from audit.row_change) where version = 33")
    home_owners = {row[0] for row in cur.execute(
        "select id from profile where space_id = 'home' and not exists "
        "(select 1 from space_departure d where d.space_id = profile.id)").fetchall()}
    owners = dict(cur.execute("select id, owner from accessory").fetchall())
    legacy_home = sorted(home_owners.intersection(owners.values()))
    if _unconfirmed_home_ownership(cur, legacy_home):
        raise MigrationError("Migration 0033 found a home kit owner whose identifier was also a personal "
                             "collection. Confirm its accessory records before retrying.")
    # Older schemas allowed a personal space called 'shared'. Its kit and the
    # old shared pool would use the same key, so ancestry cannot be inferred.
    shared_kit = "shared" in owners.values() or cur.execute(
        "select 1 from visibility where owner = 'shared' and thing = 'accessories'").fetchone()
    if shared_kit and cur.execute(
            "select exists (select 1 from space where id = 'shared' union all "
            "select 1 from space_departure where space_id = 'shared' union all "
            "select 1 from audit.row_change where table_name = 'space' and row_key->>'id' = 'shared')").fetchone()[0]:
        raise MigrationError("Migration 0033 cannot distinguish the shared kit or its visibility choice from a "
                             "personal collection with the same identifier. Resolve its ownership before retrying.")
    home_owners.update(("", "shared"))
    personal_owners = {row[0] for row in cur.execute("select id from profile where space_id <> 'home' "
                                                     "union select space_id from space_departure")}
    if set(owners.values()) - home_owners - personal_owners - {"home"}:
        raise MigrationError("Migration 0033 found kit with an unclassified owner. Check the original "
                             "profile and space in the pre-update configuration or backup, restore the "
                             "confirmed membership with sync-profiles, and retry. No kit was moved.")
    moved = [key for key, owner in owners.items() if owner in home_owners]
    if cur.execute("select exists (select 1 from visibility where owner = 'home' and thing = 'accessories')").fetchone()[0]:
        raise MigrationError("Migration 0033 found a pre-existing Public switch for home collection kit. "
                             "Resolve that unexpected switch before retrying.")

    updates, assignments = {}, set()
    for deck_id, number, player, original in cur.execute(
            "select d.id, d.revision, d.played_by, t.text from deck d join deck_text t on t.deck_id = d.id "
            "where d.space_id = 'home' order by d.id").fetchall():
        text = without_player_header(original)
        assignments.update(value.strip() for key, value, _ in header_bullets(original) if key in ("sleeves", "deck box"))
        if text != original or player:
            updates[deck_id] = number, original, text
    for sleeves, box in cur.execute("select sleeves, deck_box from product_status where lower(trim(intact)) = 'yes'"):
        assignments.update((sleeves.strip(), box.strip()))
    if any(key in owners and owners[key] not in home_owners | {"home"} for key in assignments):
        raise MigrationError("Migration 0033 could not confirm the ownership of kit assigned to a home deck "
                             "or intact product. Check the assigned accessories and retry.")
    if not moved and not updates:
        return
    previous = pg_decks._last_revisions(cur, list(updates))
    for deck_id, (number, original, _) in updates.items():
        last = previous.get(deck_id)
        if not last or last[0] != number or last[1] == "D" or last[2] != original:
            raise MigrationError("Migration 0033 could not confirm the saved revision of a home deck. "
                                 "Run python -m decklab.db check and repair its history before retrying.")

    change = cur.execute("insert into audit.change_set (actor, source, message) values ('system', 'migration', %s) "
                         "returning id", (MESSAGE,)).fetchone()[0]
    cur.execute("select set_config('decklab.change_set', %s, true)", (str(change),))
    if moved:
        # A home profile's own note was private, even from the other home
        # profile. Keep its exact text only in this update's audited before
        # image for that profile's recovery download. Shared kit notes were
        # already household records.
        cur.execute("update accessory set owner = 'home', "
                    "notes = case when owner in ('', 'shared') then notes else '' end "
                    "where id = any(%s)", (moved,))
    for deck_id, (number, _, text) in updates.items():
        cur.execute("update deck set played_by = '', revision = %s, updated_at = now() where id = %s",
                    (number + 1, deck_id))
        cur.execute("update deck_text set text = %s where deck_id = %s", (text, deck_id))
    pg_decks._add_revisions(cur, [(deck_id, number + 1, change, "system", MESSAGE, "M", text, False)
                                  for deck_id, (number, _, text) in updates.items()])
    cur.execute("update decks_revision set revision = revision + 1")
