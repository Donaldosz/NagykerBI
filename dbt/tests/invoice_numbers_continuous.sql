-- Invoice numbers run 1, 2, 3, … within each series (type and year: VSz-2026) without gaps, and
-- every series starts at 1 in January: 23/2014. (VI. 30.) NGM rendelet 8. § (1). A gap is an
-- invoice that was issued but is in no loaded file. Returns one row per gap: the loaded numbers on
-- both sides with their issue dates, and the missing range. Gaps are found between neighbouring
-- loaded numbers (lag over invoice_seq), so the order of files and rows does not matter. The start
-- of a year is checked once the loaded real files reach back to 1 January of that year.
--
-- Only invoices from files with real numbers (provenance source or synthetic): the anonymiser
-- permutes the numbers within each series, so an anonymised series has gaps by design (it checks
-- the real numbers of each file before replacing them). Gaps in invoice_number_gap_known are left
-- out when a row covers the whole gap. Warn; the rows are kept in the audit schema.

{{ config(severity='warn', store_failures=true, schema='audit') }}

with real_files as (
    select file_id, range_from
    from {{ source('meta', 'source_file') }}
    where source_id = 'vegszamlak' and provenance <> 'anonymised'
),

numbered as (
    select
        i.invoice_prefix,
        i.invoice_year,
        i.invoice_seq,
        i.invoice_number,
        i.issue_date,
        lag(i.invoice_seq) over w                               as prev_seq,
        lag(i.invoice_number) over w                            as prev_number,
        lag(i.issue_date) over w                                as prev_issue_date
    from {{ ref('invoice') }} i
    join real_files f on f.file_id = i.source_file_id
    where i.invoice_seq is not null
    window w as (partition by i.invoice_prefix, i.invoice_year order by i.invoice_seq)
),

history as (
    select min(range_from) as first_day from real_files
),

gaps as (
    select
        invoice_prefix,
        invoice_year,
        prev_number                                             as number_before,
        prev_issue_date                                         as issued_before,
        invoice_number                                          as number_after,
        issue_date                                              as issued_after,
        prev_seq + 1                                            as missing_from,
        invoice_seq - 1                                         as missing_to
    from numbered
    where invoice_seq > prev_seq + 1
    union all
    select                                                      -- before the first number of a year
        n.invoice_prefix,
        n.invoice_year,
        null,
        null,
        n.invoice_number,
        n.issue_date,
        1,
        n.invoice_seq - 1
    from numbered n
    cross join history h
    where n.prev_seq is null
      and n.invoice_seq > 1
      and h.first_day <= make_date(n.invoice_year, 1, 1)
)

select g.*, g.missing_to - g.missing_from + 1 as missing_count
from gaps g
where not exists (
    select 1
    from {{ ref('invoice_number_gap_known') }} k
    where k.invoice_prefix = g.invoice_prefix
      and k.invoice_year = g.invoice_year
      and k.seq_from <= g.missing_from
      and k.seq_to >= g.missing_to
)
