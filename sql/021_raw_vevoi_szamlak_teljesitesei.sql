-- 021_raw_vevoi_szamlak_teljesitesei.sql
-- Landing table for vevoi_szamlak_teljesitesei (how far each invoice is paid, one row per invoice).
-- Same shape as every raw table: append-only, one row per record per file, never updated.
-- An invoice appears again in a later file after every payment; core reads its history from them.

create table raw.vevoi_szamlak_teljesitesei (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- Számlaszám
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.vevoi_szamlak_teljesitesei (record_key, exported_at);
create index on raw.vevoi_szamlak_teljesitesei (file_id);
