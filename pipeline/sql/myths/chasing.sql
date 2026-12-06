-- Compare IPL chase win rates in league games and true elimination matches.
select
    case when is_elimination then 'Knockouts' else 'League' end as stage,
    count(*) as matches,
    count_if(winner = team_batting_second) as chase_wins
from matches
where competition = 'IPL'
    and (stage = 'league' or is_elimination)
    and not is_excluded
    and not dl_affected
    and not decided_by_super_over
    and winner in (team_batting_first, team_batting_second)
group by 1
order by 1 desc
