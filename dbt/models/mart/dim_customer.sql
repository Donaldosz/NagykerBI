{{ config(post_hook="alter table {{ this }} add primary key (customer_key)") }}
-- Customer dimension: one row per partner version, with names instead of codes.
-- Facts store customer_key (the version valid on the transaction date: as-was) and
-- partner_code (join where is_current: as-is).
-- Personal and identifying details (email, street, tax number, contacts) stay in core.
-- Geography: county as ACTUAL fills it from the postcode; region (the company's sales regions) and
-- NUTS 2 from dbt/seeds/hu_county_region.csv, for partners in the home_country (dbt_project.yml) or
-- with no country. Empty for a foreign partner, even one with a county of its own country.
-- Placeholder rows stand in for partners that invoices name but no partner export has delivered
-- yet (core.partner_placeholder): one row each, valid for all time, is_placeholder true. They
-- disappear by themselves once the partner arrives.
-- The primary key is declared in the database, so the facts can declare foreign keys to it and
-- BI tools (Metabase) see the relationships.

select
    p.partner_key                                               as customer_key,
    p.partner_code,
    p.version_no,
    p.valid_from,
    p.valid_to,
    p.is_current,
    false                                                       as is_placeholder,
    p.partner_internal_id,
    p.name                                                      as customer_name,
    p.group_id,
    g.group_name,
    p.price_id,
    pc.price_column_name,
    p.currency,
    p.payment_method_id,
    pm.payment_method_name,
    pm.payment_type,
    pm.payment_type_name,
    pm.pays_later,
    p.credit_limit,
    p.country,
    p.county,
    r.region,
    r.nuts2_code,
    r.nuts2_name,
    p.city,
    p.district,
    p.zipcode,
    p.description,
    p.own_contact_name,
    p.email is not null                                         as has_email,
    p.in_latest_full_export,
    p.source_file_kind,
    p.first_seen_at,
    p.last_seen_at
from {{ ref('partner') }} p
left join {{ ref('partner_group') }} g on g.group_id = p.group_id
left join {{ ref('price_column') }} pc on pc.price_id = p.price_id
left join {{ ref('payment_method') }} pm on pm.payment_method_id = p.payment_method_id
left join {{ ref('hu_county_region') }} r
       on r.county = p.county
      and coalesce(p.country, '{{ var("home_country") }}') = '{{ var("home_country") }}'

union all

select
    md5('placeholder|' || x.partner_code)                       as customer_key,
    x.partner_code,
    1                                                           as version_no,
    '{{ var("valid_from_min") }}'::timestamptz                  as valid_from,
    '{{ var("valid_to_max") }}'::timestamptz                    as valid_to,
    true                                                        as is_current,
    true                                                        as is_placeholder,
    null::bigint                                                as partner_internal_id,
    x.partner_name                                              as customer_name,
    null::text                                                  as group_id,
    null::text                                                  as group_name,
    null::int                                                   as price_id,
    null::text                                                  as price_column_name,
    null::text                                                  as currency,
    null::int                                                   as payment_method_id,
    null::text                                                  as payment_method_name,
    null::text                                                  as payment_type,
    null::text                                                  as payment_type_name,
    null::boolean                                               as pays_later,
    null::numeric                                               as credit_limit,
    null::text                                                  as country,
    null::text                                                  as county,
    null::text                                                  as region,
    null::text                                                  as nuts2_code,
    null::text                                                  as nuts2_name,
    null::text                                                  as city,
    null::text                                                  as district,
    null::text                                                  as zipcode,
    null::text                                                  as description,
    null::text                                                  as own_contact_name,
    false                                                       as has_email,
    false                                                       as in_latest_full_export,
    'placeholder'                                               as source_file_kind,
    null::timestamptz                                           as first_seen_at,
    null::timestamptz                                           as last_seen_at
from {{ ref('partner_placeholder') }} x
