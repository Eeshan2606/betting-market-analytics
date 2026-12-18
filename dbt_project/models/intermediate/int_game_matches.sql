-- Entity resolution: pair each bookmaker event with the same Polymarket game.
-- Rules: same league, kickoff within 3 hours, and the two team names agree
-- (average similarity of the better of the two pairings at least 0.8).
-- Each event is used at most once on each side.

with overrides as (
    select league, raw_name, normalized_name from {{ ref('team_name_overrides') }}
),

bookmaker_games as (
    select
        league,
        event_id,
        arg_max(start_time, snapshot_ts) as start_time,
        arg_max(home_team, snapshot_ts)  as home_team,
        arg_max(away_team, snapshot_ts)  as away_team
    from {{ ref('stg_bookmaker_odds') }}
    group by all
),

polymarket_teams as (
    select distinct league, event_id, outcome_name
    from {{ ref('stg_polymarket_outcomes') }}
    where not is_draw
),

polymarket_games as (
    select
        t.league,
        t.event_id,
        any_value(o.start_time) as start_time,
        min(t.outcome_name)     as team_a,
        max(t.outcome_name)     as team_b,
        count(*)                as n_teams
    from polymarket_teams t
    join (
        select event_id, arg_max(start_time, snapshot_ts) as start_time
        from {{ ref('stg_polymarket_outcomes') }}
        group by 1
    ) o using (event_id)
    group by 1, 2
    having count(*) = 2
),

named as (
    select
        b.league,
        b.event_id                         as bookmaker_event_id,
        p.event_id                         as polymarket_event_id,
        b.start_time,
        abs(epoch(b.start_time) - epoch(p.start_time)) as kickoff_gap_seconds,
        b.home_team,
        b.away_team,
        p.team_a,
        p.team_b,
        coalesce(oh.normalized_name, {{ normalize_team('b.home_team') }}) as n_home,
        coalesce(oa.normalized_name, {{ normalize_team('b.away_team') }}) as n_away,
        coalesce(pa.normalized_name, {{ normalize_team('p.team_a') }})    as n_a,
        coalesce(pb.normalized_name, {{ normalize_team('p.team_b') }})    as n_b
    from bookmaker_games b
    join polymarket_games p
      on p.league = b.league
     and abs(epoch(b.start_time) - epoch(p.start_time)) <= 3 * 3600
    left join overrides oh on oh.league = b.league and oh.raw_name = b.home_team
    left join overrides oa on oa.league = b.league and oa.raw_name = b.away_team
    left join overrides pa on pa.league = b.league and pa.raw_name = p.team_a
    left join overrides pb on pb.league = b.league and pb.raw_name = p.team_b
),

scored as (
    select
        *,
        ({{ team_similarity('n_home', 'n_a') }} + {{ team_similarity('n_away', 'n_b') }}) / 2 as straight_score,
        ({{ team_similarity('n_home', 'n_b') }} + {{ team_similarity('n_away', 'n_a') }}) / 2 as crossed_score
    from named
),

candidates as (
    select
        league,
        bookmaker_event_id,
        polymarket_event_id,
        start_time,
        kickoff_gap_seconds,
        home_team,
        away_team,
        greatest(straight_score, crossed_score)                              as match_score,
        case when straight_score >= crossed_score then team_a else team_b end as polymarket_home,
        case when straight_score >= crossed_score then team_b else team_a end as polymarket_away
    from scored
    where greatest(straight_score, crossed_score) >= 0.8
),

best_for_bookmaker as (
    select * from candidates
    qualify row_number() over (
        partition by bookmaker_event_id order by match_score desc, kickoff_gap_seconds
    ) = 1
)

select
    league || ':' || polymarket_event_id as game_id,
    *
from best_for_bookmaker
qualify row_number() over (
    partition by polymarket_event_id order by match_score desc, kickoff_gap_seconds
) = 1
