-- Every invoice's payments add up to what it has paid: per invoice in the payment files, the sum of
-- fact_payment equals the paid amount of its latest state (total − balance, read here straight from
-- staging), and fact_invoice.paid_amount equals it too. Returns the invoices that differ. Error: money
-- received and the open amounts would contradict each other.

with latest as (
    select distinct on (invoice_number) invoice_number, total - balance as paid
    from {{ ref('stg_payment_state') }}
    order by invoice_number, matched_at desc, range_to desc, exported_at desc, file_id desc
),

payments as (
    select invoice_number, sum(amount) as paid
    from {{ ref('fact_payment') }}
    group by invoice_number
)

select
    coalesce(l.invoice_number, p.invoice_number)                as invoice_number,
    l.paid                                                      as paid_in_latest_state,
    p.paid                                                      as sum_of_payments,
    f.paid_amount                                               as fact_invoice_paid
from latest l
full join payments p on p.invoice_number = l.invoice_number
left join {{ ref('fact_invoice') }} f on f.invoice_number = coalesce(l.invoice_number, p.invoice_number)
where coalesce(l.paid, 0) <> coalesce(p.paid, 0)
   or (f.invoice_number is not null and f.paid_amount <> coalesce(l.paid, 0))
