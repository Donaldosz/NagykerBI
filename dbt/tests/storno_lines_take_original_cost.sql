-- A storno line takes its original line's cost (core.invoice_line_cost): the line of the cancelled
-- invoice with the same line number and item. Returns the goods lines of storno invoices whose
-- original is loaded but has no such line, so they kept their own cost. Warn: the margin of that
-- pair is then not exactly 0.

{{ config(severity='warn') }}

select l.invoice_number, l.line_no, l.item_code, i.original_invoice_number
from {{ ref('invoice_line') }} l
join {{ ref('invoice') }} i on i.invoice_number = l.invoice_number
join {{ ref('invoice_line_cost') }} c on c.invoice_number = l.invoice_number and c.line_no = l.line_no
where i.is_storno
  and l.line_type = 'goods'
  and not c.cost_from_original
  and exists (select 1 from {{ ref('invoice') }} o where o.invoice_number = i.original_invoice_number)
