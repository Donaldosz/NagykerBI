{{ config(post_hook=[
    "alter table {{ this }} add primary key (date_day)",
    "alter table {{ this }} add foreign key (date_day) references {{ ref('dim_date') }} (date_day)",
]) }}
-- Revenue against the yearly target, day by day (dashboard 2.1): one row per day of every year
-- from the first year with invoices to the year of the newest invoice data, or a later year with a
-- target. Revenue is revenue_huf by fulfilment day, as everywhere (storno pairs add up to 0).
--   is_known            the day is within the loaded invoice files (the last day they cover);
--                       after it the revenue columns are empty, so this year's line stops there
--   is_pacing_date      one day a year, the one the "vs target" headline measures to: the end of
--                       the last complete Monday–Sunday week that is known (invoices are often
--                       issued days after fulfilment, VGy at the end of the week, so the newest days
--                       are short); Dec 31 once the whole year is known
--   revenue_ly_huf      last year's revenue on the same calendar day: each of last year's days is
--                       moved one year forward and summed onto that day, so every one counts once
--                       (PostgreSQL moves Feb 29 + 1 year to Feb 28, which then holds both days).
--                       Empty in the first year with invoices
--   target_huf          the day's part of the yearly target (seed revenue_target). The year is split
--                       into months by their average share of revenue in up to
--                       var('target_history_years') earlier full years (a year with revenue in
--                       every month); without one, by weekdays. A month's part is split equally
--                       over its Monday–Friday days; Saturday and Sunday get 0, so the target line
--                       climbs like revenue does. Empty in a year without a target
--   *_ytd_huf           running totals from Jan 1
--   year_target_huf     the year's target on every row (the goal of a progress card)

with known as (
    select {{ source_known_until('vegszamlak') }} as known_until
),

daily as (
    select fulfilment_date as day, sum(revenue_huf) as revenue_huf
    from {{ ref('invoice') }}
    group by fulfilment_date
),

targets as (
    select year, target_huf from {{ ref('revenue_target') }}
),

bounds as (
    select
        (select min(extract(year from day))::int from daily)                 as first_year,
        greatest((select extract(year from known_until)::int from known),
                 (select max(year) from targets))                           as last_year
),

days as (
    select d.date_day, d.year, d.month, d.is_weekend, d.day_of_week
    from {{ ref('dim_date') }} d
    cross join bounds b
    where d.year between b.first_year and b.last_year
),

month_revenue as (
    select extract(year from day)::int as year, extract(month from day)::int as month,
           sum(revenue_huf) as revenue_huf
    from daily
    group by 1, 2
),

full_years as (
    select year, sum(revenue_huf) as revenue_huf
    from month_revenue
    group by year
    having count(*) filter (where revenue_huf > 0) = 12
),

history as (
    select t.year as target_year, f.year, f.revenue_huf,
           row_number() over (partition by t.year order by f.year desc) as n
    from targets t
    join full_years f on f.year < t.year
),

seasonal_share as (
    select h.target_year, m.month, avg(m.revenue_huf / h.revenue_huf) as share
    from history h
    join month_revenue m on m.year = h.year
    where h.n <= {{ var('target_history_years') }}
    group by h.target_year, m.month
),

weekdays as (
    select year, month, count(*) filter (where not is_weekend) as weekdays
    from days
    group by year, month
),

month_target as (
    select
        w.year,
        w.month,
        w.weekdays,
        t.target_huf * coalesce(s.share, w.weekdays::numeric / sum(w.weekdays) over (partition by w.year))
                                                                as target_huf
    from weekdays w
    join targets t on t.year = w.year
    left join seasonal_share s on s.target_year = w.year and s.month = w.month
),

last_year as (
    select (day + interval '1 year')::date as date_day, sum(revenue_huf) as revenue_huf
    from daily
    group by 1
),

pacing_dates as (
    select d.year, max(d.date_day) as pacing_date
    from days d
    cross join known k
    where d.date_day <= k.known_until
      and (d.day_of_week = 7 or (d.month = 12 and extract(day from d.date_day) = 31))
    group by d.year
),

day_rows as (
    select
        d.date_day,
        d.year,
        coalesce(d.date_day <= k.known_until, false)            as is_known,
        coalesce(d.date_day = p.pacing_date, false)             as is_pacing_date,
        case when d.date_day <= k.known_until then coalesce(r.revenue_huf, 0) end as revenue_huf,
        case when d.year > b.first_year then coalesce(ly.revenue_huf, 0) end as revenue_ly_huf,
        case when d.is_weekend then 0 else m.target_huf / m.weekdays end as target_huf,
        t.target_huf                                            as year_target_huf
    from days d
    cross join known k
    cross join bounds b
    left join daily r on r.day = d.date_day
    left join last_year ly on ly.date_day = d.date_day
    left join targets t on t.year = d.year
    left join month_target m on m.year = d.year and m.month = d.month
    left join pacing_dates p on p.year = d.year
)

select
    date_day,
    year,
    is_known,
    is_pacing_date,
    revenue_huf,
    case when is_known then sum(coalesce(revenue_huf, 0)) over w end as revenue_ytd_huf,
    revenue_ly_huf,
    case when revenue_ly_huf is not null then sum(revenue_ly_huf) over w end as revenue_ly_ytd_huf,
    case when year_target_huf is not null then target_huf end   as target_huf,
    case when year_target_huf is not null then sum(target_huf) over w end as target_ytd_huf,
    year_target_huf
from day_rows
window w as (partition by year order by date_day)
