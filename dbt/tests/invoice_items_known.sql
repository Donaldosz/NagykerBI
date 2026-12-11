-- Items on recent invoice lines that no loaded item file contains (placeholders in dim_product).
-- Recent: fulfilled within var('recent_invoice_days') before the newest fulfilment date loaded,
-- not before today, so the result does not change by itself and works on old data too. Old
-- invoices of items deleted from ACTUAL long ago are expected placeholders and stay quiet.
-- Only once an item file has been loaded at all. Warn: an item sold recently but missing from
-- the item export means the export or its window misses something.

{{ config(severity='warn') }}

with newest as (
    select {{ newest_fulfilment_date() }} as day
)

select l.item_code, min(i.fulfilment_date) as first_recent_date, count(*) as recent_lines
from {{ ref('invoice_line') }} l
join {{ ref('invoice') }} i using (invoice_number)
join {{ ref('product_placeholder') }} x on x.product_code = l.item_code
cross join newest n
where i.fulfilment_date > n.day - {{ var('recent_invoice_days') }}
  and exists (select 1 from {{ source('raw', 'cikk_export_observation') }})
group by l.item_code
