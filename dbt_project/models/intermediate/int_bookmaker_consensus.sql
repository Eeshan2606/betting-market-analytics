-- Bookmaker consensus: remove each bookmaker's margin (the vig) by scaling its
-- implied probabilities to sum to 1, then average across bookmakers.

with per_book as (
    select
        *,
        sum(implied_probability) over w as overround,
        count(*)                 over w as n_outcomes
    from {{ ref('stg_bookmaker_odds') }}
    window w as (partition by snapshot_ts, event_id, bookmaker)
),

fair as (
    select *, implied_probability / overround as fair_probability
    from per_book
    where n_outcomes = case when league in ('epl', 'laliga') then 3 else 2 end
),

consensus as (
    select
        snapshot_ts,
        league,
        event_id,
        start_time,
        home_team,
        away_team,
        outcome_name,
        avg(fair_probability)      as avg_probability,
        count(distinct bookmaker)  as n_bookmakers,
        avg(overround - 1)         as avg_margin
    from fair
    group by all
)

select
    * exclude (avg_probability),
    avg_probability / sum(avg_probability) over (partition by snapshot_ts, event_id) as probability
from consensus
