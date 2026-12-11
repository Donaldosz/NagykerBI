-- The invoices of mart.fact_invoice_to_settle: open more than settle_after_days past due although the
-- customer had no credit to use, or a storno pair open against each other. Warn while the list has
-- rows; the table itself is the list (the finance dashboard reads it), so no audit copy.

{{ config(severity='warn') }}

select invoice_number, partner_code, settle_reason, has_payment_record
from {{ ref('fact_invoice_to_settle') }}
order by settle_reason, invoice_number collate "C"
