-- Extra groups each partner belongs to now, from its latest observation. Current state only.
-- The main group and its history are on core.partner.

select distinct
    o.partner_code,
    g.group_id                                                  as extra_group_id
from {{ ref('partner_observation') }} o
join {{ ref('stg_partner_group_membership') }} g on g.row_id = o.row_id
where o.is_latest and g.group_id is not null
