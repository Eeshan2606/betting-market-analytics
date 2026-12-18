{{ config(severity = 'warn') }}
-- Warn (not fail) when, inside the window both sources cover, fewer than 70
-- percent of the games the smaller source lists could be matched: usually a
-- new team name to add to models/intermediate/team_name_overrides.sql.
select *
from {{ ref('mart_match_quality') }}
where least(bookmaker_games, polymarket_games) >= 3
  and matched_games < 0.7 * least(bookmaker_games, polymarket_games)
