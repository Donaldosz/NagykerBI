## Command cheat sheet

All commands run in PowerShell from the repo folder (except in Server: quantum-safe setup, where each
block says where it runs). `docker …` commands need Docker Desktop running; `python …` commands need
the venv active (`(.venv)` in the prompt). How the pieces fit together is in `README.md`.

**Contents:** [Every day](#every-day) · [Anonymise](#anonymise-university-phase-only) ·
[Load](#load) · [Build (dbt)](#build-dbt) · [Look at the data](#look-at-the-data) ·
[Measurements](#measurements) · [Metabase](#metabase) ([upgrading](#upgrading-metabase)) ·
[Customer lookup in Docker](#customer-lookup-in-docker) · [Customer lookup API](#customer-lookup-api) ·
[Customer lookup accounts](#customer-lookup-accounts) ·
[Backup and restore](#backup-and-restore) ·
[Server: quantum-safe setup](#server-quantum-safe-setup) ·
[Tests](#tests) · [Setup and maintenance](#setup-and-maintenance) ·
[Maintenance (updates and audits)](#maintenance-updates-and-audits) ·
[Python environment](#python-environment) · [Docker](#docker)

### Every day

1. Start Docker Desktop (Postgres, Metabase and the lookup start with it; Metabase needs a minute).
2. Open the repo in VS Code, open a terminal, check for `(.venv)`.
3. Anonymise → load → build → check:

```powershell
python -m anonymiser.anonymise partner_export "C:\exports\partner_export.xml"
python -m anonymiser.anonymise vegszamlak "C:\exports\vegszamlak_<from>-<to>.xlsx"
python -m anonymiser.anonymise vegszamla_sorok "C:\exports\vegszamla_sorok_<from>-<to>.xlsx"
python -m anonymiser.anonymise vevoi_szamlak_teljesitesei "C:\exports\vevoi_szamlak_teljesitesei_<from>-<to>.xlsx"
python -m anonymiser.anonymise cikk_export "C:\temp\log\cikk_export_<ts>.xml" --full
python -m anonymiser.anonymise cikkcsoportok "<folder>\cikkcsoportok.xlsx"   # only when exported (monthly)
python -m anonymiser.anonymise keszlet_export "C:\temp\log\keszlet_export_<ts>.csv"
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
docker exec bi-postgres psql -U bi -d bi -c "select run_id, component, source_id, status, started_at from meta.pipeline_run order by run_id desc limit 5"
```

The newest loader and dbt rows should say `ok`.

### Anonymise (university phase only)

The real file must lie outside the repository. Output goes to `data\inbox`, a report to `data\reports`.

| Command | What it does |
|---|---|
| `python -m anonymiser.anonymise partner_export "<file>"` | Anonymise a scheduled (delta) partner export |
| `python -m anonymiser.anonymise partner_export "<file>" --full` | The same for a full export |
| `… --ts YYYY_MM_DD_HH_MM_SS` | Set the export time instead of the file's modification time |
| `python -m anonymiser.anonymise vegszamlak "<folder>\vegszamlak_<from>-<to>.xlsx"` | Anonymise the invoice headers of a period (dates YYYYMMDD; the lines file must lie next to it; layout `vegszamla-export`) |
| `python -m anonymiser.anonymise vegszamla_sorok "<folder>\vegszamla_sorok_<from>-<to>.xlsx"` | Anonymise the lines of the same period (the header file must lie next to it; layout `vegszamla-sorok-export`) |
| `python -m anonymiser.anonymise vevoi_szamlak_teljesitesei "<folder>\vevoi_szamlak_teljesitesei_<from>-<to>.xlsx"` | Anonymise a payment export of a matching period (layout `fizetes-export`; needs no other file) |
| `python -m anonymiser.anonymise cikk_export "<file>" --full` | Anonymise a complete item export (today every export is complete; one per day is enough) |
| `python -m anonymiser.anonymise cikk_export "<file>"` | Anonymise an item export of changed items only |
| `python -m anonymiser.anonymise cikkcsoportok "<folder>\cikkcsoportok.xlsx"` | Anonymise the item group list (manual Excel export) |
| `python -m anonymiser.anonymise keszlet_export "<file>"` | Anonymise a stock file (complete every day; the end-of-day log copy) |
| `python -m anonymiser.anonymise szabad_szr_export "<file>"` | Anonymise an open supplier order file (orders not reserved for a customer) |
| `python -m anonymiser.anonymise visszaigazolas "<file>"` | Anonymise a supplier order confirmation file (open lines only; ACTUAL makes none when nothing is open) |
| `python -m tools.partner_backfill "<file>.xlsx" [--ts YYYY_MM_DD_HH_MM_SS]` | Excel partner list → `partner_export_backfill_<ts>.xml` next to it (one-time); then anonymise that |
| `python -c "import secrets; print(secrets.token_hex(32))"` | Generate a new `ANON_KEY` (changes every pseudonym) |

### Load

**File names and file kinds.** The loader reads a file's kind and export time from its name. 
`<ts>` is the export time, `YYYY_MM_DD_HH_MM_SS`: use the real one, since it sets the version order. A
plain name (`partner_export.xml`) is a scheduled file, timed by its modification time.

| File name | Kind |
|---|---|
| `partner_export_<ts>.xml` | Scheduled: partners changed in the last X days |
| `partner_export_full_<ts>.xml` | Full: every partner with a central email |
| `partner_export_backfill_<ts>.xml` | Backfill from `tools.partner_backfill`, used only for partners no scheduled or full file has. Never load it under another name |
| `cikk_export_full_<ts>.xml` | Full catalogue (~15 800 items). Today every export is one: give each day's newest log copy this name; one a day is enough. `in_latest_full_export` comes from the newest full file only |
| `cikk_export_<ts>.xml` | Part of the catalogue. Once ACTUAL exports changed items only: these daily, plus one full file a month |
| `keszlet_export`, `szabad_szr_export`, `visszaigazolas`, `cikkcsoportok` | Always full; no marker needed |
| `<source>_<from>-<to>.xlsx` | Range files (`vegszamlak`, `vegszamla_sorok`, `vevoi_szamlak_teljesitesei`), days `YYYYMMDD`, both included. Overlaps are harmless; a gap gets a warning |

Load in any order, then run one build. A file already loaded (same SHA-256) is skipped.

| Command | What it does |
|---|---|
| `python -m loader.load <source_id>` | Load everything waiting in `data\inbox` for that source (`partner_export`, `vegszamlak`, `vegszamla_sorok`, `vevoi_szamlak_teljesitesei`, `cikk_export`, `cikkcsoportok`, `keszlet_export`, `szabad_szr_export`, `visszaigazolas`) |

### Build (dbt)

| Command | What it does |
|---|---|
| `python -m tools.dbt_run build` | Rebuild staging, core and mart from raw and run every data test; recorded in `meta` |
| `python -m tools.dbt_run build --select partner+` | One model and everything built from it |
| `python -m tools.dbt_run test` | Only the data tests |
| `python -m tools.dbt_run parse` | Check the dbt project for errors (needs no database) |
| `python -m tools.dbt_run docs generate` | Build the documentation of every model, column and test |
| `python -m tools.dbt_run docs serve` | Open that documentation in the browser (`Ctrl+C` stops it) |
| `python -m tools.dbt_run build --vars "{pg_jit: on}"` | Build with PostgreSQL's JIT compiler on (off by default), to compare build times |
| `python -m tools.dbt_run build --exclude invoice_net_huf_matches_lines stg_payment_state+` | Build everything except one failing test and one model with everything built from it (`+`): to see the rest while those are being fixed. A failing test (error) or model skips everything built after it |
| `python -m tools.dbt_warnings` | The warnings and failures of the latest build again, explained, with the rows each test found |
| `python -m tools.dbt_warnings 42` | The same for run 42 |
| `python -m tools.dbt_warnings --list` | The latest dbt runs, with their number of warnings and failures |

### Look at the data

```powershell
docker exec -it bi-postgres psql -U bi -d bi                                         # SQL prompt
docker exec bi-postgres psql -U bi -d bi -c "select count(*) from raw.partner_export" # one query
```

Inside the SQL prompt:

| Command | What it does |
|---|---|
| `\dn` | List schemas |
| `\dt meta.*` / `\dt raw.*` | List tables in a schema |
| `\dv staging.*` | List the views in a schema (staging is all views) |
| `\d raw.partner_export` | Columns of a table |
| `\x` | Toggle one-field-per-line display (good for `payload`) |
| `\q` | Quit |

Loaded files, newest first:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select file_id, source_id, file_name, file_kind, range_from, range_to, record_count, provenance from meta.source_file order by file_id desc limit 10"
```

Names a build could not match exactly (after a `names_resolved` warning):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "\dt audit.*"
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.unmatched_payment_method_names"
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.unmatched_invoice_payment_method_names"
```

Missing invoice numbers (after an `invoice_numbers_continuous` warning) and invoices with a hole in
their line numbers (after an `invoice_lines_numbered` warning):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.invoice_numbers_continuous order by invoice_prefix, invoice_year, missing_from"
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.invoice_lines_numbered"
```

Partners that invoices name but no partner export has delivered (after an `invoice_partners_known` warning):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select * from core.partner_placeholder"
```

Items: the current version of each, with its group and type (first 20):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select product_code, product_name, product_type, main_group_name, group_name, substitute_group from mart.dim_product where is_current order by product_code limit 20"
```

Items that invoices name but no item file has (after an `invoice_items_known` warning):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select product_code, product_name, first_invoice_date, last_invoice_date, line_count from core.product_placeholder order by last_invoice_date desc"
```

Stock now: the items in stock, with open supplier orders and the last sale (first 20); and the
items without stock data that sold in the last year (after a `products_sold_without_stock` warning):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select product_code, stock_qty, stock_since, free_order_qty, last_sale_date from mart.fact_stock_current where stock_qty > 0 order by product_code limit 20"
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.products_sold_without_stock order by last_sale_date desc"
docker exec bi-postgres psql -U bi -d bi -c "select * from audit.stock_items_known"
```

The stock history of one item (each row a stretch of time with the same quantity):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select quantity, is_tracked, valid_from, valid_to from core.stock_level where product_code = 'Cikk 0a1b2c3d' order by valid_from"
```

Revenue against the target this year, as of the headline day (the end of the last complete week):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select date_day, revenue_ytd_huf, target_ytd_huf, round(100 * (revenue_ytd_huf / target_ytd_huf - 1), 1) as vs_target_pct, revenue_ly_ytd_huf, year_target_huf from mart.fact_revenue_pacing where is_pacing_date order by date_day desc limit 1"
```

Revenue per month (a quick check against ACTUAL):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select date_trunc('month', fulfilment_date)::date as month, count(*) as invoices, sum(revenue_huf) as revenue_huf from mart.fact_invoice group by 1 order by 1"
```

Open invoices of a customer, oldest due date first (the partner code is pseudonymised in the
university phase):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select invoice_number, fulfilment_date, due_date, payment_status, open_amount, currency, open_amount_huf, days_past_due, payments_known_until from mart.fact_invoice where partner_code = '01001' and payment_status <> 'paid' order by due_date"
```

Paid foreign-currency invoices with an exchange difference ACTUAL still shows open (the list for
finance to book):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select extract(year from fulfilment_date) as year, count(*) as invoices, sum(fx_residue_huf) as fx_residue_huf from mart.fact_invoice where fx_residue_huf <> 0 group by 1 order by 1"
docker exec bi-postgres psql -U bi -d bi -c "select invoice_number, partner_code, fulfilment_date, paid_date, fx_residue_huf from mart.fact_invoice where fx_residue_huf <> 0 order by abs(fx_residue_huf) desc limit 50"
```

Invoices for finance to settle in ACTUAL (open over `settle_after_days` past due although not on
credit, or a storno pair open against each other; the build warns while there are any), with their
payment method and open amount from `fact_invoice`:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select t.settle_reason, t.invoice_number, t.partner_code, f.payment_method_name, f.due_date, f.open_amount, f.currency, t.has_payment_record from mart.fact_invoice_to_settle t join mart.fact_invoice f using (invoice_number) order by 1, f.due_date"
```

Why invoices are left out of the lateness measures, and how many:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select payment_timing, coalesce(lateness_exclusion, '(counted)') as lateness, count(*) from mart.fact_invoice group by 1, 2 order by 1, 2"
```

Receivables aging (open invoices by days past due, as of the last day payments are known):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select aging_bucket_name, currency, count(*) as invoices, round(sum(open_amount_huf)) as open_huf from mart.fact_invoice where aging_bucket is not null group by aging_bucket_order, 1, 2 order by aging_bucket_order, 2"
```

Payment scores: how many customers per rating, and the latest payers with enough invoices:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select payment_rating_name, count(*) as customers from mart.fact_customer_payment_score group by 1 order by 2 desc"
docker exec bi-postgres psql -U bi -d bi -c "select partner_code, judged_invoice_count, on_time_share, avg_days_late, overdue_open_count, payment_rating from mart.fact_customer_payment_score where payment_rating <> 'too_few' order by on_time_share, avg_days_late desc nulls last limit 20"
```

Customer status: the last closed month by status (customers and the revenue waterfall's steps),
the customers overdue in the newest row, and the table's build time in the last build that made it,
its rows and its size:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select status, count(*) as customers, sum(revenue_prev_12m) as revenue_prev_12m, sum(revenue_change) as revenue_change from mart.fact_customer_status_month s join mart.dim_date d on d.date_day = s.period_end where d.month_offset = -1 group by 1 order by 1"
docker exec bi-postgres psql -U bi -d bi -c "select partner_code, status, days_since_last_invoice, usual_gap_days, invoice_count_12m from mart.fact_customer_status_month where period_end = (select max(period_end) from mart.fact_customer_status_month) and is_overdue order by days_since_last_invoice desc limit 20"
docker exec bi-postgres psql -U bi -d bi -c "select r.run_id, r.execution_time, (select count(*) from mart.fact_customer_status_month) as rows, pg_size_pretty(pg_total_relation_size('mart.fact_customer_status_month')) as size from meta.dbt_result r where r.unique_id like 'model.%.fact_customer_status_month' order by r.run_id desc limit 1"
```

Customer growth: the retained customers declining most, in forints (the sales team's list on
dashboard 3.3), in the newest row:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select partner_code, revenue_prev_12m, revenue_12m, revenue_change from mart.fact_customer_status_month where period_end = (select max(period_end) from mart.fact_customer_status_month) and growth_class = 'declining' order by revenue_change limit 20"
```

Customer concentration: per period the customers, the top 5, 10 and 20 customers' share and how
many customers bring 80 % — of the revenue, then of the margin:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select period_end, is_last_12_months, count(*) as customers, max(revenue_cumulative_share) filter (where revenue_rank = 5) as top_5, max(revenue_cumulative_share) filter (where revenue_rank = 10) as top_10, max(revenue_cumulative_share) filter (where revenue_rank = 20) as top_20, min(revenue_rank) filter (where revenue_cumulative_share >= 0.8) as customers_for_80 from mart.fact_customer_concentration_annual group by 1, 2 order by 1"
docker exec bi-postgres psql -U bi -d bi -c "select period_end, is_last_12_months, count(*) as customers, max(margin_cumulative_share) filter (where margin_rank = 5) as top_5, max(margin_cumulative_share) filter (where margin_rank = 10) as top_10, max(margin_cumulative_share) filter (where margin_rank = 20) as top_20, min(margin_rank) filter (where margin_cumulative_share >= 0.8) as customers_for_80 from mart_margin.fact_customer_margin_concentration_annual group by 1, 2 order by 1"
```

The customer lookup as its API reads it: as `lookup_api`, search a name the way the API will
(accents, case and spacing do not matter), then a customer's open balance and top items. Inside the
container `psql` needs no password:

```powershell
docker exec bi-postgres psql -U lookup_api -d bi -c "select partner_code, customer_name, city, group_name, last_invoice_date from lookup.customer where strpos(name_key, lookup.name_key('kovacs')) > 0 order by last_invoice_date desc nulls last limit 20"
docker exec bi-postgres psql -U lookup_api -d bi -c "select * from lookup.customer_balance where partner_code = '01001'"
docker exec bi-postgres psql -U lookup_api -d bi -c "select rank_by_invoices, rank_by_revenue, item_code, item_name, invoice_count, round(revenue_huf) as revenue_huf, last_net_unit_price, last_currency from lookup.customer_top_item where partner_code = '01001' order by rank_by_invoices nulls last, rank_by_revenue"
docker exec bi-postgres psql -U lookup_api -d bi -c "select item_code, item_name, stock_qty, stock_since, stock_known_at, free_order_qty, list_price_huf from lookup.item where code_key like lookup.code_key('pu 6') || '%' order by item_code limit 20"
```

The same user cannot read core or the marts — expect `permission denied`:

```powershell
docker exec bi-postgres psql -U lookup_api -d bi -c "select count(*) from core.partner_contact"
```

### Measurements

For the evaluation.

Raw storage per source: records in the files, rows stored, table sizes (content storage keeps far
fewer rows than records for `cikk_export`):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select source_id, count(*) as files, sum(record_count) as records, sum(stored_count) as stored, pg_size_pretty(pg_total_relation_size(('raw.' || source_id)::regclass) + coalesce(pg_total_relation_size(to_regclass('raw.' || source_id || '_observation')), 0)) as size from meta.source_file group by 1 order by 1"
```

Test pass rate of every build:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select run_id, round(100.0 * count(*) filter (where status = 'pass') / count(*), 1) as pass_rate from meta.dbt_result where resource_type = 'test' group by run_id order by run_id"
```

Model build time of every build (the command, including `--vars`, is in the message):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select p.run_id, p.message, round(sum(r.execution_time), 1) as model_seconds from meta.pipeline_run p join meta.dbt_result r using (run_id) where r.resource_type = 'model' group by 1, 2 order by 1"
```

Dashboard query time: p95 and average per dashboard over the last 30 days, from Metabase's own log
of every query (cached answers and errors left out; who ran a query is not read):

```powershell
docker exec bi-postgres psql -U bi -d metabase -c "select coalesce(d.name, '(no dashboard)') as dashboard, count(*) as queries, round(percentile_cont(0.95) within group (order by q.running_time)) as p95_ms, round(avg(q.running_time)) as avg_ms from query_execution q left join report_dashboard d on d.id = q.dashboard_id where q.started_at > now() - interval '30 days' and not q.cache_hit and q.error is null group by 1 order by p95_ms desc"
```

Loader throughput per run:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select run_id, source_id, rows_loaded, round(extract(epoch from finished_at - started_at)::numeric, 1) as seconds, round(rows_loaded / nullif(extract(epoch from finished_at - started_at), 0)) as rows_per_s from meta.pipeline_run where component = 'loader' order by run_id desc limit 20"
```

Freshness: the newest data loaded per source (for range files, the last day covered):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select source_id, max(coalesce(range_to::timestamptz, exported_at)) as newest, max(loaded_at) as last_load from meta.source_file group by 1 order by 1"
```

Stock: raw lines against the versions core keeps (the compression of storing only changes), and the
stock value per month end at cost and at list price (compare the closed months with ACTUAL's own stock
value report):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select (select count(*) from raw.keszlet_export) as raw_lines, (select count(*) from core.stock_level) as core_versions"
docker exec bi-postgres psql -U bi -d bi -c "select snapshot_date, is_month_closed, count(*) as items, round(sum(value_cost_huf)) as value_cost_huf, round(sum(value_list_huf)) as value_list_huf, count(*) filter (where cost_source = 'none' and stock_qty <> 0) as in_stock_without_cost from mart_margin.fact_stock_month_end group by 1, 2 order by 1"
```

Cost coverage per year: the share of goods revenue with a cost, and how the costs were found:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select extract(year from fulfilment_date) as year, round(100 * sum(revenue_in_margin_huf) filter (where line_type = 'goods') / nullif(sum(net_huf) filter (where line_type = 'goods'), 0), 1) as in_margin_pct, count(*) filter (where cost_source = 'weighted_avg') as weighted_avg, count(*) filter (where cost_source = 'last_purchase') as last_purchase, count(*) filter (where cost_source = 'none') as no_cost from mart_margin.fact_margin_line group by 1 order by 1"
```

Margin per month, to compare with ACTUAL's margin report (lines whose cost is the weighted average
should match it; lines priced at the last purchase price and storno lines can differ):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select date_trunc('month', fulfilment_date)::date as month, round(sum(revenue_in_margin_huf)) as revenue_in_margin_huf, round(sum(cost_huf)) as cost_huf, round(sum(margin_huf)) as margin_huf, round(100 * sum(margin_huf) / nullif(sum(revenue_in_margin_huf), 0), 1) as margin_pct, round(sum(net_huf) filter (where line_type = 'shipping')) as shipping_not_in_margin from mart_margin.fact_margin_line group by 1 order by 1"
```

Lateness per month of the due date: invoices on credit paid, the share paid on time, average days late
(only `counts_for_lateness`):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select date_trunc('month', due_date)::date as month, count(*) as paid, round(100.0 * count(*) filter (where days_late <= 0) / count(*), 1) as on_time_pct, round(avg(days_late), 1) as avg_days_late, round(avg(greatest(days_late, 0)), 1) as avg_days_over from mart.fact_invoice where counts_for_lateness and payment_status = 'paid' group by 1 order by 1"
```

Money received per month (every payment, storno pairs cancel out, advance invoices included):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select date_trunc('month', paid_on)::date as month, round(sum(amount_huf)) as received_huf, count(*) filter (where is_advance_invoice) as advance_payments, count(*) filter (where not paid_on_known) as booking_days from mart.fact_payment group by 1 order by 1"
```

Open amounts per partner against ACTUAL's own open amount in the partner export (to verify: ACTUAL's
figure is expected to include the unbooked exchange differences, and it is as of the partner export,
not of the payment files):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select p.partner_code, p.open_invoice_amount, p.open_invoice_amount_at, i.open_huf, i.fx_residue_huf, p.open_invoice_amount - i.open_huf - i.fx_residue_huf as difference from core.partner p join (select partner_code, sum(open_amount_huf) as open_huf, coalesce(sum(fx_residue_huf), 0) as fx_residue_huf from mart.fact_invoice group by 1) i using (partner_code) where p.is_current order by abs(p.open_invoice_amount - i.open_huf - i.fx_residue_huf) desc nulls last limit 20"
```

Reconciliation results of the last build (raw ↔ mart, invoice totals ↔ lines, margin ↔ revenue,
payments ↔ paid amounts, stock file ↔ current stock, target ↔ its days):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select unique_id, status, failures from meta.dbt_result where run_id = (select max(run_id) from meta.dbt_result) and (unique_id like '%reconcile%' or unique_id like '%matches_lines%' or unique_id like '%adds_up%')"
```

Who can read what (the general Metabase user must not read `mart_margin`; the lookup's users
only `lookup`, and `lookup_margin` for management):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select r.rolname, t.table_schema, count(*) as tables from information_schema.tables t cross join (values ('metabase_reader'), ('metabase_margin'), ('lookup_api'), ('lookup_api_margin')) r(rolname) where has_schema_privilege(r.rolname, t.table_schema, 'usage') and has_table_privilege(r.rolname, format('%I.%I', t.table_schema, t.table_name), 'select') and t.table_schema not in ('pg_catalog', 'information_schema') group by 1, 2 order by 1, 2"
```

What the lookup costs: its tables' build time in the last build and their size on disk:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select unique_id, execution_time from meta.dbt_result where run_id = (select max(run_id) from meta.dbt_result) and (unique_id like '%.lookup%' or unique_id like '%fact_customer_payment_score') order by 2 desc"
docker exec bi-postgres psql -U bi -d bi -c "select schemaname, relname, n_live_tup as rows, pg_size_pretty(pg_total_relation_size(relid)) as size from pg_stat_user_tables where schemaname in ('lookup', 'lookup_margin') order by pg_total_relation_size(relid) desc"
```

The lookup's pages: the built files and the JavaScript's size as sent (gzipped, in bytes), and the
number of npm packages the lock file holds (the build's whole supply chain):

```powershell
docker exec bi-lookup-web sh -c "ls -l /srv/assets; gzip -c /srv/assets/*.js | wc -c"
(Select-String -Path frontend\package-lock.json -Pattern '^\s*"node_modules/').Count
```

### Metabase

| Command | What it does |
|---|---|
| `python -m tools.db_setup` | Create Metabase's database and users and set their passwords from `.env` (safe to run again; also how a password is changed) |
| `docker compose up -d` | Start Postgres and Metabase |
| `docker compose logs -f metabase` | Follow the Metabase log (`Ctrl+C` stops following) |
| `docker compose restart metabase` | Restart Metabase |
| http://localhost:3000 | Metabase in the browser |
| Admin → Databases → bi → Sync database schema now | Show new mart tables and columns in Metabase (the same for the margin database) |
| Admin → Permissions → bi (margin) | Only the management and finance groups may see the margin database |
| Admin → Settings → Localization → First day of the week: Monday | Weeks start on Monday when the query builder groups or filters by week (the default is Sunday; SQL questions are not affected) |

#### Upgrading Metabase

The version is set in one place: the `image:` line of the metabase service in `docker-compose.yml`.
Upgrade the dev machine first; when it works there, the same steps on the server. In the commands,
`<old>` and `<new>` are tags such as `v0.64.2.5`.

1. **Choose the target** at https://www.metabase.com/version-support. Stay on a long-term support
   (LTS) line: supported for 14 months, against about 2 for the others. Take its latest patch, and
   move to the next LTS line before the current one ends. Read the release notes in between for
   breaking changes.
2. **Note the current version** (Settings → About Metabase, or `docker compose images metabase`).
3. **Stop Metabase:** `docker compose stop metabase`
4. **Back up its database**, with the old version in the file name:

   ```powershell
   docker exec bi-postgres pg_dump -U bi -d metabase -Fc -f /tmp/metabase-<old>.dump
   docker cp bi-postgres:/tmp/metabase-<old>.dump .\data\metabase-<old>.dump
   ```

   Never change `MB_ENCRYPTION_SECRET_KEY` in `.env`: the connection passwords saved in Metabase (and
   in this dump) are encrypted with it.
5. **Get the new image** through the mirror:

   ```powershell
   docker pull mirror.gcr.io/metabase/metabase:<new>
   docker tag mirror.gcr.io/metabase/metabase:<new> metabase/metabase:<new>
   ```

6. **Change the tag** on the `image:` line in `docker-compose.yml`, and its comment (line, end of
   support).
7. **Start it and follow the log** while it migrates its database:

   ```powershell
   docker compose up -d metabase
   docker compose logs -f metabase
   ```

   Wait for `Metabase Initialization COMPLETE`. Never stop Metabase, Docker or the PC during the
   migration: an interrupted migration can leave the database broken, and then only the rollback
   below helps. `Ctrl+C` only stops following the log, so that one is safe.
8. **Check:** About Metabase shows the new version; Admin → Databases → `bi` → Sync database schema
   now, and the same for `bi (margin)`; open every dashboard and see that each card loads; run the
   dashboard query time measurement (under Measurements) and compare it with before.
9. **Commit** `docker-compose.yml` (e.g. "Metabase <old> → <new>").

**Rollback, preferred: the backup into an empty database.** Questions and dashboards changed since
the upgrade are lost.

```powershell
docker compose stop metabase
docker exec bi-postgres dropdb -U bi metabase       # fails while anything is connected to it
python -m tools.db_setup                            # creates it again, empty, owned by metabase_app
docker cp .\data\metabase-<old>.dump bi-postgres:/tmp/metabase-<old>.dump
docker exec bi-postgres pg_restore -U bi -d metabase /tmp/metabase-<old>.dump
```

Then put `<old>` back on the `image:` line and `docker compose up -d metabase`. Not `pg_restore
--clean` into the upgraded database: it drops only what the dump contains, so the tables the new
version added would stay, under the old version. (Tested: the restored tables belong to
`metabase_app` again, and the new version's tables are gone.)

**Rollback, alternative (not tested): keep the changes made since the upgrade.** With the new tag
still on the `image:` line and Metabase stopped, the new version undoes its own migrations; then put
`<old>` back and start it:

```powershell
docker compose run --rm metabase "migrate down"
```

### Customer lookup in Docker

The pages, Caddy and the API as Docker services (README, "The customer lookup"). The first time,
pull the three base images through the mirror (Docker, at the end).

| Command | What it does |
|---|---|
| `docker compose up -d --build` | Build the lookup's two images if anything changed and start everything; the lookup is at http://localhost:8080 |
| `docker compose up -d --build caddy` | Rebuild and restart only the pages and Caddy (after a change in `frontend\`) |
| `docker compose up -d --build api` | Rebuild and restart only the API (after a change in `api\` or `requirements-api.txt`, or in `.env`) |
| `docker compose ps` | `bi-lookup-api` should be `healthy`, `bi-lookup-web` running |
| `docker compose logs -f api` | The API's log: one line per request (route, status, time, request id; never the query string) |
| `docker compose logs -f caddy` | Caddy's own messages (start, certificates, errors); it keeps no access log |
| `docker compose stop api caddy` | Stop only the lookup; Postgres and Metabase keep running |

The security headers of a page and of an API answer (Content-Security-Policy, X-Frame-Options,
Referrer-Policy and the rest should be listed):

```powershell
curl.exe -sI http://localhost:8080/
curl.exe -sI http://localhost:8080/api/v1/health
```

### Customer lookup API

| Command | What it does |
|---|---|
| `python -m api` | Run the API alone on http://127.0.0.1:8000 (`Ctrl+C` stops it); settings from `.env` |
| `python -m tools.export_openapi` | Write the API's description (every endpoint and field) to `frontend\openapi.json`, which the pages are built against: run it after every API change and commit the file (`tests\test_openapi.py` fails until then); needs no database |
| `python -m tools.api_bench --user <name> --customer <code> --invoice <number> --item <code>` | p50/p95/max per endpoint against the running API; `--parallel 20` for 20 clients at once |

Is it up (no login needed):

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

The API's own documentation pages, with "Try it out" (development only): set `API_DEV=true` in
`.env`, start the API, open http://127.0.0.1:8000/docs. A login there needs the header field
`X-Requested-With` filled with `bi-lookup`.

A benchmark: the API limits requests per user per minute, so start it with a high limit for the run,
in its own terminal, then run the benchmark in another (the partner code and the invoice number as
stored: pseudonymised in the university phase). Through Caddy, against the API in Docker, add
`--url http://localhost:8080` (its limit then comes from `API_RATE_LIMIT` in `.env`, followed by
`docker compose up -d api`); the difference from the API alone is Caddy's share:

```powershell
$env:API_RATE_LIMIT = "100000"; python -m api
python -m tools.api_bench --user bench --customer 01001 --invoice "VSz-2026/00101" --item "VSR 1/4" --n 50
python -m tools.api_bench --user bench --customer 01001 --invoice "VSz-2026/00101" --item "VSR 1/4" --n 50 --parallel 20
```

Who opened how many customers and invoices, per day (the access log; unusual volume is a warning sign):

```powershell
docker exec bi-postgres psql -U bi -d bi -c "select (l.at at time zone 'Europe/Budapest')::date as day, u.username, count(*) filter (where action = 'customer_open') as customers, count(*) filter (where action = 'invoice_open') as invoices, count(*) filter (where action = 'login_failed') as failed_logins from app.access_log l left join app.user_account u using (user_id) group by 1, 2 order by 1 desc, 3 desc limit 40"
```

### Customer lookup accounts

Only with this tool, as the database owner; the API cannot change accounts. Roles: `staff`, and
`management`, `finance`, `admin`, which also see costs and margins.

| Command | What it does |
|---|---|
| `python -m tools.lookup_users create kovacs.anna --name "Kovács Anna" --role staff` | New account; prints a temporary password **once** |
| `python -m tools.lookup_users reset-password kovacs.anna` | New temporary password; logs the user out everywhere |
| `python -m tools.lookup_users set-role kovacs.anna finance` | Change the role; logs the user out (the new role applies at the next login) |
| `python -m tools.lookup_users disable kovacs.anna` | No more logins; logs the user out. Accounts are never deleted (the access log names them) |
| `python -m tools.lookup_users enable kovacs.anna` | Allow logins again |
| `python -m tools.lookup_users revoke-sessions kovacs.anna` | Log the user out everywhere, nothing else |
| `python -m tools.lookup_users list` | Every account: role, active, temporary password, last login, open sessions |
| `python -m tools.lookup_users purge` | Delete access-log rows older than 12 months and ended sessions (daily, with the build) |

Usernames: lower-case letters, digits, `.`, `_`, `-` (e.g. `kovacs.anna`).

**A new colleague**
1. `create` with their role (`staff` unless they are management or finance).
2. Give them the temporary password **in person** or by phone — never by email or chat.
3. They log in and must choose their own password at once: at least 15 characters; a sentence is
   easiest to remember ("a kék szelep mindig a második polcon van"). Nothing else works until then.

**A forgotten password**
1. Make sure it is really them (in person or a call back on their known number).
2. `reset-password`, hand over the new temporary password as above. They choose a new one at login.

**Someone leaves**
1. `disable` on their last day. Their sessions end at once; the account and its log stay (12 months).

**A password may be known to someone else**
1. `reset-password` (logs them out everywhere), then hand over the temporary password as above.
2. Look at what the account opened lately (the access-log query above) and tell management if
   anything looks wrong.

**Moving to another role**
1. `set-role`; they log in again.

### Backup and restore

Into the git-ignored `data\` folder. The pipeline database (`bi`) — it also holds the customer
lookup's accounts and access log (schema `app`), the only part that cannot be rebuilt from the export
files:

```powershell
docker exec bi-postgres pg_dump -U bi -d bi -Fc -f /tmp/bi.dump
docker cp bi-postgres:/tmp/bi.dump .\data\bi.dump

docker cp .\data\bi.dump bi-postgres:/tmp/bi.dump
docker exec bi-postgres pg_restore -U bi -d bi --clean --if-exists /tmp/bi.dump
```

Metabase's own database (settings, questions, dashboards):

```powershell
docker exec bi-postgres pg_dump -U bi -d metabase -Fc -f /tmp/metabase.dump
docker cp bi-postgres:/tmp/metabase.dump .\data\metabase.dump

docker compose stop metabase
docker cp .\data\metabase.dump bi-postgres:/tmp/metabase.dump
docker exec bi-postgres pg_restore -U bi -d metabase --clean --if-exists /tmp/metabase.dump
docker compose start metabase
```

### Server: quantum-safe setup

For README section 11, Quantum-safe connections and backups. Written before the server exists: the
change that sets the server up corrects whatever differs there.

SSH, on the admin's computer (PowerShell):

```powershell
ssh -V                                                            # OpenSSH_9.0 or newer
ssh -v <user>@<server> exit 2>&1 | Select-String "kex: algorithm"  # mlkem768x25519-sha256 or sntrup761x25519-sha512…
```

SSH, on the server (Ubuntu):

```bash
ssh -Q kex | grep -E 'mlkem|sntrup'        # the post-quantum key exchanges this OpenSSH knows
sudoedit /etc/ssh/sshd_config.d/40-pq-kex.conf
#   KexAlgorithms <the names above, separated by commas>
sudo sshd -t && sudo systemctl reload ssh   # keep this session open until a new login works
sudo sshd -T | grep -i '^kexalgorithms'    # what the server offers now
```

WireGuard, on the server:

```bash
wg genpsk          # one per peer: PresharedKey = <it> in the server's [Peer] and in the device's [Peer]
sudo wg show       # every peer lists "preshared key: (hidden)"
```

Backup key pair, once, on an office computer (PowerShell; age 1.3 or newer, `E:` = the first USB
stick; then copy the identity to the second stick):

```powershell
age-keygen -pq -o E:\bi-backup-key.txt                          # the identity: never on the server
age-keygen -y -o bi-backup-recipient.txt E:\bi-backup-key.txt   # the recipient (age1pq1…): to the server
```

Encrypted backups, on the server (a scheduled script also needs `set -o pipefail`, so a failed dump
is not saved as a backup):

```bash
docker exec bi-postgres pg_dump -U bi -d bi -Fc | age -R /etc/bi/backup-recipient.txt -o bi_$(date +%F).dump.age
docker exec bi-postgres pg_dump -U bi -d metabase -Fc | age -R /etc/bi/backup-recipient.txt -o metabase_$(date +%F).dump.age
age-inspect bi_$(date +%F).dump.age         # "This file uses post-quantum encryption."
```

Decrypting one for a restore, on an office computer (then Backup and restore above):

```powershell
age -d -i E:\bi-backup-key.txt -o .\data\bi.dump bi_<date>.dump.age
```

### Tests

| Command | What it does |
|---|---|
| `pytest` | Run all tests (the database tests are skipped without `BI_TEST_DSN`) |
| `pytest -v` | Show every test by name |
| `pytest tests\test_anonymiser.py` | One test file |
| `pytest -k vat` | Only tests whose name contains `vat` |
| `pytest -x` | Stop at the first failure |

With the database tests. Either put `BI_TEST_DSN` in `.env` once (see `.env.example`; the password
comes from `PGPASSWORD`), or set it for this terminal only:

```powershell
docker exec bi-postgres createdb -U bi bi_test                                        # once
$env:BI_TEST_DSN = "postgresql://bi@127.0.0.1:5432/bi_test"
pytest
```

### Setup and maintenance

| Command | What it does |
|---|---|
| `python -m tools.migrate` | Apply new SQL files from `sql\` (`dbt_run build` does it too); stops if an applied file was edited or deleted |
| `python -m tools.migrate --accept-changed <file>` | Accept a harmless edit (a comment, spacing) of an applied file in `sql\`: its current text is recorded as applied |
| `python -m tools.check_contracts` | Check every contract in `sources\` |
| `python -m tools.db_setup` | Metabase's database, users and passwords (see Metabase); the passwords of the lookup API's users (`LOOKUP_API_PW`, `LOOKUP_API_MARGIN_PW`, `LOOKUP_APP_PW`) |

Start the pipeline data from scratch (after a change that alters every anonymised value, e.g. new
pseudonym rules, a new factor range or a new item factor). Metabase's own database is not touched, nor
are the lookup's accounts and access log (schema `app`, not dropped; migration `027` finds it in place); the anonymised files
already loaded are kept aside in `data_before_<date>`:

```powershell
docker compose stop metabase
Rename-Item data data_before_<date>
docker exec bi-postgres psql -U bi -d bi -c "drop schema if exists lookup_margin, lookup, mart_margin, mart, core, staging, audit, raw, meta cascade"
python -m tools.migrate
docker compose start metabase
```

Then anonymise and load every real export again, oldest first, and build.

Load one source again (after a change that alters only that source's anonymised values, e.g. a new
rule for one of its fields). Here `cikk_export`; the other sources keep their data:

```powershell
docker exec bi-postgres psql -U bi -d bi -c "delete from raw.cikk_export_observation; delete from raw.cikk_export; delete from meta.source_file where source_id = 'cikk_export'"
New-Item -ItemType Directory data_before_<date>
Move-Item data\archive\cikk_export data_before_<date>\archive_cikk_export
New-Item -ItemType Directory data_before_<date>\reports_cikk_export
Move-Item data\reports\cikk_export_* data_before_<date>\reports_cikk_export
```

Then anonymise that source's real exports again, oldest first, load them and build. For any other
source the first line is `delete from raw.<source_id>; delete from meta.source_file where source_id
= '<source_id>'` (`vegszamlak` and `vegszamla_sorok` only together).

### Maintenance (updates and audits)

When and why: README section 12 (the regular checks, the component table, the update procedures).

Security audit of the Python packages (pip-audit is a tool, not a dependency of the project:
install it once into the venv):

```powershell
pip install pip-audit
pip-audit -r requirements.txt
```

Security audit of the pages' npm packages, in a throwaway Node container (Node is never installed on
this machine):

```powershell
docker run --rm -v "${PWD}\frontend:/app:ro" -w /app node:26-slim npm audit
```

Fresh base images and rebuilt lookup images: the pull commands under Docker, then
`docker compose up -d --build`.

### Python environment

Windows (PowerShell):

| Command | What it does |
|---|---|
| `py -3.12 -m venv .venv` | Create the venv (once) |
| `.\.venv\Scripts\Activate.ps1` | Activate it (every new terminal) |
| `deactivate` | Leave it |
| `pip install -r requirements.txt` | Install / update the packages |
| `pip list` | Installed packages |
| `where.exe python` | Which Python is active (first line should be inside `.venv`) |
| `Remove-Item -Recurse -Force .venv` | Delete the venv, then create and install again |

Linux (Ubuntu):

| Command | What it does |
|---|---|
| `python3.12 -m venv .venv` | Create the venv (once) |
| `source .venv/bin/activate` | Activate it (every new terminal) |
| `deactivate` | Leave it |
| `pip install -r requirements.txt` | Install / update the packages |
| `pip list` | Installed packages |
| `which python` | Which Python is active (first line should be inside `.venv`) |
| `rm -rf .venv` | Delete the venv, then create and install again |

### Docker

| Command | What it does |
|---|---|
| `docker compose up -d` | Start everything in the background: Postgres, Metabase, the lookup's API and Caddy (creates the containers the first time; `--build` also rebuilds the lookup's images) |
| `docker compose ps` | Are they running? Should show `healthy` |
| `docker compose logs -f postgres` | Follow the Postgres log (`Ctrl+C` stops following, not Postgres) |
| `docker compose stop` / `start` | Stop / resume — data kept |
| `docker compose restart postgres` | Restart Postgres |
| `docker compose down` | Remove the containers — data kept in the volume |
| `docker compose down -v` | Remove the containers **and all data, Metabase's too** (fresh start) |
| `docker ps` | All running containers |
| `docker images` | Downloaded images |
| `docker volume ls` | Volumes (the data lives in `bi-platform_pgdata`) |
| `docker system df` | Disk space used by Docker |
| `docker image prune` | Delete images no container uses |

This PC can't download from Docker Hub's CDN, so images come through Google's mirror. `<tag>` is
the version on the metabase `image:` line in `docker-compose.yml` (the one place it is set):

```powershell
docker pull mirror.gcr.io/library/postgres:16
docker tag mirror.gcr.io/library/postgres:16 postgres:16
docker pull mirror.gcr.io/metabase/metabase:<tag>
docker tag mirror.gcr.io/metabase/metabase:<tag> metabase/metabase:<tag>
```

The lookup's images are built on three base images (the `FROM` lines of `api\Dockerfile` and
`frontend\Dockerfile`), pulled the same way; again monthly, for their security patches (then
`docker compose up -d --build`):

```powershell
docker pull mirror.gcr.io/library/python:3.12-slim
docker tag mirror.gcr.io/library/python:3.12-slim python:3.12-slim
docker pull mirror.gcr.io/library/node:26-slim
docker tag mirror.gcr.io/library/node:26-slim node:26-slim
docker pull mirror.gcr.io/library/caddy:2.11-alpine
docker tag mirror.gcr.io/library/caddy:2.11-alpine caddy:2.11-alpine
```
