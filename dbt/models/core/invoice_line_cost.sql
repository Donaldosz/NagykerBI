-- The cost of every invoice line, for the margin (mart_margin.fact_margin_line): one row per line of
-- core.invoice_line. Costs never go into the mart, which every BI user reads.
--
-- A line's own costs are the item's when the invoice was issued, in HUF per unit. A storno line
-- takes its original line's costs instead (the cancelled invoice's line with the same line number
-- and item) whenever the original is loaded: ACTUAL probably writes the storno day's cost, and
-- with the original's the margin of a cancelled pair is exactly 0. Until the original's file is
-- loaded, the storno keeps its own; the next build switches by itself.
--
-- Only goods lines have a margin (in_margin). Their costs:
--   unit_cost_huf                the weighted average cost, as ACTUAL's margin uses it; if that is
--                                0, the last purchase price; if that is 0 too, none (cost_source none)
--   unit_cost_last_purchase_huf  the last purchase price; if that is 0, the weighted average
-- Each falls back to the other, so both margins cover the same lines. A goods line without any cost
-- (an item never bought, or a file without the cost columns) counts in revenue, not in the margin.

with lines as (
    select l.*, i.is_storno, i.original_invoice_number
    from {{ ref('invoice_line') }} l
    join {{ ref('invoice') }} i on i.invoice_number = l.invoice_number
),

costs as (
    select
        s.invoice_number,
        s.line_no,
        s.line_type,
        o.invoice_number is not null                            as cost_from_original,
        case when o.invoice_number is not null then o.unit_cost_weighted_avg
             else s.unit_cost_weighted_avg end                  as weighted_avg,
        case when o.invoice_number is not null then o.unit_cost_last_purchase
             else s.unit_cost_last_purchase end                 as last_purchase
    from lines s
    left join {{ ref('invoice_line') }} o
           on s.is_storno
          and o.invoice_number = s.original_invoice_number
          and o.line_no = s.line_no
          and o.item_code is not distinct from s.item_code
)

select
    invoice_number,
    line_no,
    cost_from_original,
    weighted_avg                                                as unit_cost_weighted_avg,
    last_purchase                                               as unit_cost_last_purchase,
    line_type = 'goods' and coalesce(weighted_avg > 0 or last_purchase > 0, false) as in_margin,
    case
        when line_type <> 'goods' then null
        when weighted_avg > 0 then 'weighted_avg'
        when last_purchase > 0 then 'last_purchase'
        else 'none'
    end                                                         as cost_source,
    case when line_type = 'goods' then
        case when weighted_avg > 0 then weighted_avg when last_purchase > 0 then last_purchase end
    end                                                         as unit_cost_huf,
    case when line_type = 'goods' then
        case when last_purchase > 0 then last_purchase when weighted_avg > 0 then weighted_avg end
    end                                                         as unit_cost_last_purchase_huf
from costs
