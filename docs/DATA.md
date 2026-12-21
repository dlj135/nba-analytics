# Data dictionary

Everything lives in one SQLite file: `data/nba.db`. It's **not on GitHub** (too big, and
rebuildable), so on a new computer run `python update.py` to recreate it.

Most data comes from NBA.com's stats site through [`nba_api`](https://github.com/swar/nba_api)
(regular season only). Injuries come from the league's official injury report; lines from
The Odds API (optional). Salaries come from Basketball-Reference.

## Season codes

NBA.com hides the season inside its IDs:

| Season | `SEASON_ID` | Game IDs start with |
|---|---|---|
| 2026-27 | `22026` | `00226` |
| 2025-26 | `22025` | `00225` |
| 2024-25 | `22024` | `00224` |
| 2023-24 | `22023` | `00223` |
| 2022-23 | `22022` | `00222` |
| 2021-22 | `22021` | `00221` |

2021-22 to 2023-24 were collected without play-by-play (#157): box scores, shots, play types and season matchups, but no
lineups or recaps. Tracking and who guarded whom are only kept for this season and last, so older seasons never get them.

The leading `2` in `SEASON_ID` and the `002` in game IDs both mean "regular season."
`db.py` has `season_id()` and `game_prefix()` to convert.

## Tables

### `team_games`: one row per team per game
Box score line for every team in every game (2 rows per game).

| Column | Meaning |
|---|---|
| `SEASON_ID`, `GAME_ID`, `GAME_DATE` | Which season / game / day |
| `TEAM_ID`, `TEAM_ABBREVIATION`, `TEAM_NAME` | Whose row this is |
| `MATCHUP` | `BOS vs. WAS` = home game, `BOS @ WAS` = road game. **Quirk:** some home rows read `WAS @ BOS`; use `winprob.is_home()` |
| `WL`, `PTS`, `PLUS_MINUS` | Result, points, final margin |
| `FGM`/`FGA`, `FG3M`/`FG3A`, `FTM`/`FTA` | Makes / attempts: all shots, threes, free throws |
| `OREB`, `DREB`, `REB`, `AST`, `STL`, `BLK`, `TOV`, `PF` | The rest of the box score |
| `MIN` | Team minutes: 240 (5 players x 48), more with overtime |

**Unique key:** `GAME_ID` + `TEAM_ID`. **Updates:** new rows added, old ones never change.

### `shots`: one row per field goal attempt
Every shot, made or missed, all 30 teams.

| Column | Meaning |
|---|---|
| `GAME_ID`, `GAME_EVENT_ID` | Which game, which play in it |
| `PLAYER_ID`, `PLAYER_NAME`, `TEAM_ID`, `TEAM_NAME` | Who shot it |
| `PERIOD`, `MINUTES_REMAINING`, `SECONDS_REMAINING` | When |
| `LOC_X`, `LOC_Y` | Where, in **tenths of a foot**, hoop at (0, 0). Sidelines at x = +/-250, baseline at y = -47.5 |
| `SHOT_DISTANCE` | Feet from the hoop |
| `SHOT_MADE_FLAG` | 1 = make, 0 = miss |
| `SHOT_TYPE` | `2PT Field Goal` or `3PT Field Goal` |
| `ACTION_TYPE` | Kind of shot: `Jump Shot` (mostly catch-and-shoot), `Pullup Jump shot`, `Driving Layup Shot`... |
| `SHOT_ZONE_BASIC` | Restricted Area, In The Paint (Non-RA), Mid-Range, Left/Right Corner 3, Above the Break 3, Backcourt |
| `HTM`, `VTM` | Home team, visiting team |

**Unique key:** `GAME_ID` + `GAME_EVENT_ID`. **Updates:** new rows added.

### `play_by_play`: one row per event
Every event in every game: shots, rebounds, fouls, turnovers, subs, timeouts.

| Column | Meaning |
|---|---|
| `gameId`, `actionId` | Which game; `actionId` is the play's order in the game (unique) |
| `actionNumber` | NBA.com's event number. **Not unique**: a steal shares it with the turnover |
| `period`, `clock` | Quarter and time left, like `PT05M32.00S` (5:32 left) |
| `teamTricode`, `personId`, `playerName` | Who did it. For subs, this is the player going **out** |
| `actionType`, `subType` | `Made Shot`, `Missed Shot`, `Rebound`, `Turnover`, `Foul`, `Substitution`... |
| `description` | Text, like `Hauser 3PT (Pritchard 3 AST)` or `SUB: Queta FOR Robinson` |
| `scoreHome`, `scoreAway` | Score after the play (only filled in on scoring plays) |
| `location` | `h` = home team's play, `v` = visitor's |
| `isFieldGoal`, `shotValue`, `shotResult` | Shot details |

**Unique key:** `gameId` + `actionId`. **Updates:** a game is downloaded once, then skipped.
**Gotchas:** the player coming **in** on a sub is only in the text. Names in sub text drop
accents ("Gonzalez") while `playerName` keeps them ("González").

### `play_types`: Synergy play types (season totals)
How possessions end, by action. Team offense, team defense, and player offense.

| Column | Meaning |
|---|---|
| `LEVEL` | `team` or `player` |
| `TYPE_GROUPING` | `Offensive` or `Defensive` |
| `PLAY_TYPE` | Transition, Isolation, PRBallHandler, PRRollMan, Postup, Spotup, Handoff, Cut, OffScreen, OffRebound (putbacks), Misc |
| `POSS`, `POSS_PCT` | Possessions, and share of all possessions (frequency) |
| `PTS`, `PPP` | Points, points per possession |
| `PERCENTILE` | 0 to 1 vs. the league (1 = best) |
| `TEAM_ABBREVIATION` / `PLAYER_ID`, `PLAYER_NAME` | Whose numbers |

**Updates:** season totals, so each run **replaces** that season's rows.
**Gotcha:** NBA.com spells `PRRollMan` / `PRRollman` both ways. Compare in lowercase.

### `matchups`: who guarded whom (season totals)
One row per offensive player / defender pair.

| Column | Meaning |
|---|---|
| `OFF_PLAYER_ID`, `OFF_PLAYER_NAME` | The scorer |
| `DEF_PLAYER_ID`, `DEF_PLAYER_NAME`, `DEF_TEAM` | The defender and his team |
| `PARTIAL_POSS` | Possessions he guarded him (partial: switches split them) |
| `PLAYER_PTS` | Points the scorer got in those possessions |
| `MATCHUP_FGM`/`FGA`, `MATCHUP_FG3M`/`FG3A` | Shots in the matchup |

**Updates:** replaces that season's rows each run.
**Switching signal:** a scorer guarded by many different defenders, none with a big share.

### `player_games`: one row per player per game
Official box score lines from NBA.com's game log (one request per season).

| Column | Meaning |
|---|---|
| `SEASON_ID`, `GAME_ID`, `GAME_DATE`, `MATCHUP`, `WL` | Which game, and the result for his team |
| `PLAYER_ID`, `PLAYER_NAME`, `TEAM_ID`, `TEAM_ABBREVIATION` | Who |
| `MIN`, `PTS`, `REB` (`OREB`/`DREB`), `AST`, `STL`, `BLK`, `TOV`, `PF` | The box score |
| `FGM`/`FGA`, `FG3M`/`FG3A`, `FTM`/`FTA` and `_PCT` columns | Shooting |
| `PLUS_MINUS` | Team point margin while he was on the floor |

**Unique key:** `GAME_ID` + `PLAYER_ID`. **Updates:** new rows added.

### `tracking`: camera-tracking stats, one row per player per game
From the NBA's arena cameras via NBA.com (`LeagueDashPtStats`), pulled one game day at a time (3 requests a day: Passing,
Possessions, Drives) so each row is one game. Counts only: rates and shares can be worked out from them.

| Column | Meaning |
|---|---|
| `GAME_ID`, `GAME_DATE`, `PLAYER_ID`, `TEAM_ID` | Which game, who. The team comes from the box score: NBA.com lists traded players under their team today, even for old games |
| `PASSES_MADE`, `PASSES_RECEIVED` | Passes thrown and caught |
| `AST`, `FT_AST`, `SECONDARY_AST`, `POTENTIAL_AST`, `AST_ADJ`, `AST_PTS_CREATED` | Assists (matches the box score), passes that led to free throws, the pass before the assist, passes that would have been assists if the shot went in, all of them together, and points from his assists |
| `TOUCHES`, `FRONT_CT_TOUCHES`, `ELBOW_TOUCHES`, `POST_TOUCHES`, `PAINT_TOUCHES` | Times he had the ball, and where |
| `TIME_OF_POSS` | Minutes holding the ball |
| `DRIVES`, `DRIVE_FGM`/`FGA`, `DRIVE_FTM`/`FTA`, `DRIVE_PTS`, `DRIVE_PASSES`, `DRIVE_AST`, `DRIVE_TOV`, `DRIVE_PF` | Drives to the basket and what came of them |

**Unique key:** `GAME_ID` + `PLAYER_ID`. **Updates:** new game days added; a day waits until every game that day has
tracking, or a week has passed (DEN @ IND, 2026-11-07, has none). **Keep:** this season and last; older games are only
kept as summaries (owner's decision).

### `game_matchups`: who guarded whom, one row per scorer and defender per game
From the NBA's arena cameras via NBA.com (`boxscorematchupsv3`, one request per game, read raw: see `update.fetch_game_matchups`).
Unlike `matchups` (season totals), each row is one game, so backtests can use only earlier games.

| Column | Meaning |
|---|---|
| `GAME_ID`, `GAME_DATE` | Which game |
| `OFF_PLAYER_ID`, `OFF_TEAM_ID` | The scorer (offense) |
| `DEF_PLAYER_ID`, `DEF_TEAM_ID` | The player guarding him |
| `matchupMinutesSort` | **Seconds** the defender guarded him |
| `partialPossessions` | Possessions he guarded him ("partial": switches split one possession) |
| `playerPoints`, `teamPoints` | Points the scorer made against him, and his team's points in that time |
| `matchupFieldGoalsMade`/`Attempted`, `matchupThreePointersMade`/`Attempted`, `matchupFreeThrowsMade`/`Attempted`, `shootingFouls` | The scorer's shooting against him, and fouls drawn |
| `matchupAssists`, `matchupPotentialAssists`, `matchupTurnovers`, `matchupBlocks` | What else happened in the matchup |
| `helpBlocks`, `helpFieldGoalsMade`/`Attempted` | When this defender came over to help on someone else |
| `switchesOn` | Meant to count switches onto him, but NBA.com sends 0 for every row (checked 2026-12-20, saved and raw): unusable |

**Unique key:** `GAME_ID` + `OFF_PLAYER_ID` + `DEF_PLAYER_ID`. **Updates:** new games added (not with `--skip-pbp`); a game
NBA.com hasn't published yet (usually last night's) is tried again next run. **Keep:** this season and last.
**Stubs (#145):** for a few games NBA.com only ever sends a stub (a handful of rows, one team as 0). A reply counts only
if both teams are named and it covers 300+ possessions (a full game is ~940); anything else isn't saved and is asked for
again each run. As of 2026-12-20, six 2026-27 games (Oct 24-25) have no matchups for this reason.

### `schedule`: the season schedule (snapshot)
Every game, played and upcoming. Replaced each run.

| Column | Meaning |
|---|---|
| `gameId`, `gameDateEst`, `gameStatusText` | Game, date, tip time / status text |
| `gameStatus` | 1 = upcoming, 2 = live, 3 = final |
| `homeTeam_teamTricode`, `awayTeam_teamTricode` | Who's playing |
| `isNeutral` | Neutral site (international games, NBA Cup finals) |
| `SEASON_ID` | Added by the collector |

### `players`: everyone who ever played in the NBA (snapshot)
NBA.com's all-time player list, one request, replaced each run.

| Column | Meaning |
|---|---|
| `PERSON_ID`, `PLAYER_FIRST_NAME`, `PLAYER_LAST_NAME` | Who (`PERSON_ID` = `PLAYER_ID` in other tables) |
| `FROM_YEAR`, `TO_YEAR` | First and last season, by starting year. `FROM_YEAR` 2026 = a 2026-27 rookie |
| `DRAFT_YEAR`, `DRAFT_ROUND`, `DRAFT_NUMBER` | Draft pick (empty if undrafted) |
| `POSITION`, `HEIGHT`, `WEIGHT`, `COLLEGE`, `COUNTRY` | The basics |

### `draft`: every draft pick since 1947
NBA.com's draft history, one request, replaced each run.

| Column | Meaning |
|---|---|
| `PERSON_ID`, `PLAYER_NAME` | Who. A few older players were drafted twice, so they have two rows |
| `SEASON` | Draft year: `2026` = the players who were rookies in 2026-27 |
| `ROUND_NUMBER`, `ROUND_PICK`, `OVERALL_PICK` | Which pick. `OVERALL_PICK` is 0 when there's no number (712 picks, most from before 1957) |
| `DRAFT_TYPE` | `Draft`, or `Territorial`: a team could claim a local college star (until 1965) |
| `TEAM_ID`, `TEAM_ABBREVIATION`, `TEAM_CITY`, `TEAM_NAME` | Who made the pick, named as it was then. `TEAM_ID` stays the same when a team moves. Draft-night trades aren't shown |
| `ORGANIZATION`, `ORGANIZATION_TYPE` | College, high school or club |

### `career_totals`: career totals (regular season)
Everyone who has played a game, this season included. One request, replaced each run.

| Column | Meaning |
|---|---|
| `PLAYER_ID`, `PLAYER_NAME` | Who |
| `GP`, `MIN`, `PTS`, `REB`, `AST`... | Totals, not per game. Empty where the league didn't count it yet (threes before 1979-80, steals and blocks before 1973-74) |

**Checked 2026-12-19:** games, points, rebounds and assists match our own box scores for all 269 players whose whole career we have.

### `season_totals`: every player's season totals since 1996-97
Regular season, one row per player and season (traded players: one row, all teams together). Older seasons are pulled once, this season every run.

| Column | Meaning |
|---|---|
| `SEASON_ID`, `PLAYER_ID`, `PLAYER_NAME`, `AGE` | Who and when |
| `TEAM_ABBREVIATION` | His last team that season |
| `GP`, `MIN`, `PTS`, `REB`, `AST`... | Totals, not per game |

**Checked 2026-12-19:** games and points match our box scores for every player in all three seasons. Six players differ by one rebound.

### `player_roles`: games started (season totals)
One row per player who started a game or played in the NBA Cup final. Replaced each run; older seasons are filled in once.

| Column | Meaning |
|---|---|
| `SEASON_ID`, `PLAYER_ID`, `PLAYER_NAME` | Who and when |
| `STARTS` | Games started. Adds up to 10 per game played |
| `CUP_FINAL_MIN` | Minutes in the NBA Cup final (empty if not in it). Counts for the 65-game rule, not for stats |

### `injuries`: official NBA injury reports (2024-25 on, appended each run)
One row per player per report. Source: the league's injury report PDF, read by `injuries.py`.

| Column | Meaning |
|---|---|
| `game_date`, `game_time`, `matchup` | The game the listing is for (`matchup` like `NYK@BOS`) |
| `team` | 3-letter team code |
| `player` | "First Last", as the report writes it (accents included) |
| `status` | Out, Doubtful, Questionable, Probable, Available |
| `reason` | e.g. `Injury/Illness - Left Ankle; Sprain`, `G League - Two-Way` |
| `report_time`, `report_url` | Which report (the league posts a new one every 15 min on game days) |

Use `db.injuries_latest()` for the newest report only.

**Past reports (#156):** two per game day, about 11 AM and 5 PM ET, from 2024-25 on (`update.py --season YYYY-YY
--past-injuries`; the daily run fills the last 7 days). `availability.report_before_tip()` picks, for each game, the last
report posted 30+ minutes before tip-off. Times are Eastern; `game_time` has no AM/PM (10 and 11 are morning, the rest
afternoon or evening). 757 of 758 found for 2024-25 to 2026-12-20.

### `lines`: sportsbook prices (current season, appended each run; only with an Odds API key)
One row per bookmaker x market x outcome, each time `update.py` pulls. Source: The Odds API.

| Column | Meaning |
|---|---|
| `event_id`, `commence_time`, `home_team`, `away_team` | The game (full team names; tip-off in UTC) |
| `bookmaker` | e.g. `fanduel`, `draftkings` |
| `market` | `h2h` (moneyline), `spreads`, `totals`, `player_points` (more prop markets possible) |
| `name` | Team name, or `Over` / `Under` for totals and props |
| `player` | Player name for props (blank for game lines) |
| `price` | American odds (-110, +130) |
| `point` | The spread, total or prop line (blank for moneyline) |
| `last_update`, `pulled_at` | When the book changed it / when we pulled it |

`odds.latest_props()` turns this into one row per player prop: median line across books and
the fair (vig-removed) chance of the over.

### `projections_log`: every prop projection made before games (appended each run)
Saved so projections can be graded later against lines and results without hindsight.

| Column | Meaning |
|---|---|
| `GAME_ID`, `DATE`, `PLAYER_ID`, `PLAYER_NAME`, `TEAM_ABBREVIATION`, `OPP` | Who and which game |
| `PROJ_MIN`, `PROJ_PTS`, `PROJ_REB`, `PROJ_AST`, `PROJ_FG3M` | The projection at the time |
| `STATUS` | Injury report status at the time (blank = not listed) |
| `made_at` | When it was made (the latest one before tip-off is the one graded) |
| `model` | Which version made it (`projections.MODEL_VERSION`). Empty before 2026-12-19 |

### `predictions_log`: every game pick, saved before tip-off (appended each run)
How the app learns from itself: picks are frozen when they're made, then graded after the game.

| Column | Meaning |
|---|---|
| `GAME_ID`, `DATE`, `HOME_TEAM`, `AWAY_TEAM` | The game |
| `P_HOME`, `PRED_MARGIN` | Home win chance (after auto-tuning) and projected margin at the time |
| `P_RAW` | The model's win chance before auto-tuning (what tuning is fit on) |
| `HOME_MISSING`, `AWAY_MISSING` | Value of players out at the time (Game Score above replacement) |
| `made_at`, `model` | When, and which model version (`predict.MODEL_VERSION`) |

`predict.grade_live()` scores each game's last pick made on or before game day.

### `season_log`: the season outlook, saved each run
`TEAM`, `Conf`, `W`, `L`, `Proj W`, `Playoffs`, `Top 6`, `Play-in`, `1 seed`, `made_at`, `SEASON_ID`.
Feeds the "outlook over time" chart.

### `prospects`: the next draft class, ranked (pulled at most every 3 days)
Source: Ultimate Big Board's CSV download, which combines about 20 public mock drafts and big boards. Every new version is added, so the
history builds up.

| Column | Meaning |
|---|---|
| `DRAFT_YEAR`, `BOARD_DATE` | Which draft, and when the source made this version |
| `RANK`, `PLAYER_NAME`, `POSITION`, `SCHOOL` | Who, and his school or club. Not linked to a `PLAYER_ID`: they aren't in the NBA yet |
| `SOURCES` | How many mock drafts and boards went into it |
| `PULLED_AT` | When it was pulled |

A missing rank means the source listed a player twice under two spellings, and the lower one was dropped.

### `prospect_stats`: how the prospects are playing in college (current season, swapped each run)
Season totals from CollegeBasketballData.com (free key, one request per run, at most every 12 hours). Only players on the newest board.
Nobody from an overseas club is in it.

| Column | Meaning |
|---|---|
| `PLAYER_NAME`, `SCHOOL` | As on the board in `prospects` (join on both) |
| `COLLEGE_NAME`, `COLLEGE` | As the stats source spells them |
| `GP` | Games played |
| `MIN`, `PTS`, `REB`, `AST`, `STL`, `BLK`, `TOV`, `FGM`, `FGA`, `FG3M`, `FG3A`, `FTM`, `FTA` | Season totals, not per game |
| `SEASON_ID`, `PULLED_AT` | Same season code as the NBA tables (`22026` = 2026-27), and when it was pulled |

### `transactions`: every trade, signing and waiver since July 2015 (the whole list, swapped each run)
One row per player that moved. A trade is several rows with the same `DEAL_ID`.

| Column | Meaning |
|---|---|
| `SEASON_ID` | The league year, July to June, in the same code as everywhere else (`22026` = July 2026 to June 2027) |
| `DATE`, `TYPE` | When, and Trade, Signing, Waiver, Claim (off waivers) or Conversion (to another kind of contract) |
| `DEAL_ID` | Ties the rows of one trade together |
| `TEAM_ID` | The team that did it. In a trade: the team that received |
| `FROM_TEAM_ID` | Trades: the team it came from. 0 otherwise |
| `PLAYER_ID`, `PLAYER_NAME` | Who. Player 0 is draft picks or cash ("draft consideration"); which pick isn't given |
| `DETAIL` | NBA.com's sentence, with the kind of contract |

### `contracts`: salaries by season (pulled at most once a week)
One row per player, team and season, from this season on. Source: Basketball-Reference's 30 team contract pages.

| Column | Meaning |
|---|---|
| `BREF_ID`, `PLAYER_NAME` | Who, on Basketball-Reference |
| `PLAYER_ID` | The same player on NBA.com, matched by name (empty if no sure match) |
| `TEAM_ABBREVIATION` | Who pays. A player with two teams is still owed money by the old one |
| `SEASON_ID`, `SALARY` | Which season, and dollars |
| `OPTION` | `Player` or `Team` if that year is an option, else blank |
| `PULLED_AT` | When it was pulled |

**Updates:** this season and later are replaced, finished seasons are kept. Every team has to add up to its page's own
total or nothing is saved. **Not in it:** most two-way and very short deals, cap holds, past seasons.

### `api_usage`: Odds API credits left after each pull
`checked_at`, `credits_left`. The sidebar shows credits left and the daily pace.

### Files in `data/` besides the database
| File | What it is |
|---|---|
| `winprob.json` | Win probability model weights (`winprob.py`) |
| `props_model.json` | Props: miss shapes per stat, minutes share when regulars sit (`absorb`), usage bump (`usage_k`), the minutes line (`min_line`), the cut in the first games back from an absence (`return_cut`, #152), starters' cut per point of expected blowout (`blowout`, #151), and the saved report card (`summary`, `games`, `trained_at`) so the app doesn't re-run the test |
| `last_update.txt` | When the last update finished. An open app sees it change and reloads. |
| `update.lock`, `desktop.lock` | Keep two updates, or two windows, from running at once |
| `my_league.json` | Your fantasy league's scoring, typed in on the Fantasy page |
| `codex/` | Chats with Codex about code changes (`codex_review.py`), one file each |
| `logs/` | One log per daily update (newest 30), plus `desktop.log` and `phone.log` |
| `injury_sample.pdf` | A saved real injury report, for fixing the parser if the layout changes |

### `update_log`: every collector run
`ran_at`, `season`, `rows_added`, `source` (which table). Shown in the app's sidebar.

## Derived in code (not stored)

| Thing | Where | How |
|---|---|---|
| Lineups (who's on the floor) | `lineups.py` | Period starters + the substitution log |
| Possessions | `metrics.py` | FGA - offensive rebounds + turnovers + 0.44 x FTA |
| Off / def / net rating | `metrics.py` | Points per 100 possessions |
| Four Factors, luck (expected wins) | `metrics.py` | Season box score totals; expected wins = points for and against, exponent 13 |
| Games missed | `availability.py` | Team games since a player's first one that he didn't play in |
| Clutch | `metrics.py` | Last 5 min of 4th/OT, score within 5 |
| League ranks, percentiles | `app.py` | Computed from the tables above |
| What a draft pick is worth | `draft_value.py` | Game Score above replacement over his first four seasons, scaled so the typical first pick = 100 |
| Payroll, room under the cap | `contracts.py` | This season's salaries added up per team; cap minus payroll |
| Fantasy points, 9-category values | `fantasy.py` | Box scores x a scoring format. Standard matches NBA.com's own `FANTASY_PTS`. |
| Win probability | `winprob.py` | Logistic regression on lead, time left, who has the ball, home court, pregame strength. Saved to `data/winprob.json` (rebuildable) |
