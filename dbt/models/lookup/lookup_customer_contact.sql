{{ config(alias='customer_contact', post_hook="alter table {{ this }} add primary key (partner_contact_key)",
          indexes=[{'columns': ['partner_code']}]) }}
-- The contacts a call needs: only the default and the finance contact of each customer (core has
-- them all; the others stay there — data minimisation). Current state, like core.

select
    partner_contact_key,
    partner_code,
    contact_id,
    contact_name,
    position,
    coalesce(is_default, false)                                 as is_default,
    is_finance_contact,
    phone,
    mobile,
    email
from {{ ref('partner_contact') }}
where is_default or is_finance_contact
