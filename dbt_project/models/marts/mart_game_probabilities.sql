-- Every snapshot of both sources for every matched game, on one scale:
-- side is home, away or draw, probability is margin-free and sums to 1.
-- This is the history behind the movement chart.

with matches as (
    select * from {{ ref('int_game_matches') }}
),

polymarket as (
    select
        m.game_id,
        'Polymarket' as source,
        p.snapshot_ts,
        case
            when p.is_draw then 'draw'
            when p.outcome_name = m.polymarket_home then 'home'
            when p.outcome_name = m.polymarket_away then 'away'
        end as side,
        p.probability,
        cast(null as integer) as n_bookmakers,
        cast(null as double)  as bookmaker_margin
    from {{ ref('int_polymarket_probs') }} p
    join matches m on p.event_id = m.polymarket_event_id
),

bookmakers as (
    select
        m.game_id,
        'Bookmakers' as source,
        c.snapshot_ts,
        case
            when c.outcome_name = 'Draw' then 'draw'
            when c.outcome_name = m.home_team then 'home'
            when c.outcome_name = m.away_team then 'away'
        end as side,
        c.probability,
        c.n_bookmakers,
        c.avg_margin as bookmaker_margin
    from {{ ref('int_bookmaker_consensus') }} c
    join matches m on c.event_id = m.bookmaker_event_id
)

select
    u.*,
    case u.side when 'home' then m.home_team when 'away' then m.away_team else 'Draw' end as outcome
from (
    select * from polymarket
    union all
    select * from bookmakers
) u
join matches m using (game_id)
where u.side is not null
