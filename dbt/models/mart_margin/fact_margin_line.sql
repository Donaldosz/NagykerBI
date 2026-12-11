{{ config(post_hook=[
    "alter table {{ this }} add primary key (invoice_number, line_no)",
    "alter table {{ this }} add foreign key (invoice_number) references {{ ref('fact_invoice') }} (invoice_number)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
    "alter table {{ this }} add foreign key (fulfilment_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- Margin, one row per revenue line: every invoice line except the advance deduction. Only
-- bi_margin_reader reads this schema (Metabase's second connection, for management and finance).
--
-- Only goods lines with a cost are in the margin (in_margin); the others are here too, so a margin
-- chart can show beside it what it leaves out: shipping, services and other lines by line_type, and
-- goods without a cost by cost_source = 'none'. Revenue (net_huf) adds up to fact_invoice.revenue_huf.
--   margin %        sum(margin_huf) / sum(revenue_in_margin_huf): the revenue of the lines in the margin,
--                   so goods without a cost, shipping and services do not lower it
--   second measure  margin_last_purchase_huf: on the last purchase price, the same lines
-- Costs are HUF per unit × quantity (a storno's quantity is negative, so are its cost and margin).
-- Everything is exact; round only when showing it.

select
    f.invoice_number,
    f.line_no,
    f.issue_date,
    f.fulfilment_date,
    f.customer_key,
    f.partner_code,
    f.product_key,
    f.item_code,
    f.product_code,
    f.item_name,
    f.line_type,
    f.delivery_note_number,
    f.quantity,
    f.unit,
    f.currency,
    f.rate,
    f.net_huf,
    c.in_margin,
    case when c.in_margin then f.net_huf end                    as revenue_in_margin_huf,
    c.cost_source,
    c.cost_from_original,
    c.unit_cost_huf,
    c.unit_cost_huf * f.quantity                                as cost_huf,
    f.net_huf - c.unit_cost_huf * f.quantity                    as margin_huf,
    c.unit_cost_last_purchase_huf,
    c.unit_cost_last_purchase_huf * f.quantity                  as cost_last_purchase_huf,
    f.net_huf - c.unit_cost_last_purchase_huf * f.quantity      as margin_last_purchase_huf,
    f.is_storno,
    f.is_cancelled
from {{ ref('fact_invoice_line') }} f
join {{ ref('invoice_line_cost') }} c on c.invoice_number = f.invoice_number and c.line_no = f.line_no
where f.line_type <> 'advance_deduction'
