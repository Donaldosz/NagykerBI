-- 015_raw_vegszamla_sorok.sql
-- Landing table for vegszamla_sorok (customer invoice lines, one row per line).
-- Same shape as every raw table: append-only, one row per record per file, never updated.
-- File periods may overlap; which file's row counts for an invoice is decided in core.

create table raw.vegszamla_sorok (
    row_id        bigint generated always as identity primary key,
    file_id       bigint      not null references meta.source_file (file_id),
    record_key    text        not null,                -- Bizonylatszám|S.sz.
    payload       jsonb       not null,                -- the record as it was in the file
    payload_hash  char(64)    not null,                -- sha256 of the canonical payload
    exported_at   timestamptz not null,                -- copied from meta.source_file
    loaded_at     timestamptz not null default now()
);

-- Core reads "all versions of one key in export order".
create index on raw.vegszamla_sorok (record_key, exported_at);
create index on raw.vegszamla_sorok (file_id);
