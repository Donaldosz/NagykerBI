{{ config(post_hook=[
    "alter table {{ this }} add primary key (invoice_number)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
    "alter table {{ this }} add foreign key (issue_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (fulfilment_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (due_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (paid_date) references {{ ref('dim_date') }} (date_day)",
]) }}
-- One row per invoice (header level): what is counted per invoice, not per line (weight,
-- shipping, payment, storno, who issued it).
-- Revenue: revenue_huf, every line except the advance deduction, rounded once as ACTUAL rounds.
-- Use it, not net_huf: an invoice settled by an advance invoice has a net_huf of 0.
-- Storno pairs cancel out by themselves (the storno invoice is negative).
-- Payment (core.invoice_payment): how far the invoice is paid, gross, and whether it counts in the
-- lateness measures (counts_for_lateness; lateness_exclusion says why not). Average lateness and the
-- share paid on time are measured over counts_for_lateness only; money received is in fact_payment.
-- Aging (receivables): days_past_due (core.invoice_payment) on every open invoice, not only those
-- counted for lateness (an unpaid cash-on-delivery invoice is money not in yet), as of
-- payments_known_until, and its band from the aging_bucket seed; sum open_amount_huf by
-- aging_bucket_name, sorted by aging_bucket_order. The customer's own lateness: the same
-- days_past_due where counts_for_lateness.
-- customer_key: the partner's version valid on the fulfilment date (as-was); partner_code: join
-- dim_customer where is_current for the present state (as-is).
-- The shipping name and street stay in core (they can be a private person's home).
-- Keys are declared in the database, so Metabase sees the links to the dimensions.

select
    i.invoice_number,
    i.invoice_prefix,
    t.invoice_type_name,
    coalesce(t.is_collective, false)                            as is_collective,
    i.order_number,
    i.issue_date,
    i.fulfilment_date,
    i.due_date,
    c.customer_key,
    i.partner_code,
    i.payment_method_id,
    i.payment_method_name,
    pm.payment_type,
    pm.payment_type_name,
    i.payment_timing,
    pt.payment_timing_name,
    i.payment_term_days,
    i.currency,
    i.rate,
    i.net,
    i.gross,
    i.net_huf,
    i.vat_huf,
    i.gross_huf,
    i.revenue_net,
    i.revenue_huf,
    i.advance_deducted_net,
    i.advance_deducted_huf,
    i.advance_line_count,
    i.advance_invoice_number,
    i.line_count,
    i.is_storno,
    i.original_invoice_number,
    i.is_cancelled,
    i.cancelled_by_invoice_number,
    i.storno_reason,
    i.agent,
    i.created_at,
    i.created_by,
    i.total_weight,
    i.shipping_method,
    i.ship_country,
    i.ship_postcode,
    i.ship_city,
    p.paid_amount,
    p.open_amount,
    p.open_amount_huf,
    p.payment_status,
    p.paid_date,
    p.counts_for_lateness,
    p.lateness_exclusion,
    p.days_late,
    p.days_past_due,
    a.aging_bucket,
    a.aging_bucket_name,
    a.sort_order                                                as aging_bucket_order,
    p.fx_residue_huf,
    p.payments_known_until
from {{ ref('invoice') }} i
join {{ ref('invoice_payment') }} p on p.invoice_number = i.invoice_number
left join {{ ref('aging_bucket') }} a
       on p.days_past_due >= coalesce(a.min_days, p.days_past_due)
      and p.days_past_due <= coalesce(a.max_days, p.days_past_due)
left join {{ ref('dim_customer') }} c
       on c.partner_code = i.partner_code
      and c.valid_from <= i.fulfilment_date::timestamp at time zone 'Europe/Budapest'
      and i.fulfilment_date::timestamp at time zone 'Europe/Budapest' < c.valid_to
left join {{ ref('invoice_type') }} t on t.invoice_prefix = i.invoice_prefix
left join {{ ref('payment_method') }} pm on pm.payment_method_id = i.payment_method_id
left join {{ ref('payment_timing') }} pt on pt.payment_timing = i.payment_timing
