-- Current items whose group code is in no item group of the newest cikkcsoportok file: they get
-- no group name and no line type from their group. Items typed by their code (special_item seed)
-- are left out: the deprecated ones have no group. Warn: load a new cikkcsoportok export.

{{ config(severity='warn') }}

select p.product_code, p.group_code
from {{ ref('product') }} p
where p.is_current
  and not exists (select 1 from {{ ref('item_group') }} g where g.group_code = p.group_code)
  and not exists (select 1 from {{ ref('special_item') }} s where s.item_code = p.product_code)
