-- Payments: one row each time an invoice's paid amount changed between two of its states (see
-- payment_state), with the amount in the invoice's currency and in HUF at the invoice's own rate
-- (Összeg HUF / Összeg), the payment date (Fizetés dátum) and when it was matched (Pontozás ideje).
-- Final and advance invoices: an advance invoice's payment (VSzE) is the money of the final invoice
-- it is deducted on, which itself never appears in the payment export.
--
-- Money received is sum(amount) over every invoice, storno invoices included: a storno pair
-- matched against each other gives a payment and a negative payment that cancel out.
-- An invoice's first loaded state is one payment of everything paid by then: what happened before
-- the first loaded file is not known.
-- paid_on_known is false for a foreign-currency payment dated more than
-- var('payment_date_unknown_after_days') after the due date: the manual exchange-difference cleanup
-- of 2026-09-01 dated old invoices by its booking day. An invoice loaded before such a line keeps its
-- payment date (the line changes no balance, so it is no payment here).

select
    s.invoice_number,
    s.matched_at,
    s.invoice_prefix,
    coalesce(t.is_advance, false)                               as is_advance_invoice,
    s.partner_code,
    s.fulfilment_date,
    s.due_date,
    s.paid_on,
    not (s.currency <> 'HUF'
         and s.paid_on > s.due_date + {{ var('payment_date_unknown_after_days') }}) as paid_on_known,
    s.currency,
    s.paid - s.prev_paid                                        as amount,
    case when s.total = 0 then s.paid - s.prev_paid
         else (s.paid - s.prev_paid) * s.total_huf / s.total end as amount_huf,
    s.file_id                                                   as source_file_id
from {{ ref('payment_state') }} s
left join {{ ref('invoice_type') }} t on t.invoice_prefix = s.invoice_prefix
where s.paid <> s.prev_paid
