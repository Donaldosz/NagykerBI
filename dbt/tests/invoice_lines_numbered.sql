-- An invoice's lines are numbered 1, 2, 3, … (S.sz.) without gaps, so a hole is a line missing from
-- the loaded line file. Measured on 832 real invoices (2026-11-24): no holes. The totals check
-- (invoice_net_matches_lines) misses a missing line of 0 value; this one does not. A missing last
-- line leaves no hole: the totals check finds that one. Line numbers are not anonymised, so it runs
-- on every file. Returns the invoices with a hole and the missing
-- numbers. Warn; the rows are kept in the audit schema.

{{ config(severity='warn', store_failures=true, schema='audit') }}

with numbered as (
    select invoice_number, count(*) as line_count, min(line_no) as min_line_no, max(line_no) as max_line_no
    from {{ ref('invoice_line') }}
    group by invoice_number
)

select
    n.invoice_number,
    n.line_count,
    n.max_line_no,
    array(
        select s from generate_series(1, n.max_line_no) s
        except
        select l.line_no from {{ ref('invoice_line') }} l where l.invoice_number = n.invoice_number
        order by 1
    )                                                           as missing_line_nos
from numbered n
where n.min_line_no < 1 or n.max_line_no <> n.line_count
