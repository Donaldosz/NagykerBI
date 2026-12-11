-- A storno invoice names its original. The original has the same fulfilment date, so if that
-- date lies inside the loaded invoice history, the original must be loaded too. Returns the storno
-- invoices whose original is missing. Warn: the original's file may simply not be loaded yet.

{{ config(severity='warn') }}

with history as (
    select min(range_from) as first_day
    from {{ source('meta', 'source_file') }}
    where source_id = 'vegszamlak' and file_kind = 'range'
)

select s.invoice_number, s.original_invoice_number, s.fulfilment_date
from {{ ref('invoice') }} s, history h
where s.is_storno
  and s.fulfilment_date >= h.first_day
  and not exists (select 1 from {{ ref('invoice') }} o where o.invoice_number = s.original_invoice_number)
