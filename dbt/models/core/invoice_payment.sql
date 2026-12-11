-- How far every invoice of core.invoice is paid, from the payment export (see payment_state), and
-- whether it counts in the lateness measures. Amounts are gross (what the customer pays).
--   paid_amount, open_amount  in the invoice's currency. An invoice never matched is in no payment
--                             file: nothing paid, its whole Bruttó open.
--   open_amount_huf           open_amount × the invoice's Árfolyam; a never-matched one: Bruttó HUF
--   payment_status            paid (nothing open) | partially_paid | unpaid
--   paid_date                 the payment date of the state in which the balance last reached 0, so
--                             a later exchange-difference line does not move it. An invoice settled
--                             by an advance invoice (total 0): the advance invoice's.
--   fx_residue_huf            on a paid foreign-currency invoice: the HUF ACTUAL still shows open
--                             (Összeg HUF − Pontozott összeg HUF), an exchange difference not booked
--                             yet; not an open amount
--   lateness_exclusion        why the invoice is not in the lateness measures (NULL: it is in them):
--                               not_on_credit       prepaid, cash on delivery or immediate: there is
--                                                   no due date the customer has to meet
--                               storno              a storno invoice or a cancelled original
--                               paid_by_fulfilment  the money came by the fulfilment day: prepaid
--                                                   in fact (a credit customer's large order)
--                               paid_date_unknown   see core.payment.paid_on_known
--   days_late                 paid_date − due_date on a paid invoice in the measures (negative: early)
--   days_past_due             payments_known_until − due_date on every open invoice outside a storno
--                             pair (negative: not due yet; NULL: nothing open). One column for two
--                             questions: on its own it ages the receivables (whatever the payment
--                             method: an open cash-on-delivery invoice is money not in yet); with
--                             counts_for_lateness it is the customer's own lateness
--   payments_known_until      the last day the loaded payment files cover

with latest as (
    select * from {{ ref('payment_state') }} where is_latest
),

settled as (   -- the invoices paid now, with the date of the state in which they became paid
    select distinct on (s.invoice_number)
        s.invoice_number,
        s.paid_on                                               as paid_date,
        not (s.currency <> 'HUF'
             and s.paid_on > s.due_date + {{ var('payment_date_unknown_after_days') }}) as paid_date_known
    from {{ ref('payment_state') }} s
    join latest l on l.invoice_number = s.invoice_number and l.balance = 0
    where s.became_paid
    order by s.invoice_number, s.matched_at desc
),

coverage as (
    select {{ source_known_until('vevoi_szamlak_teljesitesei') }} as payments_known_until
),

state as (
    select
        i.invoice_number,
        i.fulfilment_date,
        i.due_date,
        i.payment_timing,
        i.is_storno or i.is_cancelled                           as in_storno_pair,
        l.invoice_number is not null                            as has_payment_record,
        l.matched_at                                            as last_matched_at,
        coalesce(l.paid, 0)                                     as paid_amount,
        coalesce(l.balance, i.gross)                            as open_amount,
        case when l.invoice_number is null then i.gross_huf
             else round(l.balance * i.rate, 0) end              as open_amount_huf,
        case when l.currency <> 'HUF' and l.balance = 0
             then l.total_huf - l.matched_huf end               as fx_residue_huf,
        case when s.invoice_number is not null then s.paid_date
             when i.gross = 0 then a.paid_date end              as paid_date,
        case when s.invoice_number is not null then s.paid_date_known
             when i.gross = 0 then a.paid_date_known end        as paid_date_known,
        c.payments_known_until
    from {{ ref('invoice') }} i
    cross join coverage c
    left join latest l on l.invoice_number = i.invoice_number
    left join settled s on s.invoice_number = i.invoice_number
    left join settled a on a.invoice_number = i.advance_invoice_number
),

status as (
    select
        *,
        case when open_amount = 0 then 'paid'
             when paid_amount <> 0 then 'partially_paid'
             else 'unpaid' end                                  as payment_status
    from state
),

measured as (
    select
        *,
        case
            when payment_timing is distinct from 'on_credit' then 'not_on_credit'
            when in_storno_pair then 'storno'
            when payment_status = 'paid' and paid_date <= fulfilment_date then 'paid_by_fulfilment'
            when payment_status = 'paid' and not coalesce(paid_date_known, false) then 'paid_date_unknown'
        end                                                     as lateness_exclusion
    from status
)

select
    invoice_number,
    has_payment_record,
    last_matched_at,
    paid_amount,
    open_amount,
    open_amount_huf,
    payment_status,
    paid_date,
    paid_date_known,
    fx_residue_huf,
    lateness_exclusion,
    lateness_exclusion is null                                  as counts_for_lateness,
    case when lateness_exclusion is null and payment_status = 'paid'
         then paid_date - due_date end                          as days_late,
    case when open_amount <> 0 and not in_storno_pair
         then payments_known_until - due_date end               as days_past_due,
    payments_known_until
from measured
