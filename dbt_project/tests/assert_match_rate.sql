{{ config(severity = 'warn') }}
-- Warn (not fail) when fewer than 70 percent of upcoming bookmaker games in a
-- league could be matched to Polymarket: usually a new team name to add to
-- models/intermediate/team_name_overrides.sql.
select *
from {{ ref('mart_match_quality') }}
where bookmaker_games >= 3
  and matched_games < 0.7 * bookmaker_games
