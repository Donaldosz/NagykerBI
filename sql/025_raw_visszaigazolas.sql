-- 025_raw_visszaigazolas.sql
-- Landing table for visszaigazolas (the open lines of supplier order confirmations; loaded into raw
-- and staging only).
-- Same shape as every raw table: append-only, one row per record per file, never updated.

create table raw.visszaigazolas (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- order_number|product_id|confirmed_date
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Only staging reads it (no core model); the indexes match the other raw tables.
create index on raw.visszaigazolas (record_key, exported_at);
create index on raw.visszaigazolas (file_id);
