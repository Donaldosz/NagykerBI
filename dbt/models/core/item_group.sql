-- The item group tree (cikkcsoportok), current state: every group of the newest file, with its
-- level and the names of its parents. Items name their group by its code (group_code).
-- Groups are not versioned: a renamed group shows its new name everywhere; an item moved to
-- another group gets a new version in core.product.
-- A group whose parent is not in the file has no level and no path (test: item_group parent).

with recursive latest_file as (
    select file_id
    from {{ ref('stg_item_group') }}
    order by exported_at desc, file_id desc
    limit 1
),

groups as (
    select *
    from {{ ref('stg_item_group') }}
    where file_id = (select file_id from latest_file)
),

tree as (
    select group_id, 1 as level, array[group_name] as names, array[group_id] as ids
    from groups
    where parent_group_id is null
    union all
    select g.group_id, t.level + 1, t.names || g.group_name, t.ids || g.group_id
    from groups g
    join tree t on g.parent_group_id = t.group_id
    where not g.group_id = any(t.ids)                           -- a loop in the file stops here
)

select
    g.group_id,
    g.group_code,
    g.group_name,
    g.parent_group_id,
    p.group_code                                                as parent_group_code,
    t.level,
    t.names[1]                                                  as main_group_name,
    t.names[2]                                                  as level2_name,
    t.names[3]                                                  as level3_name,
    array_to_string(t.names, ' » ')                             as group_path,
    array_to_string(t.names[1:t.level - 1], ' » ')              as parent_path,
    g.exported_path,
    g.note,
    g.is_active,
    g.file_id                                                   as source_file_id
from groups g
left join tree t on t.group_id = g.group_id
left join groups p on p.group_id = g.parent_group_id
