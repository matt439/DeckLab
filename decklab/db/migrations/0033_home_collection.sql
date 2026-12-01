-- Convert household kit and current home deck headers in a single audited
-- transaction. migrate.py calls migration_home_collection.convert under this
-- same lock. Inventory writes, membership changes and profile sync all take
-- a conflicting lock. The migration receipt's cutoff distinguishes historic
-- 'shared' kit from a personal collection that has that same identifier.
select pg_advisory_xact_lock(hashtext('inventory'));
alter table public.schema_migration add column legacy_kit_audit_through bigint
    check (legacy_kit_audit_through is null or (version = 33 and legacy_kit_audit_through >= 0));
