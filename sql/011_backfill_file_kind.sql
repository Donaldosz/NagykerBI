-- 011_backfill_file_kind.sql
-- A fourth file kind: a one-time file that fills a gap the regular export leaves
-- (e.g. partners without a central email, converted from an Excel export).
-- Core must know which rows came from such a file: a backfill row never
-- overrides a row from a real export, and a backfill is never a complete state.

alter table meta.source_file drop constraint source_file_file_kind_check;
alter table meta.source_file add constraint source_file_file_kind_check
    check (file_kind in ('scheduled', 'full', 'range', 'backfill'));
