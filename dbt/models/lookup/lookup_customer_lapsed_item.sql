{{ config(alias='customer_lapsed_item', post_hook="alter table {{ this }} add primary key (partner_code, item_code)") }}
-- What a customer bought regularly but no longer (macro sold_lines: goods, storno pairs left out):
-- on at least var('lapsed_min_invoices') invoices within the lookup's window (lookup.date_window:
-- var('lookup_window_months')) before the quiet period, and not at all in the var('lapsed_quiet_days')
-- days up to the reference day (the last day the loaded invoice files cover). The first
-- var('lapsed_items') of each customer, those on the most invoices first. For the sales staff: the
-- customer may buy it elsewhere now. By the item's code today (product_code): an item bought
-- under its old code and now under the new one is not lapsed.

{%- set quiet = var('lapsed_quiet_days') %}

with lines as (
    select l.*, l.fulfilment_date > w.reference_day - {{ quiet }} as is_recent
    from ({{ sold_lines() }}) l
    cross join {{ ref('lookup_date_window') }} w
    where l.fulfilment_date between {{ window_start('w.reference_day - ' ~ quiet, 'w.window_months') }}
                                and w.reference_day
),

items as (
    select
        partner_code,
        product_code                                            as item_code,
        (array_agg(item_name order by fulfilment_date desc, invoice_number desc))[1] as item_name,
        count(distinct invoice_number)                          as previous_invoice_count,
        max(fulfilment_date)                                    as last_bought_date
    from lines
    group by partner_code, product_code
    having count(*) filter (where is_recent) = 0
       and count(distinct invoice_number) >= {{ var('lapsed_min_invoices') }}
),

ranked as (
    select
        i.*,
        row_number() over (partition by partner_code
                           order by previous_invoice_count desc, last_bought_date desc, item_code) as n
    from items i
)

select partner_code, item_code, item_name, previous_invoice_count, last_bought_date
from ranked
where n <= {{ var('lapsed_items') }}
