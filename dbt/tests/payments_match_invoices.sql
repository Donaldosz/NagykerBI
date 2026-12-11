-- The payment files describe an invoice as the invoice files do: the same partner, currency, gross
-- total (Összeg = Bruttó) and due date, on each invoice's latest payment state. Returns the invoices
-- that differ, with both values. Warn: open amounts and lateness come from the payment file's
-- amounts and the invoice file's due date.

{{ config(severity='warn') }}

with latest as (
    select distinct on (invoice_number) *
    from {{ ref('stg_payment_state') }}
    order by invoice_number, matched_at desc, range_to desc, exported_at desc, file_id desc
)

select
    l.invoice_number,
    i.partner_code as invoice_partner,   l.partner_code as payment_partner,
    i.currency     as invoice_currency,  l.currency     as payment_currency,
    i.gross        as invoice_gross,     l.total        as payment_total,
    i.due_date     as invoice_due_date,  l.due_date     as payment_due_date
from latest l
join {{ ref('invoice') }} i on i.invoice_number = l.invoice_number
where l.partner_code <> i.partner_code
   or l.currency <> i.currency
   or l.total <> i.gross
   or l.due_date <> i.due_date
