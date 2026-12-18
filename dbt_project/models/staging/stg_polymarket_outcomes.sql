-- One row per (snapshot, Polymarket game, outcome).
-- NBA and NFL markets list the two teams as outcomes. Football markets are one
-- Yes/No market per outcome (home win, draw, away win); the Yes price is the
-- probability of that outcome.

with src as (
    select
        cast(snapshot_ts as timestamptz)              as snapshot_ts,
        league,
        event_id,
        title,
        cast(start_time as timestamptz)               as start_time,
        event_closed,
        score,
        market_id,
        group_item_title,
        market_closed,
        volume,
        from_json(outcomes, '["VARCHAR"]')            as outcome_list,
        from_json(outcome_prices, '["VARCHAR"]')      as price_list
    from {{ source('bronze', 'polymarket_game_markets') }}
),

team_markets as (
    select * exclude (i), outcome_list[i] as outcome_name, try_cast(price_list[i] as double) as price
    from (
        select *, unnest(generate_series(1, len(outcome_list))) as i
        from src
        where outcome_list <> ['Yes', 'No']
    )
),

yes_no_markets as (
    select
        *,
        case when group_item_title like 'Draw%' then 'Draw' else group_item_title end as outcome_name,
        try_cast(price_list[1] as double)                                          as price
    from src
    where outcome_list = ['Yes', 'No']
)

select
    snapshot_ts,
    league,
    event_id,
    title,
    start_time,
    outcome_name,
    outcome_name = 'Draw'          as is_draw,
    price,
    market_closed,
    event_closed,
    score,
    volume
from (
    select * exclude (outcome_list, price_list) from team_markets
    union all by name
    select * exclude (outcome_list, price_list) from yes_no_markets
)
where price is not null
  and outcome_name is not null
