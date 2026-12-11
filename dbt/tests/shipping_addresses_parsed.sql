-- Cím (hová) is "<name> - <country code> <postal code> <city>, <street>". Returns the invoices
-- fulfilled within var('recent_invoice_days') before the newest invoice whose shipping address has
-- another format, so country, postal code and city are missing. An issued invoice cannot be
-- corrected, so older ones stay quiet: a warning fades once its invoice is older (earlier runs keep
-- it in meta.dbt_result), and a new format still shows up. Warn: the address is kept whole in
-- core.invoice.ship_to.

{{ config(severity='warn') }}

with newest as (
    select {{ newest_fulfilment_date() }} as day
)

select i.invoice_number, i.fulfilment_date, i.ship_to
from {{ ref('invoice') }} i
cross join newest n
where i.ship_to is not null
  and i.ship_country is null
  and i.fulfilment_date > n.day - {{ var('recent_invoice_days') }}
