{#- Typed values in the formats of ACTUAL's spreadsheet exports. Like json_values.sql: raw stores
    text, empty means NULL, and a value that does not fit stops the build (a source problem must
    be loud). -#}

{#- An exact number: no fixed scale, so nothing is rounded (invoice amounts are compared to the
    cent and the forint; json_decimal would round to 4 decimals). -#}
{% macro json_numeric(json, key) -%}
    ({{ json_text(json, key) }})::numeric
{%- endmacro %}

{#- Dates and times. Only these formats are read; any other value stops the build with an error
    that names it ("invalid input syntax for type date: "unknown date format: 05/10/2026""), and an
    impossible date (2026.02.30.) fails the same way. No loose cast: it would read a time in the
    session's time zone and a date like 05/10/2026 by the server's DateStyle, without any error.
    The contracts' date_format points here.
      ACTUAL's text     YYYY.MM.DD. (the closing dot optional), with a time YYYY.MM.DD. H:MM[:SS]
                        (an hour before 10 has one digit: 2026.09.01. 9:05:07)
      Excel date cell   YYYY-MM-DD[ HH:MM[:SS]], as common/tabular.py writes one
    A time is Budapest local time.
    hu_timestamp(expr, allow_date=true) also reads a date alone (YYYY.MM.DD., YYYY-MM-DD) as midnight
    Budapest time: only for a column the contract says has dates without a time (Pontozás ideje
    before 2023). Elsewhere a time cut off is an error, as any other shape. -#}
{% macro hu_date(expr) -%}
    case when {{ expr }} is null then null
         when {{ expr }} ~ '^[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.?$'
         then regexp_replace({{ expr }}, '^([0-9]{4})\.([0-9]{2})\.([0-9]{2})\.?$', '\1-\2-\3')::date
         when {{ expr }} ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}( [0-9]{1,2}:[0-9]{2}(:[0-9]{2})?)?$'
         then left({{ expr }}, 10)::date
         else ('unknown date format: ' || {{ expr }})::date end
{%- endmacro %}

{% macro hu_timestamp(expr, allow_date=false) -%}
    case when {{ expr }} is null then null
         when {{ expr }} ~ '^[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.? [0-9]{1,2}:[0-9]{2}(:[0-9]{2})?$'
         then regexp_replace({{ expr }}, '^([0-9]{4})\.([0-9]{2})\.([0-9]{2})\.? ', '\1-\2-\3 ')::timestamp
              at time zone 'Europe/Budapest'
         when {{ expr }} ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{1,2}:[0-9]{2}(:[0-9]{2})?$'
         then ({{ expr }})::timestamp at time zone 'Europe/Budapest'
         {%- if allow_date %}
         when {{ expr }} ~ '^[0-9]{4}(\.[0-9]{2}\.[0-9]{2}\.?|-[0-9]{2}-[0-9]{2})$'
         then ({{ hu_date(expr) }})::timestamp at time zone 'Europe/Budapest'
         {%- endif %}
         else ('unknown time format: ' || {{ expr }})::timestamptz end
{%- endmacro %}

{#- A number of ACTUAL's CSV exports: an optional minus, digits and a decimal comma when the value
    is not whole (2,5: energy chain is sold by the metre, and less than a metre too). A decimal
    point is read the same way (12.5, as the anonymiser's other rules and the spreadsheet reader
    write one). Any other shape (a space, a thousands separator, two marks) stops the build with an
    error that names it ("invalid input syntax for type numeric: "unknown number format: 1 234""). -#}
{% macro hu_number(expr) -%}
    case when {{ expr }} is null then null
         when {{ expr }} ~ '^-?[0-9]+([,.][0-9]+)?$' then replace({{ expr }}, ',', '.')::numeric
         else ('unknown number format: ' || {{ expr }})::numeric end
{%- endmacro %}

{#- Igen / Nem → true / false; anything else fails. -#}
{% macro hu_bool(expr) -%}
    case lower({{ expr }}) when 'igen' then true when 'nem' then false
         else ({{ expr }})::boolean end
{%- endmacro %}

{#- The parts of an address written in one field as
    "<name> - <country code> <postal code> <city>, <street>"; part: name | country | postcode |
    city | street. NULL when the text has another format. -#}
{% macro address_part(expr, part) -%}
    {%- set groups = {'name': 1, 'country': 2, 'postcode': 3, 'city': 4, 'street': 5} -%}
    (regexp_match({{ expr }}, '^(.+) - ([A-Z]{2}) ([^ ]+) ([^,]+), (.+)$'))[{{ groups[part] }}]
{%- endmacro %}

{#- The parts of a document number like VSz-2026/00101: its type (prefix), year and sequence number;
    part: prefix | year | seq (year and seq as numbers: 00101 → 101). NULL when the text has
    another shape. The anonymiser keeps this shape (rule document_number) and reads it the same way
    (DOCUMENT_NUMBER_RE in anonymiser/pseudonyms.py). -#}
{% macro document_number_part(expr, part) -%}
    {%- set groups = {'prefix': 1, 'year': 2, 'seq': 3} -%}
    {%- set value = "(regexp_match(" ~ expr ~ ", '^([A-Za-z][A-Za-z0-9]*)-([0-9]{4})/([0-9]+)$'))[" ~ groups[part] ~ "]" -%}
    {%- if part == 'year' -%}({{ value }})::int
    {%- elif part == 'seq' -%}({{ value }})::bigint
    {%- else -%}{{ value }}{%- endif -%}
{%- endmacro %}
