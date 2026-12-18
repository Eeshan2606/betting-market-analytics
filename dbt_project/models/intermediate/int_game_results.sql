-- Results come from Polymarket itself: once a game is settled, the winning
-- outcome's price goes to 1. A game counts as resolved only when exactly one
-- outcome settled at 1 in its latest closed snapshot.

with closed as (
    select *
    from {{ ref('stg_polymarket_outcomes') }}
    where market_closed
    qualify snapshot_ts = max(snapshot_ts) over (partition by event_id)
)

select
    event_id                                       as polymarket_event_id,
    any_value(score)                               as score,
    max(outcome_name) filter (where price >= 0.99) as winning_outcome
from closed
group by event_id
having count(*) filter (where price >= 0.99) = 1
