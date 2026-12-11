{{ config(post_hook="alter table {{ this }} add primary key (date_day)") }}
-- Calendar: one row per day, from var('dim_date_start') or the first invoice or payment date if
-- earlier, to the end of the year after the last date any invoice or payment names (due dates run
-- ahead) or today. Facts join on the date itself (date_day); Metabase formats the names in its own
-- language.
-- Relative periods measure to the reference day: the last day the loaded invoice files cover
-- (source_known_until('vegszamlak')), not the clock, so "this year" and "the last 12 months" hold
-- the newest data and nothing is empty before the day's files arrive. NULL in all four columns
-- before the first invoice file.
--   year_offset        the day's year − the reference day's year: 0 this year, −1 last year
--   month_offset       the same in calendar months: 0 the reference day's month, −1 the one before
--   is_ytd             the day is not after the reference day and its month and day are not after
--                      the reference day's, in every year: Year Offset ≥ −1 and Is Ytd compares this
--                      year so far with the same part of last year. Feb 29 counts as Feb 28, as
--                      fact_revenue_pacing matches last year's days.
--   is_last_12_months  within the 12 months up to the reference day, to the day (window_start)

with dates as (
    select least(issue_date, fulfilment_date) as first_date, greatest(due_date, fulfilment_date, issue_date) as last_date
    from {{ ref('invoice') }}
    union all
    select paid_on, paid_on
    from {{ ref('stg_payment_state') }}
),

bounds as (
    select
        least('{{ var("dim_date_start", "2015-01-01") }}'::date, min(first_date)) as first_day,
        (date_trunc('year', greatest(current_date, max(last_date)))
            + interval '2 years' - interval '1 day')::date      as last_day
    from dates
),

days as (
    select
        d::date                                                 as day,
        -- month × 100 + day, Feb 29 as Feb 28: the place of the day within any year
        extract(month from d)::int * 100 + extract(day from d)::int
            - (to_char(d, 'MM-DD') = '02-29')::int              as month_day
    from bounds, generate_series(bounds.first_day, bounds.last_day, interval '1 day') as d
),

reference as (
    select
        r.day,
        extract(month from r.day)::int * 100 + extract(day from r.day)::int
            - (to_char(r.day, 'MM-DD') = '02-29')::int          as month_day
    from (select {{ source_known_until('vegszamlak') }} as day) r
)

select
    d.day                                                       as date_day,
    extract(year from d.day)::int                               as year,
    extract(quarter from d.day)::int                            as quarter,
    extract(month from d.day)::int                              as month,
    to_char(d.day, 'YYYY-MM')                                   as year_month,
    date_trunc('month', d.day)::date                            as month_start,
    date_trunc('week', d.day)::date                             as week_start,
    extract(isoyear from d.day)::int                            as iso_year,
    extract(week from d.day)::int                               as iso_week,
    extract(day from d.day)::int                                as day_of_month,
    extract(isodow from d.day)::int                             as day_of_week,
    extract(isodow from d.day) in (6, 7)                        as is_weekend,
    extract(year from d.day)::int - extract(year from r.day)::int
                                                                as year_offset,
    (extract(year from d.day)::int - extract(year from r.day)::int) * 12
        + extract(month from d.day)::int - extract(month from r.day)::int
                                                                as month_offset,
    d.day <= r.day and d.month_day <= r.month_day               as is_ytd,
    d.day between {{ window_start('r.day', 12) }} and r.day     as is_last_12_months
from days d
cross join reference r
