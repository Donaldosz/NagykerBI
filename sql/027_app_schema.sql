-- 027_app_schema.sql
-- The customer lookup's own state: user accounts, sessions and the access log. Unlike everything
-- else in this database it cannot be rebuilt from the export files, so the database backup is what
-- keeps it (command-cheatsheet.md, "Backup and restore"). dbt never touches this schema.
--
-- lookup_app is the API's login for it. It may read the accounts and change only their login
-- columns, keep the sessions, and add to and read the access log — never change or delete a log
-- row. Accounts are created, changed and disabled, and old log rows purged, only by
-- python -m tools.lookup_users, which connects as the database owner: a bug in the API can neither
-- make an account nor erase its traces. Its password comes from .env through python -m
-- tools.db_setup, never from this file.
--
-- A user is disabled, never deleted while the access log still names them (the foreign key
-- refuses it); the log rows go after 12 months (tools.lookup_users purge).

do $$
begin
    if not exists (select from pg_roles where rolname = 'lookup_app') then
        create role lookup_app login;
    end if;
end
$$;

create schema if not exists app;

create table if not exists app.user_account (
    user_id              integer     generated always as identity primary key,
    username             text        not null unique
                         check (username ~ '^[a-z0-9][a-z0-9._-]{1,39}$'),   -- lower-case ASCII
    display_name         text        not null,
    role                 text        not null
                         check (role in ('admin', 'management', 'finance', 'staff')),
    password_hash        text        not null,                 -- Argon2id, with its settings in it
    must_change_password boolean     not null default true,    -- a temporary password from the tool
    is_active            boolean     not null default true,
    created_at           timestamptz not null default now(),
    password_changed_at  timestamptz not null default now(),
    last_login_at        timestamptz
);

create table if not exists app.session (
    token_hash    bytea       primary key,                     -- SHA-256 of the cookie's token
    user_id       integer     not null references app.user_account (user_id),
    created_at    timestamptz not null,
    last_seen_at  timestamptz not null
);
create index if not exists session_user_id on app.session (user_id);

create table if not exists app.access_log (
    log_id      bigint      generated always as identity primary key,
    at          timestamptz not null,
    user_id     integer     references app.user_account (user_id),   -- NULL: a login with an unknown username
    action      text        not null
                check (action in ('login_ok', 'login_failed', 'logout', 'password_changed',
                                  'customer_open', 'invoice_open')),
    object_key  text,                                          -- partner code or invoice number
    ip          inet
);
create index if not exists access_log_at on app.access_log (at);
create index if not exists access_log_user_at on app.access_log (user_id, at);
create index if not exists access_log_ip_at on app.access_log (ip, at);

grant usage on schema app to lookup_app;
grant select on app.user_account to lookup_app;
grant update (password_hash, must_change_password, password_changed_at, last_login_at)
    on app.user_account to lookup_app;
grant select, insert, update, delete on app.session to lookup_app;
grant select, insert on app.access_log to lookup_app;

-- belt and braces, as for the other API users: no query longer than 5 s
alter role lookup_app set statement_timeout = '5s';
