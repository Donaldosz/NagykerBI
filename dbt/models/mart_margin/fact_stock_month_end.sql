{{ config(post_hook=[
    "alter table {{ this }} add primary key (snapshot_date, product_code)",
    "alter table {{ this }} add foreign key (snapshot_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- Stock at month end, with its value: one row per tracked item per month, from the first month of
-- stock data to the newest. snapshot_date is the month's last day once a stock file of that day or
-- later is loaded (is_month_closed), else the day of the newest stock file: the current month's
-- rows are the stock now. A day's stock is the one at its end (core.stock_level). Items that were
-- not tracked that day are not here; zero stock is.
-- Two values, at that day's prices (both from cikk_export, kept with history):
--   value_cost_huf   × the weighted average cost, the cost ACTUAL values its stock at; if the item
--                    was never bought, its last purchase price (cost_source as in fact_margin_line:
--                    weighted_avg | last_purchase | none). NULL without a cost
--   value_list_huf   × the HUF list price (price column 1); NULL without one
-- Their difference is the markup sitting in stock. Sum the values per snapshot_date, never across
-- dates. Costs: only bi_margin_reader reads this schema.

with stock_days as (
    select (min(exported_at) at time zone 'Europe/Budapest')::date as first_day,
           (max(exported_at) at time zone 'Europe/Budapest')::date as newest_day
    from {{ ref('stg_stock') }}
),

snapshots as (
    select
        least((date_trunc('month', m) + interval '1 month - 1 day')::date, s.newest_day) as snapshot_date,
        (date_trunc('month', m) + interval '1 month - 1 day')::date <= s.newest_day as is_month_closed
    from stock_days s,
         generate_series(date_trunc('month', s.first_day), date_trunc('month', s.newest_day), interval '1 month') as m
),

-- the end of each snapshot day: the next midnight in Budapest
moments as (
    select snapshot_date, is_month_closed,
           (snapshot_date + 1)::timestamp at time zone 'Europe/Budapest' as day_end
    from snapshots
    where snapshot_date >= (select first_day from stock_days)
),

stock as (
    select m.snapshot_date, m.is_month_closed, m.day_end, s.product_code, s.quantity
    from moments m
    join {{ ref('stock_level') }} s on s.valid_from < m.day_end and m.day_end <= s.valid_to
    where s.is_tracked
),

priced as (
    select
        s.*,
        c.weighted_average_cost,
        lp.net_price                                            as last_purchase_price,
        l.net_price                                             as list_price_huf
    from stock s
    left join {{ ref('product_cost') }} c
           on c.product_code = s.product_code and c.valid_from < s.day_end and s.day_end <= c.valid_to
    left join {{ ref('product_price') }} lp
           on lp.product_code = s.product_code and lp.price_id = -100
          and lp.valid_from < s.day_end and s.day_end <= lp.valid_to
    left join {{ ref('product_price') }} l
           on l.product_code = s.product_code and l.price_id = 1
          and l.valid_from < s.day_end and s.day_end <= l.valid_to
)

select
    p.snapshot_date,
    p.is_month_closed,
    d.product_key,
    p.product_code,
    p.quantity                                                  as stock_qty,
    case when p.weighted_average_cost is not null then 'weighted_avg'
         when p.last_purchase_price > 0 then 'last_purchase'
         else 'none' end                                        as cost_source,
    coalesce(p.weighted_average_cost, nullif(p.last_purchase_price, 0)) as unit_cost_huf,
    p.quantity * coalesce(p.weighted_average_cost, nullif(p.last_purchase_price, 0)) as value_cost_huf,
    p.list_price_huf,
    p.quantity * p.list_price_huf                               as value_list_huf
from priced p
join {{ ref('dim_product') }} d
  on d.product_code = p.product_code and d.valid_from < p.day_end and p.day_end <= d.valid_to
