-- Contact persons: current state only, from each partner's latest observation.
-- No history on purpose (GDPR data minimisation): personal data of contacts is kept only as long
-- as it is current; the files in raw remain the audit trail.
-- is_finance_contact: the position names a finance role (dbt/seeds/contact_role_keyword.csv). A new
-- role is one seed row and one more column like it.

select
    md5(o.partner_code || '|' || coalesce(c.contact_id::text, 'no-' || c.contact_no)) as partner_contact_key,
    o.partner_code,
    c.contact_id,
    c.contact_name,
    c.is_default,
    c.position,
    {{ has_contact_role('c.position', 'finance') }}            as is_finance_contact,
    c.mobile,
    c.phone,
    c.email,
    o.exported_at                                               as observed_at
from {{ ref('partner_observation') }} o
join {{ ref('stg_partner_contact') }} c on c.row_id = o.row_id
where o.is_latest
