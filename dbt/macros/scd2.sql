{#- History (SCD Type 2) from a series of observations.

    relation  a relation or CTE with one row per observation: the key, the order columns and the
              tracked columns (e.g. one row per partner per loaded file)
    key       key columns that identify the record
    order_by  columns that put the observations in time order, oldest first; the first one is the
              observation time
    tracked   columns whose change starts a new version
    backdate  which first versions are assumed to have held since var('valid_from_min'):
              true = all of them; a column name = only where that column is true in the first
              observation (e.g. an address present in the partner's very first export)

    An observation equal to the previous one of the same key is not a change, so repeated and
    overlapping files create no versions. The result has every column of the observation that
    started each version, plus:
      observed_from  when this version was first seen
      valid_from     = observed_from, or var('valid_from_min') for a backdated first version
      valid_to       the next version's observed_from, or var('valid_to_max') (exclusive)
      is_current     true for the latest version
      version_no     1, 2, 3, ... per key -#}
{% macro scd2(relation, key, order_by, tracked, backdate=true) %}
    {%- set keys = key | join(', ') -%}
    {%- set order = order_by | join(', ') -%}
    {%- set t = order_by[0] -%}
    {%- set first_backdated = 'true' if backdate is sameas true else ('false' if backdate is sameas false else backdate) -%}
    with scd2_hashed as (
        select o.*, md5(row({{ tracked | join(', ') }})::text) as scd2_hash
        from {{ relation }} o
    ),
    scd2_changes as (
        select *
        from (
            select h.*, lag(scd2_hash) over (partition by {{ keys }} order by {{ order }}) as scd2_prev_hash
            from scd2_hashed h
        ) x
        where scd2_prev_hash is distinct from scd2_hash
    )
    select
        c.*,
        {{ t }} as observed_from,
        case when row_number() over w = 1 and {{ first_backdated }}
             then '{{ var("valid_from_min") }}'::timestamptz else {{ t }} end as valid_from,
        coalesce(lead({{ t }}) over w, '{{ var("valid_to_max") }}'::timestamptz) as valid_to,
        lead({{ t }}) over w is null as is_current,
        row_number() over w as version_no
    from scd2_changes c
    window w as (partition by {{ keys }} order by {{ order }})
{% endmacro %}

{#- A stable key for one version: the record key plus the time the version was first seen. -#}
{% macro version_key(key_expr, observed_from) -%}
    md5({{ key_expr }} || '|' || to_char({{ observed_from }} at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'))
{%- endmacro %}
