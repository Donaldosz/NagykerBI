-- 013_reader_roles.sql
-- Read-only access for BI tools. bi_reader (no login) may read the mart schema and nothing else:
-- personal data in core (emails, streets, tax numbers, contacts) stays out of reach.
-- metabase_reader logs in with bi_reader's rights; its password comes from .env through
-- python -m tools.db_setup, never from this file. dbt grants select on every mart table it
-- builds (+grants in dbt/dbt_project.yml), because each build recreates the tables.
-- Roles belong to the whole server, so this file is safe to apply in every database.

do $$
begin
    if not exists (select from pg_roles where rolname = 'bi_reader') then
        create role bi_reader nologin;
    end if;
    if not exists (select from pg_roles where rolname = 'metabase_reader') then
        create role metabase_reader login in role bi_reader;
    end if;
end
$$;

create schema if not exists mart;
grant usage on schema mart to bi_reader;

-- belt and braces: a reader session cannot write, and no query runs for more than a minute
alter role metabase_reader set default_transaction_read_only = on;
alter role metabase_reader set statement_timeout = '60s';
