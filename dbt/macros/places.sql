{#- Budapest districts. The city field often carries the district ("Budapest, XI. kerület",
    "Budapest XI."); the address district field holds it on its own ("IX.", "9"). For analysis
    the city is "Budapest" and the district a Roman numeral (I … XXIII). -#}

{% macro city_name(expr) -%}
    case when {{ expr }} ~* '^[[:space:]]*budapest([^[:alpha:]]|$)' then 'Budapest' else {{ expr }} end
{%- endmacro %}

{#- The district token after "Budapest" in a city field, or NULL. -#}
{% macro district_in_city(expr) -%}
    (regexp_match({{ expr }}, '^[[:space:]]*budapest[[:space:],.]+([ivxlc]+|[0-9]{1,2})[.]?([[:space:],]|$)', 'i'))[1]
{%- endmacro %}

{#- The district token at the start of a district field ("IX.", "IX. kerület", "9"), or NULL. -#}
{% macro district_token(expr) -%}
    (regexp_match({{ expr }}, '^[[:space:]]*([ivxlc]+|[0-9]{1,2})[.]?([[:space:],]|$)', 'i'))[1]
{%- endmacro %}

{#- A token from the two macros above as a Roman numeral; anything else becomes NULL. -#}
{% macro district_roman(token) -%}
    case
        when {{ token }} ~ '^[0-9]+$' and ({{ token }})::int between 1 and 23
            then (array['I','II','III','IV','V','VI','VII','VIII','IX','X','XI','XII','XIII','XIV',
                        'XV','XVI','XVII','XVIII','XIX','XX','XXI','XXII','XXIII'])[({{ token }})::int]
        when upper({{ token }}) ~ '^(X{0,2}(IX|IV|V?I{0,3})|XX(I{1,3}))$' and {{ token }} <> ''
            then upper({{ token }})
    end
{%- endmacro %}

{#- Budapest postal codes carry the district: 1XXY, where XX is the district (1095 → IX).
    Used when neither the city nor the district field names it. NULL outside Budapest. -#}
{% macro district_from_zip(zip, city) -%}
    case when {{ city }} = 'Budapest' and {{ zip }} ~ '^1(0[1-9]|1[0-9]|2[0-3])[0-9]$'
         then {{ district_roman('substr(' ~ zip ~ ', 2, 2)::int::text') }} end
{%- endmacro %}
