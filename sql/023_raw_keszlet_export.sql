-- 023_raw_keszlet_export.sql
-- Landing table for keszlet_export (stock on hand, one row per item, a complete file every day).
-- Same shape as every raw table: append-only, one row per record per file, never updated.
-- About 8 200 rows a day (~2 MB with its indexes, ~0.8 GB a year). Plain rows: content storage
-- (sql/018) would save only about a fifth here, as the record is hardly bigger than its hash.

create table raw.keszlet_export (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- product_id
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.keszlet_export (record_key, exported_at);
create index on raw.keszlet_export (file_id);
