-- One collector's private packing progress for this collection. A cleared checklist
-- keeps the last revision so an older device cannot recreate it with a stale save.
-- Like editor drafts, this scratch work has no audit trigger.
create table public.packing_checklist (
    profile_id text not null references public.profile (id) on delete cascade,
    space_id text not null references public.space (id) on delete cascade,
    revision bigint not null check (revision between 1 and 9007199254740991),
    content jsonb check (content is null or jsonb_typeof(content) = 'object'),
    primary key (profile_id, space_id)
);
