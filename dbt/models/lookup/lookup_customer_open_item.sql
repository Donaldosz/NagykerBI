{{ config(alias='customer_open_item', post_hook="alter table {{ this }} add primary key (invoice_number)",
          indexes=[{'columns': ['partner_code']}]) }}
-- Open invoices: those with days_past_due in mart.fact_invoice (something open, outside a storno
-- pair, payment data loaded), with their aging band. As of payments_known_until.

select
    partner_code,
    invoice_number,
    invoice_type_name,
    issue_date,
    due_date,
    currency,
    gross,
    open_amount,
    open_amount_huf,
    payment_status,
    payment_method_name,
    days_past_due,
    aging_bucket,
    counts_for_lateness,
    payments_known_until
from {{ ref('fact_invoice') }}
where days_past_due is not null
