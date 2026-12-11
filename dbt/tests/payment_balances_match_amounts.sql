-- ACTUAL's balance (Egyenleg, still to pay) agrees with its own amounts: total − matched so far, both
-- in the invoice's currency, within var('payment_balance_tolerance') (anonymised amounts are rounded
-- one by one). Checked on each invoice's latest state. Returns the invoices that differ. Warn: the
-- balance is what decides "paid"; a difference is worth asking finance about.

{{ config(severity='warn') }}

with latest as (
    select distinct on (invoice_number) *
    from {{ ref('stg_payment_state') }}
    order by invoice_number, matched_at desc, range_to desc, exported_at desc, file_id desc
)

select invoice_number, currency, total, matched, balance, total - matched - balance as difference
from latest
where abs(total - matched - balance) > {{ var('payment_balance_tolerance') }}
