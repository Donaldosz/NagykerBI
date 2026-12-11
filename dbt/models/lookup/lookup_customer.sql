{{ config(alias='customer', pre_hook="{{ create_lookup_functions() }}",
          post_hook="alter table {{ this }} add primary key (partner_code)") }}
-- The lookup's customers: one row per current customer of dim_customer (placeholders too), with the
-- details a phone call needs that the mart leaves in core (central email, street, tax number), the
-- search keys, the payment term, recent revenue and the payment score.
--   name_key, vat_key      search keys: the name as normalise_name compares it (the API searches
--                          with lookup.name_key()); the tax number's digits only
--   payment_term_days      the newest invoice on credit's (ACTUAL exports no term per partner)
--   last_invoice_date      the newest fulfilment day of an invoice outside a storno pair
--   revenue_recent_huf     revenue_huf fulfilled within the lookup's window (lookup.date_window: the
--                          var('lookup_window_months') up to the reference day); revenue_previous_huf
--                          within the window of the same length before it
--   payment score          from mart.fact_customer_payment_score (the logic lives there)
-- The pre-hook (re)creates lookup.name_key() and lookup.code_key(), the search functions of the API
-- (macro create_lookup_functions), so they always match the keys stored here.

with invoices as (
    select
        f.partner_code,
        max(f.fulfilment_date) filter (where not (f.is_storno or f.is_cancelled)) as last_invoice_date,
        sum(f.revenue_huf) filter (where f.fulfilment_date between w.window_from and w.reference_day)
                                                                as revenue_recent_huf,
        sum(f.revenue_huf) filter (where f.fulfilment_date between w.previous_from and w.previous_to)
                                                                as revenue_previous_huf,
        (array_agg(f.payment_term_days order by f.fulfilment_date desc, f.invoice_number desc)
            filter (where f.payment_timing = 'on_credit' and not (f.is_storno or f.is_cancelled)))[1]
                                                                as payment_term_days
    from {{ ref('fact_invoice') }} f
    cross join {{ ref('lookup_date_window') }} w
    group by f.partner_code
)

select
    c.partner_code,
    c.customer_name,
    {{ normalise_name('c.customer_name') }}                     as name_key,
    p.vat_number,
    nullif(regexp_replace(coalesce(p.vat_number, ''), '[^0-9]', '', 'g'), '') as vat_key,
    c.is_placeholder,
    c.in_latest_full_export,
    c.group_name,
    c.price_column_name,
    c.currency,
    c.payment_method_name,
    c.pays_later,
    i.payment_term_days,
    c.credit_limit,
    c.description,
    p.email,
    c.country,
    c.zipcode,
    c.city,
    p.street,
    i.last_invoice_date,
    coalesce(i.revenue_recent_huf, 0)                           as revenue_recent_huf,
    coalesce(i.revenue_previous_huf, 0)                         as revenue_previous_huf,
    s.judged_invoice_count,
    s.on_time_share,
    s.avg_days_late,
    s.payment_rating
from {{ ref('dim_customer') }} c
left join {{ ref('partner') }} p on p.partner_code = c.partner_code and p.is_current
left join invoices i on i.partner_code = c.partner_code
left join {{ ref('fact_customer_payment_score') }} s on s.partner_code = c.partner_code
where c.is_current
