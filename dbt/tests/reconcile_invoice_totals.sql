-- Reconciliation for the evaluation: per month of issue, the invoices in raw (each from its newest
-- file, read straight from the JSON) against the mart: the number of invoices and the sum of
-- Nettó HUF must be equal. Returns the months that differ: an invoice lost or doubled on the way.

with raw_newest as (
    select distinct on (r.record_key)
        r.record_key,
        to_date(r.payload ->> 'Kiállítás', 'YYYY.MM.DD')         as issue_date,
        (nullif(btrim(r.payload ->> 'Nettó HUF'), ''))::numeric   as net_huf
    from {{ source('raw', 'vegszamlak') }} r
    join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
    order by r.record_key, f.range_to desc, r.exported_at desc, r.file_id desc
),

raw_months as (
    select date_trunc('month', issue_date)::date as month, count(*) as invoices, sum(net_huf) as net_huf
    from raw_newest
    group by 1
),

mart_months as (
    select date_trunc('month', issue_date)::date as month, count(*) as invoices, sum(net_huf) as net_huf
    from {{ ref('fact_invoice') }}
    group by 1
)

select coalesce(r.month, m.month) as month, r.invoices as raw_invoices, m.invoices as mart_invoices,
       r.net_huf as raw_net_huf, m.net_huf as mart_net_huf
from raw_months r
full join mart_months m on m.month = r.month
where r.invoices is distinct from m.invoices or r.net_huf is distinct from m.net_huf
