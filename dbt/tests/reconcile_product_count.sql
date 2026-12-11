-- Reconciliation: every item ever loaded has exactly one current version, in core and in the
-- mart. Returns a row (= fails) when the three counts differ. The mart's placeholder rows (items
-- only invoices know) are not loaded items and are left out.

with loaded as (
    select count(distinct record_key) as n from {{ source('raw', 'cikk_export_observation') }}
),
core_current as (
    select count(*) as n from {{ ref('product') }} where is_current
),
mart_current as (
    select count(*) as n from {{ ref('dim_product') }} where is_current and not is_placeholder
)

select l.n as items_loaded, c.n as core_current, m.n as mart_current
from loaded l, core_current c, mart_current m
where not (l.n = c.n and c.n = m.n)
