-- Reconciliation: the current addresses in core are exactly the addresses in each partner's
-- latest observation. Returns a row (= fails) when the counts differ.

with expected as (
    select count(*) as n
    from {{ ref('stg_partner_address') }} a
    join {{ ref('partner_observation') }} o on o.row_id = a.row_id
    where o.is_latest
),
actual as (
    select count(*) as n from {{ ref('partner_address') }} where is_current
)

select e.n as addresses_in_latest_files, a.n as current_in_core
from expected e, actual a
where e.n <> a.n
