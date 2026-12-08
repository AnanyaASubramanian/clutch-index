import { esc } from "../util.js";

const fmt = (n) => Number(n).toLocaleString("en");

function robustnessTable(views) {
  const label = { playoff: "All playoffs", elimination: "Knockouts only", bat: "Batters", bowl: "Bowlers" };
  return `<div class="table-wrap" tabindex="0" aria-label="Robustness check results"><table>
    <thead><tr><th scope="col">View</th><th scope="col" class="r">Players</th>
      <th scope="col" class="r">Top-25 rank correlation</th><th scope="col" class="r">Same top 25</th>
      <th scope="col" class="r">Quadrant changes</th><th scope="col" class="r">Resampled matches, top-25 correlation</th></tr></thead>
    <tbody>${views.map((v) => `<tr><td>${label[v.split]} · ${label[v.role]}</td>
      <td class="r">${v.qualified_players}</td><td class="r">${v.spearman_top25.toFixed(2)}</td>
      <td class="r">${v.top25_shared} of 25</td><td class="r">${v.quadrant_changes}</td>
      <td class="r">${v.bootstrap_top25_median.toFixed(2)} (${v.bootstrap_top25_p10.toFixed(2)}–${v.bootstrap_top25_p90.toFixed(2)})</td></tr>`).join("")}
    </tbody></table></div>`;
}

const pts = (x) => `${(x * 100).toFixed(1)} points`;

function moversTable(movers, byId) {
  const name = (m) => {
    const player = byId.get(m.player_id);
    return player ? `<a href="#/player/${esc(player.slug)}?role=${m.role}&comp=${m.pool}">${esc(m.name)}</a>` : esc(m.name);
  };
  return `<div class="table-wrap" tabindex="0" aria-label="Biggest movers after the venue adjustment"><table>
    <thead><tr><th scope="col">Player</th><th scope="col">Role</th><th scope="col" class="r">Knockout innings</th>
      <th scope="col" class="r">Index without → with venue</th><th scope="col" class="r">Knockout balls on flat / bowler-friendly pitches</th></tr></thead>
    <tbody>${movers.map((m) => `<tr><td>${name(m)} <span class="role">${m.pool === "ipl" ? "IPL" : "INTL"}</span></td>
      <td>${m.role === "bat" ? "Batter" : "Bowler"}</td><td class="r">${m.innings}</td>
      <td class="r">${m.index_without_venue.toFixed(1)} → ${m.index.toFixed(1)}
        (${m.index > m.index_without_venue ? "+" : "−"}${Math.abs(m.index - m.index_without_venue).toFixed(1)})</td>
      <td class="r">${Math.round(m.share_flat * 100)}% / ${Math.round(m.share_bowler_friendly * 100)}%</td></tr>`).join("")}
    </tbody></table></div>`;
}

const corr = (c) => `${c > 0 ? "+" : c < 0 ? "−" : ""}${Math.abs(c).toFixed(2)}`;
const signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(1)}%`;

export function methodView(app, meta, byId = new Map()) {
  const { ipl, t20wc: wc, asiacup: asia } = meta.coverage;
  const intl = meta.pools.find((pool) => pool.key === "intl");
  const others = meta.competitions.filter((c) => c.key !== "ipl");
  const [first, last] = ipl.seasons;
  const p = meta.index.parameters.ipl;
  const kBat = Math.round(p["bat/playoff"].k_balls / 10) * 10;
  const kBowl = Math.round(p["bowl/playoff"].k_balls / 10) * 10;
  const otherList = others.map((c) => `every ${esc(c.label.replace(/^Men's/, "men’s"))} match from
    ${meta.coverage[c.key].seasons[0]} to ${meta.coverage[c.key].seasons[1]} (${fmt(meta.coverage[c.key].matches)} matches)`);
  const check = meta.model.world_cup_check;
  const sections = [
    ["data", "The data", `
      <p>Every ball of every IPL match from ${first} to ${last} (${fmt(ipl.matches)} matches)${otherList.length
        ? `, ${otherList.join(" and ")}` : ""}, from
        <a href="${esc(meta.source.url)}">${esc(meta.source.name)}</a> (${esc(meta.source.license)}).
        Matches with no result are left out. ${fmt(meta.balls_with_wpa)} balls carry a win probability.</p>
      ${intl ? `<p>“International” on this site means the men’s T20 World Cup and the men’s T20 Asia Cup. The
        Asia Cup is played as a T20 in some years and as a 50-over event in others; only the T20 editions count.
        Fifty-over World Cups and the Champions Trophy are a different format, and bilateral T20 internationals
        aren’t tournaments with knockouts. Qualifying tournaments are left out.</p>
        <p>Some matches are missing because Cricsheet has no ball-by-ball record of them: the 2024 World Cup
        semi-final between South Africa and Afghanistan, and every Afghanistan game at the 2022 and 2025 Asia
        Cups.</p>` : ""}`],
    ["win-probability", "Win probability", `
      <p>Before and after every ball, a model estimates each side’s chance of winning from the match situation alone:
        runs needed, balls left and wickets in hand in a chase; in the first innings, a forecast of the final
        total, run through the chase model to ask how often that total gets chased down.</p>
      <p>The model doesn’t know the teams or the players. That’s deliberate: a player gets credit for
        what they did compared with an average side in the same spot. It does know the ground’s par (see
        <a href="#/method?s=pitches">Pitches and venues</a>), so the same spot on a flat pitch and on a slow one
        aren’t treated alike. Scoring has risen from about 160 to about 195
        an innings since the early 2010s, so runs are rescaled to a common scale, like adjusting prices for inflation.</p>
      <p class="stat-note">Model: ${esc(meta.model.chase_model)}; trained on ${fmt(meta.model.balls)} balls from
        ${fmt(meta.model.matches)} IPL matches and checked on seasons it never saw.</p>
      ${check ? `<p><strong>International games.</strong> The model learns only from the IPL. World Cup and Asia Cup
        matches are scored by the same model, which has never seen an international game, so the
        ${fmt(check.matches)} World Cup matches it scored are a clean
        test. In chases its probabilities are off by ${pts(check.calibration_error.chase.world_cups)} on average
        (${pts(check.calibration_error.chase.ipl)} for IPL seasons it didn’t see). In the first innings they’re off by
        ${pts(check.calibration_error.first_innings.world_cups)} (IPL: ${pts(check.calibration_error.first_innings.ipl)}):
        at World Cups the side batting first wins a little more often than the model expects. A steady gap like that
        mostly cancels out of WPA, which measures how much each ball <em>changes</em> the probability.</p>
      <p>Scoring levels are tracked within each competition: the last 60 IPL matches for an IPL game, the last 20
        World Cup matches for a World Cup game, since tournaments are two years apart and conditions change
        between them. Asia Cup T20s are few and years apart, so an Asia Cup game uses the last 20 World Cup and
        Asia Cup matches together.</p>` : ""}`],
    ["wpa", "Win Probability Added (WPA)", `
      <p>Each ball’s change in win probability is credited to the batter on strike (or the batter who was out),
        and the same amount, with the sign flipped, to the bowler. Wides go to no batter, since the striker couldn’t
        play them; the bowler is charged for every ball, extras included. Hit a six that takes your side from 40% to 55%
        and you get +15%; the bowler gets −15%.</p>
      <p>Add it up over an innings and you have the win probability a player added. It rewards the situation,
        not just the runs: a single to win off the last ball is worth far more than a boundary in a lost cause.</p>`],
    ["leverage", "Leverage", `
      <p>Leverage is how much a ball <em>could</em> swing the match, before it is bowled, scaled so an average ball
        is 1.0. The last over of a close chase can be 10 or 20; the first ball of a match is well under 1.
        A ball counts as high leverage at ${meta.index.high_leverage_threshold} or above. The strike-rate, economy and
        pressure-gap tiles on each Clutch Card use high-leverage balls, and are shown only once a player has
        at least ${meta.index.min_high_leverage_balls} of them.</p>`],
    ["knockouts", "What counts as a knockout", `
      <p><strong>All playoffs</strong> (the default) means every IPL playoff: Qualifier 1, the Eliminator,
        Qualifier 2 and the Final, plus the semi-finals of early seasons. That’s ${ipl.playoff_matches} matches.</p>
      <p><strong>Knockouts only</strong> drops Qualifier 1, because its loser gets a second chance. It leaves the
        ${ipl.elimination_matches} matches where the loser goes home. The 2010 third-place play-off is in neither set.</p>
      ${wc ? `<p>At a <strong>T20 World Cup</strong>, the knockouts are the semi-finals and the final:
        ${wc.playoff_matches} matches. Group games, first rounds and Super 8, 10 and 12 games are the World Cup’s
        “league” games. Every World Cup knockout sends the loser home, so both settings include them all.</p>` : ""}
      ${asia ? `<p>At a <strong>T20 Asia Cup</strong>, the final is a knockout. The Super Four is a second round in
        which each of four teams plays the other three, with the top two reaching the final: it counts as a
        playoff, like Qualifier 1, but losing a single game doesn’t knock a team out. So <strong>All
        playoffs</strong> includes the Super Four games and the final (${asia.playoff_matches} matches), and
        <strong>Knockouts only</strong> keeps just the finals (${asia.elimination_matches}). The 2016 edition had no
        Super Four: every team played every other, then the top two met in the final.</p>` : ""}`],
    ["rain", "Rain-affected matches", `
      <p>A ball is used only if we know the innings length, and in a chase the target, that applied when it was
        bowled. Matches shortened before the start are modelled at their reduced length. In a Duckworth–Lewis
        match the first innings is kept if it ran its full course, and the chase is modelled against the revised
        target from the point of revision. If the data can’t say when the target changed, the chase is left out
        rather than guessed. Super overs are left out; a tie counts as half a win for each side.</p>`],
    ["index", "The Clutch Index", `
      <p>The Clutch Index starts from a player’s WPA per knockout ball. A batter who has faced 40 knockout balls
        could look brilliant or awful by luck alone, so each player’s record is blended with the average for their
        role, weighted by how many knockout balls they have. A batter’s own record and the average count equally at
        about ${fmt(kBat)} knockout balls faced; a bowler’s at about ${fmt(kBowl)} balls bowled, because bowling
        records are noisier. Below that the average dominates; above it the player’s own record does.</p>
      <p>That blended rate, times the player’s knockout balls per innings, is the win probability they typically add
        in a knockout. The index puts it on a 0–100 scale: 50 is exactly average, and about two-thirds of qualified
        players land between 35 and 65. Each card also shows the raw, unblended WPA and the number of innings
        behind it.</p>
      <p><strong>Range.</strong> Each Clutch Card shows an estimated range: the middle 80% of the index across
        many replays of history, each resampling the player’s knockout matches. A wide range means a short record.</p>
      <p><strong>International.</strong> International players are indexed against each other, not against IPL
        players: World Cup and Asia Cup knockouts are pooled, so an IPL index and an international index each say how
        a player compares within that pool. The spread between players that sets the blending is measured only among
        players who have played an international knockout: group games include Associate nations, and the gap
        between their players and the Test nations’ would otherwise make knockout records look more reliable than
        they are.</p>
      <p><strong>Minimum sample.</strong> The dashboard shows players with at least
        ${meta.defaults.min_knockout_innings} knockout innings by default; change it in the Filters panel. Each
        index’s scale and percentiles are set by players with
        ${meta.pools.map((pool) => `${pool.min_innings}+ ${esc(pool.label)}`).join(" or ")} knockout innings, so a
        player’s index doesn’t change when you move the slider. International tournaments have only a few knockouts
        each.</p>
      <p><strong>Filters.</strong> Pick competitions, seasons, pitches or grounds in the Filters panel and the index is recomputed
        from the matches you picked, in your browser, with the same steps: each pool compared within itself, the
        blending and the scale measured afresh. With every competition and season picked it gives exactly the
        published numbers. The estimated range needs thousands of replays, so it is shown only for the full
        record. Team, sample-size and quadrant filters only choose who is shown; the percentile on each Clutch
        Card is among the players shown.</p>
      <p><strong>All-rounders.</strong> Players who, in the knockouts picked, faced at least 6 balls and bowled
        at least 12 a match on average. Their batting and bowling WPA, each blended as above, are added together
        per knockout match, and the index is scaled among all-rounders.</p>`],
    ["quadrants", "The four quadrants", `
      <p>The Clutch vs Choke chart puts each player’s knockout WPA per innings against their league WPA per innings
        (World Cup and Asia Cup group games, for international players), both blended the same way, and splits at the average of the
        players shown.</p>
      <ul class="method-list">
        <li><span class="qtag" style="--qc:var(--q-big_game_hunter)">${esc(meta.quadrants.big_game_hunter)}</span>: above average in league games and in knockouts.</li>
        <li><span class="qtag" style="--qc:var(--q-rise_to_the_occasion)">${esc(meta.quadrants.rise_to_the_occasion)}</span>: below average in league games, above it in knockouts.</li>
        <li><span class="qtag" style="--qc:var(--q-flat_track_bully)">${esc(meta.quadrants.flat_track_bully)}</span>: above average in league games, below it in knockouts.</li>
        <li><span class="qtag" style="--qc:var(--q-quiet_in_big_games)">${esc(meta.quadrants.quiet_in_big_games)}</span>: below average in both.</li>
      </ul>`],
    ["pitches", "Pitches and venues", `
      <p>Cricsheet names the same ground several ways (with and without its city, under old names), so every
        match is first mapped to one ground: ${meta.pitch.venues.length} of them have rated matches. See them ranked on
        <a href="#/venues">Venues</a>.</p>
      <p><strong>Par score.</strong> The first-innings total to expect at a ground. It comes from how freely runs
        came there: the run rate over both innings of its last ${meta.pitch.window} matches, each compared with
        the scoring level of its own era and competition, so the Impact Player seasons and international games
        sit on the same scale. Only matches played <em>before</em> the day count. A ground with few matches is
        pulled toward average: with ${meta.pitch.shrinkage_matches} matches its own record and the average count
        equally. Both innings are used because a single first-innings total swings by about 33 runs from match to
        match, against about 5 between grounds; the run rate over both innings predicts the next first-innings
        total better.</p>
      <p><strong>Labels.</strong> Every match is labelled by its ground’s par going in: the top third of matches
        <span class="qtag" style="--qc:var(--pitch-flat)">${esc(meta.pitch.labels.flat)}</span> (more than
        ${signed(meta.pitch.cutoffs.flat_above - 1)} against an average ground), the bottom third
        <span class="qtag" style="--qc:var(--pitch-bowler_friendly)">${esc(meta.pitch.labels.bowler_friendly)}</span>
        (below ${signed(meta.pitch.cutoffs.bowler_friendly_below - 1)}), the rest
        <span class="qtag" style="--qc:var(--pitch-balanced)">${esc(meta.pitch.labels.balanced)}</span>. Grounds differ
        less than their reputations: once the era is taken out, the extremes are about 6% from average. A ground’s
        label can change over the years as its recent matches change.</p>
      <p><strong>In the model.</strong> The par is one more input to both win-probability models: a chase at a flat
        ground needs a little more, and a first innings there is expected to go a little further. So a run on a
        slow pitch counts for slightly more WPA than the same run on a flat one. It made no measurable difference to
        how accurate the probabilities are; what it changes is who gets credit.</p>
      <p><strong>How it changed the rankings.</strong> Clutch Indexes moved by
        ${meta.venue_effect.median_abs_change} points on the median player, ${meta.venue_effect.max_abs_change} at
        most, and ${meta.venue_effect.quadrant_changes} of ${meta.venue_effect.players} player ratings changed quadrant
        (all near a boundary). The direction follows the pitches: the larger the share of a batter’s knockout balls
        on flat pitches, the more they slipped (correlation ${corr(meta.venue_effect.flat_share_vs_change_correlation.bat)});
        bowlers moved the other way (${corr(meta.venue_effect.flat_share_vs_change_correlation.bowl)}). Most of the
        biggest movers rose: batters whose knockouts came mostly on bowler-friendly pitches, where their runs now
        count for more, and bowlers whose came on flat ones:</p>
      ${moversTable(meta.venue_effect.movers, byId)}
      <p><strong>On the dashboard.</strong> Filter by pitch or by ground, and the index is recomputed from those
        matches only. Each Clutch Card shows WPA per innings on flat and on bowler-friendly pitches, across every
        stage, and adds a line when the gap is too large to be luck.</p>`],
    ["robustness", "How much to trust it", `
      <p>${esc(meta.robustness.summary)}</p>
      ${robustnessTable(meta.robustness.views)}
      <p class="stat-note">Rank correlation: 1.00 means the two versions put players in exactly the same order.
        The last column resamples the knockout matches instead of the model: median, with the 10th–90th percentile.</p>
      <p>The model check covers IPL matches. International matches were never part of training, so both versions of
        the model give them the same probabilities; their index ranges still come from resampling their knockouts.</p>
      <p>Knockout form also barely repeats from one set of knockouts to the next, or from the IPL to international
        tournaments; see
        <a href="#/myths">Myth Busters</a>. Read any single Clutch Index as a summary of what happened, not a
        prediction.</p>`],
    ["limits", "What it doesn’t capture", `
      <ul class="method-list">
        <li>Fielding and captaincy aren’t modelled: a dropped catch or a brilliant run-out lands on the bowler.</li>
        <li>The non-striker gets nothing, even when their running made the run possible.</li>
        <li>Team strength: the model compares every player with an average side, including in World Cup
          group games between a Test nation and an Associate.</li>
        <li>Conditions on the day: dew, a damp pitch or a short boundary aren’t known before the match, so only the
          ground’s usual par goes in.</li>
        <li>Only men’s T20 cricket: the IPL, the T20 World Cup and the T20 Asia Cup.</li>
      </ul>`],
  ];
  app.innerHTML = `<section class="hero"><div class="hero-text"><div class="eyebrow">Method</div>
      <h1>How the Clutch Index works</h1>
      <p>Plain-language notes on the model, the credit and the caveats. The code and the full write-ups are on
        <a href="https://github.com/AnanyaASubramanian/clutch-index">GitHub</a>.</p></div></section>
    <div class="method">
      <nav class="method-toc panel" aria-label="On this page"><ol>
        ${sections.map(([id, title]) => `<li><a href="#/method?s=${id}" data-section="${id}">${title}</a></li>`).join("")}
      </ol></nav>
      <div class="method-body">${sections.map(([id, title, body]) =>
        `<section class="panel prose" id="method-${id}"><h2>${title}</h2>${body}</section>`).join("")}</div>
    </div>`;
  const jump = (id) => app.querySelector(`#method-${id}`)?.scrollIntoView({ block: "start" });
  const onClick = (event) => {
    const link = event.target.closest("[data-section]");
    if (!link) return;
    event.preventDefault();
    history.replaceState(null, "", link.getAttribute("href"));
    jump(link.dataset.section);
  };
  app.addEventListener("click", onClick);
  const initial = new URLSearchParams(location.hash.split("?")[1]).get("s");
  if (initial) requestAnimationFrame(() => jump(initial));
  return () => app.removeEventListener("click", onClick);
}
