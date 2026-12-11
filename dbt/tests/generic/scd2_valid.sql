{#- Checks a history table (SCD Type 2). Returns one row per problem.

    key            columns that identify the record
    allow_deleted  true when a record can disappear (e.g. a deleted address): its versions may
                   then have gaps, and it may have no current version
    Always checked: valid_from < valid_to; versions of a key do not overlap; at most one current
    version, which is the last one and open-ended; a last open-ended version is current. -#}
{% test scd2_valid(model, key, valid_from='valid_from', valid_to='valid_to', current='is_current', allow_deleted=false) %}
{%- set keys = [key] if key is string else key -%}
{%- set k = keys | join(', ') -%}
with ordered as (
    select
        {{ k }},
        {{ valid_from }} as vf,
        {{ valid_to }} as vt,
        {{ current }} as cur,
        lead({{ valid_from }}) over (partition by {{ k }} order by {{ valid_from }}) as next_vf
    from {{ model }}
),

problems as (
    select {{ k }}, 'valid_from is not before valid_to' as problem from ordered where not (vf < vt)
    union all
    select {{ k }}, 'overlaps the next version' from ordered where next_vf < vt
    union all
    select {{ k }}, 'current version is not the last one' from ordered where cur and next_vf is not null
    union all
    select {{ k }}, 'current version is not open-ended' from ordered
     where cur and vt <> '{{ var("valid_to_max") }}'::timestamptz
    union all
    select {{ k }}, 'open-ended version is not current' from ordered
     where not cur and vt = '{{ var("valid_to_max") }}'::timestamptz
    union all
    select {{ k }}, 'more than one current version' from ordered
     group by {{ k }} having count(*) filter (where cur) > 1
{%- if not allow_deleted %}
    union all
    select {{ k }}, 'gap before the next version' from ordered where next_vf > vt
    union all
    select {{ k }}, 'no current version' from ordered
     group by {{ k }} having count(*) filter (where cur) = 0
{%- endif %}
)

select * from problems
{% endtest %}
