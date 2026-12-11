-- Partners that invoices fulfilled within var('recent_invoice_days') before the newest invoice name,
-- but no partner export has delivered (placeholders in dim_customer). Warn: they appear when a
-- partner is new or has no central email and the backfill missed it. Fix in ACTUAL (a central email
-- puts the partner into the export), then load the partner export. Older placeholders (partners
-- deleted from ACTUAL long ago) are expected and stay quiet, so a warning fades once its invoices
-- are older; earlier runs keep it in meta.dbt_result.

{{ config(severity='warn') }}

with newest as (
    select {{ newest_fulfilment_date() }} as day
)

select p.partner_code, p.partner_name, p.first_invoice_date, p.last_invoice_date, p.invoice_count
from {{ ref('partner_placeholder') }} p
cross join newest n
where exists (
    select 1 from {{ ref('invoice') }} i
    where i.partner_code = p.partner_code
      and i.fulfilment_date > n.day - {{ var('recent_invoice_days') }}
)
