-- Data quality: how many upcoming games each source lists, and how many could
-- be matched across sources. Unmatched names show where the matching rules or
-- the team_name_overrides model need work.

with as_of as (
    select max(snapshot_ts) as t
    from (
        select snapshot_ts from {{ ref('stg_polymarket_outcomes') }}
        union all
        select snapshot_ts from {{ ref('stg_bookmaker_odds') }}
    )
),

bookmaker_upcoming as (
    select distinct b.league, b.event_id, b.home_team || ' vs ' || b.away_team as game
    from {{ ref('stg_bookmaker_odds') }} b, as_of
    where b.start_time > as_of.t
      and b.snapshot_ts = (select max(snapshot_ts) from {{ ref('stg_bookmaker_odds') }})
),

polymarket_upcoming as (
    select distinct p.league, p.event_id, p.title as game
    from {{ ref('stg_polymarket_outcomes') }} p, as_of
    where p.start_time > as_of.t
      and not p.market_closed
      and p.snapshot_ts = (select max(snapshot_ts) from {{ ref('stg_polymarket_outcomes') }})
),

matched as (
    select bookmaker_event_id, polymarket_event_id from {{ ref('int_game_matches') }}
),

leagues as (
    select league from bookmaker_upcoming
    union
    select league from polymarket_upcoming
)

select
    l.league,
    (select count(*) from bookmaker_upcoming b where b.league = l.league)  as bookmaker_games,
    (select count(*) from polymarket_upcoming p where p.league = l.league) as polymarket_games,
    (select count(*) from bookmaker_upcoming b
       where b.league = l.league
         and b.event_id in (select bookmaker_event_id from matched))       as matched_games,
    (select string_agg(b.game, '; ' order by b.game) from bookmaker_upcoming b
       where b.league = l.league
         and b.event_id not in (select bookmaker_event_id from matched))   as unmatched_bookmaker_games
from leagues l
