-- Each source's probabilities for a game snapshot must sum to 1.
select game_id, source, snapshot_ts, sum(probability) as total
from {{ ref('mart_game_probabilities') }}
group by all
having abs(sum(probability) - 1) > 0.001
