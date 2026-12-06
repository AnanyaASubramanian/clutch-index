-- Win-probability swing per ball by phase, per IPL match, for the death-overs myth.
-- over_no counts from 0, so overs 1-6 are 0-5 and the death overs (16-20) are 15-19.
select
    match_id,
    is_elimination,
    case when over_no < 6 then 'powerplay' when over_no < 15 then 'middle' else 'death' end as phase,
    count(*) as balls,
    sum(abs(wpa)) as swing
from ball_wpa
where competition = 'IPL'
    and (stage = 'league' or is_elimination)
group by all
