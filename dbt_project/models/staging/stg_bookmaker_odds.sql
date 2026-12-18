-- One row per (snapshot, bookmaker event, bookmaker, outcome) for match odds.
-- Flattens dlt's nested tables and converts decimal odds to implied probability.

with events as (
    select * from {{ source('bronze', 'bookmaker_odds') }}
),

bookmakers as (
    select * from {{ source('bronze', 'bookmaker_odds__bookmakers') }}
),

markets as (
    select * from {{ source('bronze', 'bookmaker_odds__bookmakers__markets') }}
),

outcomes as (
    select * from {{ source('bronze', 'bookmaker_odds__bookmakers__markets__outcomes') }}
)

select
    cast(e.snapshot_ts as timestamptz)   as snapshot_ts,
    e.league,
    e.id                                 as event_id,
    cast(e.commence_time as timestamptz) as start_time,
    e.home_team,
    e.away_team,
    b.key                                as bookmaker,
    o.name                               as outcome_name,
    o.price                              as decimal_odds,
    1.0 / o.price                        as implied_probability
from events e
join bookmakers b on b._dlt_parent_id = e._dlt_id
join markets   m on m._dlt_parent_id = b._dlt_id
join outcomes  o on o._dlt_parent_id = m._dlt_id
where m.key = 'h2h'
  and e.league is not null
  and o.price > 1.0
