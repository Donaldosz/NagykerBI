-- 018_content_storage.sql
-- Content storage for cikk_export (contract key raw_storage: content). Every complete item file
-- repeats ~16 000 items, nearly all unchanged, so the raw row is split in two:
--   raw.cikk_export_observation  every item of every file: file, key, content hash (small)
--   raw.cikk_export              each distinct content of an item once, the first time it arrives
-- Staging joins them back, so dbt sees every item of every file as before. The history is decided
-- at build time by export time, so files can still be loaded in any order (late or old ones too).
-- Other sources keep one raw row per record per file (raw_storage: rows, the default).
--
-- meta.source_file.stored_count: the rows a file added to its raw table. Equal to record_count
-- for row storage; for content storage only the contents raw did not have yet.

alter table meta.source_file add column stored_count integer;
update meta.source_file set stored_count = record_count;

create table raw.cikk_export_observation (
    observation_id  bigint generated always as identity primary key,
    file_id         bigint      not null references meta.source_file (file_id),
    record_key      text        not null,                -- product_id
    payload_hash    char(64)    not null,                -- the content: raw.cikk_export (record_key, payload_hash)
    exported_at     timestamptz not null                 -- copied from meta.source_file
);

create index on raw.cikk_export_observation (record_key, exported_at);
create index on raw.cikk_export_observation (file_id);

-- Rows loaded before this migration: each one is an observation; then keep each content once
-- (the first loaded copy) and count what every file stored.
insert into raw.cikk_export_observation (file_id, record_key, payload_hash, exported_at)
select file_id, record_key, payload_hash, exported_at
from raw.cikk_export
order by row_id;

delete from raw.cikk_export r
using raw.cikk_export k
where k.record_key = r.record_key and k.payload_hash = r.payload_hash and k.row_id < r.row_id;

create unique index cikk_export_content on raw.cikk_export (record_key, payload_hash);

update meta.source_file f
set stored_count = (select count(*) from raw.cikk_export r where r.file_id = f.file_id)
where f.source_id = 'cikk_export';

alter table meta.source_file alter column stored_count set not null;
