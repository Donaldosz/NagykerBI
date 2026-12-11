{{ config(post_hook=[
    "alter table {{ this }} add primary key (partner_code)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
]) }}
-- How each customer pays: one row per current customer of dim_customer (placeholders too), over
-- its invoices on credit (counts_for_lateness of core.invoice_payment) due within
-- var('payment_score_window_days') before the last day payments are known (as_of_date). Each is
--   on time        paid at most var('payment_grace_days') after its due date (early too)
--   paid late      paid later than that
--   overdue open   not fully paid and more than the grace days past its due date
-- An open invoice not yet due, or within the grace days, is not judged yet and left out. The
-- overdue open ones count: without them a customer who does not pay would look punctual.
--   judged_invoice_count  on time + paid late + overdue open
--   on_time_share         on time / judged_invoice_count (0.9 = 90 %), to 3 decimals
--   avg_days_late         the average days late of the invoices paid late
--   payment_rating        too_few under var('payment_score_min_invoices') judged invoices; else
--                         reliable from var('payment_score_good_share') on time, late under
--                         var('payment_score_poor_share'), mixed between (labels: seed payment_rating)
-- Measured as of the payment data, not the clock, so a rebuild on the same files gives the same.
-- For the finance dashboard (expected payments by each customer's usual lateness) and the lookup.

{%- set grace = var('payment_grace_days') %}

with as_of as (
    select {{ source_known_until('vevoi_szamlak_teljesitesei') }} as day
),

judged as (
    select
        i.partner_code,
        count(*) filter (where p.payment_status = 'paid' and p.days_late <= {{ grace }})  as on_time_count,
        count(*) filter (where p.payment_status = 'paid' and p.days_late > {{ grace }})   as late_paid_count,
        count(*) filter (where p.payment_status <> 'paid' and p.days_past_due > {{ grace }}) as overdue_open_count,
        avg(p.days_late) filter (where p.payment_status = 'paid' and p.days_late > {{ grace }}) as avg_days_late
    from {{ ref('invoice_payment') }} p
    join {{ ref('invoice') }} i on i.invoice_number = p.invoice_number
    cross join as_of a
    where p.counts_for_lateness
      and i.due_date > a.day - {{ var('payment_score_window_days') }}
    group by i.partner_code
),

scored as (
    select
        c.partner_code,
        c.customer_key,
        a.day                                                   as as_of_date,
        coalesce(j.on_time_count, 0)                            as on_time_count,
        coalesce(j.late_paid_count, 0)                          as late_paid_count,
        coalesce(j.overdue_open_count, 0)                       as overdue_open_count,
        coalesce(j.on_time_count + j.late_paid_count + j.overdue_open_count, 0) as judged_invoice_count,
        round(j.avg_days_late, 1)                               as avg_days_late
    from {{ ref('dim_customer') }} c
    cross join as_of a
    left join judged j on j.partner_code = c.partner_code
    where c.is_current
)

select
    s.partner_code,
    s.customer_key,
    s.as_of_date,
    s.on_time_count,
    s.late_paid_count,
    s.overdue_open_count,
    s.judged_invoice_count,
    round(s.on_time_count::numeric / nullif(s.judged_invoice_count, 0), 3) as on_time_share,
    s.avg_days_late,
    r.payment_rating,
    r.payment_rating_name
from scored s
cross join lateral (
    select case
        when s.judged_invoice_count < {{ var('payment_score_min_invoices') }} then 'too_few'
        when s.on_time_count >= {{ var('payment_score_good_share') }} * s.judged_invoice_count then 'reliable'
        when s.on_time_count < {{ var('payment_score_poor_share') }} * s.judged_invoice_count then 'late'
        else 'mixed'
    end as rating
) x
join {{ ref('payment_rating') }} r on r.payment_rating = x.rating
