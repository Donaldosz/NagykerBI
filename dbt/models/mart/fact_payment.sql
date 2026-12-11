{{ config(post_hook=[
    "alter table {{ this }} add primary key (invoice_number, matched_at)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
    "alter table {{ this }} add foreign key (paid_on) references {{ ref('dim_date') }} (date_day)",
]) }}
-- One row per payment: each time an invoice's paid amount changed (core.payment). Money received
-- per day or month is sum(amount_huf) by paid_on over every row: storno pairs matched against each
-- other cancel out, and the advance invoices (is_advance_invoice) are here, the only place their
-- money appears. amount is in the invoice's currency, amount_huf at the invoice's own rate, gross.
-- paid_on_known false: the date is a booking day, not the payment day (see core.payment).
-- customer_key: the partner's version on the invoice's fulfilment date (as-was), as in fact_invoice.

select
    p.invoice_number,
    p.matched_at,
    p.invoice_prefix,
    p.is_advance_invoice,
    c.customer_key,
    p.partner_code,
    p.paid_on,
    p.paid_on_known,
    p.currency,
    p.amount,
    p.amount_huf
from {{ ref('payment') }} p
left join {{ ref('dim_customer') }} c
       on c.partner_code = p.partner_code
      and c.valid_from <= p.fulfilment_date::timestamp at time zone 'Europe/Budapest'
      and p.fulfilment_date::timestamp at time zone 'Europe/Budapest' < c.valid_to
