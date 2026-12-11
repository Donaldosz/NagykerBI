-- One row per contact person per partner per loaded file (the partnercontacts list, exploded).

select
    r.row_id,
    r.file_id,
    r.exported_at,
    r.record_key                                                as partner_code,
    c.contact_no,
    {{ json_int('c.item', 'contact_id') }}                      as contact_id,
    {{ json_text('c.item', 'contact_name') }}                   as contact_name,
    {{ json_bool('c.item', 'default_contact') }}                as is_default,
    {{ json_text('c.item', 'position') }}                       as position,
    {{ json_text('c.item', 'mobil') }}                          as mobile,
    {{ json_text('c.item', 'tel') }}                            as phone,
    lower({{ json_text('c.item', 'email') }})                   as email
from {{ source('raw', 'partner_export') }} r
cross join lateral jsonb_array_elements({{ json_list('r.payload', 'partnercontacts') }})
    with ordinality as c(item, contact_no)
