-- 020_margin_roles.sql
-- Margins and costs have their own read role. bi_margin_reader (no login) may read the mart_margin
-- schema and, as a member of bi_reader, the mart; metabase_margin logs in with its rights (Metabase's
-- second connection, for management and finance). bi_reader, and so metabase_reader, never reads
-- mart_margin: PostgreSQL enforces it, whatever Metabase's own settings say. metabase_margin's
-- password comes from .env through python -m tools.db_setup, never from this file. dbt grants select
-- on every mart_margin table it builds (+grants in dbt/dbt_project.yml).
-- Roles belong to the whole server, so this file is safe to apply in every database.

do $$
begin
    if not exists (select from pg_roles where rolname = 'bi_margin_reader') then
        create role bi_margin_reader nologin in role bi_reader;
    end if;
    if not exists (select from pg_roles where rolname = 'metabase_margin') then
        create role metabase_margin login in role bi_margin_reader;
    end if;
end
$$;

create schema if not exists mart_margin;
grant usage on schema mart_margin to bi_margin_reader;

-- belt and braces, as for metabase_reader: read-only sessions, no query longer than a minute
alter role metabase_margin set default_transaction_read_only = on;
alter role metabase_margin set statement_timeout = '60s';
