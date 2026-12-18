-- Who forecasts better? Only finished games where both sources had a price
-- before kickoff are scored, so the comparison is like for like.

with scored as (
    select *
    from {{ ref('mart_games') }}
    where status = 'final'
      and brier_bookmakers is not null
      and brier_polymarket is not null
)

select
    coalesce(league_name, 'All leagues')                                   as league_name,
    count(*)                                                               as games_scored,
    round(avg(brier_bookmakers), 4)                                        as brier_bookmakers,
    round(avg(brier_polymarket), 4)                                        as brier_polymarket,
    round(avg((bookmakers_favourite = result_side)::int), 3)               as favourite_won_bookmakers,
    round(avg((polymarket_favourite = result_side)::int), 3)               as favourite_won_polymarket,
    case
        when avg(brier_bookmakers) < avg(brier_polymarket) then 'Bookmakers'
        when avg(brier_polymarket) < avg(brier_bookmakers) then 'Polymarket'
        else 'Tie'
    end                                                                    as more_accurate
from scored
group by grouping sets ((league_name), ())
