{#- The invoice lines that count as sales of an item: goods with a positive quantity, storno pairs
    left out (an original and its storno cancel out, so neither was a sale). Every item-sales
    figure starts here: the last sale day of fact_stock_current, and in the lookup a customer's top
    and lapsed items, an item's buyers and its sales per month. A select, used as a subquery.
    Group a sale by product_code, the item's code today (an old code counts for the item it was
    renamed to, core.product_rename); item_code is the code as invoiced. -#}
{% macro sold_lines() -%}
    select *
    from {{ ref('fact_invoice_line') }}
    where line_type = 'goods' and quantity > 0 and not (is_storno or is_cancelled)
{%- endmacro %}

{#- The calendar months of a chart in the lookup: 12 months for each of the last `years` years, up to
    the month of the reference day (the last day the loaded invoice files cover, as dim_date), oldest
    first (month = its first day): 12 for an item's sales, 24 for a customer's revenue (each month
    beside the same month a year earlier). A chart is always 12 months: the pages say so
    (CHART_MONTHS in frontend/src/pages/CustomerPage.tsx). is_partial: the newest month, while the
    reference day is not its last day. No rows before the first invoice file. -#}
{% macro chart_months(years) -%}
    select
        (date_trunc('month', n.day) - make_interval(months => k))::date as month,
        k = 0 and n.day < (date_trunc('month', n.day) + interval '1 month - 1 day')::date as is_partial
    from (select {{ source_known_until('vegszamlak') }} as day) n
    cross join generate_series(0, 12 * {{ years }} - 1) k
    where n.day is not null
{%- endmacro %}
