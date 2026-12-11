{{ config(materialized='view') }}
-- Which loaded rows count as observations of a partner, with every code filled in.
-- A backfill row never overrides a real export: once a partner has a row from a real export
-- (scheduled or full), all of its backfill rows are ignored. Backfill rows only stand in for
-- partners the regular export does not contain.
-- The backfill carries names where the export has codes (group, price column, payment method):
-- join_code matches them. A name is matched only where the code is missing; *_matched_by says how.

with partners as (
    select * from {{ ref('stg_partner') }}
),

observations as (
    select p.*
    from partners p
    where p.file_kind <> 'backfill'
       or not exists (
            select 1 from partners r
            where r.partner_code = p.partner_code and r.file_kind <> 'backfill'
       )
)

select
    o.row_id,
    o.file_id,
    o.file_kind,
    o.exported_at,
    o.partner_code,
    o.partner_internal_id,
    o.name,
    o.email,
    coalesce(o.group_id, grp.code)                              as group_id,
    o.group_name,
    grp.matched_by                                              as group_matched_by,
    coalesce(o.price_id, prc.code::int)                         as price_id,
    o.price_name,
    prc.matched_by                                              as price_matched_by,
    o.currency,
    o.zipcode,
    o.city,
    o.district,
    o.street,
    coalesce(o.payment_method_id, pay.code::int)                as payment_method_id,
    o.payment_method_name,
    pay.matched_by                                              as payment_method_matched_by,
    o.open_invoice_amount,
    o.credit_limit,
    o.vat_number,
    o.description,
    o.own_contact_name,
    row_number() over (partition by o.partner_code order by o.exported_at desc, o.file_id desc) = 1 as is_latest
from observations o
{{ join_code('case when o.group_id is null then o.group_name end', 'partner_group', 'grp') }}
{{ join_code('case when o.price_id is null then o.price_name end', 'price_column', 'prc') }}
{{ join_code('case when o.payment_method_id is null then o.payment_method_name end', 'payment_method', 'pay') }}
