-- 016_raw_cikk_export.sql
-- Landing table for cikk_export (the item catalogue, one row per item, prices and links nested).
-- Same shape as every raw table: append-only, one row per record per file, never updated.
-- Which rows are new versions of an item is decided in core.

create table raw.cikk_export (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- product_id
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.cikk_export (record_key, exported_at);
create index on raw.cikk_export (file_id);
