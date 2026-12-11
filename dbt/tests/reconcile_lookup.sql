-- The lookup lost or doubled nothing on its way from the marts: as many customers, invoices, lines,
-- margin lines and items as the marts have, the open amounts per currency of the customers'
-- balances add up to the open invoices of mart.fact_invoice, and the monthly charts add up to the
-- marts over their months (customers' revenue, items' quantities). Returns what differs. Error.

with counts as (
    select 'customers' as what,
           (select count(*) from {{ ref('dim_customer') }} where is_current)::numeric as mart,
           (select count(*) from {{ ref('lookup_customer') }})::numeric as lookup
    union all
    select 'invoices', (select count(*) from {{ ref('fact_invoice') }}),
           (select count(*) from {{ ref('lookup_customer_invoice') }})
    union all
    select 'invoice lines', (select count(*) from {{ ref('fact_invoice_line') }}),
           (select count(*) from {{ ref('lookup_invoice_line') }})
    union all
    select 'margin lines', (select count(*) from {{ ref('fact_margin_line') }}),
           (select count(*) from {{ ref('lookup_invoice_line_margin') }})
    union all
    select 'items', (select count(*) from {{ ref('dim_product') }} where is_current and current_product_code = product_code),
           (select count(*) from {{ ref('lookup_item') }})
    union all
    select 'customer months', (select coalesce(sum(revenue_huf), 0) from {{ ref('fact_invoice') }}
                               where fulfilment_date >= (select min(month) from {{ ref('lookup_customer_month') }})),
           (select coalesce(sum(revenue_huf), 0) from {{ ref('lookup_customer_month') }})
    union all
    select 'item months', (select coalesce(sum(quantity), 0) from ({{ sold_lines() }}) l
                           where fulfilment_date >= (select min(month) from {{ ref('lookup_item_month') }})),
           (select coalesce(sum(quantity), 0) from {{ ref('lookup_item_month') }})
    union all
    select 'open ' || coalesce(f.currency, b.currency), f.open_amount, b.open_amount
    from (select currency, sum(open_amount) as open_amount from {{ ref('fact_invoice') }}
          where days_past_due is not null group by currency) f
    full join (select currency, sum(open_amount) as open_amount from {{ ref('lookup_customer_balance') }}
               group by currency) b on b.currency = f.currency
)

select what, mart, lookup
from counts
where mart is distinct from lookup
