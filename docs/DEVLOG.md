# Devlog

What happened each session: what got built, what I found, what bit me.
Newest at the top.

---

## 2026-12-24: Betting guidance is allowed (#182)

New rule: the app may guide bets on props and games, always labelled a model estimate (conditions in CLAUDE.md).
The old disclaimers are replaced by one warning, `ui.WARNING`. Wording only: no features or models changed.

## 2026-12-24: A shorter CLAUDE.md (#180)

Read every session, so it now holds only how we work (263 lines to 116). Vision, scope, current state and audiences are in
[PROJECT.md](PROJECT.md), the file table in [ARCHITECTURE.md](ARCHITECTURE.md). New: Claude codes by default, `gh` is run directly
(the `github-check` helper is gone), one job per session.

## 2026-12-21: How much to trust a gap to the books

**Question (#178):** should the model learn from the hit rate of each gap range (10 to 20 points, 20 to 30)?

**Answer: track the ranges, but don't train on them.** The top ranges are nearly empty (15 props at 20+), so a model would learn luck.
Built one "trust" number instead (`projections.gap_trust`): 0 = go with the books, 1 = believe our gap fully. It learns from every
graded prop at once, and its range redraws whole games because props from one game hit and miss together.

**First look, 3 nights, 574 props:** trust -0.18, plausible range -0.69 to 0.32. No evidence yet that our gaps add anything to the
books' number, and full trust looks too high. At 10 to 20 points we expected 63% right and got 43% (115 props). The nights disagree:
bigger gaps helped on the first two and hurt on the third.

**Checked:** on made-up props where the true trust was 0, 0.3 and 1, it found 0.00, 0.30 and 1.00.

**How long it takes:** about 900 props in one range to tell a true 57% from break-even, 2,900 for a true 55%. The 20 to 30 range
gets about 4 a night. Display only: no projection uses it until it holds up on nights it hasn't seen.

---

## 2026-12-21: Separate live records for game picks and props

**Why (#176):** the live record on Track record (12 of 14) is game picks only, and it didn't say so. Props had no plain hit rate.

**Built:** two scorecards at the top of Track record, "which team wins" and "over or under", plus props hit rates by gap size
and by stat (`projections.props_record`). The pick is the side our chance favors more than the books' chance does.

**First look, 3 nights:** 278 of 574 props right (48%; break-even at -110 is 52.4%). Counted again without the app's grading code:
same numbers, and no projection was saved after tip-off.

| Gap | Props | Right |
|---|---|---|
| Under 5 points | 267 | 48% |
| 5 to 10 | 177 | 53% |
| 10 to 15 | 83 | 43% |
| 15 to 20 | 32 | 41% |
| 20 or more | 15 | 53% |

**No "strong pick" cutoff yet:** bigger gaps haven't been right more often, and three nights can't settle it either way.

**Fixed:** a result exactly on the line counted as an under. Those 6 pushes are now left out.

---

## 2026-12-20: Opponents that allow paint touches: real for teams, too small for one player

**Question (#166):** the miss review found that teams facing a defense that allows paint touches beat their props
projections. Does adding that to the opponent step make props better? `python matchup.py paint` runs it: each week learned
from the weeks before, 21,428 player-games since December 2025.

**Answer: not in props (still props-v4).** Average miss, before and after adding paint touches allowed:

| | Per player | t | Team's players added up | t |
|---|---|---|---|---|
| Points | 4.7706 -> 4.7700 | -1.1 | 12.53 -> 12.49 | -2.0 |
| Assists | 1.4216 -> 1.4212 | -0.8 | 4.25 -> 4.22 | -2.7 |
| Threes | 0.9525 -> 0.9522 | -1.6 | 2.94 -> 2.93 | -0.9 |

- The typical nudge is 0.08 points: one player's night swings far more than that. It only shows once a team is added up.
- It isn't steady: better in 2025-26, but points and assists got a little worse this season (5,952 player-games).
- The biggest nudges, where it should help most, didn't help points or threes.
- Adding near-assists (potential assists) allowed changes nothing for points and assists.
- Over/under chances: a hair better, inside the noise for paint touches alone.

**Looked at on the side:** splitting by role (time in the paint, drives, threes, minutes) didn't clearly beat one number for
everyone. The points effect sits with players under heavy minutes in both halves; starters show none.

**Not tested:** team totals and margins as their own prediction, where the signal did show up. And a lead for threes: trusting
near-assists allowed *more* and threes made against the opponent *less* cut the miss (0.9525 -> 0.9517, t -2.8). That was the
best of 36 combinations tried, so it needs its own test before anyone believes it (#173). Team totals: #174.

---

## 2026-12-20: Codex writes code, Claude reviews it

**Why (#170):** 94% of the week's Claude output came from the main session, mostly writing and iterating on code. Codex
(free ChatGPT plan, its own allowance) now takes coding tasks: it works in a locked copy of the project and hands back a
diff; Claude reviews every line, sends it back or applies it, and runs the checks and the real-data tests. Analysis, model
decisions and anything that needs the database stay with Claude.

**The lock, tried for real before every task:** Codex can write only inside the copy, read the project's Python to run
ruff and tests, and nothing else: reading outside the copy, `.env`, writing outside and the internet were all refused.

**First task (#171):** finished seasons now say "the season is over" on Games & picks and Props instead of telling you to
run `update.py`. Round 1 got the change right but damaged two unrelated lines: PowerShell reads a backtick plus "n" as a
new line. The review caught it, round 2 fixed it, and every brief now tells Codex to edit with its patch tool. 46 seconds a
round; the allowance still read 2%. Both pages load on 2021-22 and on the current season.

---

## 2026-12-20: GitHub lookups on Haiku

**Changed (#168):** the `github-check` helper runs on Haiku at low effort instead of Sonnet at medium. It only runs a few
`gh` commands and summarizes them, and a test run on Haiku gave the same kind of answer. Part of a wider effort to spend the
cheapest tokens that still do the job well; the main session keeps the analysis and the decisions.

---

## 2026-12-20: Miss review, round 2

**Question (#150):** round 1 found the minutes problems (fixed in props-v3 and v4). What else goes wrong, and does it hold
in both halves of the games? `python misses.py more` runs it all (picks on six seasons, props on the last three).

**Checked, no pattern:**
- Players: the model doesn't keep misjudging the same ones (early vs. late half correlation 0.01-0.05, 294 players).
- Opponents: misses against a team in Oct-Dec barely predict Jan-Apr (points 0.08, rebounds 0.10, threes 0.10).
- Points, rebounds and assists over/under chances: what the model says is what happens, within 1-4 points.
- Picks by month: nothing holds in both halves. October home teams beat the pick both times (+2.8, +0.7), but on 156 games.

**Held, each its own issue:**
- Threes chances are too confident: says under 30%, happens 19% (6,396 cases); says 70%+, happens 66% (#164).
- April: minutes +1.1-1.5 and points +1 above projection. The injury report explains a little; most is bench and rotation
  players on losing teams playing 3-6 more minutes (#165).
- Opponents that allow paint touches (from earlier games, so known before tip) give up more than projected: correlation with
  the team's points miss 0.07 / 0.10, assists 0.08 / 0.12, threes 0.07 / 0.06 (noise about 0.05). Potential assists allowed
  points the same way. The first tracking signal that holds for props (#166). Assists also repeat by opponent more (0.30).

---

## 2026-12-20: Six seasons of history

**Built (#157):** 2021-22, 2022-23 and 2023-24 collected (`update.py --season X --skip-pbp`): 1,230 games each, 82 per team,
no duplicates, player points add up to team points in every game. No play-by-play (optional, hours longer), so no lineups
or recaps for those years. `update.py` now skips tracking and who guarded whom for any season before last (`keeps_tracking`),
so collecting old seasons can't break the keep rule. Every page loads with 2021-22 picked.

**Tested:** on the same 1,548 games from 2025-26 on, trained with 6 seasons vs. 3:
| | 3 seasons | 6 seasons |
|---|---|---|
| Picks right | 67.4% | 68.2% (Brier t -0.5: no real difference) |
| Props minutes miss | 4.689 | 4.685 (better) |
| Props points miss | 4.798 | 4.800 (worse, t +5) |
| Props assists miss | 1.424 | 1.425 (worse, t +8) |

Picks learn from every season (no harm, maybe a little help). Props stay on the last 3 seasons (`projections.PROPS_SEASONS`),
so they come out exactly as before. The picks' overall track record now reads 65.8% on 6,127 games (was 67.4% on 2,571):
the older seasons were harder to call (2022-23: 61.3%), the model isn't worse. Untested: weighting recent seasons more,
which might get minutes' gain without the rates' loss: #162.

---

## 2026-12-20: Past injury reports: the track record was honest

**Question (#156):** every backtest decides "who was out" from who actually sat, which the live model can't know. How much
does that flatter the track record?

**Built:** two past injury reports per game day (about 11 AM and 5 PM ET) back to 2024-25: 757 of 758 found, ~68,000 rows
(the league's PDFs are still online; older seasons are named `_05PM`, newer `_05_00PM`). The daily run now also keeps the
last week's. `availability.reported_absences()` builds "who's missing" from the last report 30+ minutes before tip-off,
weighted the way live picks weight it. `past_absences` now shares `regulars_before()` with it (same output, checked row by row).

**Found (`python misses.py honest`, all 2,575 games):**
| Built from | Picks right | Picks Brier | Points miss | Minutes miss |
|---|---|---|---|---|
| Who actually sat | 67.5% | 0.2061 | 4.830 | 4.742 |
| Report before tip-off | 67.3% | 0.2074 | 4.837 | 4.761 |

So the track record barely flatters itself. Also: regulars listed Questionable sat 47% of the time (2,193 cases; live assumes
30%), Doubtful 98.6% (assumes 80%). But learned rates didn't help on the later half (picks unchanged, t -0.2; props points a
bit worse, t +2.0: the rate drifts, 51% then 44%), and Questionable or Probable players who play get their usual minutes.
Nothing in the models changes.

**Bug found and fixed:** the report sometimes drops "Jr." ("Bobby Portis" vs. the box score's "Bobby Portis Jr."), so those
players never matched, live picks and props included. New `injuries.name_key()` (accents, suffixes and punctuation ignored)
is used wherever a report name is matched to a player; `plain()` stays as it was for free text (the question box uses it).
Sportsbook names have the same problem: #160. Also: names like "Udeh, Jr., Ernest" now parse right.

---

## 2026-12-20: Props v4: starters sit in expected blowouts

**Change (#151):** when the game pick expects a lopsided game, starters get fewer projected minutes (every stat moves with
them): -0.30% per point of expected margin beyond 5, either way, for a full starter (34+ projected minutes; none below 24).
A 17-point expected margin costs a starter about a minute. Bench players' gains weren't steady across halves, so they're left
alone. The backtest uses each game's walk-forward pick (pregame only); live, the daily update computes fresh margins
(`predict.upcoming_margins`) and the app reads the newest saved pick. Saved as `blowout` in `props_model.json`.

**Test (`python versions.py`, learned on the first half, graded on 1,365 later games):** points miss 4.800 -> 4.796, rebounds
1.942 -> 1.940, assists 1.423 -> 1.422, over/under Brier unchanged (0.2408). Minutes miss is a hair worse (4.700 -> 4.702):
garbage time is all-or-nothing, so cutting a starter a minute is right on average but not in any one game. The learned size
was steady: -0.27% on the earlier half, -0.33% on the later half alone.

**Also:** most of what #151 first described (heavy-minute players running high in every game) was already handled by the
minutes line; this covers what was left.

---

## 2026-12-20: Props v3: fewer minutes in the first games back

**Change (#152):** a player coming back from missed games gets fewer projected minutes (every stat moves with them), learned
from past games: -5.8% in the first game back after missing 1-2, -13.9% after missing 3+, -3.8% in the second game back after
3+. Counted per team, so a trade starts over. Live props use the same rule for a player whose last game was a while ago
(players listed Out are already dropped). Saved as `return_cut` in `props_model.json`.

**Test (`python versions.py`, learned on the first half, graded on 1,365 later games):** minutes miss 4.722 -> 4.700, points
4.815 -> 4.800, rebounds 1.947 -> 1.942, assists 1.426 -> 1.423, over/under Brier 0.2412 -> 0.2408. Small overall since ~6%
of player-games are returns; on those games alone every stat improved with t -5 to -7.

**Caught on the way:**
- The miss review compared against props without two live steps (the minutes line and the usage bump). Against the real
  pipeline, the first-games-back pattern still held, but most of #151 was already fixed: only expected blowouts are left.
  `misses.py` now uses `projections.fitted_backtest`, the same steps `train()` runs, so it can't happen again.
- First try averaged each player's minutes ratio, which small projections swing: it over-corrected by 0.5-1 minute. Now
  total minutes / total projected per situation.
- Codex review: trades carried counters across teams (fixed); two other claims checked and didn't hold.

---

## 2026-12-20: Miss review, round 1: picks are clean, props minutes aren't

**Question (#150):** where are the picks and props wrong, not just how often? `python misses.py` lines up every past
walk-forward prediction (earlier games only) with what happened. A pattern counts only if it shows in both halves of the games.

**Game picks (2,575 games): nothing found.**
- Margins: actual = 1.05x / 1.00x predicted (early / late half), so not over- or under-confident. Win chances match too:
  "72%" won 72% / 74%.
- No team stays misjudged: a team's miss in the first half of its season vs. the second correlates 0.17, 0.22, -0.24 across
  three seasons; its last 10 games predict its next miss at 0.01.
- Back-to-backs, missing players, point in the season, overtime: nothing in both halves. Late-season games flip sign between
  halves (tanking or resting, maybe): worth a closer look with more seasons.

**Props (44,888 player-games): two patterns, both in both halves.**
- **Heavy minutes and expected blowouts (#151):** players projected for 32+ minutes play ~1 minute less than projected in close
  games and 2.4-2.7 less when the pick expects an 11+ point game either way (1.3-1.5 points short); bench players gain.
- **First games back (#152):** after missing games, minutes come in 1.5-3.3 short, worst in the first game back, mostly gone by
  the third. Looks like minutes limits after injury.
- Players don't stay over- or under-projected: a player's last 10 misses predict his next one at about 0, every stat.

**Not checked yet (round 2):** props by opponent style, whether misses match the over/under chances, what tracking explains after
the fact.

---

## 2026-12-20: Does the defender a scorer draws change his props? Not his total

**Question (#130):** today's props adjust for the opponent's team defense. Do the specific defenders a scorer is likely to draw
(their earlier record of points allowed beyond usual) say more? `python matchup.py defenders`.

**Built (earlier games only):** likely defenders = the opponent's defenders who played, weighted by their earlier possessions on
scorers within 2 inches of his height; their record vs. the defenders he usually faces, times his usual possessions guarded.
Learned on the earlier half of 26,800 player-games, scored on the later half.

**Found:**
- Points and threes: no help (correlation with the miss -0.009 and -0.003; threes slightly worse, t +4.1).
- Even in hindsight, using the defenders he **actually** faced, it's 0.03. So it isn't a bad guess at who guards whom: a
  scorer's total barely moves with his defender. A defender's record does repeat within a matchup (#125), so points seem to
  shift between defenders (who gets charged when help comes) more than they add up.

**Untested, still open:** specific scorer-vs-defender pairs with long history (stars vs. their usual stopper); shot volume
and shot type rather than points; who gets *attacked* as a team-level input for picks (#125); assists, where the defender
of the passer may matter differently.

---

## 2026-12-20: Matchup stubs no longer count as games

**Bug (#145):** for six games from Oct 24-25, NBA.com's who-guarded-whom reply is a stub: 6-50 rows, 2-15 possessions (a full
game is ~940), and in four of them one team's ID is 0. The save step only skipped empty replies, so it kept the stubs and never
asked again. Re-pulling today returns the same stubs: they're broken on NBA.com's side, not late.

**Fix:** a reply counts only if both teams are named and it covers 300+ possessions (smallest real game: 404). Stubs saved
earlier are removed by `update.py` itself and asked for again; every run retries them (one request each, a few seconds),
in case NBA.com fills them in. `update_test.py` covers it (fails on the old code). Real database: 6 games removed, no team-0
rows or near-empty games left.

---

## 2026-12-20: Who offenses attack, who teams hide, and switch-like defenses

**Question (#125, #126):** from who guarded whom, can we see what's being abused, and read a defense's scheme?

**What's being abused (#125), `python matchup.py defense`:**
- First try: points a defender allows minus what those scorers usually score. It carried forward strongly, but the list was all
  centers. Bigs get charged for rim finishes when they come over to help, so raw numbers mostly measure height. Fix: compare each
  defender with others of the same height.
- What's left splits in two. **Attacked:** how often his man finishes a play against him beyond that scorer's usual (shots,
  free throws, turnovers). This is most of it (0.83 with points allowed) and repeats season to season at 0.69. Reed Sheppard,
  Buddy Hield, Isaiah Jackson at the top. **Per play:** points per play he faces beyond usual: Caruso, Claxton, Gobert,
  Dyson Daniels tough; Hield, Monk, Wiggins beaten. Weaker: 0.32 season to season.
- Offenses staying away means one of two things: too good to attack (Amen Thompson, Thybulle) or hidden on a non-shooter
  (Markkanen, Porter Jr., Wolf). The per-play number tells which, but it's noisy: Curry and Lillard tag as "stoppers", Kris Dunn as
  "hidden". Treat the tags as leads.

**Schemes (#126):**
- NBA.com's `switchesOn` is 0 in every row (checked raw too), so switches can't be counted.
- How spread a defender's possessions are across scorers is steady within a season (0.92) but mixes zone, switching and how much
  the offense moves. Splitting by size helps: **cross-size matchups** (defender 5+ inches from his man) repeat at 0.80 season to
  season, top: Houston, San Antonio, Dallas, Golden State. That reads as switching. **Zone isn't readable yet:** "spread but same
  size" lists change completely between seasons, and there's nothing to check them against.

**Not tested yet:** none of this has been tried in the picks or props. Next: what a scorer does against defenders offenses
attack (#130), and a team's exposure as a game input. Also found: 4 games saved from stub replies (#145).

---

## 2026-12-20: Roadmap brought up to date

**Changed:** CLAUDE.md's "Current state", "Next up" and area table now reflect the tracking data, the matchup model tests, video
behind the scenes and the tracking ideas. New conventions: every PR that changes what's built, known or next updates "Current
state" (it had fallen a day behind), and a theme spanning many issues gets a `topic:` label instead of an index issue, since every
issue has to close through a pull request.

**Closed here, with where each landed:**
- #109 (more footage): answered. NBA.com's play clips are off limits (terms + robots.txt), live video is copy-protected, older
  tracking logs skipped (owner: recent only). Video waits for legal footage.
- #111 (tracking stats): per-game tracking done (#114). Who-passes-to-whom moved to #139.
- #107 (who gets the ball): role re-split tested (#121), too small. Lineup shares moved to #140.
- #113 (matchup model): profiles built, styles tested for picks (#120). Keys to the game moved to #141, pruning old raw tracking
  to #142; new inputs come from the `topic: tracking` ideas.
- #123 (tracking index): replaced by the `topic: tracking` label.

---

## 2026-12-20: Creative with the numbers, tidy with the code

**Changed:** the working agreement's "simplest thing that works" is gone (owner's call). It read as "keep ideas small" and pushed
the tracking work toward the first narrow test, then toward calling a narrow "no" a general one. Now: be creative with what the data
can say (new measures, combinations, schemes, matchups, what's being abused), keep the code plain, and report a failed test as
exactly what it tested, with what's still open. Original analysis is now part of the vision. The tracking ideas are on #123.

---

## 2026-12-20: Who picks up a missing teammate's shots? Finishers, a little

**Question (#107):** when a teammate is out, props bump everyone left by the same share. Does tracking's ball-handling role (time
holding the ball per minute, earlier games only) say who really picks up his shots?

**Found:**
- Once the extra minutes are handed out, there's almost no per-minute bump left, and its size swings by period: projections ran
  high when someone was out in Oct-Feb 2025-26 and low after. So "how big" isn't stable.
- "Who" is: the players who hold the ball least (bigs, off-ball wings) beat their projection by about 5% more than ball-handlers,
  per 10% of team usage missing, in both halves. The offense keeps running; the open shots go to finishers, not to the next
  ball-handler. My first guess (ball-handlers gain) was backwards.
- **But it's small.** Re-splitting projections by role (team total unchanged, learned on the earlier half, scored on the later
  8,488 player-games) moved the average miss by about a thousandth of a point. Right direction for every stat, none clear of noise.

**So:** props stay as they are. This tested one thing (re-splitting points by time on the ball when someone's out), and #120 one
other (team style averages for picking winners). Everything else tracking can say is still untested: rebounding, deflections,
assist and three projections, switching, what's being abused, schemes, sets (the list is #123).

---

## 2026-12-20: Matchup model, step 1: do team styles help pick winners? No

**Added:** `matchup.py` builds each team's tracking profile going into every game, from earlier games this season only: drives,
near-assists, the pass before the assist, paint touches and passes per 100 possessions, points per drive, and the same numbers
allowed on defense. For a game, each style becomes an edge: home offense against away defense, minus the reverse.
`predict.backtest` can now take extra inputs (`extra`, `features`); with the defaults nothing changes (track record identical).

**Tested:** the current picks against the picks plus each edge, walk-forward on the same 1,397 games (the two seasons with
tracking). None helped: every difference is noise (paired t under 1), and all of them together did slightly worse (67.4% right
vs. 67.9%).

**Why:** the edges do lean toward the winner (paint touches r = 0.27 with the margin, points per drive 0.22), but they're mostly a
picture of good teams: r ~0.5 with the season-strength gap the picks already use. Good teams get to the paint; the point margin
already says they're good.

**So:** team style averages stay out of the picks. Tracking's value is more likely in props (who gets the ball when someone's
out, #107), player-vs-player (`game_matchups`) and plain-English "why" for a game, which is where the matchup model goes next.

---

## 2026-12-20: Video lab off the menu

**Changed:** Video lab is no longer in the sidebar. Broadcast clips stay behind the scenes (owner's call): video tracking is for better
models and data, not something to watch in the app. The page still opens at `?page=video`, to check the tracker's work.

---

## 2026-12-20: Who guarded whom, every game

**Added:** a `game_matchups` table: for every game, each scorer against each player who guarded him, for how many possessions,
and what he did (points, shots, assists, turnovers, fouls drawn, switches). From the NBA's arena cameras. The old `matchups` table
only had season totals; this one is per game, so the matchup model (#113) can use only games before the one it predicts, and the app
can answer "how did X do against Y last time".

**Direction (owner):** video stays behind the scenes. Its job is better models and data, mostly this season and team vs. team / player
vs. player. Until there's footage, the NBA's own camera data (this table and `tracking`) is that data.

**Checked:** matchup points line up with box score points (correlation 0.995 this season, 0.996 last), and 98% of all points are
charged to a defender (the rest: points no one was guarding). Last season 1,230 of 1,230 games; this season 396 of 414, the rest are
Dec 18-19 (not published yet) plus two games NBA.com may never publish.

**What bit me:** `nba_api`'s parser for this endpoint crashes on games that aren't published yet, and its offense / defense labels
contradict its own data. Read the raw reply instead, and settled which side is the offense against the box score.

---

## 2026-12-20: Tracking stats (passes, touches, drives)

**Added:** a `tracking` table with the NBA's own camera-tracking numbers for every player in every game: passes made and caught,
assists and near-assists, touches (and where), time holding the ball, drives and what came of them. This is how the models will
learn how teams move the ball, and against whom. It replaces video for this: there's no free, legal source of this season's
footage (#109), but NBA.com publishes what its arena cameras measure.

**How:** one game day at a time (3 requests a day), so each row is one game and a backtest never sees later games. A day waits
until every game that day has tracking, or gives up after a week.

**Checked:** assists match the box scores exactly (21,739 of 21,739 this season). Every game has tracking except DEN @ IND on
Nov 7: NBA.com has none for it.

**What bit me:** NBA.com lists a traded player under his team *today*, even for games he played for his old team. Matching on
team dropped 233 player-games; matching on player + day (one game a day) and taking the team from the box score fixed it.

**Decided (owner):** the team-vs-team model that uses this gets a neutral name ("matchup model"). Raw tracking is kept for this
season and last, so every new version can be re-tested on the same games; older games keep only a summary.

---

## 2026-12-20: Video lab page

**Added:** the video work is in the app now: Learn > Video lab. Pick one of the 11 NBA clips and watch the broadcast with the 2D court under it,
next to its speed and spacing numbers from the tracker and from the hand-marked players. Three cards up top say how far to trust it:
players found 86%, spot on the court ~0.3 ft off, right player all along 52%.

**How:** the app never runs the video code. It reads finished files from `data/video/out/`: `score.json` (from `video.py score`),
`spacing.json` (new, saved by `spacing.py`) and each clip's `.mp4` (from `spacing.py draw`). Without them (the Mac), the page says so.

**What bit me:** `draw` wrote video with OpenCV's `mp4v` codec, which browsers won't play. It now writes H.264 through PyAV (already in the
video setup): plays in the app and on the iPhone, and the files went from 48-87 MB to 12-38 MB.

**More footage (#109):** NBA.com's per-play clips are out. Its terms only allow downloading "where the function is available" (no
button there) and its robots.txt tells automated tools to stay off `/stats/events`, the play video page. Live video is out too: broadcasts are
copy-protected. The live piece will come from the data feed instead (shot locations, #103).

---

## 2026-12-19: Spacing and movement from video

**Added:** `spacing.py` turns players' spots on the court into basketball: how much floor the offense covers, how far each player is from his nearest
teammate, how many are behind the three-point line, and how fast everyone moves. `spacing.py draw` puts it on the 2D court video.

**How much to trust it** (11 NBA clips, the same moments measured from the hand-marked players): floor covered is off by 39 square feet (a typical
offense covers about 490), the nearest teammate by 0.9 ft, players behind the line by 0.3. It names the right offense 98% of the time.
Average speed 4.5 mph, by hand 4.4. It reads slightly tight: about 27 square feet low on average.

**The limit:** it needs all five attackers, which it has for 23% of a clip (46% when people mark the players). Hidden players are filled in for up to
2 seconds; longer than that and the errors grew. Two games is far too little to say anything about a team: this shows that measuring works.

---

## 2026-12-19: Players on a 2D court

**Added:** `video.py` now works out where each player stands, in feet, and draws it on a 2D court under the clip. A small network (`court_net.py`,
taught on 850 labeled NBA frames) finds the court's fixed markings, and those pin down the whole floor.

**How good**
- On two matchups it never saw (206 frames): typically 0.33 ft off. The worst tenth of frames are off by 1.6 ft or more.
- On our 11 NBA clips, camera moving: couldn't read 0% to 10% of frames, depending on the clip.
- Right player number 51.9% of the time (40.4% in the picture alone), 69 mix-ups a clip (77), 11 numbers for 10 players. Team right 92%.
- With the hand-marked players, they average 4.4 mph and top out at 10 to 18 mph, in line with real NBA tracking.

**What didn't work:** following players only by their spot on the court, frame by frame (34%, 551 mix-ups). Short stretches from the picture,
joined up on the court, did.

**Still shaky:** telling teammates apart after they cross. Same jersey, so that needs the numbers on it. NBA courts only: FIBA and college lines differ.

---

## 2026-12-19: Did the last change help?

**Added:** `versions.py` grades each model against the version before it, on the same games, learning only from earlier ones. The Track record page
shows the table. `update.py` redoes it once a week, or right away when a model changes. Saved props projections now say which version made them.

**What it says:** all three changes helped, mostly by a little. Game picks: winners missed 33.5% -> 32.6% (2,571 games) from knowing who's out.
Props: points miss 4.836 -> 4.815. Win probability: last-minute Brier 0.0534 -> 0.0490 from knowing who has the ball.

**When a model changes:** bump its `MODEL_VERSION` and make "before" in `versions.py` the version being replaced.

---

## 2026-12-19: All-time page

**Added:** an All-time page (under Players): the career list for seven stats, which active players are about to pass someone and in about how many
games, and up to four careers side by side from any era. Player pages get a section with the same places. No new data: it uses `career_totals`.

**Checked:** totals match the known records (Abdul-Jabbar 38,387 points, Stockton 15,806 assists, Chamberlain 23,924 rebounds), and the place and
"needs this many to pass" were recounted the slow way for every active player in all seven stats: no differences.

---

## 2026-12-19: video, first test run: finding and following players

**Built:** `video.py`, separate from the app, with its own Python folder (`data/video/venv`). It finds every player in broadcast clips, then
follows each one from frame to frame. The player finder is ready-made (E-BARD's RF-DETR) and also knows referees, the ball and the hoop.

**Tested** on 30 real possessions where people had marked every player by hand (SportsMOT), 11 of them from two NBA games:

| | NBA | FIBA and college |
|---|---|---|
| Players found | 86% | 91% |
| Boxes that really were players | 95% | 96% |
| Time each player keeps the right number | 40% | 53% |
| Number mix-ups per clip | 77 | 47 |

**Reading it:** finding players works today, at 50+ frames a second on the home PC (live video is 25 to 30). Following them doesn't yet: when two
players cross, the numbers swap. Next: court positions (#39) and jersey colors, which a plain tracker doesn't use.

**Footage:** the clips are for non-commercial use and stay in `data/video/`. No frames go in the repo.

---

## 2026-12-19: win probability v2: who has the ball

**Added:** the model now knows who has the ball, worked out from the play-by-play (`winprob.possession`), and has a second clock that keeps
tightening through the last minute. Down 1 with the ball and down 1 without it are no longer the same.

**Tested** on five blocks of unseen games (all 2,870). Brier score, lower is better:

| | Before | After |
|---|---|---|
| Whole game | 0.1505 | 0.1503 |
| Last 5 minutes, within 8 points | 0.1278 | 0.1259 |
| Last minute, within 8 | 0.0767 | 0.0730 |
| Last 20 seconds, within 4 | 0.1018 | 0.0948 |

**Tried and left out:** timeouts left, team fouls and free throws still to come. None beat luck once the model knew who had the ball.

**Check:** right before a shot or turnover, the team the model says has the ball is the one that shot or lost it 98.4% of the time. The rest is
nearly all offensive fouls, which are logged just before their own turnover.

---

## 2026-12-19: Player pages: the headline first

**Changed:** a Player page now opens with four cards (points, rebounds / assists, true shooting, the team with and without him), one line on his
last 10 games, and the shot chart with zones. Everything else (all numbers and ranks, game log, play types, trends, matchups, on/off, contract,
season by season, the shareable card) is one click away in expanders, with the takeaway in the title where there is one. Nothing was removed.

This is the trial run for the other pages (#4).

---

## 2026-12-19: props: starters no longer projected a minute too high

**Fixed:** players projected for 28+ minutes were playing 1.2 fewer than projected. `projections.py` now learns a straight line from projected to
real minutes (`fit_minutes`) and moves every projection onto it. A 36-minute projection becomes about 34.6; a 12-minute one barely moves.

**Tested** on 23,489 later player-games, learned only on earlier ones: starters' minutes went from 1.17 too high to 0.10, and the average miss in
points from 4.831 to 4.810. Over/under chances stayed the same (points a hair better, the others a hair worse).

---

## 2026-12-19: research: lost leads

**Question:** when do 10-point leads get lost, and is it the bench? (`notebooks/lost_leads.ipynb`)

**Answer:** 47% are lost completely (Boston: 33%), mostly in the 2nd and 3rd quarters. Bench units lose 2.9 points per 100 possessions with a
lead, but they're nearly as weak in close games and only play about a sixth of those minutes.

---

## 2026-12-19: research: the starters' right corner

**Question:** is Boston's cold right corner a real weakness? (`notebooks/right_corner.ipynb`)

**Answer:** most likely not. The starters made 19 of 60 where their last two seasons say 22. The hot left corner (38 of 74, 31 expected) is the
stranger half. A small lean to the left is real: about 5 points, not 20.

---

## 2026-12-19: research: back-to-backs

**Question:** does the second night hurt? (`notebooks/back_to_backs.ipynb`)

**Answer:** yes, about 2.6 points a game (give or take 1) when the other team is rested, about the same at home and on the road. Each game is
compared with what the two teams' strength and home court say, because back-to-backs aren't spread evenly.

---

## 2026-12-19: research: Boston against good and bad teams

**Question:** does Boston struggle with good teams more than others do? (`notebooks/good_vs_bad_teams.ipynb`)

**Answer:** no. They win about 80% against bad teams and 58% to 68% against good ones, and the drop is about normal or smaller.

**Watch out:** an opponent is judged on its *other* games. Otherwise a blowout by Boston helps make it a "bad team".

---

## 2026-12-19: research: threes at home and on the road

**Question:** do teams shoot threes better at home? (`notebooks/home_road_threes.ipynb`)

**Answer:** yes, by 0.71 percentage points, worth about 0.8 points a game. On 214,226 threes that isn't luck. For one team in one season it's
mostly noise: 17 of 60 team-seasons shot worse at home.

---

## 2026-12-19: lineups no longer mix up teammates with the same last name

**The bug:** lineups looked players up by last name. With three Williamses in Oklahoma City, subs went to the wrong one, and lineups came
out with a number for a name, or with four or six players. The Lineups page, on/off numbers and recaps all had it.

**Why it was tricky:** NBA.com writes "Williams", "J. Williams" or "Jal. Williams" depending on who else is in that game. So the names are
now learned game by game, from the plays that also give the player's ID.

**Checked against official minutes,** every player in every game:

| Season | Plays without exactly five players | Player-games off by 3+ minutes |
|---|---|---|
| 2024-25 | 73,289 to 8,989 | 1,265 to 108 |
| 2025-26 | 48,141 to 3,310 | 833 to 54 |
| 2026-27 | 5,790 to 1,224 | 94 to 26 |

What's left is mostly the known blind spot: a player who does nothing for a whole quarter.

---

## 2026-12-19: scouting report: lineups and what each player does

**Built:** the scouting report shows the opponent's most used lineups and the three plays each main player finishes most. The downloadable
report has both.

**Trades:** play types and lineups are stored under the team a player was on at the time. This season the report goes by today's rosters:
lineups with a traded player are left out, and a new arrival brings his numbers along. Past seasons show the team as it was.

---

## 2026-12-19: real tiebreakers and the new draft lottery

**Built:** the season outlook breaks ties like the NBA does instead of flipping a coin, and the Playoff race page shows draft lottery odds.

**Tiebreakers:** head-to-head, division winner, division record, conference record, starting over whenever a bigger tie is partly broken.
Checked on the real final standings of nine seasons: 268 of 270 seeds right, 41 of 42 ties. The miss (Boston and Milwaukee, 2022) needed
the record against playoff teams, which the simulation leaves out.

**Lottery:** the rules changed for the 2027 draft: 16 teams, all 16 picks drawn, 2 balls for the three worst records, 3 for the other
teams outside the play-in, 2 for seeds 9 and 10, 1 for losing the 7/8 game. The draw matches the NBA's published odds. Rules from before
2027 aren't built, so past seasons don't show a lottery.

---

## 2026-12-19: shot heat map

**Built:** Shots, Player pages and Defense can switch from dots to a heat map. A bigger hexagon means more shots from that spot. Green
means better shooting than the league from that zone, red worse (flipped on Defense).

**Small samples:** my first version colored each hexagon by itself, and it was confetti: one made shot glowed green. Now each spot
blends in the shots around it plus 15 average ones, so only real hot and cold areas stand out. Hovering shows the real makes and attempts.

---

## 2026-12-19: league ranks on more numbers

**Built:** player pages show where each per-game and shooting number ranks in the league, and Defense shows where the team ranks at
limiting opponents' shooting. This replaces the single eFG% percentile on player pages.

**Who gets ranked:** players in 70% of their team's games, the NBA's own rule. My first cutoff (half the games) put two players in the
top 10 that NBA.com leaves out. Shooting ranks also need 5 shots a game, or 2 threes a game for 3P%.

**Check:** scoring ranks match NBA.com's leaders for every player in all three seasons (737 of 737). Defense numbers match the shot log.

---

## 2026-12-19: faster pages

**Fixed:** every page opens two to four times faster after a fresh start or an update. Same numbers. (Going back to a page was already quick.)

| Page | Before | After |
|---|---|---|
| Home | 11.0s | 4.6s |
| Games & picks | 10.2s | 4.6s |
| Playoff race | 10.8s | 4.7s |
| Track record | 10.9s | 5.7s |
| Overview | 12.5s | 5.8s |
| Awards | 6.0s | 2.9s |
| Props | 5.0s | 2.0s |
| Lineups | 5.5s | 2.0s |
| Player pages | 6.0s | 2.3s |
| Glossary | 3.8s | 1.2s |

**What was slow:** not what the issue guessed. Season lookups used `LIKE '00226%'`, which can't use the index, so every page read all
510,000 shots twice. `BETWEEN` fixes it. Every page also loaded the matchups table that only Schemes uses. Past absences, the lineup
rebuild and the season simulation were slow loops, rewritten to give the same answers.

**Why not save results ahead of time:** faster code can't go stale, and it was enough.

**Check:** old and new code side by side: lineups for every team and season (2.9 million rows), absences, simulations, and
everything all 22 pages show.

---

## 2026-12-19: transactions

**Built:** a Transactions page (League): trades as cards showing who got what, signings and cuts, and every player's numbers before and
after he changed teams. New file `moves.py`, new table `transactions`: 10,175 moves since July 2015, in one request to NBA.com.

**Before and after:** his last 30 games before the move against his first 30 after. Under 10 games on either side is marked as a small
sample and listed last.

**Check:** `python moves.py` looks for every time a player turned up on a new team in the box scores: 433 of 439 have a move that explains
it. The file skips some training camp deals. Counting contract conversions as arrivals found 12 of the 18 that were missing at first.

**Can't do:** say which draft picks were traded. The file only says "draft consideration", so the mock draft (issue 77) needs another source.

---

## 2026-12-19: draft prospects, part two: college stats

**Built:** the Prospects view now shows each player's college season: points, rebounds, assists, minutes, threes, true shooting. From
CollegeBasketballData (free key, 1,000 requests a month; we use one per run). New table `prospect_stats`.

**Matching:** the two sources spell names differently. Same school and same name first, then a near-identical name at that school, then a
two-name nickname list (Jojo is Joseph Tugler, Juni is John Mobley). If it still isn't sure, the row stays blank.

**Honest numbers:** 3P% needs 20 attempts, and the page says college schedules aren't equal. Overseas players have no stats.

**Check:** points add up from made shots for all 10,050 college players in the source, and my true shooting matches theirs.

---

## 2026-12-19: draft prospects, part one

**Built:** a Prospects view on the Draft page: the top 60 for the next draft, next to what past picks in that spot became. New file
`prospects.py`, new table `prospects`.

**Picking a source:** most draft sites ban automated collection or block it in robots.txt. Ultimate Big Board offers a CSV download that
combines 19 mock drafts and boards, and only asks for credit. Checked and rejected: NBADraft.net, The Draft Model, Barttorvik, Tankathon.

**What bit me:** their board lists three players twice under two spellings (7 and 11 are the same Arizona player). My first
rule (names that look alike at one school) also merged Jalen and Jaylin Williams, two real teammates. Now the first name has to match and the
last name nearly match, or the last name match and one first name be short for the other.

**Next:** college stats from CollegeBasketballData, which needs a free key (issue 72 stays open for it).

---

## 2026-12-19: what a draft pick is worth

**Built:** a second view on the Draft page: the value of every pick, how often each range turns into a star or a starter, and the biggest
steals and misses. New file `draft_value.py`, new table `season_totals` (31 seasons, pulled once, then one request a run).

**How others do it:** read five studies first. Most judge players on their first four seasons (the rookie deal), by production above a
replacement player, and compare everything to the first pick. So that's what this does, with the Game Score the app already uses.

**What I tested:**
- The first idea was career minutes. It failed: team minutes don't track wins (r = 0.11). Game Score does (0.78, 60 team seasons).
- The curve gives picks 5, 10 and 30 a value of 61, 45 and 18. A Win Shares study of 1977-2005 drafts gives 62, 45 and 19.
- The first four seasons track the rest of a career at r = 0.79 (minutes 0.65, points 0.73).

**What it says:** 63% of first picks had a star season within four years, 31% of picks 2 to 5, 4% of picks 15 to 30, 1% of second-rounders.

**Left out:** pay. Late first-rounders are cheap, so they're a better deal than this chart shows.

---

## 2026-12-19: draft history

**Built:** a Draft page: every pick since 1947, by year or by team, with career numbers. Two new tables, `draft` and `career_totals`, one
request each per run. The big draft issue (32) is now three: this one (70), what a pick is worth (71), and prospects (72).

**Checked:** career totals match our own box scores for all 269 players whose whole career we have. Pick numbers match the player list for
all 1,905 players drafted since 1990 who are on it.

**What bit me:** picking "All years" jumped back to 2026. Streamlit reads an option of `None` as "nothing picked".

**Watch out:** `nba_api` says the career totals function is going away. It works today. If it stops, the old totals stay and the log says FAILED.

---

## 2026-12-19: the same fix for the schedule, players and season stats

**Fixed:** the other steps that delete old rows before writing new ones (schedule, players, player roles, play types, matchups) now do
both together or not at all, like the salaries (issue 67).

**What bit me:** the players table was dropped and remade, and undoing a drop doesn't work here: pandas saves right after it makes a
table, before any rows go in. So the table is emptied instead of dropped.

**Tested:** `update_test.py` now breaks all six tables before and during the write. With the old code, 14 of those checks failed.

---

## 2026-12-19: a failed save no longer wipes the salaries

**Fixed:** the salaries step deleted the old rows, then wrote the new ones. If it failed in between, the next step to save made the
delete permanent. Now the two happen together or not at all (issue 62).

**Tested:** new `update_test.py` runs the real step on a temporary database with made-up salaries, and breaks it before and during the
write. The "before" case lost every row with the old code. The "during" case was already safe: pandas undoes a failed write itself.

**Left for later:** the schedule, players and season stats steps have the same weakness (issue 67).

---

## 2026-12-19: reading less, and a helper for GitHub

**Built:** `context_mcp.py`, a small MCP server that Claude and Codex both use. Four read-only tools: outline a file, show one function or
page, find text, show what changed. It only serves files git tracks or would track, so never `.env` or `data/`.

**Does it save anything?**
- Five typical lookups: 97% less text than whole files, but only 17% less than searching and reading a few lines, which is
  how it was mostly done already.
- The same Codex review, two runs each way: about half the text read (33,000 characters instead of 64,000). Total tokens barely
  moved (72,800 instead of 77,500, within the noise), because it took more steps and every step sends the conversation again.
- Both runs with the tools found the real bug from this morning (issue 62). Neither run without them did. Two runs each is a lead, not proof.

**Codex still gets things wrong:** three of the four runs said the question box could reach salaries through a view. Tested: it can't.

**GitHub helper:** `.claude/agents/github-check.md` does every GitHub lookup on Sonnet at medium effort, read-only. Between issues it looks for
new ones Claude didn't open. Everything uses one account, so issues Claude opens now carry a `by: claude` label.

---

## 2026-12-19: a second opinion from Codex

**Built:** `codex_review.py`. Claude does the work and asks OpenAI's Codex to review risky changes, on the free ChatGPT plan. Both
sides are saved to a chat file on the computer. Two rounds at most, then a person decides.

**Keeping it locked in:** Codex gets a copy of the project without `.env` or `data/`, and a sandbox that can't read anything
else, write, or go online. The script tests that lock before every message and sends nothing if it fails.

**What bit me:** the first review came back "I can't access the files". Windows had handed over the short folder name
(`COMPUT~1`), which PowerShell can't open inside the sandbox. The lock test missed it because it used a different shell. Now it
uses the same one as Codex.

**The trial:** it reviewed the salaries change. One real bug (a failed save can wipe the old salaries), two claims that testing
proved wrong, and one non-problem. In round two it took back both wrong claims and improved the planned fix. Worth keeping for risky
changes, as long as every claim is tested.

**Free plan:** one small model (GPT-6 Luna), and an allowance that resets about every 30 days. Not tried on the Mac yet.

---

## 2026-12-19: salaries and contracts

**Built:** a Salaries page (every payroll against the cap, tax and aprons, room under the cap, every player's contract) and a
contract row on player pages. New file `contracts.py`, new table `contracts`, pulled once a week.

**The source:** Basketball-Reference. Its rules allow slow automated use with credit, but not giving its data to an AI or
building a replacement for it. So the question box is blocked from the table, and a public release would need permission.

**What bit me:** the plan was one request, because one page lists every contract. But 9 of 30 payrolls came out too high, one by
$22.5M. When two teams pay the same player, that page shows the combined amount on both rows. The 30 team pages split it right.

**Checked:** all 30 teams add up to their page's own total, in every season listed. 29 of 30 also match the site's summary
page (it has Dallas $1M higher than its own Dallas page). All 461 players matched to NBA.com. A broken page, a wrong total or the
site going down halfway all leave the old data alone.

**Not covered:** 74 of 499 players used this season have no contract listed. Real cap space (it needs cap holds), past seasons.

---

## 2026-12-19: security check, and a shorter CLAUDE.md

**Security, fixed:**
- If a sportsbook lines request failed, the error message included the Odds API key, and `daily.py` saves those messages to
  its log. The key is now left out. No key was found in the logs or in the git history.
- The question box could build one giant value (900 MB in a test) and eat the memory. Values are now capped at 1 MB.

**Security, checked and fine:** the app only answers to this computer, Tailscale only shares it with the owner's own devices,
files outside `static/` can't be opened through the app, the question box can't read files, and none of the 119 packages has a
known security problem. GitHub's alerts for vulnerable packages are now on.

**CLAUDE.md:** 221 lines down to 199. Long instruction files get followed less closely, so rules that only matter for one area
moved to `.claude/rules/`, where they load by themselves when a matching file is opened. Rules that always apply stayed. Added
four: think before coding, simplest thing that works, small focused changes, decide what "done" looks like. A script compared
old and new: 221 of 226 statements are word for word the same, the other five were reworded on purpose.

---

## 2026-12-19: award races

**Built:** an Awards page with five races (MVP, Defensive Player, Rookie, Sixth Man, Most Improved) and a 65-game rule tracker
that shows how many more games each star can miss. Two new tables: `players` (rookie seasons, draft) and
`player_roles` (games started).

**How it ranks:** one short formula per award, written out on the page. Against the real votes from 2024-25 and 2025-26, the
winner came out first in 7 of 9 races and in the top 3 in all nine. The two misses: Evan Mobley (3rd for Defensive Player in
2024-25) and Cooper Flagg (2nd for Rookie in 2025-26, a close vote). The formulas were chosen with those votes in view, so
this season is the real test.

**Checked:** starts add up to exactly 10 per game in all three seasons. The 65-game count matches what happened in 2025-26:
Dončić and Cunningham one or two short (the league let them in), Edwards short (denied), Wembanyama on exactly 65 thanks to the
Cup final.

**Left for later:** all-time comparisons (the other half of the issue).

---

## 2026-12-19: updates reach a copy that's already running

**Fixed:** after a `git pull`, the phone's copy showed `module 'ui' has no attribute 'ask_columns'`. It had been running since
before the update, with the old `ui.py` in memory. Streamlit only watches for changed files while a page is open.

`app.py` now checks the project's files on every page load and reloads them if any changed. No restart needed after a
pull. Reproduced the error with a separate copy that was open during an update, then confirmed the fix clears it.

---

## 2026-12-19: ask a question in plain English

**Built:** an "Ask a question" page. A free AI model runs on the home PC through Ollama, so it costs nothing and questions
don't leave the computer. iPhone access also got its real test: it works on the phone.

**How it avoids making things up**
- The model never answers from memory. It writes a database lookup, and the number comes from the database.
- It sees simple tables (`views()` in `ask.py`), not NBA.com's raw ones.
- `check()` catches lookups that run but give a wrong number, like averaging a whole season when asked for the last 10
  games, and sends the model back to fix them. It also insists on a fair sample for shooting leaders.
- Its sentence is dropped if it has a number or a player that isn't in the result.
- The connection can only read.

**Tested:** 64 questions with hand-written answers. `qwen3.5:9b` got 56 right, and 17 of 18 on questions written after the
instructions were final. Usually 3 seconds. 3 of its 8 misses said "I couldn't find that", 5 were wrong answers.
`qwen2.5-coder:7b` was close (57, and 16 of 18) and faster, but gave 6 wrong answers. `qwen3.5:4b` was well behind.

**Weak spots:** who guarded whom (it mixes up the two players), attempts vs. makes, and comparing two seasons.

---

## 2026-12-19: NBA Lab on an iPhone

**Decided:** no paid services. So the phone gets this same app through a home screen icon and Tailscale (free), not a
separate mobile app. The question box will use a free AI model running on the home PC instead of a paid one.

**Built**
- `phone.py` runs a copy of the app for the phone, and `setup_windows.ps1 -Phone` starts it at every login.
- The app still only answers to its own computer. `tailscale serve` passes it to devices on the same Tailscale account, so
  nothing opens on the Wi-Fi or the internet.
- Plain http on purpose: Tailscale already encrypts the traffic, and an https certificate would put the computer's
  name on a public list.
- A home screen icon, and no Safari bars when it's opened from there.

**Tested with a stand-in for Tailscale:** the app loads under a Tailscale name in an iPhone-sized browser, another
website's connection is refused, and the Wi-Fi address is refused. The real iPhone is still to do.

**Didn't need:** the private data service (#42). The phone shows the app itself, so it reads the same database.

---

## 2026-12-19: League pages, team pages, and phones

**Why:** the sidebar had a team picker right under a team search, and the picked team leaked into pages about the
whole league (a "Boston Celtics" banner on Props).

**Changed**
- The menu is now **League / Teams / Players / Learn**. The team picker and the clutch switch sit on the team pages.
  The app remembers the team while you move around, and a link to a team page opens on that team.
- **Home is about the league:** it leads with the game of the night (two good teams, close to even).
- Games & picks and Fantasy can be narrowed to one team. Playoff race has its own picker for the charts.
- League pages no longer load a team's play-by-play.

**Phones (#6):** stat boxes sit two across, charts use the full width, courts have no empty space around them,
swiping over a chart scrolls the page, and the menu closes after a tap.

**New**
- **Overview:** season Four Factors with ranks on both ends, and a luck check (#5).
- **Roster:** games missed, and the team's record and margin with and without each player (#34). It can't see someone who's
  been out since opening night.

**What the luck test said:** over 60 half-seasons, luck in the first half had nothing to do with luck in the second
(correlation 0.02). But expected record didn't predict the second half better than plain record (0.74 vs. 0.76), so the
app doesn't claim it does.

**What bit me:** the script that closes the phone menu looked for a marker Streamlit doesn't have. A test that
tapped through the menu on a phone-sized screen caught it.

---

## 2026-12-19: Desktop window, daily updates, search, fantasy

**Decided:** the homelab box will run Windows, and the Mac doesn't need to share its database. Until the box is
set up, the home PC does the daily update. The homelab isn't urgent: the desktop app never needed it.

**Built**
- **Desktop window** (`desktop.py`): NBA Lab in its own window with an icon. Streamlit runs hidden behind it and stops
  when the window closes. First load takes about 15 seconds.
- **Daily update** (`daily.py`, `setup_windows.ps1`): Windows runs it at 10:00, or at the next login if the PC was off.
  Logs in `data/logs/`. An open app notices and reloads the numbers.
- **One update at a time:** the daily run, the app's button and a run by hand now share a lock.
- **Search** in the sidebar: any player or team, from any page.
- **Fantasy page:** rankings (Standard, ESPN, DraftKings, your own league, 9 categories), risers, 7-day schedule.

**Tested:** Standard fantasy points match NBA.com's for every box score this season. Projecting a player's next week, the
best mix was 30% last 5 games and 70% season average in both full seasons (miss 5.82 and 5.92 points a game,
vs. 5.97 and 6.06 for the season average alone). So hot streaks matter a little. This season so far says 10%, on
far fewer games.

**What bit me:** the window's code ran before the window existed, so setting the icon crashed and it hung on the
loading screen. It now waits for the window, and a failed icon can't stop the app.

**Not done:** a real `.exe` that works without Python installed. ESPN and DraftKings scoring came from articles, some
of them old, so the app says to check your league.

---

## 2026-12-19: Visual overhaul phases 2-4, and three seasons on the PC

**Backfill checked:** 2024-25 and 2025-26 are complete on the PC. 1,230 games each, 82 per team, no duplicates,
play-by-play and shots for every game, final scores match, player points add up to team points. (One 2025-26
team-game is off by a single missed shot between NBA.com's shot chart and box score.)

**Built, from the approved mockups**
- **Home:** your team's next game (win chance, spread, 1 seed odds), "What are you here for?", a card per game with
  a win bar and injuries. It now uses the same model as Games & picks (it had an older one that ignored injuries
  and rest, so the two pages could disagree). The mockup's Fantasy card waits for the fantasy page; Playoff race has its spot.
- **Props:** stat buttons, and a row per player: grey tick = the line, blue dot = our projection, both chances, the gap.
- **Overview:** headline cards: record, net rating, projected finish, playoff odds.
- **Deeper pages:** table colors made for dark, plain column names, short zone names. Box scores print shooting as
  7-16 so +/- fits; zone tables put "vs League" where it can be seen; numbers on player cards aren't cut off.
- New file `ui.py` holds the look, so `app.py` stays about the basketball.

**Fixed**
- Overview crashed for finished seasons (it averaged the strength of zero remaining games).
- The first predictions load had grown with three seasons of data. Almost all of it was `availability.past_absences`
  looping over every game: 12.7 s, now 1.7 s. Same 6,005 absences, same predictions.

**What three seasons say about the model:** 67.4% of winners on 2,571 test games, vs. 54.0% for always picking the
home team. By season: 67.5%, 68.6%, and 63.3% so far in 2026-27. The old 61.3% came from only 150 games.

**Learned:** old seasons are a different case (nothing upcoming), so test them too.

---

## 2026-12-19: The roadmap moved to GitHub issues

**Why:** one long checklist was hard to keep true. Some items were listed twice, and some were
done but never checked off.
**What changed**
- Every open item in `ROADMAP.md` is now a GitHub issue with `type:` and `area:` labels.
  Duplicates were merged. Parking lot ideas are labeled `idea`.
- New way of working: branch, pull request with `Closes #N`, merge closes the issue.
- `ROADMAP.md` is gone. Its rules and big-picture view moved to `CLAUDE.md` ("Working agreement"
  and "Project scope"). Finished items didn't become issues: they're in this devlog, and the
  old file is in the Git history.

---

## 2026-12-18: Bug fix: games saved while still being played

**Symptom:** Game recaps opened on a game called "nan" with a "needs play-by-play" message.
**Cause (a real data bug):** `update.py` ran at 9:40 PM while tonight's games were on. NBA.com
lists in-progress games (no W/L yet, partial stats: Boston had 40 points), and the collector
saved them. Because it only adds what's new, those half-finished box scores would have stayed
forever, and partial play-by-play too. 12 games were affected.
**Fix**
- `update.py` only saves finished games (W/L filled in) for team and player box scores, so
  play-by-play is only pulled for finished games too.
- `repair_unfinished()` runs at the start of every update: any game saved unfinished gets
  deleted from every table so that run re-collects it complete.
- Every read in the app and models filters `WL IS NOT NULL`, so a bad row can't show up anyway.
**Lesson:** "only add what's new" needs "only add what's final."

---

## 2026-12-18: Bug fix: Game recaps crash after switching teams

`IndexError: single positional indexer is out-of-bounds` on Game recaps. The game dropdown kept
a game picked for the previous team, which isn't in the new team's list, so the lookup came back
empty. Fix: the dropdown is keyed by team + season, and the lookup falls back to the latest game
if it ever comes back empty. Same guard added to the Props player picker.

---

## 2026-12-18: Faster Props, line fix, honest lineups, auto-tuning

- **Props opened slowly (~15 s).** Two causes: it re-ran the season-long props test every time,
  and the upcoming projections processed every season of history. Now `update.py` saves the test
  results in `props_model.json` and the app just reads them, and projections only load the latest
  season. Props opens in a few seconds.
- **Check a line kept the old number** when switching player or stat (26.5 points carried over to
  rebounds). The line box is now keyed by player + stat, so it resets to the right default.
- **Lineups: a +90 "best lineup".** Tiny samples. The slider is gone; lineups are filtered with
  Regulars / Some minutes / Everything buttons and sorted by an **adjusted** net rating
  (net x poss / (poss + 150)), which pulls low-minute lineups toward 0. Boston's top lineup is now
  George / Queta / Tatum / Walsh / White: +23.9 raw, +11.9 adjusted over 70 minutes.
- **Auto-tuning:** `predict.calibration_fit` learns from the live record how to correct the win
  chances (Platt scaling, pulled toward "change nothing"). Switches itself on at 200 graded live
  games, re-fit every update. Picks now log both `P_RAW` and the tuned `P_HOME`, so tuning never
  learns from its own corrections. Track record shows the status in plain words.

---

## 2026-12-18: Overview and Game recaps: why, not just what

**Feedback:** the point-margin bar charts led both pages, and they're "last 5" bait: they show
what happened, never why. Picked from a list of replacements:

**Overview (team)**
- **Schedule:** how tough the schedule has been and what's left (opponents' average net
  rating, ranked "3rd toughest" / "easiest"), plus a schedule-adjusted net rating.
  Boston: easiest schedule so far, +8.4 raw → +6.7 adjusted.
- **Form:** rolling 10-game net rating line in the team's color, with the season average
  dotted. A trend here is real; one blowout doesn't move it much.
- **Who drives it:** team net rating with each regular on the floor vs. on the bench
  (`metrics.on_off_all`, one pass for the whole roster), dumbbell chart.
  Boston: Paul George +15.4 on / +1.8 off.
- Margin bar chart removed; game log moved into an expander.

**Game recaps**
- Win probability stays the default chart; **plays that decided it** lists the 3 biggest swings
  (quarter, clock, score, play, swing).
- **What decided it:** the Four Factors for both teams with who won each, plus a line on shot
  volume (offensive rebounds, turnovers).
- **Hot hand or good looks?** Points on field goals vs. points expected from where each team
  shot (league FG% by zone). Washington scored 95, expected 103: shot cold.

---

## 2026-12-18: Track record and Playoff race get their own pages

**Feedback:** Games & picks was still a wall: picks, the model grading itself, and the season
outlook all on one page. And switching pages kept you scrolled to the bottom.

**Done**
- **Games & picks** = just the games: day buttons, picks table, game breakdown, and one line
  on the track record with a "Full track record" button.
- **Track record** (new, under Learn): everything where the app grades itself. Game picks
  (test on past games, live record, "are the percentages honest?", recent picks ✅/❌, stats
  for the curious) and props (test vs. season average, vs. the books).
- **Playoff race** (new, under Today): the season outlook, both conferences, plus your team's
  win-total chart and outlook over time.
- Props: a one-line honest summary and a "Track record" button instead of the full report.
- Changing pages scrolls to the top (a tiny script; `st.components.v1.html` is deprecated but
  `st.html` can't reach the page scroll, so it stays for now).

---

## 2026-12-18: Friendlier controls

- Games & picks: the "Days ahead" slider is now day buttons (Tonight · Tomorrow · Sun Dec 20 ...).
  The table shows one day at a time, so the Date column is gone.
- Props: the "Min. projected minutes" slider is gone. Deep-bench players (under 15 projected
  minutes, mostly noise) are hidden by default; a "Show bench players" switch brings them back.

---

## 2026-12-18: Props open on your team's game

The sidebar team now drives Props: it opens on that team's next game (their players plus the
opponent's), with "All games" one click away for the whole slate. No game in the next couple
of days: shows every game and says why. The model-vs-books table and the injury report follow
the game you pick. Games & picks pins your team's game to the top of the table.

---

## 2026-12-18: Games & picks in plain words; app goal on the roadmap

**Feedback:** "61% picked the winner?" was confusing at the top of the page.
**Fix:** tonight's picks come first. Below them, "How much to trust these picks" says it in
words: right 61% in a test on 150 games already played (92 of 150), each picked using only
what the model knew before it; picking the home team every time gets 51%; margins miss by
about 11 points (sportsbook spreads miss by ~9-10). An "are the percentages honest?" table
with plain headers. Live record reads "55 of 95 right since ...". Brier scores and model weights
moved into a "For the stats-minded" expander.

**Roadmap:** Phase 7, ship it as an app (desktop + mobile, not a website): homelab first,
then a desktop app, then phone via a private connection to the homelab, and the licensing
questions to answer before it ever goes to other people.

---

## 2026-12-18: Visual overhaul, phase 1

**Why:** the app had grown to 14 tabs of tables and charts on a bright background: a lot to
look at, hard to find your way. Goal: easy on the eyes, and every kind of visitor (fan,
bettor, fantasy player, analyst) knows where to go.

**Mockup first:** a Design canvas with Home, My team and Props screens. Approved direction:
soft dark slate, off-white text, one calm blue, the selected team's color as a gentle tint.

**Built (phase 1, the frame around every page)**
- `.streamlit/config.toml` theme (dark slate #0f1318, cards #171d24, text #e9edf1, blue #6cb4ee),
  Deploy button hidden.
- Fonts: Inter for text, Space Grotesk for headings and big numbers. Metrics render as cards.
- **Grouped sidebar menu** replaces the tab strip: Today (Home, Games & picks, Props), My team
  (Overview, Game recaps, Shots, Lineups, Schemes, Scouting, Defense, Roster), Players (Player
  pages, Compare), Learn (Glossary). Only the open page runs now (tabs ran all 14 every time),
  so it's faster. The page is in the URL (`?page=props`), so refresh keeps your spot.
- Team-tinted header band on every page (`TEAM_COLORS`, picked to stay visible on dark).
- One Plotly template (`nbalab`) for every chart; court lines and card backgrounds recolored for dark.
- Tested: all 14 pages load with no errors; screenshots checked.

**Next:** phase 2 rebuilds Home like the mockup, then Props and the team overview.

---

## 2026-12-18: Learning from itself (foundation) + credit tracker

**Idea:** the app should check itself from today on: how did its picks actually do, and
eventually tune itself from that.

**Already true:** every model retrains on every new game each run. **Missing:** a frozen
record of what it predicted *before* games. Props projections were saved; game picks weren't.

**Built**
- `update.py` step `self-check`: saves the next two days of game picks (`predictions_log`,
  tagged with `predict.MODEL_VERSION`) and the full season outlook (`season_log`) every run.
- `predict.grade_live`: each game's last pick made on or before game day vs. the final score.
  Predictions tab: live accuracy, Brier, margin miss, live vs. simulated test, calibration table
  (shown after 30 games).
- Season outlook over time chart (playoff odds + projected wins), from `season_log`.
- Credits: every pull saves credits left (`api_usage`); sidebar shows credits left and daily pace.
  Optional `ODDS_DAILY_MAX` in `.env` caps the extra prop markets.

**Plan for fine-tuning (not built yet, on purpose):** ~200 graded games first (about 3 weeks).
Then recalibrate the win chances from live results and tune priors. Tuning on 30 games just
chases noise.

---

## 2026-12-18: Who's out, usage, more prop markets, season outlook

**Built**
- `availability.py`: finds every game a regular (5+ of the team's last 10, 15+ min) missed but
  came back from (skips trades and season-enders), values him by Game Score above replacement.
  Upcoming games use the injury report (Questionable = 30%).
- **Predictions v2:** new feature `missing_gap`. Walk-forward on 150 games: 61.3% winners (was 60.0%),
  Brier 0.230 (was 0.231). The data set the weight at about half the prior. Small sample, real direction.
  Upcoming picks now say "SAS without De'Aaron Fox, Keldon Johnson".
- **Props, teammates out:** the old 85% minutes rule was way too generous. Past games say the rotation
  picks up ~42% of missing minutes (stable in both halves of the season); the rest goes to deep bench.
  Minutes miss improved 4.86 → 4.70 on games with a regular out. The usage bump learned per stat is
  small (points +0.07, assists +0.05 per share of usage out): more minutes explain most of it so far.
- Fixed double counting: a player out for weeks is already in teammates' recent minutes, so only the
  "newly missing" share counts (share of the team's last 5 games he played).
- **More prop markets:** rebounds, assists, threes, limited by a daily credit budget (credits left minus a
  25 reserve, divided by days left in the month), earliest games first. Lines skip if pulled in the last
  3 hours, so the app's refresh button can't burn credits.
- **Season outlook** (`season.py` + Predictions tab): 10,000 simulated seasons with the pregame model,
  each redrawing team strength by its uncertainty; play-in simulated. Projected record, 80% win range,
  playoff / top-6 / play-in / 1-seed odds, win-total chart for the selected team. ~2 seconds.
- Glossary: Game Score, players out, usage, season outlook, play-in.

**Correction:** I first said extra prop markets would cost ~30 more credits a month. It's ~30 more a *day*
(3 markets x ~10 games). Hence the budget.

**Learned**
- Test the obvious rule before trusting it: "85% of minutes go to the rotation" sounded right and was
  double the real number.
- Fitting on the first half and checking on the second half keeps every number honest.

---

## 2026-12-18: ruff (formatter + linter) and a library-first rule

**Why:** advice to keep the code consistent and checked after every change, and to use
existing libraries instead of hand-rolling things. (A Rust rewrite was also suggested and
skipped: the data stack here is Python-native, and speed isn't the bottleneck.)

**Done**
- `ruff.toml`: line length 120, checks for real bugs (F), common gotchas (B), import order (I), style (E/W).
- `ruff format .` reformatted 12 files (no behavior change). `ruff check .` found 16 issues: unused
  variables/imports, an ambiguous `l` variable name, a `raise` without `from`. All fixed.
- CLAUDE.md working agreement: "use existing libraries" + "format and check after every change".
- Re-tested: all 14 tabs load with no errors, `projections.py` and `predict.py` give the same numbers.

---

## 2026-12-18: First live run of Phase 4.8, injury parser rebuilt

**First real run (PC):** box scores (8,798 lines, all 398 games), schedule, 167 points props
from 6 books + game lines from 9 (about 11 credits), 296 projections saved. Real box scores
gave the same track record as the rebuilt test data.

**What broke:** the injury report. Plain PDF text squashes spaces ("GoldenStateWarriors")
and wraps long reasons onto the lines above and below the player, so teams came out blank
and most reasons were empty.

**Fix:** `injuries.parse_pdf` reads word positions instead. x position -> column (from the
header on page 1), a line with a status is a player row, wrapped reason lines go to the
nearest row without its own reason, and a reason that runs over a page break joins the
last row of the page before. Checked on the real 7:45 PM report: 163 of 163 players, all
28 listed teams, no blank or broken reasons.

**Also fixed**
- Minutes boost when teammates sit is capped (+4 each, 38 max). Wembanyama was getting
  ~6 extra minutes and a 42.8-point projection.
- Model vs. lines now matches on player AND game day (teams on back-to-backs were showing twice).

**Noticed:** the model averages 1.6 points above the books' lines today, and its biggest
gaps are role changes it doesn't know about yet (a bench guy's line at 6.5 vs. a 2.7
projection). That's the "big gap = missing news" warning in action.

---

## 2026-12-18: Props, injuries and lines (Phase 4.8)

**Idea:** make NBA Lab useful for people looking at player props, in three steps:
projections, injury data, then sportsbook lines to test against.

**Research (where the data comes from)**
- **Injuries:** the NBA's official injury report. Teams must file it, the league posts it as a
  PDF every 15 minutes on game days. One PDF per run, read with `pdfplumber`.
- **Lines:** The Odds API. Free plan = 500 credits a month. Game lines for the slate cost 3
  credits; props cost 1 credit per market per game. Points props for a normal day ≈ 11 credits.
  Historical odds are paid only, so the history gets built by collecting every day.

**Built**
- `projections.py`: minutes (60% last 5, 40% season) x per-minute rate (70% season, 30% last
  10) x opponent allowed (softened) x pace x home. Over/under chances from the actual shape
  of past misses, not a bell curve.
- `injuries.py`: finds the newest report, parses the PDF, maps team names to codes.
  `python injuries.py` prints it.
- `odds.py`: pulls game lines + points props, removes the vig, takes the median across books.
  Stops pulling props when credits run low. Key lives in `.env`.
- `update.py`: three new steps for the current season: `injuries`, `lines` (skipped without a
  key), `props` (refreshes the model and saves projections to `projections_log`).
- **🎲 Props tab:** projections table, model vs. sportsbook lines, check any line (chance of the
  over, hit rates, last-20 chart, context), injury report, track record, and a "vs. the market"
  scoreboard that fills in as lines and results pile up.
- Glossary: prop, line, vig, fair probability, gap, closing line, hit rate, injury report.

**Checked (2026-27, box scores rebuilt from play-by-play since the real ones aren't collected yet)**
- Walk-forward on 5,620 player-games. Average miss: points 4.7, rebounds 1.9, assists 1.4,
  threes 1.0. **Same as just using the season average** (within 0.01). Honest result.
- Over/under chances are well calibrated once the miss shape is used: "45% over" happened
  41-47% of the time.
- First try used a bell curve and overrated the over every time. Stat lines are lopsided:
  the median game is ~6% below the average for points, ~17% below for threes.
- Injuries: a fake "Tatum out" shared 85% of his 37 minutes with teammates (~3.5 more each for starters).
- Odds: tested with mocked API responses. Injury parser: tested on sample text. Both need a
  live check on the PC.

**Learned**
- Beating a season average is hard; the value is in the context it misses (injuries, minutes
  trends, opponent). The market is the real bar, and that needs weeks of saved lines.
- Grade against what was known *before* the game. That's why projections get saved every run.

---

## 2026-12-18: Predictions tab

**Idea:** a tab for people who want to predict outcomes: who wins upcoming games, by how
much, and why. Framed as analysis and fun, with the track record always visible.

**First, an honest check:** the in-game win probability model's tip-off number picked the
winner 64% of the time but its percentages were barely better than a coin flip (Brier
0.234). It was built for in-game situations, so predictions get their own model.

**Built**
- `predict.py`, the pregame model:
  - features: season strength gap, last-10 form gap, rest gap, back-to-back flags, home court
  - win chance (logistic regression) + projected margin (linear regression)
  - **priors:** every weight starts at a common-sense value and the data adjusts it. Without
    them, a few hundred games taught it that a back-to-back *helps* the home team.
  - walk-forward backtest: each week predicted using only earlier games
- **🔮 Predictions tab:** track record, upcoming games (pick, win chance, projected score,
  spread, notes like back-to-backs and hot streaks), a breakdown of what's driving any one
  prediction, team comparison, head-to-head, and recent picks marked ✅/❌.
- Glossary: win chance, projected score/spread, back-to-back, walk-forward test, prior.

**Checked (PC, 2026-27 only)**
- Walk-forward on 150 games: **60.0%** winners picked (always-home baseline: 51.3%),
  Brier 0.231, average margin miss 10.8 points. Last two weeks: 43 of 73.
- That's a real but modest edge. Expect it to sharpen with three seasons of history.
- Upcoming-games section tested with a made-up schedule; the real one arrives with the next
  `update.py`.

**Learned**
- A model can look accurate and still have bad percentages. Accuracy (right/wrong) and
  Brier (how good the percentages are) measure different things.
- Small data needs priors, or the model memorizes noise.

---

## 2026-12-18: Home tab, box scores, game logs

**Why:** the goal is to never need another site for a score, a box score or the standings.

**Built**
- `update.py` now also pulls:
  - `player_games`: every player's box score line for every game (one request per season)
  - `schedule`: the full season schedule, played and upcoming (one request per season)
- **🏠 Home tab** (first tab, league-wide):
  - latest results as score cards + the night's top performances
  - **up next** with pregame win chances from the win probability model
  - standings by conference: W-L, PCT, games back, net rating, last 10, streak
  - league leaders (points, rebounds, assists, steals, blocks, threes) + most efficient scorers
- **Game tab:** full box score for both teams.
- **Player page:** per-game averages (minutes, points, rebounds, assists, stocks, true
  shooting) and a full game log.
- **Roster tab:** per-game table for the whole team.
- **Glossary:** true shooting %, stocks.

**Checked**
- Standings, results and predictions tested on the PC's real 2026-27 data.
- Box scores, leaders and game logs tested on **simulated** box scores. The two new NBA.com
  requests haven't run for real yet: the next `python update.py` is their first real test.

**Learned**
- `GB` (games back) = ((leader's wins - your wins) + (your losses - leader's losses)) / 2.
- True shooting % = PTS / (2 x (FGA + 0.44 x FTA)). Counts free throws, unlike eFG%.

---

## 2026-12-18: Win probability v1

**Built**
- `winprob.py`: for every play, how likely is each team to win from here?
  - **Inputs:** home team's lead, seconds left, home court, and each team's pregame strength
    (average margin in earlier games, trusted less early in the season).
  - **Model:** logistic regression, fit with Newton's method in plain numpy (no new
    packages). The features are shaped so the model learns basketball sense: a lead counts
    more as time runs out (`lead / sqrt(minutes left + 1)`); home court and talent matter
    early and fade late.
  - `python winprob.py` trains on every game, tests on the newest 20% it never saw,
    prints accuracy, saves `data/winprob.json`. `update.py` now retrains it every run.
- App:
  - **Game tab:** win probability chart (toggle back to score margin), hover shows every
    play, plus the **biggest single swing** of the game.
  - **Recap:** comebacks and collapses now say how unlikely they were.
  - **Season tab:** best comebacks, worst collapses, most dramatic games.
  - **Glossary:** win probability, swing, drama, Brier score.

**Checked (PC, 2026-27 only: 398 games, 204,433 plays)**
- Tested on 80 games it never saw: **Brier score 0.158** (coin flip = 0.250).
- At halftime, the team it favored won **76.5%** of the time.
- Calibration is decent but a bit overconfident in the 60-90% range. More seasons should
  help: retrain on the Mac (3 seasons) or after the PC backfill.

**Found**
- Nov 11 at TOR: Boston's low point was a **14%** chance to win (down 22). Won 98-93.
- Nov 22 at GSW: Boston had a **90%** chance at their high point. Lost 87-88.
- Dec 16 vs WAS: biggest swing was a Tatum three in the 4th, **+51%**.

**Gotcha**
- Found a game where **both** rows say `DEN @ IND`. `MATCHUP` can't always tell home from
  away, so `winprob.is_home()` also treats a row ending in `@ <own team>` as home. The app
  uses it now too.
- Not modeled yet: who has the ball, timeouts, fouls to give. The last minute is roughest.

---

## 2026-12-18: Home PC, the bigger vision, CLAUDE.md

**Home PC (Windows)**
- Cloned with `git clone` (not "Download ZIP": a clone keeps the link to GitHub so it can
  push and pull). Created `.venv` with `py -m venv .venv`, installed `requirements.txt`.
  Everything installed cleanly on Windows, including Python 3.15 wheels.
- "Add Python to PATH" wasn't checked in the installer. Doesn't matter: the `py` launcher
  works without it, and inside an activated `.venv` plain `python` / `pip` work.
- Collecting 2026-27 from scratch with `update.py`. Past seasons: run overnight.
  (Windows has no `caffeinate`: set Sleep to Never, then
  `python update.py --season 2025-26; python update.py --season 2024-25`.)

**The vision got bigger**
- NBA Lab should become the one place to go for ball knowledge: user-friendly, visually
  appealing, accessible. Posting it is not the main goal; growing it is.
- Beyond the game: salaries, draft, fantasy, injuries, transactions, awards. New ROADMAP
  phases 4.6 (everyday use) and 4.7 (beyond the game).

**New: `CLAUDE.md`, the project brief**
- One file with the vision, principles, working agreement, machines, architecture, current
  state and known gotchas. Start of any session: "read CLAUDE.md, ROADMAP and DEVLOG."
- Named `CLAUDE.md` on purpose: Claude Code reads that file automatically when it opens a
  project, so it's ready for Phase 5.
- ROADMAP cleanup: checked off work that was already done (trends, recaps, scouting export,
  corner verdict, PC setup).

---

## 2026-12-18: Exports, recaps, glossary

**Built**
- **Exports:**
  - Every chart: the camera icon now downloads a **2x-resolution PNG** with a small
    "NBA Lab" credit line, named after the chart.
  - **Player card** (Player tab): one image with the shot chart, the headline numbers,
    eFG% percentile, and FG% by zone vs. league. Made to be posted.
  - **Scouting report download:** a self-contained HTML file (works offline) with ratings,
    keys to the game, shot chart, zones vs. league and top shooters. Print to PDF from the browser.
- **Game recap** (Game tab), written from the data:
  - final score, comeback or blown lead, lead changes, biggest run (and who had it)
  - leading scorers (rebuilt from the running "(N PTS)" totals in play-by-play)
  - stat of the night: the team stat furthest from its season average
  - best lineup stint
  - downloads as plain text
- **Glossary tab:** every stat in plain English, plus how to read numbers honestly.

**Checked**
- Player points rebuilt from play-by-play matched the official box score in **54 of 54**
  team-games.

**Found (from the recaps)**
- Nov 11 at TOR: Boston came back from down 22 and won 98-93, with a 16-0 run in the 2nd.
- Dec 14 vs WAS: 43 assists in a 31-point win, way above their 27 average.
- Nov 22 at GSW: lost 87-88 after leading by 11.

---

## 2026-12-18: Backfilled 2024-25, three seasons in

**Data**
- `python update.py --season 2024-25` ran clean in about 52 minutes, no failures:
  1,230 games (full season), 219,527 shots, 606,536 plays (every game),
  4,040 play type rows, 145,782 matchup rows (all 30 defenses).
- The database now holds three seasons (2024-25, 2025-26, 2026-27 so far):
  2,858 games, ~508,000 shots, ~1.43 million plays. About 420 MB, local only.
- Season picker and player season-by-season history now have real data behind them.

**Notes**
- Data doesn't update itself. Run `python update.py` (or the dashboard's button) before
  using it. Skipped days get caught up automatically.
- Each computer keeps its own database. To get it onto another machine, copy
  `data/nba.db` (USB / cloud drive; too big for GitHub) or rebuild with `update.py`.
- Automatic daily updates: planned for the homelab (one always-on box, one database).

---

## 2026-12-18: Backfilled 2025-26, locked the dashboard to this computer

**Data**
- `python update.py --season 2025-26` ran clean in about 34 minutes, no failures:
  1,230 games (the full season), 219,160 shots, 621,881 plays (every game),
  4,024 play type rows, 151,961 matchup rows (all 30 defenses).
- Database is now about 240 MB with two seasons. Still local only, never on GitHub.
- Next: `--season 2024-25`.

**Security check**
- No secrets in the repo: the GitHub token lives in the Mac's Keychain, and `.gitignore`
  blocks `.env`, `.streamlit/secrets.toml`, `.venv` and `data/`.
- Fixed: Streamlit was reachable by anyone on the same Wi-Fi (its "Network URL").
  `.streamlit/config.toml` now limits it to `localhost` and turns off usage stats.
- Commit emails are public. GitHub's "keep my email private" + a noreply address hides it.

---

## 2026-12-18: Renamed to nba-analytics

**Why:** it covers all 30 teams now, so "celtics-analytics" undersold it.

**Changed**
- Repo: `celtics-analytics` → `nba-analytics`. Dashboard: Celtics Lab → **NBA Lab** (🏀).
- Boston is still the default team (`DEFAULT_TEAM` in `app.py`), and the notebooks stay as
  Celtics case studies.
- New `docs/DATA.md`: a data dictionary for every table in the database.

**Data status (2026-27)**
- First league-wide collector run worked: 398 games, 69,663 shots, 204,433 plays
  (every game, every team), 2,619 play type rows, 62,410 matchup rows (all 30 defenses).
- No past seasons yet. Next: `python update.py --season 2025-26`.

**Renaming steps (for future reference)**
1. GitHub: repo Settings > General > Repository name. GitHub redirects the old URL.
2. Local: `git remote set-url origin https://github.com/dlj135/nba-analytics.git`
3. Move the folder, then rebuild `.venv` (a venv remembers the folder it was made in,
   so a moved one breaks).

---

## 2026-12-18: League-wide, history, player pages

**Goal:** stop being a Celtics-only tool. Any team, any season, any player.

**Built**
- `update.py`:
  - play-by-play and matchups for **all 30 teams** now (matchups: one request per defending team)
  - `--season 2025-26` to backfill past seasons, `--skip-pbp` for a fast version
  - play types / matchups swap out just that season's rows, so seasons stack up
  - database **indexes** (like a book's index) so finding one team's shots stays instant
- `db.py`: loads only what a page needs (one team, one season, one player) instead of everything.
- `metrics.py`: on/off ratings for any player.
- `app.py`:
  - **Season + Team pickers** in the sidebar. Every tab follows them.
  - **🔎 Player page** for anyone in the league: shot chart, zones vs. league, eFG% percentile
    (vs. players with 150+ shots), rolling trends, play types, who guards him and who he guards,
    on/off for his team, and season-by-season history once past seasons are pulled.
  - **Compare** works for any two players in the league now.
  - Defense tab colors flipped: green = opponents shooting worse than usual.
- Notebooks now filter to Celtics 2026-27 explicitly, since the tables hold everyone.

**Found**
- Tatum: 486 shots, 50.3% eFG, 24th percentile among high-volume shooters. On/off is basically
  even (+8.4 on, +8.3 off). Biggest workload: pick-and-roll ball handler (0.92 PPP) and
  isolation (0.85).

**Gotcha**
- The shots table used to be Celtics-only, so old notebook queries like `SELECT * FROM shots`
  would suddenly pull the whole league. Anything reading the database has to say which team
  and season it wants now.

---

## 2026-12-18: Clutch, compare, trends, scouting

**First full collector run with everything:** 69,663 shots (all 30 teams), 2,619 play type
rows, 4,377 matchup rows. Every step worked first try.

**Built**
- **Clutch switch** in the sidebar (last 5 minutes of the 4th/OT, within 5). Flips Shot Chart,
  Lineups (clutch-only net ratings), Players and Compare. Boston: 14 clutch games, 94 shots.
- **Compare tab:** two players side by side: shooting, shot diet, assisted %, shot charts,
  zone by zone, and how they get their points by play type.
- **Trends** in the Players tab: rolling 10-game eFG%, 3P% and shot volume vs. the team.
- **Scouting tab:** pick any opponent and get ratings with NBA ranks (offense, defense, net,
  pace), past results vs. Boston, auto-written **keys to the game** from play types, the
  **biggest danger**, their shot chart vs. league, and who takes their shots. Plus a full
  league table.

**Found**
- Spurs are #1 in net rating (+9.2). Boston is #4 (+8.4): #8 offense, #2 defense.
- Boston's defense is 97th percentile against spot-ups and transition.
- Boston's putbacks are 3rd percentile. Isolation is 21st.

**Gotcha**
- NBA.com writes the roll man play type as "PRRollMan" in the data but "PRRollman" in the
  request. Play type names are now matched ignoring capital letters.

---

## 2026-12-18: Dashboard v2, toward schemes

**Goal:** get from "what happened" to "how they play": actions, matchups, switching, and
how Boston stacks up against a specific opponent.

**Built**
- `update.py` now also pulls:
  - shots for **all 30 teams** (league averages + opponents' shots against Boston)
  - **Synergy play types** for every team, offense and defense, plus every player's offense
  - **matchups**: who guarded whom, both directions
  - each step fails on its own without killing the whole run
- `metrics.py`: possessions (FGA - OREB + TOV + 0.44 x FTA), offensive/defensive/net rating
  per lineup, score flow per game. Checked: lineup points and +/- add up exactly to the box
  scores (3,039 points, +252).
- `app.py` new tabs:
  - **Game:** lead/deficit over the whole game, shots for both teams, lineup +/- that night
  - **Lineups:** net rating leaderboard with a minimum-minutes slider (on/off explorer kept)
  - **Schemes:** play type frequency + points per possession vs league, offense and defense;
    matchup preview vs any opponent with an "edge" per action; who runs each action;
    who guards whom, with # of defenders as a switching signal
  - **Defense:** every opponent shot against Boston, zone by zone vs the league
- Zone tables now show **vs League** when league shots exist.

**Found**
- Boston: 114.5 offensive rating, 105.0 defensive, +9.5 net through 27 games.
- Starting group (George / Queta / Tatum / Walsh / White): 70 minutes, +23.9 net.

**Honest limit**
- True positioning and spacing (where all 10 guys stand) is optical tracking data, not public.
  Play types + matchups + shot locations get close. Video tracking (Phase 6) is the real thing.

---

## 2026-12-18: The dashboard

**Why:** notebooks felt like work. I want something I *want* to open.

**Built**
- `app.py`: Celtics Lab, a Streamlit dashboard. Run `streamlit run app.py` and it opens in
  the browser. No code, just clicking:
  - **Season:** record, home/road, every game's margin with a 5-game trend line, game log.
  - **Shot Chart:** filter by player, quarter, 2s/3s, home/road, date range. Hover any shot
    to see who, what kind, when, and who assisted. Zone table colored by points per shot.
  - **Lineups:** pick who's ON and who's OFF the floor, see every shot in those minutes.
    The Pritchard on/off thing from the notebook is now two clicks.
  - **Players:** every Celtic's shooting profile, sortable.
  - **Pull latest games** button runs the collector from inside the app.

**Learned**
- Notebooks = the lab (dig into a new question). Dashboard = the showroom (use what I've built).
- Once a notebook question is answered, it can become a tab in the app.

---

## 2026-12-18: Assists and lineups

**Built**
- Play-by-play collector in `update.py` (13,706 plays from 27 games).
- `notebooks/assists.ipynb`: matched all 288 corner threes to their play-by-play event (100%)
  and pulled the passer out of the description text with a regex.
- `lineups.py`: rebuilds which five Celtics were on the floor for every play, using the
  substitution log. Checks: 100% of plays have 5 players, and the shooter is in the lineup
  on 100% of shots.
- `notebooks/lineups.ipynb`: corner threes with each player on vs. off the floor.

**Found**
- 98.5% of left-corner makes and 94.2% of right-corner makes are assisted.
- Pritchard assists lean hard left (15 vs 6), George leans right (7 vs 12), Tatum is even.

**Found (lineups)**
- The Pritchard theory flipped. Corner threes with Pritchard ON: .403 left, .406 right, no gap.
  With him OFF: .537 left, .320 right, a 21.7-point gap.
- The gap lives in the starters' minutes (George / Tatum / White / Walsh + a big), and it's
  mostly a cold right corner, not a hot left one. With Pritchard's units both corners are ~40%.
- Updated story: left corner hotter -> assists say it's Pritchard -> all shots say it's the
  starters' cold right corner. Possible first LinkedIn post: "how I almost fooled myself."

**Gotchas**
- NBA.com writes "González" with the accent in player names but "Gonzalez" without it in the
  sub descriptions. That broke the lineups (only 81% complete) until names were compared
  with accents stripped.
- Play-by-play `actionNumber` isn't unique (a steal shares a number with the turnover).
  `actionId` is, so lineups use that.
- Sub rows list the player going OUT in `personId`. The player coming IN is only in the text.

**Learned**
- Regex: a pattern for pulling text out of text, like the passer from "(Pritchard 3 AST)".
- Makes-only data (assists) can only tell half the story, and here it told the wrong half.
- On/off splits get tangled: players who share the floor share numbers.

**Next**
- Commit this checkpoint.
- Right corner deep dive for the starters: where exactly are they shooting from, who's passing?
- Draft the "how I almost fooled myself" post.

---

## 2026-12-18: The Corner Mystery

**Found**
- Points per shot by zone: left corner 3 = **1.40**, restricted area 1.34, right corner 3 1.08,
  above the break 3 1.08, paint 0.88, mid-range **0.80**. 49% of Boston's shots are threes.
- Boston takes the same number of corner threes from each side (144 each) but hits
  **46.5%** from the left and **36.1%** from the right.
- Not one player: almost everyone is better from the left. Jordan Walsh lives in the left
  corner (26 vs 10 attempts) and hits 53.8% there.
- The gap is all in plain "Jump Shot" (mostly catch-and-shoot): .508 vs .345 on 120/119 attempts.
- Shuffle test: a gap this big happens by chance 9% of the time. Can't rule out luck.

**Verdict:** a lead, not a conclusion. Team-wide catch-and-shoot gap, maybe about how open
shooters are on each side. Full write-up in `notebooks/corners.ipynb`.

**Learned**
- Points per shot (FG% x shot value) is a better way to compare zones than FG% alone.
- Shuffle (permutation) test: check if a gap could be luck with zero formulas.
- Garden of forking paths: slice data enough ways and something always looks weird.
- Reusable code goes in `.py` files (`court.py`), not copied between notebooks.

**Next**
- Play-by-play collector, to see who assisted each corner three.
- Re-run the corners notebook every couple weeks and watch whether the gap holds.

---

## 2026-12-18: Day one

**Built**
- Created the repo, set up the work Mac from zero (Git, Python 3.15, venv).
- `first_pull.py`: first real data. Celtics' last 10 games, straight from NBA.com.
- `notebooks/home_vs_road.ipynb`: first actual question answered.
- `update.py`: the collector. Every game for every team goes into `data/nba.db`.
- These docs: README, ROADMAP, DEVLOG, CHEATSHEET.

**Found**
- Boston is 19-8 through 27 games and was on an 8-game win streak.
- Home: 9-2, +11.7 per game. Road: 10-6, +7.7. Good everywhere, great at home.
- Only 11 home games though. One more loss drops the home win % from .818 to ~.730.
  Small sample, not a conclusion yet.

**Gotchas**
- `git push` wants a **token**, not my GitHub password. Fine-grained token,
  Contents: Read and write. Mac saves it in Keychain after the first time.
- Pasting code into `nano` from chat broke it (invisible "smart" characters).
  Fix: have the file written directly, or paste from a plain-text source.
- `>` overwrites a file, `>>` adds to the end. Almost wiped GitHub's `.gitignore`.
- "SAS @ BOS" on Dec 11 vanished when I filtered to Regular Season. Most likely
  an NBA Cup knockout game, which doesn't count in the standings.
  Lesson: when a row looks weird, find out why.
- `MIN` = 240 in team stats is 5 players x 48 minutes.

**Later that morning**
- Ran `update.py` for the first time. `data/nba.db` exists.
- Collector v2: now also pulls **every Celtics shot** (made and missed, with court x/y)
  into a `shots` table. Key detail: NBA.com's shot endpoint skips misses unless you
  ask for `FGA`.
- `home_vs_road` now reads from my database instead of hitting NBA.com.
- New notebook: `shot_chart.ipynb`. Draws a real court and plots makes and misses,
  team-wide and per player, plus a shot zone breakdown.
- Added "Rules of the road" to the ROADMAP.

**Next**
- Set up the home PC (after 5).
- Look at the real shot chart and find something interesting in the zone table.
- Shot chart polish so it's ready to post.
