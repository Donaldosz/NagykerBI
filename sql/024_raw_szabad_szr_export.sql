-- 024_raw_szabad_szr_export.sql
-- Landing table for szabad_szr_export (open supplier orders not reserved for a customer order,
-- one row per item, a complete file every day).
-- Same shape as every raw table: append-only, one row per record per file, never updated.

create table raw.szabad_szr_export (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- product_id
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.szabad_szr_export (record_key, exported_at);
create index on raw.szabad_szr_export (file_id);
