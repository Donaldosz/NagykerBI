# bi-platform: working rules for Claude

## What this is

A BI data platform for a wholesaler: ERP exports (XML, CSV, XLSX), webshop and web-analytics data
are loaded into PostgreSQL in layers (`raw` → `staging` → `core` → `mart`). It is an MSc project
(autumn 2026) and a prototype meant to become a production system. See `README.md` for setup,
commands and how the pieces connect.

Design decisions are made outside this repository. Changes usually arrive as a self-contained
change request (a markdown file pasted into the session): apply it exactly as written.

## Never

- Never put real company data into the repository: no real exports, customer or contact names,
  prices, emails, tax numbers. `data/` and `.env` are git-ignored; everything under
  `tests/fixtures/` is invented.
- Never edit a migration in `sql/` that may already be applied; add the next number instead.
  The migrations will be merged into final files only when the database is rebuilt, and only when
  that is explicitly requested.
- Never connect to or expose the ERP. It is read-only and on-premises; it only delivers files.
- Never push to `main`. Work on a new branch and open a pull request.

## Layout

| Folder | What it holds |
|---|---|
| `sources/` | one contract (YAML) per export: format, keys, fields, sensitive and dropped fields, notes. `_template.yml` documents every key |
| `common/` | settings, contract reader, XML, spreadsheet and CSV readers — shared by everything |
| `anonymiser/` | university phase only: turns a real export into an anonymised copy |
| `loader/` | loads files from `data/inbox` into `raw` and `meta` |
| `tools/` | command-line tools: migrations, contract checker, dbt wrapper, database setup, lookup accounts, API benchmark, one-off converters |
| `api/` | the customer lookup's API (FastAPI, synchronous): routes, auth, response models. Run with `python -m api`; its image: `api/Dockerfile` |
| `frontend/` | the customer lookup's pages (React 19, React Router 8, TypeScript, Vite), `Caddyfile`, the image that builds and serves them (`frontend/Dockerfile`); `openapi.json`, the API's description the pages are built against |
| `sql/` | numbered migrations for `meta`, `raw` and `app` (the API's accounts, sessions, access log) |
| `dbt/` | dbt project: `staging` (views), `core` (integrated, with history), `mart` (star schema), `lookup` (the customer lookup's API), seeds and data tests. Run it only through `python -m tools.dbt_run` |
| `tests/` | pytest |

## Conventions

- Python 3.12. Code, comments and messages in English. Settings and user-facing messages go in a
  `# ── Config ──` block at the top of each module.
- The contract is the only description of an export: code reads fields, rules and file names from
  `sources/*.yml` and never hard-codes them.
- Nothing in `loader/` or `common/` may import `anonymiser/` (a test enforces this): production runs
  without the anonymiser.
- Tests cover reusable code only (contracts, file names and kinds, anonymiser, loader, the dbt
  project). No tests for one-off scripts. Database tests run only when `BI_TEST_DSN` is set.
- dbt data tests check what can actually go wrong (a source breaking its contract, history that
  does not add up, totals that do not reconcile). Do not add tests for what the database or the
  SQL already guarantees: they only inflate the pass rate.
- Every dbt test explains itself to the person running the build: a singular test (one SQL file in
  `dbt/tests/`) has an entry in `dbt/tests/_tests.yml` with `description`, `meta.explain` (what a
  hit means, in business terms) and `meta.fix` (what to do); a new generic test type gets its two
  texts in `EXPLAIN_GENERIC` in `tools/dbt_run.py`. `tests/test_dbt.py` checks both. Return columns
  that identify the problem (codes, dates, counts): the first 5 rows are printed and stored.
- Tests and models never rely on the database's text sort order. It depends on the collation: the
  Docker database uses `en_US.utf8`, which ignores punctuation at first (`vegszamlak` sorts before
  `vegszamla_sorok`), while another database may sort by bytes. Order by numbers or dates, sort in
  Python, or compare sets.
- Every new command gets a row in `command-cheatsheet.md`.
- BI tools read only `mart`, through read-only users in the role `bi_reader` (`sql/013`); dbt grants
  every mart table to it. Costs and margins never go into `mart`: they live in `mart_margin`, which
  only `bi_margin_reader` reads (`sql/020`). The customer lookup's API reads only `lookup` (and
  `lookup_margin` for management and finance) through `lookup_api` / `lookup_api_margin` (`sql/026`);
  Metabase never reads them. Lookup models only select from core and the marts: logic a dashboard
  could use goes into a mart. Every login role reads exactly its schemas (`ROLE_SCHEMAS` in
  `tests/conftest.py`, checked by `check_role_access`). No logic lives in Metabase: rules belong in dbt. No
  password ever goes into a file of the repository; `tools/db_setup.py` applies them from `.env`.
- In `.env.example` every comment stands on its own line, never after a value (`KEY=value # …`).
  Password settings end in `_PW`, except names another program reads: `PGPASSWORD` (libpq and the
  Postgres image) and, inside `docker-compose.yml`, a container's own variable (Metabase's
  `MB_DB_PASS: ${MB_DB_PW}`).
- An item's sales in the lookup and the marts count from the macro `sold_lines` (goods, quantity
  above 0, storno pairs left out); a new sales figure uses it too, so all of them agree. Group an
  item's figures by `product_code` (its code today), never by `item_code` (the code as invoiced):
  an old code counts for the item it was renamed to (`core.product_rename`).
- Names are matched to codes only in dbt (`join_code`; the lists in `core.code_name`, old names in
  `dbt/seeds/name_alias.csv`). Python converters change the format only and write names as they are.
- Database tests use the `test_db` fixture in `tests/conftest.py`; they never open their own
  connection to `BI_TEST_DSN`.
- A test never relies on the rows or values of a seed you maintain, nor on a dbt setting's value in
  `dbt/dbt_project.yml`: editing a seed or tuning a setting must never break a test. Tests run dbt
  only through `run_dbt` in `tests/conftest.py`: every command gets `TEST_SETTINGS` (every var, with
  the value the tests were written for; `tests/test_dbt.py` fails when one is missing), and a build
  gives each seed of `SAMPLE_SEEDS` (the rows the invented samples rely on) exactly those rows. A
  test either sets what else it relies on (`seeds=`, `settings=`) or compares with the seed's table
  (a label, a region, a limit it only passes through), never with a literal. A new var goes into
  `TEST_SETTINGS`, a new seed the samples rely on into `SAMPLE_SEEDS`. Seeds of codes the logic
  itself is built on (invoice prefixes, special items, item group line types, currencies, payment
  timings, aging bands, payment ratings) load from their files: changing one is a rule change, made
  together with its tests.
- Anonymised data keeps every relation the real data has (sums, ACTUAL's rounding, keys and
  joins), so a test that passes on real data passes on anonymised data too. Two things it hides
  are checked on the real data instead, before anything is replaced: header totals against their
  lines (the anonymiser recomputes the totals from the lines; a mismatch stops it), and document
  numbers running without gaps (`keys.sequence`: the anonymiser warns; dbt's check skips anonymised
  files, whose numbers are permuted). Identifiers printed
  on documents (partner codes, document numbers) and items get pseudonyms that are the same in
  every source and never shared by two real values. An item's quantities are × its quantity
  factor and its unit prices ÷ the same in every source (rules `quantity`, `item_price`, `item` on
  `amount_exact`); a new source with item quantities or prices uses the same rules. Every
  `item_code` rule keeps exactly the codes of `dbt/seeds/special_item.csv` (a test checks it).
- Raw keeps every record of every file (for a source with `raw_storage: content`: every record as
  key + content hash, each distinct content once). Core puts the history in order at every build,
  by export time, so a file may be loaded late or out of order. Keep it that way: a storage change
  must never depend on the order files are loaded in.
- Amounts are exact `numeric` from staging to the mart: never float, never rounded before they
  are summed. Round only where ACTUAL rounds (invoice totals: `round(numeric)`, half away from
  zero).
- Mart tables declare their primary and foreign keys in post-hooks; a new fact declares its links,
  in the order the others do: `fact_invoice`, `dim_customer`, `dim_date`, `dim_product`. Adding a
  foreign key locks both tables until the model commits, so two models that take them in opposite
  orders deadlock when dbt builds them side by side.
- A mart model reads core (and seeds). It reads another mart model only for what that model works
  out: a dimension's surrogate keys (placeholders included), the calendar of `dim_date`, the line
  keys of `fact_invoice_line`. A column another mart model only passes on from core is read from
  core.
- Relative periods ("this year", "the last 12 months", "the newest month") measure to the reference
  day, the last day the loaded invoice files cover (`source_known_until('vegszamlak')`), never to
  `current_date` or `now()`; payments measure to the last day the payment files cover. A window of
  N months ending on a day starts at `window_start(day, N)` (`dbt/macros/periods.sql`), in the
  marts and the lookup alike, so the same "last 12 months" holds the same invoices everywhere.
- The API (`api/`): every route depends on `current_user` or `require_user` (closed by default;
  `tests/test_api.py` calls every route of the OpenAPI description without a session). Answers go
  through the models in `api/models.py` (allow-lists). Costs and margins only through their own
  routes (`require_margin`), read with the margin pool. No CORS. Errors are codes, never stack traces
  or echoed input; logs never hold query strings, request bodies or passwords. Handlers are plain
  `def` (README, "Synchronous API"). Accounts change only through `tools/lookup_users.py`.
- Cryptography in the code is symmetric or a hash only, from an established library (Argon2id,
  SHA-256, HMAC, symmetric encryption under a key from `.env`); a new stored secret, such as a TOTP
  secret, is protected that way. No RSA, no JWT, no public-key encryption or key exchange of our
  own: what needs one uses a hybrid post-quantum method (README section 10, "Quantum-safe").
- The pages (`frontend/`): TypeScript in strict mode; the API's types come from `frontend/openapi.json`
  (`npm run types`), never written by hand — after an API change run `python -m tools.export_openapi`
  and commit the file. Every Hungarian text in `src/strings.ts`, every setting in `src/config.ts`,
  the look in `src/styles.css` (variables at the top). Text from the data is shown as text: no
  `dangerouslySetInnerHTML`, no inline `<script>` or `<style>` (the Content Security Policy forbids
  them). Search text never goes into a page address. Runtime dependencies stay `react`, `react-dom`
  and `react-router` unless the change says why another is needed: charts are SVG drawn by React
  (`MonthChart`), no chart library. SVG only as React elements, never from a string: no
  `dangerouslySetInnerHTML`, no `<script>`, `<foreignObject>`, `<style>`, `<use>`, `<image>`, links
  or `href` in it, a number checked to be finite before it becomes a coordinate, colours from
  classes in `src/styles.css`. Imports from `react-router` (`react-router-dom` no longer exists). A
  page's view choices (a tab, a list page, an ordering, an open window) go into the history entry
  (`useRemembered` in `src/history.ts`), not into the address.
- npm runs only in this cloud session and in the Docker build, never on the user's machine. Versions
  in `frontend/package.json` are exact; install with `npm install --before=<cut-off date>
  --ignore-scripts` (the date the request names) and commit `package-lock.json` with it.
- Anything a change defers to production is added to README section 11, "Before production", in
  the same change. Anything it adds to look after (a dependency, a pinned version or image, a known
  future task) is added to README section 12, "Maintenance", in the same change.
- Before finishing any change: `python -m tools.check_contracts` reports no errors,
  `python -m tools.dbt_run parse` prints `dbt parse: ok`, and `pytest` passes; after a change in
  `frontend/`, `npm run build` there passes too.

## Applying a change request

- Apply the steps in order and change nothing else.
- A step that is already present: skip it and say so. Quoted text that cannot be found: do not
  guess — stop that step and report it.
- Run the checks the request lists, commit on a new branch, open a pull request, and report each
  step as done, already present or not found, plus the check results.
