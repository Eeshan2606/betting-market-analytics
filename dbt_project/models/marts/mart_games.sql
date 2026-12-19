-- One row per matched game. Both sources are judged at the same moment: the
-- last bookmaker snapshot before kickoff, paired with the Polymarket snapshot
-- taken in the same run (within 30 minutes of it). Polymarket-only runs add
-- history for the charts but never give one side a fresher price.
-- data_as_of is the latest snapshot time, used instead of the clock so the
-- model gives the same answer whenever it is rebuilt.

with as_of as (
    select max(snapshot_ts) as data_as_of
    from (
        select snapshot_ts from {{ ref('stg_polymarket_outcomes') }}
        union all
        select snapshot_ts from {{ ref('stg_bookmaker_odds') }}
    )
),

matches as (
    select * from {{ ref('int_game_matches') }}
),

probs as (
    select p.*, m.start_time
    from {{ ref('mart_game_probabilities') }} p
    join matches m using (game_id)
    where p.snapshot_ts < m.start_time
),

bookmaker_choice as (
    select game_id, max(snapshot_ts) as bookmakers_snapshot_ts
    from probs
    where source = 'Bookmakers'
    group by game_id
),

polymarket_choice as (
    select
        p.game_id,
        arg_min(p.snapshot_ts, abs(epoch(p.snapshot_ts) - epoch(b.bookmakers_snapshot_ts))) as polymarket_snapshot_ts,
        min(abs(epoch(p.snapshot_ts) - epoch(b.bookmakers_snapshot_ts)))                     as pairing_gap_seconds
    from probs p
    join bookmaker_choice b using (game_id)
    where p.source = 'Polymarket'
    group by p.game_id
    having min(abs(epoch(p.snapshot_ts) - epoch(b.bookmakers_snapshot_ts))) <= 30 * 60
),

pre_kickoff as (
    select p.*, c.pairing_gap_seconds
    from probs p
    join bookmaker_choice b on p.game_id = b.game_id and p.snapshot_ts = b.bookmakers_snapshot_ts
    join polymarket_choice c on p.game_id = c.game_id
    where p.source = 'Bookmakers'
    union all
    select p.*, c.pairing_gap_seconds
    from probs p
    join polymarket_choice c on p.game_id = c.game_id and p.snapshot_ts = c.polymarket_snapshot_ts
    where p.source = 'Polymarket'
),

wide as (
    select
        game_id,
        max(probability) filter (where source = 'Bookmakers' and side = 'home') as bookmakers_home,
        max(probability) filter (where source = 'Bookmakers' and side = 'draw') as bookmakers_draw,
        max(probability) filter (where source = 'Bookmakers' and side = 'away') as bookmakers_away,
        max(probability) filter (where source = 'Polymarket' and side = 'home') as polymarket_home,
        max(probability) filter (where source = 'Polymarket' and side = 'draw') as polymarket_draw,
        max(probability) filter (where source = 'Polymarket' and side = 'away') as polymarket_away,
        max(n_bookmakers)     filter (where source = 'Bookmakers')              as n_bookmakers,
        max(bookmaker_margin) filter (where source = 'Bookmakers')              as bookmaker_margin,
        max(snapshot_ts)      filter (where source = 'Bookmakers')              as bookmakers_snapshot_ts,
        max(snapshot_ts)      filter (where source = 'Polymarket')              as polymarket_snapshot_ts,
        max(pairing_gap_seconds)                                                as pairing_gap_seconds
    from pre_kickoff
    group by game_id
),

base as (
    select
        m.game_id,
        m.league,
        case m.league
            when 'nba' then 'NBA' when 'nfl' then 'NFL'
            when 'epl' then 'Premier League' when 'laliga' then 'La Liga'
        end                                         as league_name,
        m.start_time                                as kickoff,
        m.home_team,
        m.away_team,
        m.home_team || ' vs ' || m.away_team        as game,
        w.* exclude (game_id),
        r.score,
        case
            when r.winning_outcome = 'Draw' then 'draw'
            when r.winning_outcome = m.polymarket_home then 'home'
            when r.winning_outcome = m.polymarket_away then 'away'
        end                                         as result_side,
        a.data_as_of
    from matches m
    left join wide w using (game_id)
    left join {{ ref('int_game_results') }} r using (polymarket_event_id)
    cross join as_of a
),

labelled as (
    select
        *,
        case
            when result_side is not null then 'final'
            when kickoff > data_as_of then 'upcoming'
            else 'awaiting result'
        end as status,
        case result_side when 'home' then home_team when 'away' then away_team when 'draw' then 'Draw' end as result,
        bookmakers_home - polymarket_home                       as gap_home,
        bookmakers_away - polymarket_away                       as gap_away,
        bookmakers_draw - polymarket_draw                       as gap_draw
    from base
)

select
    *,
    greatest(abs(gap_home), abs(gap_away), coalesce(abs(gap_draw), 0)) as max_abs_gap,
    -- Brier score: squared error of the forecast against what happened, summed
    -- over outcomes. 0 is perfect; lower is better.
    case when result_side is not null then
        power(bookmakers_home - (result_side = 'home')::int, 2)
      + power(bookmakers_away - (result_side = 'away')::int, 2)
      + coalesce(power(bookmakers_draw - (result_side = 'draw')::int, 2), 0)
    end as brier_bookmakers,
    case when result_side is not null then
        power(polymarket_home - (result_side = 'home')::int, 2)
      + power(polymarket_away - (result_side = 'away')::int, 2)
      + coalesce(power(polymarket_draw - (result_side = 'draw')::int, 2), 0)
    end as brier_polymarket,
    case
        when bookmakers_home >= greatest(bookmakers_away, coalesce(bookmakers_draw, 0)) then 'home'
        when bookmakers_away >= coalesce(bookmakers_draw, 0) then 'away'
        else 'draw'
    end as bookmakers_favourite,
    case
        when polymarket_home >= greatest(polymarket_away, coalesce(polymarket_draw, 0)) then 'home'
        when polymarket_away >= coalesce(polymarket_draw, 0) then 'away'
        else 'draw'
    end as polymarket_favourite
from labelled
