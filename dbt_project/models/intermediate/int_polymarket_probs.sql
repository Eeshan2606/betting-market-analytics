-- Polymarket probabilities for open games, rescaled so each game sums to 1
-- (raw prices sum to about 1.00 to 1.02 because of the bid/ask spread).
-- Only complete snapshots are kept: 2 outcomes for NBA/NFL, 3 for football.

with open_prices as (
    select *
    from {{ ref('stg_polymarket_outcomes') }}
    where not market_closed
),

totals as (
    select
        *,
        sum(price) over (partition by snapshot_ts, event_id)  as price_total,
        count(*)   over (partition by snapshot_ts, event_id)  as n_outcomes
    from open_prices
)

select
    snapshot_ts,
    league,
    event_id,
    title,
    start_time,
    outcome_name,
    is_draw,
    price,
    price / price_total as probability
from totals
where price_total > 0
  and n_outcomes = case when league in ('epl', 'laliga') then 3 else 2 end
