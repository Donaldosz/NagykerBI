# bi-platform

Unified data platform for the ERP, the two webshops and web analytics. Exports are loaded into
PostgreSQL and built up in layers; Metabase shows the result.

```
export files → raw → staging → core → mart → Metabase
```

Covered so far, from the export to the mart: **partners** (`partner_export` → `dim_customer`) and
**invoices** (`vegszamlak`, `vegszamla_sorok` → `fact_invoice`, `fact_invoice_line`, `dim_date`).
**Items** and **item groups** (`cikk_export`, `cikkcsoportok` → `dim_product`, `fact_product_price`,
`bridge_product_link`). The **margin** (`mart_margin.fact_margin_line`), from the costs on the
invoice lines, in a schema of its own that only management and finance read. **Payments**
(`vevoi_szamlak_teljesitesei` → the payment columns of `fact_invoice`, `fact_payment`). **Stock**
and open supplier orders (`keszlet_export`, `szabad_szr_export` → `fact_stock_current`; stock values
in `mart_margin.fact_stock_month_end`). The **revenue target** against revenue, day by day (seed
`revenue_target` → `fact_revenue_pacing`). Each customer's **status** month by month (new,
reactivated, retained, lost), rhythm and growth (`fact_customer_status_month`). Customer
**concentration**: how much of the revenue and the margin the largest customers bring, by year and
over the last 12 months (`fact_customer_concentration_annual`,
`mart_margin.fact_customer_margin_concentration_annual`). Receivables **aging** and
each customer's **payment score** (`fact_invoice.aging_bucket`, `fact_customer_payment_score`). The
data of the **customer lookup** (schemas `lookup` and `lookup_margin`), which only its API reads;
the **API** itself (`api/`: login, sessions, roles, the lookup's endpoints), with its accounts and
access log in the schema `app`; the lookup's **pages** (`frontend/`), served by Caddy, and the
Docker services that run both.

Every command, with what it does: [`command-cheatsheet.md`](command-cheatsheet.md).

**Contents**

1. [How it fits together](#1-how-it-fits-together)
2. [First-time setup](#2-first-time-setup)
3. [Every day](#3-every-day)
4. [The sources](#4-the-sources)
5. [The anonymiser (university phase only)](#5-the-anonymiser-university-phase-only)
6. [dbt: staging, core and mart](#6-dbt-staging-core-and-mart)
7. [Metabase](#7-metabase)
8. [Tests](#8-tests)
9. [Rules of this repository](#9-rules-of-this-repository)
10. [The customer lookup](#10-the-customer-lookup)
11. [Before production](#11-before-production)
12. [Maintenance](#12-maintenance)

## 1. How it fits together

| Layer | Built by | What it holds |
|---|---|---|
| export files | ACTUAL (scheduled) or by hand | stay **outside** the repository; in the university phase they are anonymised first |
| `raw` | the loader | every record of every file as JSON, append-only, never changed |
| `staging` | dbt (views) | the JSON as typed columns, one row per record per file |
| `core` | dbt (tables) | one integrated version of each entity, with history where it matters |
| `mart` | dbt (tables) | the star schema the dashboards read: dimensions and facts |
| `mart_margin` | dbt (tables) | costs, margins and stock values: only management and finance read them (see section 6) |
| `lookup` | dbt (tables) | what the customer lookup's API reads, shaped for its questions (see section 6) |
| `lookup_margin` | dbt (tables) | the lookup's costs and margins, for management and finance only |
| `app` | migrations, the API, `tools.lookup_users` | the API's accounts, sessions and access log — the only state that cannot be rebuilt from the export files: back it up (section 10) |
| `meta` | loader, dbt | every run, every loaded file, every test result (the evaluation reads these) |
| `audit` | dbt (data tests) | the rows some warnings found, for a closer look (see section 6) |

```
docker-compose.yml       Postgres 16, Metabase, the lookup's API and Caddy, bound to localhost only
.env.example             every setting, documented (copy to .env, never commit .env)
requirements.txt         pinned Python packages (includes requirements-api.txt, the API image's)
sources/                 one contract per source; _template.yml explains every key
common/                  settings, contract reader, XML, spreadsheet and CSV readers
anonymiser/              university phase only: real file in, anonymised file out
loader/                  data/inbox → raw.<source_id> + meta
tools/                   migrate, check_contracts, dbt_run, dbt_warnings, db_setup, lookup_users, api_bench,
                         export_openapi, partner_backfill (one-time)
api/                     the customer lookup's API (FastAPI): python -m api; its Dockerfile
frontend/                the lookup's pages (React, TypeScript), Caddy's configuration, the image
                         that builds and serves them; openapi.json, the API's description
sql/                     numbered migrations for meta, raw and app, applied once each, in order
dbt/                     staging, core and mart models; seeds (code lists); data tests
tests/                   pytest; everything under tests/ is invented data
data/                    inbox/ archive/ rejected/ reports/  (git-ignored)
```

## 2. First-time setup

Windows, PowerShell. Needs Docker Desktop (WSL2 backend) and Python 3.12.

```powershell
copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # paste the output into ANON_KEY in .env
# in .env also set every other empty value: the six ANON_*FACTOR_MIN/MAX ranges (their order is in
# .env.example), PGPASSWORD, for Metabase MB_DB_PW, MB_READER_PW, MB_MARGIN_PW, MB_ENCRYPTION_SECRET_KEY,
# and for the lookup LOOKUP_API_PW, LOOKUP_API_MARGIN_PW, LOOKUP_APP_PW (docker-compose.yml and
# tools.db_setup require them)

docker compose up -d postgres              # starts Postgres
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1                 # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt

python -m tools.migrate                    # creates the meta and raw tables
python -m tools.check_contracts            # every contract must say "ok"
python -m tools.dbt_run parse              # must print "dbt parse: ok"
pytest                                     # the database tests are skipped unless BI_TEST_DSN is set
```

* Back up `ANON_KEY` and the six factor ranges (e.g. in a password manager). A new key changes every
  pseudonym and new ranges every anonymised amount, so files anonymised before no longer match new
  ones.
* This PC cannot download from Docker Hub's CDN; images come through Google's mirror (the commands
  are in the cheat sheet, under Docker).

**Metabase, the first time.** Its database must exist before it starts. `<tag>` is the version on
the `image:` line of the metabase service in `docker-compose.yml`, the one place it is set:

```powershell
docker pull mirror.gcr.io/metabase/metabase:<tag>
docker tag mirror.gcr.io/metabase/metabase:<tag> metabase/metabase:<tag>
python -m tools.db_setup          # Metabase's database and users, the lookup API's users, passwords from .env
python -m tools.dbt_run build     # applies the migrations and grants the mart and the margin to their readers
docker compose up -d              # starts Metabase; the first start takes a minute or two
```

Then open http://localhost:3000:

1. Create your own admin account.
2. Add the data: PostgreSQL, host `postgres`, port `5432`, database `bi`, user `metabase_reader`,
   password the `MB_READER_PW` from `.env`. Optionally limit the schemas to `mart`.
3. Skip the sample questions.
4. Add the margin as a second database: the same, but user `metabase_margin`, password the
   `MB_MARGIN_PW` from `.env`, display name e.g. `bi (margin)`, schemas `mart` and `mart_margin`.
   Then, in Admin → Permissions, give only the management and finance groups access to it (see
   section 7).

## 3. Every day

1. Start Docker Desktop (Postgres, Metabase and the lookup start with it; Metabase needs a minute).
2. Open the repo in VS Code, open a terminal, check for `(.venv)` in the prompt.
3. Put the new exports in the export folder (outside the repository), then:

```powershell
# university phase: anonymise every new real file first (production: copy them into data\inbox)
python -m anonymiser.anonymise partner_export "C:\exports\partner_export.xml"
python -m anonymiser.anonymise vegszamlak "C:\exports\vegszamlak_20261016-20261022.xlsx"
python -m anonymiser.anonymise vegszamla_sorok "C:\exports\vegszamla_sorok_20261016-20261022.xlsx"
python -m anonymiser.anonymise vevoi_szamlak_teljesitesei "C:\exports\vevoi_szamlak_teljesitesei_20261016-20261022.xlsx"
python -m anonymiser.anonymise cikk_export "C:\temp\log\cikk_export_<ts>.xml" --full   # the day's newest
python -m anonymiser.anonymise cikkcsoportok "C:\exports\cikkcsoportok.xlsx"            # only when exported (monthly)
python -m anonymiser.anonymise keszlet_export "C:\temp\log\keszlet_export_<ts>.csv"      # the end-of-day file
python -m anonymiser.anonymise szabad_szr_export "C:\temp\log\szabad_szr_export_<ts>.csv"

python -m loader.load partner_export
python -m loader.load vegszamlak
python -m loader.load vegszamla_sorok
python -m loader.load vevoi_szamlak_teljesitesei
python -m loader.load cikk_export
python -m loader.load cikkcsoportok
python -m loader.load keszlet_export
python -m loader.load szabad_szr_export
python -m tools.dbt_run build
```

4. Check the result: the newest loader and dbt rows in `meta.pipeline_run` say `ok`, and the build
   printed no error. Warnings are worth a look: the build explains each one at its end (see
   section 6), and `python -m tools.dbt_warnings` shows them again later.

## 4. The sources

Each export has a contract in `sources/` (format, keys, fields, sensitive and dropped fields,
notes). The contract is the only description of a file: the anonymiser, the loader and
`check_contracts` read it.

### Partner export (`partner_export`)

Scheduled export from ACTUAL: the partners changed in the last few days (a delta), now and then
a full file.

* The anonymiser writes `data/inbox/partner_export_full_<ts>.xml` with `--full`, otherwise
  `partner_export_<ts>.xml` (`<ts>` = the file's modification time; override with
  `--ts YYYY_MM_DD_HH_MM_SS`), plus a provenance report in `data/reports/`.
* The loader loads every matching inbox file, oldest first, then moves it to
  `data/archive/partner_export/<year>/`. Rejected files go to `data/rejected/` with a
  `.reason.txt`. Loading the same file twice does nothing.
* The loader does not need the anonymiser. It also accepts the plain name ACTUAL writes
  (`partner_export.xml`, export time = file modification time). `meta.source_file.provenance`
  says where each file came from: `anonymised` or `synthetic` when a report exists in
  `data/reports/`, otherwise `source`. During the semester this query must return 0:
  `select count(*) from meta.source_file where provenance = 'source'`.

### Partners without a central email (one-time backfill)

The partner export only contains partners with a central email address. The others come once
from ACTUAL's partner list, exported to Excel (customers only), and converted into the
partner_export structure:

```powershell
python -m tools.partner_backfill "F:\BI-system\exports\partnerek_email_nelkul.xlsx"
python -m anonymiser.anonymise partner_export "F:\BI-system\exports\partner_export_backfill_<ts>.xml"
python -m loader.load partner_export
```

* The converter writes `partner_export_backfill_<ts>.xml` next to the Excel (still real data, so
  outside the repo). `meta.source_file.file_kind` becomes `backfill`.
* It stops on a missing column or an empty or repeated partner code. It does not translate names:
  partner group, price column and payment method stay names in the file, and dbt matches them to
  codes (section 6). The summary lists the names it wrote.
* Rows with an email address are skipped: those partners come with the regular export.
* In production, skip the anonymiser: copy the converted file into `data\inbox` and load.

### Invoices (`vegszamlak`, `vegszamla_sorok`)

Two manual Excel exports from the Bizonylatkereső, always for the same period by issue date:
`vegszamlak` (one row per invoice) and `vegszamla_sorok` (one row per invoice line). Save them as
`vegszamlak_<from>-<to>.xlsx` and `vegszamla_sorok_<from>-<to>.xlsx` (dates YYYYMMDD, both days
included) in one folder outside the repository, for example the last 7 days, every day.

* Periods may overlap: core takes each invoice, with all its lines, from the newest file that has
  it. The window can change at any time.
* A day without invoices is a valid, empty file.
* A day that no loaded file covers is reported by the data test `range_files_have_no_gaps` (warn).
* **Invoice numbers** run 1, 2, 3, … in every series (type and year: `VSz-2026`) without gaps and
  start at 1 every January (23/2014. (VI. 30.) NGM rendelet 8. § (1)). `core.invoice` splits the
  number into `invoice_prefix`, `invoice_year` and `invoice_seq`; the data test
  `invoice_numbers_continuous` (warn) reports every missing range between two loaded numbers, and
  before the first number of a year once the loaded files reach back to 1 January. All gaps are
  kept in `audit.invoice_numbers_continuous`. Anonymised files are left out of it (their numbers are
  permuted); the anonymiser checks the real numbers instead. A gap that is checked and explained
  goes into `dbt/seeds/invoice_number_gap_known.csv` with the reason; a row must cover the whole gap.
* **Line numbers** (`S.sz.`) run 1, 2, 3, … in every invoice: `invoice_lines_numbered` (warn,
  `audit.invoice_lines_numbered`) reports an invoice with a hole, i.e. a line missing from the file.
* Anonymising either file needs the other one of the same period in the same folder: the lines
  take their partner code from the header file, and the header's `Nettó` and `Nettó HUF` are
  recomputed from the anonymised lines, rounded as ACTUAL rounds them. The order does not matter.
  Because the anonymised totals always match the lines, the anonymiser first checks the real ones:
  a header total that the real lines do not give stops the run (a line missing or extra). A
  `Nettó HUF` 1 Ft further from zero passes: ACTUAL rounds a few EUR invoices up (section 6, Rounding).
* For the history, export one pair of files per year. A year takes about two minutes per file to
  anonymise.
* Export with the saved column layouts (Változat): `vegszamla-export` for the invoices (with the
  internal note, `Belső megjegyzés`) and `vegszamla-sorok-export` for the lines: 18 columns, no
  invoice-level column, with the delivery note each line was invoiced from (`Bizonylatszám
  (forrás)`) and the item's two costs when the invoice was issued (`Utolsó besz.ár`, `Mérlegelt
  átlagár`, HUF per unit). A lines file in another layout stops the anonymiser (an invoice-level
  column such as `Hová` is unknown there); without the anonymiser, dbt warns about a lines file
  without the cost columns (`invoice_line_files_have_costs`).

### Payments (`vevoi_szamlak_teljesitesei`)

A manual Excel export of the list "Vevői számlák teljesítései", in the saved column layout
`fizetes-export`, filtered on the matching time (Pontozás ideje): one row per invoice whose
payment was matched in the period, with what is still to pay (`Egyenleg`, in the invoice's
currency) and the date of its latest payment. Save it as
`vevoi_szamlak_teljesitesei_<from>-<to>.xlsx`, like the invoices: the last few days, every day.

* One row is an invoice's state, not a payment. Every later payment (or exchange-difference line)
  moves the invoice's matching time, so it appears again in a later file. Keep loading every file:
  core reads each invoice's payments from the changes between its states. Overlaps are harmless.
* An invoice never matched is in no file: it is open in full (from the invoice export).
* Advance invoices (VSzE) are here and in no other export.
* For the history, export one file per year of matching time (the server's load decides the size).
  Each invoice appears once, in the period of its latest matching.
* Before 2023 ACTUAL kept only the day of a matching (`Pontozás ideje` is `YYYY.MM.DD.`): dbt reads
  it as midnight.
* `Zárt` (ACTUAL's closed flag) is not reliable and not in the layout; `Egyenleg` decides.
* The anonymiser needs no other file: amounts get the partner's factor, so a payment equals its
  invoice's anonymised `Bruttó`.

### Items (`cikk_export`)

Scheduled export from ACTUAL: the item catalogue with prices, links between items and every
supplier of an item. The items sit inside `<products>`; the contract says so (`xml.record:
products/product`).

* Today every export is the whole catalogue (about 16 000 items); exports of changed items only
  are planned. Both work: a scheduled file is treated as a delta, and only a file anonymised with
  `--full` (`cikk_export_full_<ts>.xml`) tells core which items no longer exist.
* While every export is complete, load **one file per day**: the day's newest log copy (with export
  file logging on, ACTUAL copies every export to its log folder, by default `c:\temp\log`, with the
  export time in the name). Once exports carry changed items only, load every file, plus a full file
  monthly.
* If a complete export ever arrives split into several files (the manual mentions a 15 000-item
  limit), no part is a full file: anonymise the parts without `--full`.
* The reader refuses a file whose bytes are UTF-8 while it declares ISO-8859-2: an editor re-saved
  it. Use the original from ACTUAL.
* **Stored by content** (`raw_storage: content` in the contract). A complete file repeats ~16 000
  items, nearly all unchanged, so raw keeps every item of every file only as key + content hash
  (`raw.cikk_export_observation`, ~3 MB per complete file) and each distinct content of an item once
  (`raw.cikk_export`). `meta.source_file.stored_count` says how many contents a file added.
* **Old files can be loaded any time.** History is put in order at every build by export time,
  so ACTUAL's old log copies (if found) can be anonymised and loaded later, with the export time in
  their names: the price and item history then starts there. Other sources are the same: a file
  loaded late is never a problem.

```powershell
python -m anonymiser.anonymise cikk_export "C:\temp\log\cikk_export_<ts>.xml" --full
python -m loader.load cikk_export
```

### Item groups (`cikkcsoportok`)

The item group tree, exported by hand from the item group search window to Excel and saved as
`cikkcsoportok.xlsx` (every group, inactive ones included). Items name their group by its code
(`Kód` = `category_id` in `cikk_export`). Export it again whenever groups change; monthly is plenty.

```powershell
python -m anonymiser.anonymise cikkcsoportok "C:\exports\cikkcsoportok.xlsx"
python -m loader.load cikkcsoportok
```

### Stock and supplier orders (`keszlet_export`, `szabad_szr_export`, `visszaigazolas`)

Scheduled exports of ACTUAL's webshop module, as CSV files without a header row: every field ends
with `;`, and the contract's `csv.columns` names them in file order. With export file logging on,
ACTUAL copies each to its log folder with the export time in the name. **The server keeps those
copies for 30 days only, and stock history cannot be exported later**: load (or at least keep)
every day's file.

* `keszlet_export`: the stock on hand of every item exported for the webshop (about 8 200 of the
  ~16 000 items), complete every day at the end of the day: `load_type: full`, so the loader records
  each file as full and an item missing from one is no longer tracked. Only the item code and the
  quantity are used; the supplier's part number is dropped (the item export has it). After the last
  `;` the export pads the line with commas; the reader accepts nothing else there. If ACTUAL is ever
  switched to "changed in the last X days", set `load_type: delta` and load a complete file
  (`keszlet_export_full_<ts>.csv`) monthly; files loaded before keep their kind.
* `szabad_szr_export`: per item, the quantity on open supplier orders that no customer order has
  reserved. Only the orders entered in ACTUAL, which today is not all of them: a lower bound, for a
  quick look per item, not for analysis.
* `visszaigazolas`: the open lines of supplier order confirmations (item, quantity, confirmed date,
  order number). Rarely entered (one in 2026), and ACTUAL makes no file when nothing is open. Loaded
  into raw and staging only; no model is built on it, and it has no freshness limit.
* **Numbers.** A quantity that is not whole has a decimal comma (`2,5`: energy chain is sold by
  the metre, and in less). The staging views read it with `hu_number`; any other shape stops the
  build with the value in the message. The anonymiser keeps the comma, so the university data reads
  like the real files.
* **Encoding.** ISO-8859-2 like the other webshop exports; every real file so far is plain ASCII.
  The reader refuses a file whose bytes are UTF-8 (a re-saved copy, or ACTUAL writing UTF-8 after
  all), so an accented code is never read wrong silently.
* **Size.** A daily stock file is about 2 MB in raw with its indexes, ~0.8 GB a year: plain rows, as
  content storage would save only about a fifth here. Core keeps only the changes (about 250 a day).

```powershell
python -m anonymiser.anonymise keszlet_export "C:\temp\log\keszlet_export_<ts>.csv"
python -m loader.load keszlet_export
```

## 5. The anonymiser (university phase only)

It runs on the company side and turns a real export into an anonymised copy. Production has no
anonymiser: nothing else depends on it. The real file stays **outside** this folder; the
anonymiser refuses input from inside the repo.

* **Allowlist.** Only the fields the contract lists pass. An unknown field stops the run before
  anything is written, so a new field in an ERP update cannot slip through.
* **Pseudonyms** are derived from `ANON_KEY` (HMAC): the same real value gets the same pseudonym in
  every file and every source, and nobody without the key can reverse them.
* **Identifiers printed on documents** get others of the same shape: partner codes
  (`01001 → 52830`) and document numbers (`VSz-2026/00101 → VSz-2026/48213`; type and year kept;
  delivery notes such as `VSl2-2026/00012` likewise).
  Item codes and names become `Cikk <hash>` / `Termék <hash>`, so no public list price can be
  looked up for an item; the links between items carry the same pseudonyms. Two real values never
  share a pseudonym, so every key and join still works. The special items of
  `dbt/seeds/special_item.csv` (the advance item `Előleg`, six deprecated service items) keep their
  codes: dbt recognises them by the code.
* **Suppliers and item groups.** Supplier names become `Szállító <hash>` and their part numbers
  `Szállítói cikk <hash>`, the same in every source. Item group names become `Cikkcsoport <hash>`
  (the top level is mostly a supplier or brand, and lower names can name one too), except the
  generic names the contract keeps; the path of names still matches the groups. Barcodes are
  emptied, ACTUAL's internal item ids replaced by others of the same length.
* **Amounts** are multiplied by a secret factor per partner (the same in every file, between
  `ANON_FACTOR_MIN` and `ANON_FACTOR_MAX` in `.env`; keep those values out of the thesis). Line
  amounts are multiplied exactly and invoice totals recomputed from them, so the anonymised data
  keeps ACTUAL's rounding and every reconciliation holds. Unit prices become the price actually
  charged and the discount is emptied.
* **Item prices and quantities.** Each item has three more secret factors, the same in every file:
  its list and sale prices × a **list factor** of 1 or more (`ANON_LIST_FACTOR_*`), so a list price
  stays above every price charged; its purchase prices (also the costs on the invoice lines) × a
  **cost factor** below every partner factor (`ANON_COST_FACTOR_*`), so a cost stays below every
  price charged and the anonymised margins are not the real ones; and every quantity of
  the item (invoice lines, stock levels) × a **quantity factor** of 1, 2, 4 or 5, with its unit
  prices and unit weight divided by the same. Every amount and total weight stays exact. The
  quantity factor hides volumes in charts; it is not a strong protection, since it can be
  recovered per item from the line quantities (their common divisor).
* **The three ranges** have no defaults: the anonymiser stops while one of the six values is
  missing from `.env`. They are ordered, each above the one before: item cost, what customers pay
  (at most 1), item list price (at least 1); `.env.example` gives the exact conditions.
* **CSV files** (stock, supplier orders) go through the same rules: item codes become `Cikk <hash>`,
  quantities get the item's quantity factor, supplier order numbers another number of the same
  shape. Every column stays in its place (a dropped one empty), and nothing follows the last `;`.
* **Leak check.** Before writing, it checks the fields that pass unchanged for real identifiers
  (emails, phone and tax numbers, company names).
* **Checks on the real data** — what anonymising hides is checked before it is replaced. Header
  totals against their lines (rule `line_total`): a mismatch stops the run, except what the field's
  `check_slack` allows (counted in the report as `within_slack`). Document numbers of the
  contract's `keys.sequence` field (invoices: `Bizonylatszám`): every gap within a series (type and
  year) in the file, and a series not starting at 1 in a file that covers 1 January, is printed as a
  warning with the real numbers; the file is still written.
* **Report:** `data/reports/<file>.json` (record count, rules applied, key fingerprint; the checks
  above as counts only: `line_total_check`, `sequence_check`).

**When the anonymiser stops** — it stops **before writing anything**, on purpose:

| Message | Meaning and fix |
|---|---|
| `Unknown element <x> in record …` | The file has a field the contract does not list. Decide: kept → add it to `fields`; sensitive → also add it to `sensitive` with a rule; not needed → add it to `dropped`. |
| `Unexpected attribute …` | The XML has attributes; contracts cannot describe them yet. |
| `Leak check failed …` | A field that passes through unchanged still contains a real identifier: a real email, phone or tax number of any partner, or a real company name (of any partner as the whole field, of the same partner anywhere in it). The message counts the hits per field, then lists record key, field and where the real value came from — never the value. Usually someone typed it into a free-text field: fix it in ACTUAL, or mark the field sensitive or dropped. |
| `… needs … next to it` | An invoice file without its pair of the same period in the same folder. |
| `… has no lines with …` / `… has no Bizonylatszám …` | The two invoice files were not exported for the same invoices: export both again, together. |
| `… a total does not equal the sum of its lines …` | In the real files a header total (`Nettó`, `Nettó HUF`) is not what its lines give, so a line is missing or extra. The message lists invoice and field, never amounts. Export both files again for the same period, together. |
| `… is not one document number …` | An invoice number in an unexpected format. Tell the developer. |
| `… already exists` | That output name is taken; the file was anonymised before. |
| `Unknown element <Hová> …` (or another invoice column) in `vegszamla_sorok` | The lines were exported in another column layout. Export them again with the layout `vegszamla-sorok-export`. |
| `unexpected element <x> in <y>` / `<x> under <y> holds data` | Data outside the records, or in a list the contract expects empty (e.g. `<categories>` in `cikk_export`). Tell the developer. |
| `… price_id '…' is in neither the list nor the cost values …` | A new price column in `cikk_export`. Decide whether it is a selling or a purchase price and add it to the rule in the contract. |
| `… says it is ISO-8859-2, but its bytes are UTF-8` | An editor re-saved the export. Use the original file from ACTUAL. |
| `… line N: K fields, the contract lists M` / `… after the last field` | A CSV line of another shape: a value holding `;`, or the export changed. Compare the line with `csv.columns` in the contract. |
| `… the contract says ISO-8859-2, but the file's bytes are UTF-8` (CSV) | A re-saved copy, or ACTUAL writes UTF-8: use the original; if ACTUAL itself writes UTF-8, change the contract's `encoding`. |

## 6. dbt: staging, core and mart

dbt turns what the loader put into `raw` into the layers the dashboards read. Run it only through
the wrapper, which reads `.env` and records every build:

```powershell
python -m tools.dbt_run build
```

| Schema | What it holds |
|---|---|
| `staging` | views: the raw JSON as typed columns, one row per record per file; lists (addresses, contacts, extra groups, prices, links, suppliers) as rows of their own. Items: one row per item per file (`stg_product_observation`) and one per distinct content (`stg_product`). Stock, open supplier orders and confirmations (`stg_stock`, `stg_free_supplier_order`, `stg_supplier_order_confirmation`) |
| `core` | `partner`, `partner_address`, `product`, `product_price`, `product_cost`, `stock_level` and `free_supplier_order` with every version (SCD Type 2); contacts, group memberships, item links, substitute groups, item suppliers and the item group tree (current state); `invoice` and `invoice_line` (each invoice from its newest file), `invoice_line_cost`; `payment` and `invoice_payment`; `partner_placeholder`, `product_placeholder`; `code_name`; the seeds |
| `mart` | `dim_customer`, `dim_product`, `dim_date`, `fact_invoice`, `fact_invoice_line`, `fact_payment`, `fact_customer_payment_score`, `fact_invoice_to_settle`, `fact_product_price`, `bridge_product_link`, `fact_revenue_pacing`, `fact_customer_status_month`, `fact_customer_concentration_annual`, `fact_stock_current` |
| `mart_margin` | `fact_margin_line`, `fact_stock_month_end`, `fact_customer_margin_concentration_annual`: costs, margins and stock values. Only `bi_margin_reader` reads it (migration `020`), not the general reader |
| `lookup` | the customer lookup: `customer`, `customer_contact`, `customer_balance`, `customer_open_item`, `customer_invoice`, `invoice_line`, `customer_top_item`, `customer_month`, `customer_lapsed_item`, `item`, `item_substitute`, `item_month`, `item_customer`, `freshness`, `date_window`; the search functions `name_key()` and `code_key()`. Only `lookup_reader` reads it (migration `026`), never Metabase; `lookup_margin` (costs and margins) only `lookup_margin_reader` |
| `lookup_margin` | `invoice_line_margin`, `customer_margin`, `customer_month_margin`, `item_margin`, `item_month_margin`, `item_customer_margin`: the lookup's costs and margins. Only `lookup_margin_reader` reads it |
| `audit` | the rows some warnings found: names a build could not match to a code, items sold without stock data, stock codes no item file has (see below) |

**How a build works**

* Every build recreates the tables from `raw`, so it can be repeated at any time: the result
  depends only on what was loaded.
* The data tests run in the same build. A failing test (error) stops everything built from the
  failing model, so the mart keeps its previous, correct state. A warning does not stop the build.
* Every build is recorded in `meta.pipeline_run` (component `dbt`) and, per model, seed and test,
  in `meta.dbt_result`; the test pass rate for the evaluation comes from there.
* **Explained warnings.** After the build, every test that warned or failed is printed with what
  it means, what to do, and the first 5 rows it found (the test's query run again):

  ```
  WARN  anomaly_source_freshness — 1 row
    The newest file of these sources is older than their limit in dbt/seeds/source_freshness.csv,
    measured at the time of the build: the dashboards show old data for them.
    Do: Export and load the sources listed (in the university phase: anonymise them first). ...
      · source_id=partner_export  newest_data=2026-10-06 16:30:00+02:00  max_age_days=3
  ```

  The same is stored with the result (`meta.dbt_result`: `explanation`, `action`, `sample`), and
  `python -m tools.dbt_warnings` prints it again: the latest run, a given run (`... dbt_warnings 42`),
  or the list of runs with their warnings (`--list`). The texts of the singular tests (one SQL file
  each in `dbt/tests/`) are in `dbt/tests/_tests.yml`; generic tests (`unique`, `relationships`,
  `consistent_per_key`, ...) get a text built from their arguments in `tools/dbt_run.py`.
* PostgreSQL's JIT compiler is off for the dbt models: on these queries compiling took longer than
  it saved. `python -m tools.dbt_run build --vars "{pg_jit: on}"` builds with it, for measuring.

**Partners**

* `core.partner` starts a new version when anything that describes the partner changes.
  `own_contact_name` and `open_invoice_amount` are not versioned; they carry the latest exported
  value. A backfill row never overrides a row from a real export.
* `dim_customer` has one row per partner version. Facts store `customer_key`, the version valid on
  the transaction date (as-was), and `partner_code` (join where `is_current`: as-is). Personal
  details (email, street, tax number, contacts) stay in core.
* Geography: `county` is ACTUAL's own, filled from the postcode. `dim_customer` adds two regions
  from the `hu_county_region` seed: `region`, the company's five sales regions (Pest is Budapest and
  Pest county), and `nuts2_code` / `nuts2_name`, the eight NUTS 2 regions of official statistics.
  They do not nest (Zala is Nyugat-dél but HU22 Nyugat-Dunántúl). Only partners in Hungary (the
  `home_country` var in `dbt/dbt_project.yml`, as ACTUAL names it) or with no country get a region,
  and only for them is a county the seed lacks a warning: a foreign partner's own county (a
  Romanian megye, a Spanish provincia) is ignored. Shipping is analysed by city and postcode.
* `core.partner_contact.is_finance_contact`: the position contains a keyword of the
  `contact_role_keyword` seed (`penzugy`; case and accents don't count). A new role is one seed row
  and one more column calling the `has_contact_role` macro.

**Invoices**

* Each invoice, with all its lines, comes from the newest file that has it (latest period end,
  then latest export), so overlapping exports are harmless. The lines have no dates of their own:
  they take the invoice's (`core.invoice_header`, the newest header of each invoice).
* `fact_invoice_line.delivery_note_number`: the delivery note the line was invoiced from (one per
  line on a weekly collective invoice). The internal note (`Belső megjegyzés`) stays in
  `core.invoice`: free text that can hold anything.
* **Revenue** is `fact_invoice.revenue_huf`: every line except the advance deduction, summed
  exactly and rounded once, half away from zero, as ACTUAL rounds an invoice total. Not `net_huf`:
  an invoice settled by an advance invoice has a total of 0. `line_type` is the sold item's
  `product_type` (see Items): `goods`, `shipping`, `service`, `credit`, `correction` or
  `advance_deduction`.
* **Rounding.** Line amounts are exact and never rounded before summing (`fact_invoice_line.net_huf`
  = net × rate). Two tests that fail the build check every invoice: `Nettó` = the sum of its lines,
  rounded once; `Nettó HUF` = that sum × Árfolyam, rounded once. Measured on the history 2018–2026:
  `Nettó` and every HUF invoice's `Nettó HUF` hold without exception; on 18 of about 4 500 EUR
  invoices ACTUAL's `Nettó HUF` is 1 Ft more (each just below half a forint; how ACTUAL gets there
  is not known), so the test accepts exactly 1 Ft further from zero.
  Revenue stays the lines' sum, 1 Ft below ACTUAL's total on those invoices. A failure means a
  missing line or mismatched files. On anonymised files they cannot fail, since the anonymiser
  recomputes the totals from the lines: it checks the real totals before that (section 5), with
  the same 1 Ft allowance (`check_slack` in the contract).
* **Numbering.** Invoice numbers per series and line numbers per invoice run without gaps:
  `invoice_numbers_continuous` and `invoice_lines_numbered` (both warn, rows in `audit`; section 4,
  Invoices).
* **Payment timing** per invoice: in advance (an advance deducted, a transfer in advance — "Előre
  utalás", both names —, a transfer due on or before its fulfilment or issue day, an online card),
  on credit (a transfer due after both), cash on delivery, immediate (cash, card terminal). A
  prepaid invoice whose fulfilment was moved back to the day the money came keeps its issue day as
  due date, hence the issue day in the rule. The payment method's name is matched to its code as
  below.
* **Storno.** A storno invoice is negative and names its original, so a cancelled pair adds up to
  0. Whether an original is cancelled is read from the storno invoices.
* **Unknown partners.** An invoice whose partner no partner export has delivered gets a placeholder
  row in `dim_customer` (`is_placeholder`), and the test `invoice_partners_known` warns while the
  partner is on invoices of the last 30 days (`recent_invoice_days`; older placeholders, mostly
  partners deleted from ACTUAL, are expected). It disappears by itself once the partner arrives.
  `shipping_addresses_parsed` looks at the same 30 days: an issued invoice cannot be corrected.
  A warning that stops this way stays in `meta.dbt_result` for the runs that had it.
* **Keys.** The mart declares primary and foreign keys in the database: a fact pointing to a
  missing dimension row fails the build, and Metabase sees the links.
* **Reconciliation:** `reconcile_invoice_totals` compares, per month, the invoices and their
  `Nettó HUF` in raw with the mart.

**Items**

* `core.product` starts a new version when anything that describes the item changes (names,
  group, supplier, units, weight, VAT, flags, stock levels). The first version is backdated like a
  partner's. Prices have their own history (`core.product_price`, per price column, not backdated;
  a sale price that is over has no current row). The costs of the item export stay in core; the
  margin takes its costs from the invoice lines (see Margin).
* `fact_invoice_line.product_key` is the item's version on the fulfilment date (as-was);
  `item_code` is the code as invoiced, `product_code` the item's code today, which joins
  `dim_product.product_code` where `is_current` (as-is).
* **Renamed items.** When ACTUAL changes an item's code it keeps its internal id (`primary_id`), so
  `core.product_rename` finds the old code by itself: the old code keeps its versions in
  `dim_product` (`current_product_code` points to today's code), and invoice lines with it get
  today's code as `product_code`. Item sales, in the lookup too, are grouped by `product_code`; the
  lookup lists only today's codes and finds an item by an old one (`former_codes`). A code renamed
  before the first loaded item file is on old invoices only and no file links it: add it to
  `dbt/seeds/name_alias.csv` as `product,<old code as invoiced>,<code today>` (it is then no longer
  a placeholder, and takes today's item's type, e.g. shipping). The seed holds real codes, so in
  anonymised data these lines do not act; renames from the item files do.
* **Product type** (and so an invoice line's `line_type`): the `special_item` seed by item code,
  else the item group's type (`item_group_line_type` seed: 301/305 shipping, 302/303/304/308
  service, 306 advance deduction, 307 credit), else `goods`.
* `dim_product` spells the item group out (main group, levels 2 and 3, own group, path) and has the
  item's **substitute group**: items connected through substitute links, in either direction and
  over several steps. `bridge_product_link` has every link between items.
* `fact_product_price`: list and sale prices over time (`valid_from` inclusive, `valid_to`
  exclusive). Prices do not add up: filter on a date. The purchase price is not in the mart.
* **Unknown items.** An item that invoices name but no item file has (mostly old items deleted
  from ACTUAL) gets a placeholder row in `dim_product`. `invoice_items_known` warns only for items
  sold within 30 days of the newest invoice: old ones are expected. A placeholder you recognise as
  an item of today under an older code: a `product` line in `name_alias.csv` (Renamed items).
* **Reconciliation:** `reconcile_product_count`: every loaded item has one current version in core
  and in the mart.

**Margin** (`mart_margin.fact_margin_line`)

* The costs come from the invoice lines: the item's weighted average cost (`Mérlegelt átlagár`,
  what ACTUAL's margin report uses) and last purchase price when the invoice was issued, in HUF
  per unit, for EUR invoices too. Costs are never in `mart`, which every BI user reads.
* One row per revenue line (every line except the advance deduction), so its revenue adds up to
  `fact_invoice.revenue_huf` (`reconcile_margin_lines`, error). Only **goods** lines with a cost
  are in the margin (`in_margin`); shipping, services and other lines stay in the table with
  their revenue, so a margin chart can show what it leaves out. ACTUAL gives shipping no cost.
* **Cost:** the weighted average; if it is 0, the last purchase price; if that is 0 too, none
  (`cost_source = 'none'`: revenue, not margin; no warning, the line is only marked). A second
  measure, `margin_last_purchase_huf`, uses the last purchase price first. Both cover the same lines.
* **Margin %** = `sum(margin_huf) / sum(revenue_in_margin_huf)`. `revenue_in_margin_huf` is the
  revenue of the lines in the margin (goods with a cost), NULL on the others, so lines without a
  cost do not lower the percentage.
* **Storno.** A storno line takes its original line's cost (same line number and item on the
  cancelled invoice) once the original is loaded, so a cancelled pair's margin is exactly 0.
  `storno_lines_take_original_cost` warns if a storno line finds no such line.
* `invoice_line_files_have_costs` warns about a lines file in use without the cost columns (another
  column layout): export that period again in the right layout and load it.

**Payments** (`fact_invoice` payment columns, `fact_payment`)

* **Paid** means `Egyenleg` = 0: what is still to pay, in the invoice's currency. Open amounts and
  payments are gross (what the customer pays); revenue stays net. An invoice in no payment file is
  open in full. `payment_status`: `paid`, `partially_paid`, `unpaid`.
* **Each invoice's states** (`core.payment_state`): one per matching time, from the newest file that
  has it. A **payment** (`core.payment`, `mart.fact_payment`) is a change of the paid amount between
  two states, dated by that state's `Fizetés dátum`. An exchange-difference line changes no balance,
  so it is no payment and does not move `paid_date` (the day the balance last reached 0). The first
  loaded state of an invoice is one payment of everything paid by then.
* **Money received** = `sum(fact_payment.amount_huf)` by `paid_on`, over every row: a storno pair
  matched against each other cancels out, and the advance invoices (`is_advance_invoice`) are only
  here. `matched_at` (Pontozás ideje) is when the payment was entered: payments are often matched
  days, sometimes months, after they arrived, so past open amounts change when they come in.
* **Exchange differences.** On a paid foreign-currency invoice, `fx_residue_huf` is the HUF ACTUAL
  still shows open (an exchange difference not booked). It is not an open amount; list the invoices
  for finance (command cheat sheet).
* **Lateness** is measured only where the customer has a due date to meet: `counts_for_lateness`, or
  `lateness_exclusion` for the reason why not — `not_on_credit` (prepaid, cash on delivery,
  immediate; there `Fizetés dátum` is when GLS, the terminal or the cash desk settled),
  `storno`, `paid_by_fulfilment` (the money came by the fulfilment day: a credit customer
  prepaying a large order), `paid_date_unknown` (a foreign-currency payment dated over 365 days
  after its due date: the manual exchange-difference cleanup of 2026-09-01 dated old invoices by
  its booking day; `paid_on_known` on `fact_payment`). `days_late` = `paid_date − due_date`
  (negative: early); on an open invoice, `days_past_due` (below) where `counts_for_lateness`.
* **Aging** (`fact_invoice`): `days_past_due` = `payments_known_until − due_date` on every open
  invoice outside a storno pair — also those not counted for lateness, since an unpaid cash-on-delivery
  invoice is owed too — and its band, `aging_bucket` / `aging_bucket_name` (`not_due`, `1_30`,
  `31_60`, `61_90`, `over_90`; sort by `aging_bucket_order`). The bands are rows of the seed
  `aging_bucket` (change a band there); `aging_buckets_cover` (error) checks that they cover every
  day once. The receivables aging report: `sum(open_amount_huf)` by `aging_bucket_name`.
* **Payment score** (`mart.fact_customer_payment_score`, one row per current customer): the
  invoices counted for lateness due within a year (`payment_score_window_days`) before
  `payments_known_until`. Each is on time (paid at most `payment_grace_days`, 3, after its due date
  — a transfer sent on the due date is booked 1–2 working days later), paid late, or open and more
  than the grace days overdue; an open one not yet due, or within the grace days, is not judged
  yet. The overdue open ones count: otherwise a customer who does not pay would look punctual.
  `on_time_share` = on time / judged, `avg_days_late` over the late-paid ones, `payment_rating`:
  `too_few` under 3 judged invoices, `reliable` from 90% on time, `late` under 50%, `mixed` between
  (variables `payment_score_*`; labels in the seed `payment_rating`). For the finance dashboard
  (expected payments by each customer's usual lateness) and the customer lookup.
* **Tests:** `reconcile_payments` (error) — per invoice the payments add up to what its latest
  state says it has paid; `payment_balances_match_amounts` — ACTUAL's balance is the total minus
  what was matched; `paid_invoices_loaded` — a final invoice the payment files name is loaded when
  its issue date is inside the loaded history (only numbers in ACTUAL's format: a document in
  another numbering is in no invoice export); `payments_match_invoices` — the two exports agree on
  partner, currency, gross total and due date (all warn). `range_files_have_no_gaps` covers this
  source too: a day no payment file covers loses the matchings of that day until a later payment.

**Periods** (`mart.dim_date`)

* Relative periods measure to the **reference day**: the last day the loaded invoice files cover
  (macro `source_known_until('vegszamlak')`), never to the clock. On 1 December, before the first
  December file, the newest month is still November, not an empty December; on the anonymised
  copy, whose data ends earlier, "this year" is still its last year with data. Payments measure to
  the last day the payment files cover (`payments_known_until`), as before.
* `dim_date` has four columns for it, and every fact reaches them through its dates (in Metabase
  e.g. Fulfilment Date → Year Offset):
  * `year_offset`: the day's year − the reference day's year (0 this year, −1 last year);
  * `month_offset`: the same in calendar months (0 the reference day's month, −1 the closed month
    before it);
  * `is_ytd`: the day is not after the reference day and falls in the same part of its year (its
    month and day are not after the reference day's; Feb 29 counts as Feb 28, as the revenue
    target's last-year columns match days);
  * `is_last_12_months`: the 12 months up to the reference day, to the day.
* **Which filter answers which question** (instead of `now()` expressions and This month / Previous
  month filters, which follow the clock and are empty in a month's first hours):

  | Question | Filter |
  |---|---|
  | this year so far | Year Offset = 0 |
  | this year against last year to the same day | Year Offset ≥ −1 and Is Ytd |
  | the whole of last year | Year Offset = −1 |
  | the last two years | Year Offset ≥ −1 |
  | the last 3 months, the running one included | Month Offset ≥ −2 |
  | closed months only | Month Offset < 0 |
  | the last 12 months, to the day | Is Last 12 Months |
  | the newest row of the customer status table | Period End → Month Offset = 0 |

* **The window rule:** the N months that end on a day start at `window_start(day, N)`
  (`dbt/macros/periods.sql`): a day is in the window when the same day N months later falls after
  the window's end. At a month end that is exactly the N calendar months; on another day the window
  starts the day after the same day N months earlier, or on the 1st of the next month where that day
  does not exist (a window ending 28 Feb 2029 starts on 1 Mar 2028, not on 29 Feb 2028). The window
  before it ends the day before it starts. `dim_date`, the customer status table, the
  concentration tables and the lookup all use it, so "the last 12 months" holds the same invoices
  everywhere; `window_start_known_days` (error) checks it on days with known answers.

**Revenue target** (`mart.fact_revenue_pacing`, dashboard 2.1)

* The yearly target is the seed `dbt/seeds/revenue_target.csv` (year, net HUF, company level; the
  same revenue as `revenue_huf`, shipping included). In the university phase the value is
  synthetic: set it to anything sensible. `revenue_target_set` warns when the year of the newest
  invoice data has none.
* One row per day. The target is split into months by their average share of revenue in up to three
  earlier full years (a year with revenue in every month; `target_history_years`), or by weekdays
  if there is none; then equally over the month's Monday–Friday days, weekends 0, so the target
  line climbs like revenue does. Public holidays still get a target (a seed for them can come
  later); the gap closes at the month's end. `revenue_target_adds_up` (error): every year's days
  add up to its target.
* `is_known`: the day is within the loaded invoice files; after it the revenue columns are empty.
  `is_pacing_date` marks the day the "vs target" headline measures to: the end of the last complete
  Monday–Sunday week that is known (Dec 31 for a finished year), because invoices are often issued
  days after fulfilment and VGy at the end of the week.
* Last year is compared by **calendar day**, the usual BI convention (not 364 days back, which only
  weekend-driven retail needs). Each of last year's days is moved one year forward and summed onto
  that day: PostgreSQL turns Feb 29 + 1 year into Feb 28 (checked), so that row holds both days and
  no day is lost or counted twice, whatever the grouping.
* In Metabase set Admin → Settings → Localization → First day of the week to Monday (the default
  is Sunday); it decides how the query builder groups and filters by week.

**Customer status** (`mart.fact_customer_status_month`, dashboard 3.1)

* One row per customer and month, for every customer who bought in the 12 months up to the row's
  `period_end` or in the 12 before them (`status_window_months`). A purchase is an invoice that is
  neither a storno nor cancelled by one, by its fulfilment day; revenue is `revenue_huf`.
* **Status:** `new` (bought in the last 12 months, never before), `reactivated` (in the last 12, not
  in the 12 before, but earlier), `retained` (in both), `lost` (in the 12 before only, more than 2
  purchases in all: `occasional_max_invoices`), `lapsed_occasional` (the same with at most 2: a
  one-off buyer gone). A customer who bought in neither window has no row: it moves nothing.
* **Revenue waterfall:** for one month, sum `revenue_change` by status. The 12 months before + new +
  reactivated + retained's change − lost − lapsed_occasional = the last 12 months. A retained
  customer with `revenue_change` below 0 buys less than a year before. `customer_status_reconciles`
  (error): every row's two windows hold exactly the invoices of `fact_invoice`, worked out from
  `period_end` alone.
* **`period_end`** is the last day a row counts to: the month's last day, and in the reference
  day's month the reference day (see Periods). A closed month's windows are its 12 calendar
  months and the 12 before; the newest row's run to the day, so the oldest days drop out one by one
  and a purchase made today counts today. When the reference day is a month's last day, the newest
  row is that closed month. The rows start two windows after the first purchase month (before that
  the earlier window is incomplete). In Metabase: Period End → Month Offset = 0 is the newest row,
  Month Offset < 0 the closed months (for the waterfall and the trend). A closed month still
  changes when an invoice issued later is dated in it.
* **Rhythm:** `days_since_last_invoice` counts to `period_end`. `usual_gap_days` is the median of
  the days between the customer's purchase days within the 24 calendar months up to `period_end`
  (`usual_gap_months`), given at least 4 of them
  (`usual_gap_min_purchase_days`). `is_overdue`: still active, but silent for more than 3 × that
  (`overdue_gap_factor`) and at least 30 days (`overdue_min_days`). Every month has it, so how well
  it warns can be measured on the history: of the customers overdue in a month, how many were lost
  later. On invented data of about 200 000 invoices from 6 000 customers (more than twice the real
  history) the table has about 200 000 rows (25 MB) and builds in about 4 s, most of it the
  median: an average would be about three times quicker, but a holiday would stretch it.
* **Growth** (dashboard 3.3): `growth_class` sorts the retained customers into `growing`,
  `declining` (`revenue_change` more than 10 % of `revenue_prev_12m` up or down:
  `growth_stable_band`) and `stable`; the other statuses have none, their status says it. The sales
  team's list: the newest row's `declining` customers, ordered by `revenue_change` (the largest loss
  in forints first, not the largest percentage).

**Customer concentration** (`mart.fact_customer_concentration_annual`,
`mart_margin.fact_customer_margin_concentration_annual`, dashboard 3.2)

* One row per customer and period. The periods are every calendar year the loaded invoice files
  cover from 1 Jan to 31 Dec and that is over, and the last 12 months up to the files' last day
  (`is_last_12_months`): never a part of a year, so a period is comparable with the others in any
  month. A year whose files end on its 31 Dec is still the last 12 months until a later day is
  loaded. Purchases as in the customer status (storno pairs left out), revenue `revenue_huf`; the
  margin table counts the goods lines in the margin and has a row only for customers with such lines.
* **Ranking:** `revenue_rank` (1 = the largest; equal amounts by partner code, so a top 5 is always 5
  customers), `revenue_share_of_total`, `revenue_cumulative_share` (this customer and every larger
  one), `customer_cumulative_share` (rank ÷ the period's customers); the same with `margin_` in the
  margin table, ranked by margin. In the query builder: the top N's share is
  `revenue_cumulative_share` at rank N; the customers bringing 80 % of the revenue are the Min of
  `revenue_rank` where `revenue_cumulative_share` is at least 0.8; the Pareto curve is
  `revenue_cumulative_share` over `customer_cumulative_share`. For margin % or the margin of the
  largest customers by revenue, join the two tables on `period_end` and `partner_code`.
* A customer below cost ranks last in the margin table with a negative share, so the margin's
  cumulative share passes 1 before it ends at 1: the customers above bring more than the whole
  margin. `customer_concentration_reconciles` (error): every period adds up to `fact_invoice` and
  `fact_margin_line`.
* On anonymised data the shares and ranks are distorted: every partner's amounts are × its own
  factor. The tables are built the same; the write-up shows the effect.

**Stock** (`core.stock_level`, `mart.fact_stock_current`, `mart_margin.fact_stock_month_end`)

* **Only the changes are kept.** `core.stock_level` has one row per stretch of time an item's stock
  stayed the same (SCD Type 2, not backdated): about 250 a day, not 8 000. An item missing from a
  full file is no longer exported: its version from that file is `is_tracked = false` (stock
  unknown). The shared macro `snapshot_observations` (`dbt/macros/source_files.sql`) adds those
  "missing from a full file" rows; `core.free_supplier_order` uses it too (missing = 0 open).
* A file is the stock at the end of the day it was exported; a day's stock is the version valid at
  the end of that day (a file exported after midnight counts for the next day).
* `mart.fact_stock_current` (everyone): one row per current item, tracked or not, with stock, open
  supplier orders (a lower bound) and the last sale day. `is_stock_tracked = false` lists the items
  without stock data. No values here: stock values are costs.
* `mart_margin.fact_stock_month_end` (management and finance): stock of every tracked item at each
  month end, and for the current month at the newest stock day; valued at the weighted average cost
  (what ACTUAL values stock at; the last purchase price for an item never bought; `cost_source` as in
  the margin) and at the HUF list price, both as on that day. The cost history (`core.product_cost`)
  comes from the item export, not the invoice lines: invoice lines carry a cost only on the days an
  item sells, while stock that does not sell is exactly what stock value is about.
* Item codes that only stock files name get a placeholder in `dim_product`, like unknown invoice
  items. Warnings, their rows kept in `audit`: `products_sold_without_stock` (goods sold in the last
  year, `stock_sold_check_days`, without stock data now) and `stock_items_known` (codes in the newest
  stock or open order file that no item file has; also catches an accented code read in the wrong
  encoding).
* **Reconciliation:** `reconcile_stock` (error): the newest full stock file has the same items and
  total quantity as the current stock in core and in the mart.

**Customer lookup** (`lookup`, `lookup_margin`)

* **Why its own schema**, when the data is already in core and the marts: (1) the lookup needs
  personal details the marts leave in core (the default and finance contacts, the central email,
  street and tax number). Its API user cannot read core, where every contact, address, version,
  employee name and internal note is; `lookup` holds only the rows and columns the lookup needs, so
  what the API can ever read is exactly what is in the schema (data protection by default, GDPR
  Art. 25(2)); (2) one schema per reader is one boundary each: Metabase `mart` (+ `mart_margin`),
  the lookup API `lookup` (+ `lookup_margin`), checked for every table by one test; (3) a stable
  interface: the marts follow the dashboards and change with them, the lookup is the API's
  contract (a read model); (4) answers precomputed per customer, indexed for one customer at a time.
* **Tables, not views:** dbt rebuilds a table by renaming the old one and dropping it with
  `cascade`, which drops a view on it too (checked); views on the marts would vanish during every
  build until rebuilt, and after a partial build until the next full one.
* **The logic stays in the marts** (aging, payment score), where the dashboards use it too. The
  lookup models only select, filter and join; their own work is the search keys, the contact filter
  (only the default and the finance contact), the rankings and monthly sums below, and the open
  balance per currency.
* **Sales** of an item are the lines of macro `sold_lines` (`dbt/macros/sales.sql`): goods with a
  positive quantity, storno pairs left out. The top items, an item's buyers, its months and the lapsed
  items all count from it (and the last sale day of `fact_stock_current`), so they agree.
* **Search:** `name_key` (a name as `normalise_name` compares it) and `code_key` (a code's letters and
  digits, lower case: `PU 6,35/4,35N` → `pu635435n`). The API normalises what is typed with the SQL
  functions `lookup.name_key(text)` and `lookup.code_key(text)`, made from the same macros (the
  pre-hook of `lookup.customer`), and searches with `strpos(name_key, lookup.name_key(…)) > 0` — no
  `LIKE`, so a typed `%` matches nothing special. Names that differ only in accents get the same key:
  the search lists every match with its partner code, city and group, and never picks one.
* **The window** (`date_window`, one row): the lookup's figures over "the last 12 months" count the
  `lookup_window_months` (12) up to the reference day (see Periods: the same days as a dashboard's
  Is Last 12 Months), and a customer's earlier revenue the 12 before them; the pages' labels show
  the length from here (`GET date-window`), so they follow the setting. The payment score keeps its
  own window in days (`payment_score_window_days`), counted to the last day payments are known.
* **Top items** (`customer_top_item`): the goods a customer bought within the window, in two
  rankings — by the number of invoices (what they order
  again and again) and by revenue — the first `lookup_top_items` (20) of either; a rank is empty
  outside its list. `last_net_unit_price`: what they last paid per unit after the discount. An
  item's buyers (`item_customer`) are the same figures ranked per item, by number of invoices and by
  quantity; both come from the ephemeral `lookup_recent_sales`.
* **Monthly charts:** always 12 calendar months, not a setting. `item_month` (an item's quantity
  and revenue per month, the 12 months up to the reference day's month) and `customer_month` (a
  customer's revenue, 24 months, to compare each of the last 12 with the same month a year earlier:
  `revenue_huf` of `fact_invoice`, the status strip's revenue); 0 in a month without sales; the newest
  month `is_partial` until it is over (macro `chart_months`). `lookup_margin` has the margin per month
  of both, and an item's margin per buyer.
* **Lapsed items** (`customer_lapsed_item`): what a customer had on at least `lapsed_min_invoices`
  (3) invoices within the window before the last `lapsed_quiet_days` (90) up to the reference day, and
  not at all in those days; the first `lapsed_items` (5), the most invoices first.
* **Substitutes** (`item_substitute`): the other members of an item's substitute group
  (`core.substitute_group`) that are items of ours; one in no item file and on no invoice is left out.
* **Costs** (`lookup_margin.item_margin`): the weighted average cost and the last purchase price
  now, with the day each was first seen, and the margin on the list price (on the weighted average,
  else the last purchase price, as the margin counts it).
* **Stock** in `lookup.item` is the previous day's closing stock (the newest stock file), not live:
  the BI never queries the ERP. An item without stock data has no quantity (not 0).
* `lookup.freshness`: the newest data of each source and its allowed age, so the lookup can say
  "as of" and warn about old data (the rule of `anomaly_source_freshness`, macro `source_newest_data`);
  for invoices and payments, whose files cover whole days, also the last day covered (`known_until`),
  the day the pages show for them.
* **Reconciliation:** `reconcile_lookup` (error): as many customers, invoices, lines, margin lines
  and items as the marts, the customers' open balances add up to the open invoices, and the monthly
  charts add up to the marts over their months.

**Anomaly checks** (warn; valid data that looks wrong; thresholds in `dbt/dbt_project.yml`)

* `anomaly_full_file_volume`: a full file with under 90% of the previous full file's records. Every
  file of a full source counts (stock, item groups), except the lists of open items in
  `full_file_volume_exempt` (open supplier orders, confirmations), which shrink when items arrive.
* `anomaly_range_file_volume`: a range file (covering at least 3 days) with under a third of the
  usual records per day (the median of the previous 10 files).
* `anomaly_source_freshness`: a source's newest file older than its limit in
  `dbt/seeds/source_freshness.csv` (3 days for the daily exports, 45 for item groups; none for the
  supplier order confirmations). It is also
  the freshness measure of the evaluation. `--vars "{as_of: '2026-11-03 08:00+01'}"` measures at
  another time.
* `anomaly_list_price_jumps`: a list price that moved more than 50% in one step.
* `products_have_known_group`, `item_group_paths_match`: an item whose group is missing from the
  newest item group file; a group path that does not match its parents.

**Code lists and names**

* Code lists whose meaning appears in no export are seeds: `dbt/seeds/*.csv` (payment methods,
  price columns, currencies and their decimals, invoice types including the advance invoice, special
  items, payment timing, counties and their regions, contact roles, the yearly revenue target, aging
  bands, payment ratings). Every build reloads them whole
  (`+full_refresh: true`), so a new column in a seed needs nothing more than the build.
* Dates and times are read by `hu_date` / `hu_timestamp` (`dbt/macros/source_formats.sql`): only the
  formats listed there; any other value stops the build and the error shows it. A time is Budapest
  local time.
* Names instead of codes (the backfill, invoices) are matched to codes in `core` and nowhere else:
  `join_code` looks a name up in `core.code_name`, every name of every code list plus the old names
  in `dbt/seeds/name_alias.csv`. Case, accents, spacing and the kind of dash don't matter. A name
  that matches only by its beginning, or not at all, is a warning, and the names are kept in the
  `audit` schema. Fix: add the name to `name_alias.csv`, then build again. A renamed code is one
  line there, not a new code. A name ACTUAL no longer has (a retired partner group) gets an empty
  code: it matches (`matched_by` = `retired`), gets no code and no longer warns.

## 7. Metabase

The dashboards. Metabase reads only the `mart` schema, through the read-only user
`metabase_reader` (migration `013`): the personal data in `core` is out of its reach, and it cannot
change anything. All logic stays in dbt; questions in Metabase are simple queries on mart tables.

* **The margin** has its own connection: user `metabase_margin` (migration `020`), which reads
  `mart` and `mart_margin` (margins and stock values). Give only the management and finance groups access to that database
  in Metabase (Admin → Permissions); the general connection cannot read `mart_margin` at all,
  because PostgreSQL refuses it, whatever Metabase's settings say.
* Metabase keeps its own settings, questions and dashboards in its own database, `metabase`, on
  the same Postgres server. Back it up (cheat sheet): they exist nowhere else, because the free
  edition cannot export them to files.
* After new mart tables or columns: Admin → Databases → bi → "Sync database schema now".
* Upgrading: pull and tag the new version, change the image tag in `docker-compose.yml`, back up
  the `metabase` database, then `docker compose up -d`. Metabase updates its own database on start.
  Version 64 is a long-term support release with security fixes until December 2027.

## 8. Tests

```powershell
pytest
```

* The tests use invented data only (`tests/fixtures/`, `tests/invoice_samples.py`,
  `tests/payment_samples.py`, `tests/product_samples.py`, `tests/stock_samples.py`).
* The database tests never depend on what you maintain: they build with their own dbt settings
  (`TEST_SETTINGS` in `tests/conftest.py`) and their own rows for the seeds the invented data relies
  on (`SAMPLE_SEEDS`: payment methods, price columns, name aliases, the finance keyword, the revenue
  target, known invoice-number gaps, freshness limits). Edit those seeds and tune
  `dbt/dbt_project.yml` freely; the real values are checked by the real build
  (`python -m tools.dbt_run build`), not by `pytest`.
* The database tests need a separate, **empty** database, because they drop and recreate the
  `meta`, `raw`, `staging`, `core`, `mart`, `mart_margin`, `lookup`, `lookup_margin`, `app` and
  `audit` schemas. Set `BI_TEST_DSN` once in `.env`
  (see `.env.example`; the password comes from `PGPASSWORD`), or for one terminal only:

```powershell
docker exec bi-postgres createdb -U bi bi_test
$env:BI_TEST_DSN = "postgresql://bi@127.0.0.1:5432/bi_test"
pytest
```

* The lookup's pages have no tests of their own: their build type-checks them (strict TypeScript)
  against the API's description, and `tests/test_openapi.py` keeps that description equal to the
  API. The security rules are enforced by the API and tested in `tests/test_api.py`.

## 9. Rules of this repository

* Real exports are never stored in the repo. `data/` and `.env` are git-ignored.
* Never edit a migration that has been applied; add a new numbered file in `sql/`. Migrations shape
  `meta`, `raw` and `app` (the API's state); dbt never touches `app`. `meta.schema_migration` keeps
  a checksum of every applied file (line endings and a byte order mark do not count), and every
  migration run (also the one the loader, `tools.dbt_run`, `tools.db_setup` and
  `tools.lookup_users` start with) stops before applying anything if an applied file was edited or
  deleted. Undo the edit; only an edit that changes nothing the database does (a comment, spacing)
  is accepted with `python -m tools.migrate --accept-changed <file>`.
* Every raw table has the same shape and is append-only: every row of every file is kept.
  What changed is decided in `core`, by comparing each row with the previous one of the same key.
  The exception is a source stored by content (`cikk_export`): every record of every file is kept
  as key + content hash, each distinct content once. Files can be loaded in any order either way.
* `staging`, `core` and `mart` are built only by dbt, always from `raw`. Never edit them by hand.
* The lookup's pages are built only inside Docker: no `npm install` on a machine with company data
  (section 10).
* What a change defers to production goes into section 11, what it adds to look after (a dependency,
  a pinned version, a future task) into section 12, in the same change.

## 10. The customer lookup

The customer lookup (M4) answers a phone call: who is this customer, how much do they owe, do they
pay on time, what do they buy, is it in stock. Three parts, one address:

| Part | Where | Runs as |
|---|---|---|
| the pages | `frontend/` (React 19, React Router 8, TypeScript, Vite) | static files, served by Caddy |
| the web server | `frontend/Caddyfile` | the Docker service `caddy`: the pages, `/api/` passed on, security headers |
| the API | `api/` (FastAPI) | the Docker service `api`, or `python -m api` on this machine |

The pages and the API share one address, so the browser sends the session cookie to the API and no
cross-origin rules (CORS) are needed.

**Running it.** The first time, the three base images come through the mirror like the others
(command cheat sheet, Docker); then:

```powershell
docker compose up -d --build       # Postgres, Metabase, the API and Caddy; the first build takes minutes
start http://localhost:8080        # log in with an account made by tools.lookup_users
```

`--build` rebuilds the two images after a change in `api/` or `frontend/`; without it Docker uses the
ones it has. Node is never installed on this machine: the pages are built inside Docker (the decision
is below). `python -m api` still runs the API alone on port 8000, with `/docs` when `API_DEV=true`.
Plain http works here: Chrome, Edge and Firefox accept the `__Host-` session cookie from
`http://localhost` (use `localhost`, not `127.0.0.1`). On the server the address is https (section 11).

**The pages** (in Hungarian; their addresses too):

| Address | Page |
|---|---|
| `/belepes`, `/jelszo` | login; password change (forced after a temporary password) |
| `/` | how current each source is |
| `/vevo/{partner code}` | the customer: a status strip (open and overdue amounts, payment rating, revenue with its months in a window, open amounts by days late), open items, invoices (10 a page), top items by invoices or by revenue with stock, lapsed items, payment terms, contacts, the note; the margin for the margin roles, first in the side column |
| `/szamla?szam=…` | an invoice (with the customer's name) and its lines; each line's cost and margin for the margin roles |
| `/cikk?kod=…` | an item: list price and EUR export price, the previous day's closing stock, the open supplier order, the estimated delivery time; sales per month (a chart), substitutes with stock, its buyers by invoices or by quantity; for the margin roles its costs, margin over the year, per month and per buyer |

* The search is in the top bar of every page: customers or items, results from 2 characters on,
  ↑ ↓ Enter and Esc, and `/` from anywhere. The search text stays in the page's memory: never in the
  address, never in a log.
* Each section of the customer page has its own endpoint and loads on its own, so a slow or failing
  section does not hold up the rest.
* Where the customer page's two columns do not fit side by side (under 1100 px), a switch under the
  status strip shows one group at a time: Számlák (open items, invoices), Cikkek (top and lapsed
  items), Adatlap (margin, payment, contacts, note). The chosen group, the invoice page and the
  orderings are kept in the browser history entry (`src/history.ts`), not in the address: the back
  button returns to them. The monthly window opens the same way, so the back button closes it too.
* The first column of every table (invoice number, item code, customer) stays in place when the table
  is swiped sideways; a rank or line number stands small before it.
* The charts are SVG drawn by React (`src/components/MonthChart.tsx`): bars per month on the left
  axis, and for the margin roles the margin % as a line on a right axis from 0. Pointing at a
  month (mouse over, a tap, keyboard focus; the arrow keys move along) shows its figures in a small
  table beside its column; nothing is shown otherwise, and a second tap or one outside the chart
  hides it. The customer's monthly window is wide on a large screen. No chart library: two small
  charts do not justify a dependency. The SVG is only ever React elements (no markup from a
  string, nothing in it that runs or loads anything), coloured from `styles.css`.
* The stale-data warning groups the sources by the last day of their data (for invoices and
  payments the last day their files cover, not the midnight after it), the oldest day first, with a
  link to the start page's table; on a phone it is one line: how many sources, the oldest day.
* The name and role in the top bar open the account menu (password change, logout). After a
  search result is opened, the search box empties.
* After a lost session the login page comes, then the page the user was on (only an address on this
  site is accepted as the way back).
* The pages hide what a role may not see; the API refuses it anyway.
* Texts: `frontend/src/strings.ts`; settings: `frontend/src/config.ts`; the look:
  `frontend/src/styles.css` (colours, type and spacing are the variables at its top). Amounts arrive
  as decimal strings and are formatted without floating point.

**The contract between the API and the pages.** `frontend/openapi.json` is the API's description,
written by `python -m tools.export_openapi` and committed. The pages' build generates their
TypeScript types from it, so a page that reads a field the API does not send fails the build, and
`tests/test_openapi.py` fails when the file no longer matches the API. After changing the API: run
the export, commit the file, rebuild.

1. Change what the API sends; `pytest` then fails in `tests/test_openapi.py`.
2. Run `python -m tools.export_openapi` and commit `frontend/openapi.json`.
3. Rebuild the pages, `docker compose up -d --build` on your machine. A page that no longer fits
   stops the build, with its file and line.
4. Fix those pages, then rebuild.

**Caddy** (`frontend/Caddyfile`):

* The site address is `LOOKUP_SITE` (`.env`). With an https address Caddy gets and renews the
  certificate itself.
* The pages get a strict Content Security Policy (only their own scripts, styles, images and
  connections; no framing; no form sent elsewhere), `nosniff`, no referrer, HSTS, and the browser
  features they do not use switched off. The API's answers keep the API's own headers.
* The start page is always checked for a newer version; the built files under `/assets/` (their
  names change with their content) are cached for a year, and a missing one is a 404.
* No access log: the API logs every request without the query string, and a Caddy log would keep it.
* Caddy replaces any `X-Forwarded-For` a browser sends with the caller's real address, and the API
  believes only that header (`API_FORWARDED_ALLOW_IPS`), so the login limit per address and the
  access log see the real caller, not Caddy.

**Docker** (`docker-compose.yml`):

* `api` (`api/Dockerfile`): Python 3.12 slim with only `requirements-api.txt`, `common/` and `api/`,
  running as an ordinary user; port 8000 is not published; its health check calls `/api/v1/health`.
  It gets the three lookup passwords and the `API_*` settings only: not the owner's password, not
  `ANON_KEY`.
* `caddy` (`frontend/Dockerfile`): Node builds the pages (`npm ci --ignore-scripts` from the lock
  file), then the image is Caddy and the built files, nothing else. Published on `127.0.0.1:8080`.
* Two networks: Caddy shares `web` with the API only; the API also reaches Postgres. The one service
  that faces users cannot reach the database.
* `.dockerignore` keeps `.env`, `data/` and local packages out of every build.

**Pages built only in Docker** (an architectural decision)

* *Decision:* the pages are built inside the Docker build (`frontend/Dockerfile`). Node and npm are
  never installed on the machine that holds company data, and never run on the server.
* *Why:* npm packages can run code when they are installed, and maintainers' accounts have been
  taken over to publish poisoned versions (the September 2025 incidents). In the build they install
  with `--ignore-scripts`, from a lock file made with a cut-off date (section 12), in a container that
  sees only `frontend/`.
* *Rejected:* Vite's development server on this machine: changes show instantly, but Node and every
  package would sit next to the company's files.
* *Consequences:* a change to the pages shows after `docker compose up -d --build` (about a minute),
  not instantly. Live reload (`npm run dev`) is for an environment without company data, such as the
  cloud session.
* *Measured:* the size of the built JavaScript and the number of npm packages (command cheat sheet,
  Measurements).

**The API.** Login, sessions, roles and the endpoints the pages call. FastAPI, in `api/`; it reads the
`lookup` schemas and keeps its own state in `app`.

**Accounts and database users.** People log in with their own username and password; the database
keeps only an Argon2id hash (`app.user_account`). Accounts are made and changed only with
`python -m tools.lookup_users` (the runbook is in the command cheat sheet), never by the API. The
API itself reaches Postgres as three users of its own, with passwords from `.env`:

| Database user | Reads | Used for |
|---|---|---|
| `lookup_api` | `lookup` | requests of the role `staff` |
| `lookup_api_margin` | `lookup`, `lookup_margin` | requests of `management`, `finance`, `admin` |
| `lookup_app` | `app` (accounts: read, login columns only; sessions; access log: add and read, never change) | login, sessions, the access log |

So a person's role decides which database user the API uses for them, and PostgreSQL refuses a
staff request costs and margins even if the API code asked for them.

**Endpoints** (`/api/v1`; the version is insurance for a second client, not a plan):

| Endpoint | Who | What |
|---|---|---|
| `POST auth/login`, `POST auth/logout`, `POST auth/password`, `GET auth/me` | anyone / logged in | session cookie; password change; who am I |
| `GET health` | anyone | is the API up and its database reachable (no data) |
| `GET freshness` | logged in | how current each source is, and whether it is older than its limit |
| `GET date-window` | logged in | how long the lookup's windows are (`lookup.date_window`), for the labels |
| `GET customers?q=` | logged in | search: name (case and accents do not matter), partner code, tax number; at most 20 hits |
| `GET customers/{code}` | logged in | details, default and finance contact, balance per currency, payment score (logged) |
| `GET customers/{code}/open-items`, `…/invoices?page=&size=`, `…/top-items?by=invoices\|revenue` | logged in | open invoices with aging; invoices in pages (≤ 100); top items with stock |
| `GET customers/{code}/months`, `…/lapsed-items` | logged in | revenue per month (24 months); lapsed items |
| `GET invoice?number=` | logged in | an invoice, the customer's name and the lines (logged) |
| `GET items?q=`, `GET item?code=` | logged in | item search (code without punctuation, or name); list price, EUR export price and stock |
| `GET item/substitutes?code=`, `…/months?code=`, `…/customers?code=&by=invoices\|quantity` | logged in | substitutes with stock; sales per month; buyers |
| `GET customers/{code}/margin`, `GET invoice/margin?number=`, `GET item/margin?code=` | management, finance, admin | the customer's margin (with its months); each line's cost and margin; an item's costs and margin (over the year, per month, per buyer) |

Invoice numbers and item codes contain `/`, so they are query parameters. Costs and margins have
endpoints of their own instead of extra fields: the authorization is then per route (a staff user
gets 403), each answer has one response model, and no staff answer can carry a margin field.

**Security rules** (approved; the standards: OWASP API Security Top 10 2023, OWASP ASVS 5.0, NIST SP
800-63B-4, the OWASP cheat sheets on passwords, sessions and CSRF):

* **Passwords:** 15–128 characters, no rules on character classes, no expiry; refused when they contain
  the username, a part of the name, a blocked word (`API_PASSWORD_BLOCKED_WORDS` adds the company's)
  or fewer than 4 different characters. Argon2id at argon2-cffi's defaults (64 MiB, 3 passes, 4
  lanes; above the OWASP minimum); a hash with older settings is renewed at the next login, the only
  moment the plain password is at hand.
* **Login:** the same answer for a wrong password and an unknown user (which is checked against a
  dummy hash, so the time does not tell either). 10 failures for an account since its last good
  login within 15 minutes, or 30 from one address, and logins wait (429).
* **Sessions:** a 256-bit random token in the cookie `__Host-lookup_session` (HttpOnly, Secure,
  SameSite=Strict); the database keeps only its SHA-256. Ends after 30 minutes without a request, 10
  hours after login, at logout (deleted on the server), and for every session of a user whose
  password, role or account changes. A temporary password must be changed before anything else.
* **CSRF:** login, logout and password change need the header `X-Requested-With: bi-lookup` (a form
  on another site cannot send it) and an `Origin` in `API_ORIGINS`. No CORS at all: the pages and
  the API share one address.
* **Every route is closed by default** (`require_user`); `tests/test_api.py` calls every route of the
  generated OpenAPI description without a session and expects 401. Response models are allow-lists
  (`api/models.py`).
* **No more than needed leaves:** searches need 2 characters and give 20 hits, no "list all", pages of
  at most 100, 120 requests per user per minute; opening a customer or an invoice is logged (who,
  when, which, from where), the search text never. Every answer: `Cache-Control: no-store`, `nosniff`,
  no framing, no referrer, an `X-Request-ID`. Errors are codes (`{"error": "session_expired"}`),
  never a stack trace, never the input echoed back. The request log line has the route template,
  never the query string.
* **API documentation** (`/docs`, `/redoc`, `/openapi.json`) only with `API_DEV=true`.
  `python -m tools.export_openapi` writes the description to a file without starting anything.
* **Quantum-safe:** the platform's own protection is symmetric cryptography and hashes only —
  Argon2id for the passwords, a random token and its SHA-256 for the sessions, HMAC-SHA256 in the
  anonymiser, a secret key for the database passwords Metabase keeps (`MB_ENCRYPTION_SECRET_KEY`). A
  quantum computer does not break these: at most it halves their strength, and 256-bit keys and
  hashes leave enough. The code has no RSA, no JWT and no public-key encryption. What a quantum
  computer would break is the classic key exchange of today's connections, so traffic recorded now
  could be read later: HTTPS, SSH, the VPN and the backups are set up against that (section 11,
  Quantum-safe connections and backups). Certificates and other signatures need nothing now: forging
  one needs a quantum computer at the moment of the attack, and they move on with Let's Encrypt,
  Caddy, OpenSSH and the browsers.

**Synchronous API** (an architectural decision)

* *Decision:* every handler is an ordinary `def`; FastAPI runs them in its thread pool (40
  threads). One process (`python -m api`, one uvicorn worker), connection pools of 5 per database
  user.
* *Why:* about ten users, a few requests a second at the busiest, each answered by millisecond
  queries on indexed tables: 40 threads is far beyond the need. The code stays like the rest of the
  project (synchronous psycopg, as in the loader and the tools); `tools.lookup_users` shares it;
  errors and tests are simpler. And no blocking call can freeze everyone: the deliberately slow
  password hash only delays its own request, whereas in an async server a single blocking call (that
  hash, if not moved off the event loop) stalls every user at once.
* *Rejected:* async handlers (`async def`, an asyncpg or async psycopg pool). They serve thousands of
  open connections cheaply, which this load never needs, at the price of every function on the path
  being async and nothing blocking.
* *Consequences:* at most 40 requests in progress per process, the 41st waits; a request that cannot
  get a database connection within 5 s gets 503 (`busy`). The request limit is counted in memory,
  which is right only for one process: more processes would need it in the database. A crashed
  process is restarted by Docker in seconds, an error for everyone meanwhile. No live push
  (websockets, server-sent events) — none is planned, and FastAPI allows async routes beside sync
  ones if one ever is. Python's GIL does not matter: the time is spent waiting for PostgreSQL, and
  Argon2 runs in C.
* *Measured:* `python -m tools.api_bench` — p50/p95/max per endpoint, one client or several at once
  (`--parallel 20`), for requirement N1 (p95 under 2 s on 10× data; our target 300 ms).

**Backup.** The `app` schema is in the `bi` database, so the usual backup of `bi` (command cheat
sheet) keeps the accounts and the access log; until now everything in `bi` could be rebuilt from the
export files, `app` cannot. The access log is kept 12 months (`tools.lookup_users purge`, daily).

## 11. Before production

What must be done or decided before the platform runs on real data for real users. **Rule: anything
a change defers to production is added here in the same change.**

**Host**

* [ ] Where the platform runs: **Lightsail**, in an EU region, or **a server on site**: a machine of
  its own, never the ERP server (it would compete with ACTUAL for the machine and widen the attack
  surface of the most critical one). An item marked (Lightsail) or (on site) applies to that choice
  only.
* [ ] (on site) Nothing on it reachable from the internet. Let's Encrypt cannot check a server it
  cannot reach, so the HTTPS certificate comes from a DNS challenge (a Caddy image built with the
  DNS provider's module, then a row in section 12) or from Caddy's own certificate authority
  (`tls internal`), its root certificate installed on every device. Remote work through a VPN into
  the office network, with a pre-shared key for every peer as below.

**Network and HTTPS**

* [x] Caddy in front of the API and the lookup's pages (section 10).
* [ ] A Compose file for the server: Caddy publishes 80 and 443 (TCP, and 443/UDP for HTTP/3) instead
  of `127.0.0.1:8080`, `LOOKUP_SITE` = the https address, a DNS record pointing at the server (on
  site: in the office network's DNS); the `caddy_data` volume (the certificates) kept across updates.
* [ ] (Lightsail) Lightsail firewall: 443 only from the office's public IP, 80 open only for the
  certificate (Caddy answers it with the ACME challenge and a redirect); Postgres, Metabase and the
  API ports closed to the outside.
* [ ] (Lightsail) Check that the office's public IP is fixed; if not, everyone uses the VPN.
* [ ] (Lightsail) WireGuard for remote work: one peer per device, each with its own pre-shared key (below), the
  BI host name in the laptop's hosts file pointing at the VPN address. Never port forwarding. The
  steps are written with the server change, where they can be tried.
* [ ] Metabase behind Caddy on a host name of its own (e.g. `metabase.<domain>`), never under a path
  of the lookup's: on the same host name Metabase's scripts would run on the lookup's origin and could
  call the API with the user's session. `MB_SITE_URL` with its https address.
* [ ] After the first logins on the server, check that `app.access_log` shows the callers' addresses
  and not Docker's (on a development machine Docker Desktop may show its own gateway instead).

**Quantum-safe connections and backups** (why: section 10, Security rules)

The aim: nothing recorded on the way today can be read later, even once a quantum computer breaks
the classic key exchanges (X25519, RSA). The hybrid methods below add a post-quantum part to the
classic one, so they are never weaker than before. The commands are in the cheat sheet (Server:
quantum-safe setup).

* [ ] HTTPS: Caddy offers the hybrid key exchange `X25519MLKEM768` by default (since 2.10; ours is
  2.11), and current Chrome, Edge, Firefox and Safari 26 (iOS 26, macOS 26) use it. Check it once from
  every kind of device that will open the lookup or Metabase: on a desktop, Chrome's or Edge's
  DevTools → Privacy and security → the site's origin → Connection names `X25519MLKEM768`; on a phone,
  Cloudflare Radar's browser check (radar.cloudflare.com/post-quantum) tells whether the browser can.
  When every device passes, make it a requirement in the server's Caddyfile
  (`tls { curves x25519mlkem768 }`): an old browser then gets no connection instead of a classic one.
* [ ] WireGuard: a pre-shared key for every peer (`PresharedKey`, in the server's and in the device's
  `[Peer]` block). WireGuard's own key exchange is classic; the pre-shared key is mixed into every
  session key, so a recording of the tunnel stays unreadable. A device's configuration, with its
  pre-shared key, travels by hand (a USB stick), never by e-mail or chat. Tailscale is no
  alternative: it cannot set pre-shared keys.
* [ ] SSH to the server: key login only, and only post-quantum key exchanges allowed (`KexAlgorithms`:
  the names `ssh -Q kex` lists with `mlkem` or `sntrup`; Ubuntu 24.04's OpenSSH 9.6 has
  `sntrup761x25519-sha512@openssh.com`, Ubuntu 26.04's OpenSSH 10 also `mlkem768x25519-sha256`).
  The admin's computer needs OpenSSH 9.0 or newer (`ssh -V`; Windows' built-in client can be older —
  then the current Win32-OpenSSH release); `ssh -v` shows the exchange used. If Lightsail's
  browser-based SSH stops connecting after this, it offered only classic exchanges: leave it so.
* [ ] (Lightsail) The exports reach the server only through the WireGuard tunnel or by SFTP over that
  SSH (OpenSSH's own `sftp` or `scp`, checked with `ssh -v` on the computer that sends them). Never by
  HTTPS or FTPS from the ERP server (Windows Server 2012 has no TLS 1.3, so no quantum-safe
  exchange), and no file share (SMB) or FTP over the internet at all. On site they stay inside the
  office network.

**The API**

* [x] `API_DEV=false` (no `/docs`) and `API_ORIGINS` = `LOOKUP_SITE` in the Docker service.
* [ ] The lookup's pages and the API on the **same host name**: another domain would need CORS and
  would break the `SameSite=Strict` session cookie.
* [x] Behind Caddy, uvicorn believes Caddy's forwarded header (`API_FORWARDED_ALLOW_IPS` in
  `docker-compose.yml`), so the access log and the login limit per address see the real caller.
* [ ] `API_PASSWORD_BLOCKED_WORDS` with the company's name and products.
* [ ] `tools.lookup_users purge` scheduled daily, with the build. (It needs the database owner, as the
  API's own user may only add to the access log; it waits for the build's scheduling.)
* [ ] Where the pipeline and the tools (loader, dbt, `tools.lookup_users`) run on the server: they are
  not in the API's image, and they need the owner's password, which the API never gets.

**Secrets and accounts**

* [ ] New, long random passwords in the server's `.env` for the database owner, Metabase and the
  three lookup users — never the development ones. (`ANON_KEY` is not needed: production runs without
  the anonymiser.)
* [ ] Real accounts made with `tools.lookup_users`, temporary passwords handed over in person; as few
  `admin` accounts as possible.
* [ ] The TOTP decision (second factor): before real use, or company single sign-on.

**Data**

* [ ] Real exports, loaded without the anonymiser; a full reload.
* [ ] The real yearly target in `dbt/seeds/revenue_target.csv`.

**Backups**

* [ ] The `bi` database (now with the accounts and the access log) and the `metabase` database:
  encrypted, off the server, on a schedule; one restore tested.
* [ ] The backups encrypted on the server, before they leave it, with age 1.3 or newer
  (`age --version`; Ubuntu's package can be older) to a post-quantum recipient (`age1pq1…`): then
  neither the way out nor the storage has to be trusted, and `age-inspect` on a backup says "This
  file uses post-quantum encryption." The key pair is made on an office computer
  (`age-keygen -pq`); the server gets only the recipient, so it cannot read its own backups. The
  identity file is kept on two USB sticks the company locks away: losing both loses every backup.
  Never a classic age key (`age1…` without `pq`), an RSA or SSH key, or GPG: those are what a quantum
  computer breaks. (restic's own encryption, AES under a password, would be safe too, but the
  password would sit on the server.)

**Organisation and law**

* [ ] (Lightsail) A data processing agreement with the hosting provider (GDPR Art. 28); the
  processing records (Art. 30) name it.
* [ ] Management's written decision on where margins and customer prices may be stored.

**Monitoring**

* [x] Docker's healthcheck on `GET /api/v1/health`; restart policy for every service.
* [ ] Someone reads the build's warnings and the freshness warnings daily.

## 12. Maintenance

What keeps the platform safe and current once it runs. **Rule: a change that adds a dependency, a
pinned version or a known future task records it here in the same change.** The commands are in the
command cheat sheet (Maintenance).

**Regular checks**

| When | What |
|---|---|
| daily | the build's warnings and the stale-data warning on the lookup's start page; once the access-log purge is scheduled, that it ran |
| monthly | the security audits of the Python and the npm packages; GitHub's Dependabot alerts; the component table below for security releases; the base images pulled again and the two images rebuilt |
| quarterly | a backup restored into an empty database and opened (a backup is only as good as its last restore); `age-inspect` on it says post-quantum |
| for every new device or admin computer | the checks of section 11 (Quantum-safe connections and backups) for it: the browser's key exchange, `ssh -v`, the new peer's pre-shared key |
| before each date in the table | the upgrade planned and done |

Dependabot alerts: GitHub reads the pinned versions (`requirements*.txt`, `frontend/package-lock.json`)
and warns when one has a known vulnerability. Turn on *alerts* in the repository's settings (Security);
leave automatic pull requests off: every change goes through a change request.

**Components** (support dates as of November 2026, from the projects' own release pages):

| Component | Pinned in | Version | Support ends | What to watch |
|---|---|---|---|---|
| Python | the venv; `api/Dockerfile` | 3.12 | October 2028 | move on before then; dbt must support the new Python first |
| Python packages | `requirements.txt`, `requirements-api.txt` (exact versions) | | | the monthly audit; one package at a time (below) |
| dbt-core | `requirements.txt` | 1.11 | **18 December 2026** | 1.12 was skipped (it brought an alpha parser with no Windows package): decide again before the date; dbt 2.0 is out since September 2026 |
| PostgreSQL | `docker-compose.yml` (`postgres:16`) | 16 | 9 November 2028 | a major upgrade is a dump and a restore |
| Metabase | `docker-compose.yml` (exact tag) | 64, long-term support | December 2027 | change the tag on purpose; back up its database first |
| Caddy | `frontend/Dockerfile` (`caddy:2.11-alpine`) | 2.11 | no long-term line | a rebuild with a freshly pulled image brings 2.11's patches; a new minor is a tag change |
| Node (build only) | `frontend/Dockerfile` (`node:26-slim`) | 26 LTS | 30 April 2029 | from Node 27 on, every April release becomes LTS in October |
| React, React DOM | `frontend/package.json` | 19.3 | no published date | |
| React Router | `frontend/package.json` | 8.5 | a new major about once a year; v9 expected mid-2027 | v8 needs React 19.2.7+ and Vite 7+, and ships ES modules only; v9 will need Node 24+ in the build image (ours is 26). Imports come from `react-router`: examples (and AI suggestions) with `react-router-dom` are out of date, that package was removed in v8. Before a major: update to the newest minor, fix its deprecation warnings, then change the major |
| Vite | `frontend/package.json` | 8.3 | the previous major keeps getting security fixes | a new major comes with a migration guide |
| TypeScript | `frontend/package.json` | 5.9 | only checks the code, never runs in the browser | move to 7 (the rewrite in Go) once `openapi-typescript` supports it: change one version, fix what the stricter checks find |
| openapi-typescript | `frontend/package.json` | 7.13 | | needs TypeScript 5.x |

**Updating one Python package**

1. Read its changelog between the two versions.
2. Change the version in `requirements.txt` (or `requirements-api.txt` for the API's packages).
3. `pip install -r requirements.txt`, then `pytest` (and `python -m tools.dbt_run build` for dbt).
4. An API package: `docker compose up -d --build`, then log in to the lookup once.

**Updating one npm package** (through a change request: Node runs only in the cloud session and in
the Docker build): the session changes the version in `frontend/package.json`, runs
`npm install --before=<cut-off date> --ignore-scripts`, `npm run build` and `npm audit`, and commits
`package.json` and `package-lock.json` together. Then `docker compose up -d --build`.

**Refreshing the whole npm tree** (about once a year, or when the audit asks for it). The lock file
freezes every package, also the ones our packages pull in, so `npm ci` installs exactly the tested
tree for years. To move all of it forward:

1. Pick a new cut-off date about a week before today: a hijacked release is usually found and
   removed within days, so the newest week is left out.
2. Raise the versions in `package.json` to the newest released before that date (majors one at a
   time, with their migration guides).
3. Delete `package-lock.json` and `node_modules`, then
   `npm install --before=<cut-off date> --ignore-scripts`.
4. `npm run build` and `npm audit`; open the pages and click through them.
5. Commit both files; the cut-off date goes into the commit message.

The current tree: cut-off date 2026-11-12 (CR16).

**Moving a Docker image to a new version.** Change its tag (PostgreSQL's major: a dump and a restore;
Metabase: back up its database first), pull it through the mirror (cheat sheet, Docker), then
`docker compose up -d --build` and check `docker compose ps`, the lookup and Metabase.

**When an audit reports a vulnerability.** Check whether it touches how we use the package (a flaw
in Vite's development server does not reach the built pages). If it does, or if unsure: move to the
fixed version now, outside the monthly routine, and say why in the change.
