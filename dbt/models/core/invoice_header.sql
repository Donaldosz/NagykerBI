{{ config(materialized='ephemeral') }}
-- The header of each invoice from the newest file that has it (latest period end, then latest
-- export): what core.invoice is built from, and where an invoice line takes its dates from (the
-- line export has none). Ephemeral: dbt writes it into the models that use it, no table of its own.

select distinct on (invoice_number) *
from {{ ref('stg_invoice') }}
order by invoice_number, range_to desc, exported_at desc, file_id desc
