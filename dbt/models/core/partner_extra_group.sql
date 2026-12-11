-- Extra partner group (the partnergroups list) → its name, as last exported.
-- A code list of its own until it is known whether ACTUAL shares it with the main group.

select distinct on (group_id)
    group_id                                                    as extra_group_id,
    group_name                                                  as extra_group_name,
    exported_at                                                 as name_seen_at
from {{ ref('stg_partner_group_membership') }}
where group_id is not null
order by group_id, (group_name is null), exported_at desc, file_id desc
