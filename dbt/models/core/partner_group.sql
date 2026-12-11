-- Main partner group (partnergroup_id on the partner) → its name, as last exported.
-- Names are not versioned: a renamed group is renamed everywhere.
-- The extra groups (the partnergroups list) are kept apart in partner_extra_group: whether they
-- use the same code list is not known, and mixing two code lists would mislabel groups.

select distinct on (group_id)
    group_id,
    group_name,
    exported_at                                                 as name_seen_at
from {{ ref('stg_partner') }}
where group_id is not null
order by group_id, (group_name is null), exported_at desc, file_id desc
