{#- Names instead of codes. Some sources carry a name where the code would be (the partner
    backfill; invoices from slice 2). Names are matched to codes here, in dbt, and nowhere else:
    raw keeps the name as delivered, so a better mapping is a rebuild, never a reload. -#}

{#- The one rule for comparing names: case, accents, spacing and the kind of dash do not matter,
    and a dash always has one space on each side ("Utánvét-GLS" and "utánvét – gls" are equal). -#}
{% macro normalise_name(expr) -%}
    nullif(btrim(regexp_replace(regexp_replace(
        lower(translate({{ expr }},
            'áàâäãåāăąçćčďéèêëēėęěíìîïīįłñńňóòôöõőøōŕřśšťúùûüűůūýÿźżžÁÀÂÄÃÅĀĂĄÇĆČĎÉÈÊËĒĖĘĚÍÌÎÏĪĮŁÑŃŇÓÒÔÖÕŐØŌŔŘŚŠŤÚÙÛÜŰŮŪÝŸŹŻŽ‐‑‒–—−',
            'aaaaaaaaacccdeeeeeeeeiiiiiilnnnoooooooorrsstuuuuuuuyyzzzaaaaaaaaacccdeeeeeeeeiiiiiilnnnoooooooorrsstuuuuuuuyyzzz------')),
        '[[:space:]]*-[[:space:]]*', ' - ', 'g'), '[[:space:]]+', ' ', 'g')), '')
{%- endmacro %}

{#- Joins the code that `name` stands for in one code list of core.code_name:
      1. the same name (after normalise_name), else
      2. the longest known name the text starts with as whole words ("Bankkártya POS - Visszatérítve"
         → "Bankkártya POS"; "Készpénzes" is one longer word, so it does not start with "Készpénz"), else
      3. nothing.
    Always adds exactly one row as `alias`:
      alias.code        the code as text (cast it to the list's type), NULL if not matched
      alias.matched_by  NULL when there was no name to match, else 'exact', 'prefix', 'none', or
                        'retired': the same name as a name_alias line with an empty code (a name
                        ACTUAL no longer has; no code, and no warning)
    Pass NULL as the name where the source already has the code. -#}
{% macro join_code(name, code_list, alias) -%}
    left join lateral (
        select
            m.code,
            case
                when n.name_key is null then null
                when m.name_key is null then 'none'
                when m.name_key <> n.name_key then 'prefix'
                when m.code is null then 'retired'
                else 'exact'
            end as matched_by
        from (select {{ normalise_name(name) }} as name_key) n
        left join lateral (
            select c.code, c.name_key
            from {{ ref('code_name') }} c
            where c.code_list = '{{ code_list }}'
              and starts_with(n.name_key, c.name_key)
              and (length(n.name_key) = length(c.name_key)
                   or substr(n.name_key, length(c.name_key) + 1, 1) !~ '[[:alnum:]]')
            order by length(c.name_key) desc
            limit 1
        ) m on true
    ) {{ alias }} on true
{%- endmacro %}

{#- True when a contact's free-text position contains a keyword of `role` in the
    contact_role_keyword seed, both sides normalised by normalise_name (case, accents, hyphens do
    not count): "Pénzügy", "pénzügyes", "pénzügy-könyvelő" all contain "penzugy". False when the
    position is empty. A new role is one seed row and one more column calling this macro. -#}
{% macro has_contact_role(position, role) -%}
    exists (select 1 from {{ ref('contact_role_keyword') }} k
            where k.role = '{{ role }}'
              and strpos({{ normalise_name(position) }}, {{ normalise_name('k.keyword') }}) > 0)
{%- endmacro %}

{#- A code as the customer lookup searches it: only its letters and digits, lower case and without
    accents ("PU 6,35/4,35N" and "pu 6.35-4.35n" are both "pu635435n"), so a code typed with other
    spacing or punctuation still matches. -#}
{% macro code_key(expr) -%}
    nullif(regexp_replace(coalesce({{ normalise_name(expr) }}, ''), '[^a-z0-9]', '', 'g'), '')
{%- endmacro %}

{#- The same two rules as SQL functions, for the lookup API: it searches with
    strpos(name_key, lookup.name_key(%s)) > 0, so what is typed and what is stored are normalised by
    one definition (these macros). Made whenever lookup.customer is built (its pre-hook); migration
    026 creates the schema. -#}
{% macro create_lookup_functions() -%}
    create or replace function lookup.name_key(t text) returns text
        language sql immutable parallel safe
        return {{ normalise_name('t') }};
    create or replace function lookup.code_key(t text) returns text
        language sql immutable parallel safe
        return {{ code_key('t') }}
{%- endmacro %}
