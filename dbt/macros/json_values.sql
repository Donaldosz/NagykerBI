{#- Typed values from a JSON object in raw. Raw stores every value as text; empty means NULL.
    A value that does not fit its type stops the build: a source problem must be loud. -#}

{% macro json_text(json, key) -%}
    nullif(btrim({{ json }} ->> '{{ key }}'), '')
{%- endmacro %}

{% macro json_int(json, key) -%}
    ({{ json_text(json, key) }})::bigint
{%- endmacro %}

{% macro json_decimal(json, key) -%}
    ({{ json_text(json, key) }})::numeric(18, 4)
{%- endmacro %}

{% macro json_bool(json, key) -%}
    case {{ json_text(json, key) }} when '1' then true when '0' then false end
{%- endmacro %}

{#- A JSON list for jsonb_array_elements: a missing or non-list value counts as an empty list. -#}
{% macro json_list(json, key) -%}
    case when jsonb_typeof({{ json }} -> '{{ key }}') = 'array' then {{ json }} -> '{{ key }}' else '[]'::jsonb end
{%- endmacro %}
