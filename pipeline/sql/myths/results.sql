-- One row per completed IPL league or elimination match, for the chasing and toss myths.
-- Rain-affected matches and super-over ties are left out: their result isn't a plain chase.
select
    match_id,
    is_elimination,
    winner = team_batting_second as chase_won,
    winner = toss_winner as toss_won
from matches
where competition = 'IPL'
    and (stage = 'league' or is_elimination)
    and not is_excluded
    and not dl_affected
    and not decided_by_super_over
    and winner in (team_batting_first, team_batting_second)
