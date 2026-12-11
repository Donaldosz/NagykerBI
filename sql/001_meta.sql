-- 001_meta.sql
-- Bookkeeping for every pipeline run and every file loaded.
-- Applied once by tools/migrate.py, which records it in meta.schema_migration.

create schema if not exists meta;

create table meta.pipeline_run (
    run_id          bigint generated always as identity primary key,
    component       text        not null,              -- e.g. 'loader'
    source_id       text,
    started_at      timestamptz not null default now(),
    finished_at     timestamptz,
    status          text        not null default 'running'
                    check (status in ('running', 'ok', 'failed')),
    files_loaded    integer     not null default 0,
    files_skipped   integer     not null default 0,     -- already loaded (same checksum)
    files_rejected  integer     not null default 0,
    rows_loaded     integer     not null default 0,
    message         text
);

create table meta.source_file (
    file_id          bigint generated always as identity primary key,
    run_id           bigint      not null references meta.pipeline_run (run_id),
    source_id        text        not null,
    file_name        text        not null,
    file_sha256      char(64)    not null unique,       -- same file twice = loaded once
    file_kind        text        not null
                     check (file_kind in ('scheduled', 'full', 'range')),
    exported_at      timestamptz,                       -- from {ts} in the file name
    range_from       date,                              -- from {from}, range files only
    range_to         date,                              -- from {to}, range files only
    record_count     integer     not null,
    provenance       text        not null default 'source'
                     check (provenance in ('source', 'anonymised', 'synthetic')),
    key_fingerprint  text,                              -- anonymiser key used, if any
    unknown_fields   text[]      not null default '{}', -- schema drift seen in the file
    loaded_at        timestamptz not null default now()
);

create index on meta.source_file (source_id, exported_at);
