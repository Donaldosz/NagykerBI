-- 026_lookup_roles.sql
-- The customer lookup (M4) reads its own schemas, built by dbt for it: lookup (what every
-- employee may see: customers, the default and finance contacts, invoices, open items, items and
-- their stock) and lookup_margin (costs and margins, for management and finance). The API holds
-- two connections and picks one by the user's role:
--   lookup_api         reads lookup                   (lookup_reader)
--   lookup_api_margin  reads lookup and lookup_margin (lookup_margin_reader, a member of lookup_reader)
-- Neither reads anything else (core, mart, raw): PostgreSQL enforces it, whatever the API code
-- does. Metabase's roles (bi_reader, bi_margin_reader) never read lookup, which holds contacts.
-- The passwords come from .env through python -m tools.db_setup, never from this file. dbt grants
-- select on every table it builds in the two schemas (+grants in dbt/dbt_project.yml).
-- Roles belong to the whole server, so this file is safe to apply in every database.

do $$
begin
    if not exists (select from pg_roles where rolname = 'lookup_reader') then
        create role lookup_reader nologin;
    end if;
    if not exists (select from pg_roles where rolname = 'lookup_margin_reader') then
        create role lookup_margin_reader nologin in role lookup_reader;
    end if;
    if not exists (select from pg_roles where rolname = 'lookup_api') then
        create role lookup_api login in role lookup_reader;
    end if;
    if not exists (select from pg_roles where rolname = 'lookup_api_margin') then
        create role lookup_api_margin login in role lookup_margin_reader;
    end if;
end
$$;

create schema if not exists lookup;
create schema if not exists lookup_margin;
grant usage on schema lookup to lookup_reader;
grant usage on schema lookup_margin to lookup_margin_reader;

-- belt and braces: read-only sessions; a lookup answers in milliseconds, so 5 s means a runaway query
alter role lookup_api set default_transaction_read_only = on;
alter role lookup_api set statement_timeout = '5s';
alter role lookup_api_margin set default_transaction_read_only = on;
alter role lookup_api_margin set statement_timeout = '5s';
