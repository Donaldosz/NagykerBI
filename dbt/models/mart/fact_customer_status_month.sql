{{ config(post_hook=[
    "alter table {{ this }} add primary key (period_end, partner_code)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
    "alter table {{ this }} add foreign key (period_end) references {{ ref('dim_date') }} (date_day)",
]) }}
-- Customer status per month (dashboards 3.1 and 3.3): one row per customer and month, for every customer who
-- bought in the window up to the row's period_end or in the window before it
-- (var('status_window_months'), 12: "the last 12 months" and "the 12 before"). A purchase is an
-- invoice of core.invoice that is neither a storno nor cancelled by one: a storno pair bought
-- nothing, so it is left out whole. By fulfilment day, revenue_huf as everywhere.
--   period_end     the last day the row counts to: the month's last day, and in the month of the
--                  reference day (the last day the loaded invoice files cover) that day, so the
--                  newest row always holds the newest data. When the reference day is a month's last
--                  day, the newest row is that closed month. The window ends on period_end and starts
--                  window_start(period_end, 12) (dbt/macros/periods.sql); the one before ends the day
--                  before it. In a closed month these are exactly the 12 calendar months up to it and
--                  the 12 before; in the newest row they run to the day, so the oldest days drop out
--                  one by one. Rows from the first purchase month + two windows (before that the
--                  earlier window is incomplete). In Metabase, Period End → Month Offset = 0 is the
--                  newest row, Month Offset < 0 the closed months (dim_date). A late invoice dated in a
--                  closed month changes that month.
--   customer_key   the partner's version at period_end (as-was); partner_code for as-is
--   status         new                bought in the window, never before it
--                  reactivated        bought in the window, not in the one before, but earlier
--                  retained           bought in both windows
--                  lost               bought in the earlier window only, and more than
--                                     var('occasional_max_invoices') purchases in all
--                  lapsed_occasional  the same with at most that many: a one-off buyer gone
--                  Bought in neither window: no row.
--   revenue_12m, revenue_prev_12m   revenue of the purchases in the window and the one before;
--                  revenue_change the difference. Summed by status they make the revenue waterfall:
--                  the earlier window's revenue + new + reactivated + retained's change − lost −
--                  lapsed_occasional = the window's revenue
--   growth_class   retained only (dashboard 3.3): growing or declining when revenue_change is more
--                  than var('growth_stable_band') × revenue_prev_12m up or down, else stable; NULL
--                  for the other statuses (their status says it) and without earlier revenue
--   invoice_count_12m, invoice_count_prev_12m   purchases in the two windows
--   invoice_count_total   purchases up to period_end (it decides lost or lapsed_occasional)
--   days_since_last_invoice   days from the last purchase to period_end
--   usual_gap_days the customer's rhythm: the median of the days between consecutive purchase days
--                  within the var('usual_gap_months') calendar months up to period_end, given at
--                  least var('usual_gap_min_purchase_days') of them; else NULL (no rhythm yet)
--   is_overdue     still active (new, reactivated, retained) but silent for more than
--                  var('overdue_gap_factor') × the usual gap and at least var('overdue_min_days');
--                  NULL without a usual gap, and for lost and lapsed_occasional
-- How: the closed months come from running sums over a dense month grid (fast: one pass); the
-- newest row, when its month is not over, from the purchases in its two windows, counted by day.

{%- set window = var('status_window_months') %}
{%- set lookback = var('usual_gap_months') %}

with purchases as (
    select partner_code, fulfilment_date, revenue_huf
    from {{ ref('invoice') }}
    where not is_storno and not is_cancelled
),

known as (
    select coalesce({{ source_known_until('vegszamlak') }}, (select max(fulfilment_date) from purchases)) as known_until
),

periods as (   -- the table's months: their period_end, and whether the month is still running
    select m::date                                                  as month,
           least((m + interval '1 month' - interval '1 day')::date, k.known_until) as period_end,
           k.known_until < (m + interval '1 month' - interval '1 day')::date      as is_running
    from known k
    cross join generate_series(
        (select date_trunc('month', min(fulfilment_date)::timestamp) from purchases)
            + interval '{{ 2 * window }} months',
        date_trunc('month', k.known_until::timestamp),
        interval '1 month') m
),

firsts as (   -- every customer's first purchase day
    select partner_code, min(fulfilment_date) as first_day
    from purchases
    group by partner_code
),

monthly as (   -- purchases per customer and month
    select partner_code,
           date_trunc('month', fulfilment_date::timestamp)::date     as month,
           count(*)                                                  as invoice_count,
           sum(revenue_huf)                                          as revenue_huf,
           max(fulfilment_date)                                      as last_day
    from purchases
    group by 1, 2
),

grid as (   -- every month from a customer's first purchase to two windows after its last one
    select b.partner_code, g::date as month
    from (select partner_code, min(month) as first_month, max(month) as last_month
          from monthly group by partner_code) b
    cross join generate_series(
        b.first_month,
        least(b.last_month + interval '{{ 2 * window - 1 }} months', (select max(month) from periods)),
        interval '1 month') g
),

windows as (   -- running sums over the dense months: the window, both windows, everything so far
    select g.partner_code, g.month,
           sum(coalesce(p.invoice_count, 0)) over w1                 as invoice_count_12m,
           sum(coalesce(p.invoice_count, 0)) over w2                 as invoice_count_24m,
           sum(coalesce(p.revenue_huf, 0)) over w1                   as revenue_12m,
           sum(coalesce(p.revenue_huf, 0)) over w2                   as revenue_24m,
           sum(coalesce(p.invoice_count, 0)) over wall               as invoice_count_total,
           max(p.last_day) over wall                                 as last_day
    from grid g
    left join monthly p on p.partner_code = g.partner_code and p.month = g.month
    window w1 as (partition by g.partner_code order by g.month rows between {{ window - 1 }} preceding and current row),
           w2 as (partition by g.partner_code order by g.month rows between {{ 2 * window - 1 }} preceding and current row),
           wall as (partition by g.partner_code order by g.month rows between unbounded preceding and current row)
),

running as (   -- the newest period while its month is not over: its window's first day
    select month, period_end, {{ window_start('period_end', window) }} as window_from
    from periods
    where is_running
),

running_windows as (   -- its customers: the purchases in its two windows, counted by day
    select r.month, r.period_end, u.partner_code,
           count(*) filter (where u.fulfilment_date >= r.window_from)   as invoice_count_12m,
           count(*) filter (where u.fulfilment_date < r.window_from)    as invoice_count_prev_12m,
           coalesce(sum(u.revenue_huf) filter (where u.fulfilment_date >= r.window_from), 0) as revenue_12m,
           coalesce(sum(u.revenue_huf) filter (where u.fulfilment_date < r.window_from), 0)  as revenue_prev_12m
    from running r
    join purchases u on u.fulfilment_date between {{ window_start('r.window_from - 1', window) }} and r.period_end
    group by r.month, r.period_end, u.partner_code
),

running_history as (   -- and everything they bought up to it
    select u.partner_code, count(*) as invoice_count_total, max(u.fulfilment_date) as last_day
    from running r
    join purchases u on u.fulfilment_date <= r.period_end
    group by u.partner_code
),

customer_months as (   -- every row: the closed months, then the running one
    select w.partner_code, p.month, p.period_end,
           w.invoice_count_12m, w.invoice_count_24m - w.invoice_count_12m as invoice_count_prev_12m,
           w.revenue_12m, w.revenue_24m - w.revenue_12m             as revenue_prev_12m,
           w.invoice_count_total, w.last_day
    from windows w
    join periods p on p.month = w.month and not p.is_running
    where w.invoice_count_24m > 0
    union all
    select c.partner_code, c.month, c.period_end,
           c.invoice_count_12m, c.invoice_count_prev_12m,
           c.revenue_12m, c.revenue_prev_12m,
           h.invoice_count_total, h.last_day
    from running_windows c
    join running_history h on h.partner_code = c.partner_code
),

gaps as (   -- days since the customer's previous purchase day
    select partner_code, day, day - lag(day) over (partition by partner_code order by day) as gap_days
    from (select distinct partner_code, fulfilment_date as day from purchases) d
),

rhythm as (   -- the median gap with both purchase days within the lookback up to period_end
    select c.partner_code, c.period_end,
           count(*) + 1                                               as purchase_days,
           percentile_cont(0.5) within group (order by g.gap_days)    as median_gap
    from customer_months c
    join gaps g on g.partner_code = c.partner_code
               and g.day <= c.period_end
               and g.day - g.gap_days >= c.month - interval '{{ lookback - 1 }} months'
    group by c.partner_code, c.period_end
)

select
    w.period_end,
    w.partner_code,
    d.customer_key,
    s.status,
    w.revenue_12m,
    w.revenue_prev_12m,
    w.revenue_12m - w.revenue_prev_12m                                as revenue_change,
    case when s.status = 'retained' and w.revenue_prev_12m > 0 then
        case when w.revenue_12m - w.revenue_prev_12m > {{ var('growth_stable_band') }} * w.revenue_prev_12m then 'growing'
             when w.revenue_prev_12m - w.revenue_12m > {{ var('growth_stable_band') }} * w.revenue_prev_12m then 'declining'
             else 'stable' end
    end                                                               as growth_class,
    w.invoice_count_12m,
    w.invoice_count_prev_12m,
    w.invoice_count_total,
    s.days_since_last_invoice,
    s.usual_gap_days,
    case when s.status in ('new', 'reactivated', 'retained') and s.usual_gap_days is not null
         then s.days_since_last_invoice > {{ var('overdue_gap_factor') }} * s.usual_gap_days
          and s.days_since_last_invoice >= {{ var('overdue_min_days') }}
    end                                                               as is_overdue
from customer_months w
join firsts f on f.partner_code = w.partner_code
left join rhythm r on r.partner_code = w.partner_code and r.period_end = w.period_end
cross join lateral (
    select
        case
            when w.invoice_count_12m > 0 and w.invoice_count_prev_12m > 0 then 'retained'
            when w.invoice_count_12m > 0 and f.first_day >= {{ window_start('w.period_end', window) }} then 'new'
            when w.invoice_count_12m > 0 then 'reactivated'
            when w.invoice_count_total > {{ var('occasional_max_invoices') }} then 'lost'
            else 'lapsed_occasional'
        end                                                           as status,
        w.period_end - w.last_day                                     as days_since_last_invoice,
        case when r.purchase_days >= {{ var('usual_gap_min_purchase_days') }}
             then round(r.median_gap::numeric, 1) end                 as usual_gap_days
) s
left join {{ ref('dim_customer') }} d
       on d.partner_code = w.partner_code
      and d.valid_from < (w.period_end + 1)::timestamp at time zone 'Europe/Budapest'
      and (w.period_end + 1)::timestamp at time zone 'Europe/Budapest' <= d.valid_to
