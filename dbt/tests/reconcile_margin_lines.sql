-- The margin table holds every revenue line exactly once: per invoice, its lines' revenue (net_huf,
-- summed exactly and rounded once) equals fact_invoice.revenue_huf, and its number of lines equals
-- the invoice's lines without the advance deduction. Returns the invoices that differ. Error: a
-- margin computed on missing or doubled lines would be wrong.

with margin as (
    select invoice_number, count(*) as lines, round(sum(net_huf), 0) as revenue_huf
    from {{ ref('fact_margin_line') }}
    group by invoice_number
),

invoice_lines as (
    select invoice_number, count(*) filter (where line_type <> 'advance_deduction') as lines
    from {{ ref('fact_invoice_line') }}
    group by invoice_number
)

select i.invoice_number, i.revenue_huf, m.revenue_huf as margin_revenue_huf,
       coalesce(l.lines, 0) as revenue_lines, coalesce(m.lines, 0) as margin_lines
from {{ ref('fact_invoice') }} i
left join invoice_lines l on l.invoice_number = i.invoice_number
left join margin m on m.invoice_number = i.invoice_number
where coalesce(m.revenue_huf, 0) <> i.revenue_huf or coalesce(m.lines, 0) <> coalesce(l.lines, 0)
