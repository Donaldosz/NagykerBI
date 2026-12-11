-- A final invoice the payment files name is loaded when its issue date lies inside the loaded invoice
-- history (between the first and the last day the vegszamlak files cover). Advance invoices (VSzE)
-- are in no invoice export, and neither is a document in another numbering than ACTUAL's
-- (VSz-2026/00101, read by document_number_part): both are left out. Returns the missing invoices. Warn: their
-- invoice file may simply not be loaded yet.

{{ config(severity='warn') }}

with history as (
    select min(range_from) as first_day, max(range_to) as last_day
    from {{ source('meta', 'source_file') }}
    where source_id = 'vegszamlak' and file_kind = 'range'
),

named as (
    select distinct on (invoice_number) invoice_number, invoice_prefix, issue_date, paid_on
    from {{ ref('stg_payment_state') }}
    order by invoice_number, matched_at desc, range_to desc, exported_at desc, file_id desc
)

select n.invoice_number, n.issue_date, n.paid_on
from named n
cross join history h
left join {{ ref('invoice_type') }} t on t.invoice_prefix = n.invoice_prefix
where not coalesce(t.is_advance, false)
  and {{ document_number_part('n.invoice_number', 'prefix') }} is not null
  and n.issue_date between h.first_day and h.last_day
  and not exists (select 1 from {{ ref('invoice') }} i where i.invoice_number = n.invoice_number)
