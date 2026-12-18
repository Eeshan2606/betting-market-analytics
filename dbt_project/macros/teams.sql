{# Team names differ between sources ("Thunder" vs "Oklahoma City Thunder",
   "RCD Espanyol de Barcelona" vs "Espanyol"). normalize_team strips accents,
   punctuation and club filler words; team_similarity scores two normalized
   names: exact = 1, one is a whole-word part of the other = 0.95, otherwise
   Jaro-Winkler similarity. Whole-word matching stops "Nets" matching "Hornets". #}

{% macro normalize_team(col) -%}
trim(regexp_replace(
    regexp_replace(
        regexp_replace(replace(lower(strip_accents({{ col }})), '&', ' and '), '[^a-z0-9 ]', ' ', 'g'),
        '\b(fc|cf|afc|sc|cd|ud|rcd|rc|ca|club|de|the)\b', ' ', 'g'),
    '\s+', ' ', 'g'))
{%- endmacro %}

{% macro team_similarity(a, b) -%}
case
    when {{ a }} = {{ b }} then 1.0
    when {{ a }} <> '' and {{ b }} <> ''
         and (regexp_matches(' ' || {{ b }} || ' ', ' ' || {{ a }} || ' ')
              or regexp_matches(' ' || {{ a }} || ' ', ' ' || {{ b }} || ' ')) then 0.95
    else jaro_winkler_similarity({{ a }}, {{ b }})
end
{%- endmacro %}
