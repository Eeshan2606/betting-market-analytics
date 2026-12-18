-- Team names the matching rules cannot pair on their own. Add a row when
-- mart_match_quality lists a game as unmatched because of a renamed club.
-- Kept as a model rather than a seed file so it builds the same everywhere.

select *
from (
    values
        ('laliga', 'Real Racing Club', 'racing santander')
) as overrides (league, raw_name, normalized_name)
