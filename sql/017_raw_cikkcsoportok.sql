-- 017_raw_cikkcsoportok.sql
-- Landing table for cikkcsoportok (the item group tree, one row per group, from a manual export).
-- Same shape as every raw table: append-only, one row per record per file, never updated.
-- Every file is the complete tree; which file counts is decided in core.

create table raw.cikkcsoportok (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- <CikkCsoportID>
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.cikkcsoportok (record_key, exported_at);
create index on raw.cikkcsoportok (file_id);
