-- Partners that invoices name but no partner export has delivered yet (an inferred member):
-- the invoice still needs a customer. One row per such partner code, with the name of its
-- newest invoice. Every build starts from raw, so a placeholder disappears by itself once the
-- partner arrives in a partner export.

select distinct on (partner_code)
    partner_code,
    partner_name,
    min(issue_date) over (partition by partner_code)            as first_invoice_date,
    max(issue_date) over (partition by partner_code)            as last_invoice_date,
    count(*) over (partition by partner_code)                   as invoice_count
from {{ ref('invoice') }}
where not partner_known and partner_code is not null
order by partner_code, issue_date desc, created_at desc nulls last, source_file_id desc
