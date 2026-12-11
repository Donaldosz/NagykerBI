{#- Customer concentration (dashboard 3.2): mart.fact_customer_concentration_annual (revenue) and
    mart_margin.fact_customer_margin_concentration_annual (margin) share their periods and their
    ranking, and customer_concentration_reconciles checks them over the same periods. -#}

{#- The periods: every calendar year the loaded invoice files cover from 1 Jan to 31 Dec and that is
    over (they cover a later day), and the 12 months up to the last day they cover
    (is_last_12_months; window_start, as every "last 12 months"), if they cover all of those. So
    no period is a part of a year, and period_end never repeats: a year whose files end on its
    31 Dec is still the last 12 months. A query with period_start, period_end, is_last_12_months. -#}
{% macro concentration_periods() -%}
    select make_date(y, 1, 1) as period_start, make_date(y, 12, 31) as period_end, false as is_last_12_months
    from (select {{ source_known_from('vegszamlak') }} as known_from,
                 {{ source_known_until('vegszamlak') }} as known_until) k
    cross join generate_series(extract(year from k.known_from)::int, extract(year from k.known_until)::int) y
    where make_date(y, 1, 1) >= k.known_from and make_date(y, 12, 31) < k.known_until
    union all
    select {{ window_start('k.known_until', 12) }}, k.known_until, true
    from (select {{ source_known_from('vegszamlak') }} as known_from,
                 {{ source_known_until('vegszamlak') }} as known_until) k
    where {{ window_start('k.known_until', 12) }} >= k.known_from
{%- endmacro %}

{#- A concentration table from `rows` (period_end, is_last_12_months, partner_code and `columns`, one
    row per customer and period): those, the customer's version at the period's end (as-was), and
    its place by `measure` among the period's customers:
      <prefix>_rank              1 = the largest; equal amounts by partner_code in byte order
                                 (collate "C": the same in every database), so a top 5 is always 5
      <prefix>_share_of_total    the customer's part of the period's total
      <prefix>_cumulative_share  the part of this customer and every larger one: the Pareto
                                 curve's height, and at rank 5 the top 5's share
      customer_cumulative_share  rank ÷ the period's customers: the Pareto curve's x -#}
{% macro concentration_table(rows, columns, measure, prefix) -%}
select
    r.period_end,
    r.is_last_12_months,
    r.partner_code,
    d.customer_key,
    {%- for column in columns %}
    r.{{ column }},
    {%- endfor %}
    row_number() over ranking                                                    as {{ prefix }}_rank,
    r.{{ measure }} / nullif(sum(r.{{ measure }}) over period, 0)                as {{ prefix }}_share_of_total,
    sum(r.{{ measure }}) over (ranking rows between unbounded preceding and current row)
        / nullif(sum(r.{{ measure }}) over period, 0)                            as {{ prefix }}_cumulative_share,
    row_number() over ranking / (count(*) over period)::numeric                  as customer_cumulative_share
from {{ rows }} r
left join {{ ref('dim_customer') }} d
       on d.partner_code = r.partner_code
      and d.valid_from < (r.period_end + 1)::timestamp at time zone 'Europe/Budapest'
      and (r.period_end + 1)::timestamp at time zone 'Europe/Budapest' <= d.valid_to
window period as (partition by r.period_end),
       ranking as (period order by r.{{ measure }} desc, r.partner_code collate "C")
{%- endmacro %}
