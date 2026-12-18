select *
from {{ ref('mart_game_probabilities') }}
where probability < 0 or probability > 1
