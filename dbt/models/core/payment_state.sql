{{ config(materialized='ephemeral') }}
-- Each invoice's payment states in the order they happened: one row per invoice and matching time
-- (Pontozás ideje), from the newest file that has it (files overlap). In the invoice's currency:
--   paid          total − balance (Egyenleg is what is still to pay)
--   prev_paid     the previous state's (0 before the first: nothing paid)
--   became_paid   the balance reached 0 in this state (from open, or in the invoice's first state)
--   is_latest     the invoice's current state
-- An exchange-difference line moves the matching time and the payment date but not the balance: it
-- is a new state, not a payment. Ephemeral: dbt writes it into the models that use it.

with states as (
    select distinct on (invoice_number, matched_at) *
    from {{ ref('stg_payment_state') }}
    order by invoice_number, matched_at, range_to desc, exported_at desc, file_id desc
)

select
    s.*,
    s.total - s.balance                                         as paid,
    coalesce(lag(s.total - s.balance) over w, 0)                as prev_paid,
    s.balance = 0 and coalesce(lag(s.balance) over w <> 0, true) as became_paid,
    row_number() over (partition by s.invoice_number order by s.matched_at desc) = 1 as is_latest
from states s
window w as (partition by s.invoice_number order by s.matched_at)
