{{ config(alias='customer_invoice', post_hook="alter table {{ this }} add primary key (invoice_number)",
          indexes=[{'columns': ['partner_code', 'issue_date']}]) }}
-- Every invoice, for a customer's invoice list (newest first: the index on partner_code, issue_date).
-- order_number: the order number on the invoice (a webshop order, an ERP order or the customer's own).

select
    partner_code,
    invoice_number,
    invoice_type_name,
    order_number,
    issue_date,
    fulfilment_date,
    due_date,
    currency,
    net,
    gross,
    payment_method_name,
    payment_status,
    paid_date,
    open_amount,
    days_late,
    is_storno,
    original_invoice_number,
    is_cancelled,
    cancelled_by_invoice_number,
    line_count,
    shipping_method
from {{ ref('fact_invoice') }}
