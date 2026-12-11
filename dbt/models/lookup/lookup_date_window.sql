{{ config(alias='date_window') }}
-- The lookup's windows, one row: what its "last 12 months" figures count over. The window ends on
-- the reference day of the marts (the last day the loaded invoice files cover, as dim_date), so a
-- customer's revenue here is the same set of invoices as a dashboard card on Is Last 12 Months. The
-- lookup's models read the window from here; the API sends its lengths to the pages, whose labels
-- show them (GET /api/date-window).
--   reference_day          the last day the loaded invoice files cover; NULL before the first file
--   window_months          var('lookup_window_months'): a customer's revenue, top items and margin,
--                          an item's buyers and margin
--   window_from            its first day (window_start): the window is [window_from, reference_day]
--   previous_from, previous_to   the window of the same length before it (a customer's earlier revenue)
--   payment_window_days    var('payment_score_window_days'): the payment score's window, counted back
--                          from the last day payments are known (mart.fact_customer_payment_score)

{%- set months = var('lookup_window_months') %}

with windows as (
    select r.day, {{ window_start('r.day', months) }} as window_from
    from (select {{ source_known_until('vegszamlak') }} as day) r
)

select
    w.day                                                       as reference_day,
    {{ months }}                                                as window_months,
    w.window_from,
    {{ window_start('w.window_from - 1', months) }}             as previous_from,
    w.window_from - 1                                           as previous_to,
    {{ var('payment_score_window_days') }}                      as payment_window_days
from windows w
