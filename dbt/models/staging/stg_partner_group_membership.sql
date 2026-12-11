-- One row per extra partner group per partner per loaded file (the partnergroups list, exploded).
-- The main group is on the partner itself (stg_partner.group_id); the two may not share a code list.

select
    r.row_id,
    r.file_id,
    r.exported_at,
    r.record_key                                                as partner_code,
    g.group_no,
    {{ json_text('g.item', 'partnergroup_id') }}                as group_id,
    {{ json_text('g.item', 'partnergroup_name') }}              as group_name
from {{ source('raw', 'partner_export') }} r
cross join lateral jsonb_array_elements({{ json_list('r.payload', 'partnergroups') }})
    with ordinality as g(item, group_no)
