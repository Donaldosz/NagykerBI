-- One row per partner per loaded file (1:1 with raw.partner_export), typed and renamed.
-- Only source conventions are decoded here (empty = NULL, credit limit and price column 0 = not set, Budapest
-- districts written into the city or implied by the postal code);
-- deciding which rows are versions happens in core.

with raw_rows as (
    select r.row_id, r.file_id, f.file_kind, r.exported_at, r.record_key, r.payload
    from {{ source('raw', 'partner_export') }} r
    join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
),

fields as (
    select
        row_id,
        file_id,
        file_kind,
        exported_at,
        record_key                                              as partner_code,
        {{ json_int('payload', 'partnerid') }}                  as partner_internal_id,
        {{ json_text('payload', 'name') }}                      as name,
        lower({{ json_text('payload', 'email') }})              as email,
        {{ json_text('payload', 'partnergroup_id') }}           as group_id,
        {{ json_text('payload', 'partnergroup_name') }}         as group_name,
        nullif({{ json_int('payload', 'price_id') }}, 0)        as price_id,            -- 0 = not set
        {{ json_text('payload', 'price_name') }}                as price_name,          -- backfill only
        upper({{ json_text('payload', 'currency') }})           as currency,
        {{ json_text('payload', 'zipcode') }}                   as zipcode,
        {{ json_text('payload', 'city') }}                      as city_as_exported,
        {{ json_text('payload', 'street') }}                    as street,
        {{ json_int('payload', 'payment_method_id') }}          as payment_method_id,
        {{ json_text('payload', 'payment_method_name') }}       as payment_method_name, -- backfill only
        {{ json_decimal('payload', 'open_invoice_amount') }}    as open_invoice_amount,
        nullif({{ json_decimal('payload', 'credit_limit') }}, 0) as credit_limit,   -- 0 = not set
        {{ json_text('payload', 'vatnumber') }}                 as vat_number,
        {{ json_text('payload', 'description') }}               as description,
        {{ json_text('payload', 'own_contact_name') }}          as own_contact_name
    from raw_rows
)

select
    row_id,
    file_id,
    file_kind,
    exported_at,
    partner_code,
    partner_internal_id,
    name,
    email,
    group_id,
    group_name,
    price_id,
    price_name,
    currency,
    zipcode,
    {{ city_name('city_as_exported') }}                         as city,
    coalesce({{ district_roman(district_in_city('city_as_exported')) }},
             {{ district_from_zip('zipcode', city_name('city_as_exported')) }}) as district,
    street,
    payment_method_id,
    payment_method_name,
    open_invoice_amount,
    credit_limit,
    vat_number,
    description,
    own_contact_name
from fields
