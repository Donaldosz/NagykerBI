{{ config(alias='customer_balance', post_hook="alter table {{ this }} add primary key (partner_code, currency)") }}
-- What each customer owes, per invoice currency (an EUR customer's debt is not summed in HUF):
-- the open invoices of lookup.customer_open_item. Overdue: past the due date on an invoice the
-- customer had a due date to meet (counts_for_lateness: on credit; no grace days here, those are for
-- the payment score). An open cash-on-delivery or card invoice is in open_amount but never overdue:
-- that money is the courier's or the terminal's to settle, not the customer's.

select
    partner_code,
    currency,
    sum(open_amount)                                            as open_amount,
    coalesce(sum(open_amount) filter (where counts_for_lateness and days_past_due > 0), 0) as overdue_amount,
    count(*)                                                    as open_invoice_count,
    count(*) filter (where counts_for_lateness and days_past_due > 0) as overdue_invoice_count,
    max(days_past_due) filter (where counts_for_lateness and days_past_due > 0) as max_days_overdue
from {{ ref('lookup_customer_open_item') }}
group by partner_code, currency
