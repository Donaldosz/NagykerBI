{{ config(post_hook=[
    "alter table {{ this }} add primary key (invoice_number)",
    "alter table {{ this }} add foreign key (invoice_number) references {{ ref('fact_invoice') }} (invoice_number)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
]) }}
-- Invoices to settle (the finance dashboard; warn test invoices_to_settle): open more than
-- settle_after_days past due, although the money is not the customer's to pay late. Not receivables
-- to chase (an invoice on credit stays in the aging however old it is) but bookings for finance to
-- put right in ACTUAL, so the list is the invoice numbers: everything else is in ACTUAL, or in
-- fact_invoice by invoice_number.
--   customer_key        the partner's version on the fulfilment date, as in fact_invoice
--   settle_reason       not_on_credit_open  cash on delivery, card or prepaid, still open: the
--                                           courier's or the terminal's money not matched, a refused
--                                           delivery, or a booking gap
--                       storno_pair_open    an invoice or its storno, not matched against each other
--   has_payment_record  false: in no loaded payment file, so open in full
-- An exchange difference left on a paid invoice (fx_residue_huf) is not an open amount, so not here.

select
    p.invoice_number,
    i.partner_code,
    f.customer_key,
    case when i.is_storno or i.is_cancelled then 'storno_pair_open'
         else 'not_on_credit_open' end                          as settle_reason,
    p.has_payment_record
from {{ ref('invoice_payment') }} p
join {{ ref('invoice') }} i on i.invoice_number = p.invoice_number
join {{ ref('fact_invoice') }} f on f.invoice_number = p.invoice_number
where p.open_amount <> 0
  and p.payments_known_until - i.due_date > {{ var('settle_after_days') }}
  and (i.is_storno or i.is_cancelled or i.payment_timing is distinct from 'on_credit')
