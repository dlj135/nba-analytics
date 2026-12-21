---
paths:
  - "update.py"
  - "daily.py"
  - "db.py"
  - "lineups.py"
  - "metrics.py"
  - "winprob.py"
  - "awards.py"
  - "contracts.py"
  - "draft_value.py"
  - "prospects.py"
  - "moves.py"
  - "season.py"
  - "first_pull.py"
  - "notebooks/**"
  - "docs/DATA.md"
---

# Data and stats

- Play-by-play `actionNumber` isn't unique; `actionId` is.
- Sub rows list the player going **out**; the player coming in is only in the text.
- Names drop accents in sub text ("Gonzalez") but not in `playerName` ("González").
- Play-by-play names teammates with the same last name differently from game to game ("Williams", "J. Williams", "Jal. Williams"). Never match on last name alone: see `lineups._team_names()`.
- Synergy spells `PRRollMan` / `PRRollman` both ways: compare lowercase.
- `MATCHUP` is usually `BOS vs. NYK` = home, but sometimes the home row reads `NYK @ BOS`.
  Use `winprob.is_home()`, which checks both.
- `update.py` steps swallow errors and print FAILED: `daily.py` looks for that in the log.
- Deleting rows and writing their replacements goes inside one `with conn:`, or a failure in between loses the old rows. Use `DELETE`, not `DROP`: pandas saves right after remaking a table, so a drop can't be undone.
- Heavy tests run in `update.py`, not the app: the props report card is saved to `props_model.json`; the app reads it. Props only load the latest season.
- Awards: the NBA Cup final counts toward the 65-game rule but its stats aren't in `player_games`; its minutes are in `player_roles.CUP_FINAL_MIN`. League exceptions are typed into `awards.EXCEPTIONS` by hand.
- `PlayerIndex` for a past season leaves out everyone still playing. Use `historical_nullable="1"` (the `players` table does).
- Career totals use `leagueleaders` with `season="All Time"`, which `nba_api` calls deprecated. It's the only one-request source. It has its own step, so if it breaks, the rest still updates and the old totals stay.
- `players` mixes career averages (retired) with this season's (active, `STATS_TIMEFRAME`). For careers use `career_totals`.
- The transactions file: `Additional_Sort` is the team a traded player came from, `GroupSort` ties one trade together, and a trade row with player 0 is picks or cash ("draft consideration", never which pick).
- League ranks for players: `metrics.player_ranks()` (70% of team games, like NBA.com). Use it instead of making another cutoff.
- To pick a season by game ID, use `BETWEEN ? AND ?` with `db.game_range(season)`. `LIKE '00226%'` can't use the index and reads every row.
- Avoid `iterrows()` on play-by-play (`itertuples()` is many times faster).
- The draft lottery changed for the 2027 draft ("3-2-1", through 2029): see `season.draw_lottery()`. Older articles describe the 14-team version.
- Prospect sources checked 2026-12-19: NBADraft.net and The Draft Model ban automated collection, Barttorvik's robots.txt blocks its data files, Tankathon's singles out AI tools. Don't use them.
- Comparing players across eras: scale Game Score to the league's rate that season. It went from 0.30 a minute in 1996-97 to 0.39 in 2025-26.
- Salaries come from Basketball-Reference's 30 team pages, not its one all-players page: that one shows the combined amount on both rows when two teams pay a player, so payrolls double count.
- Tracking stats (`LeagueDashPtStats`) list a traded player under his team today, even for old games. Match them to games on player + day, and take the team from `player_games`.
- Per-game matchups (`boxscorematchupsv3`): `nba_api`'s parser crashes on unpublished games and its Off/Def labels contradict its own data. `update.fetch_game_matchups` reads the raw reply; the outer player is the offense.
- New season: add the NBA's cap, tax and apron numbers to `contracts.CAP_LINES`. Without them the page shows payrolls with no lines.
- Injury report times are Eastern and `game_time` has no AM/PM (10 and 11 are morning). For anything "before the game", use
  `availability.report_before_tip()` (last report 30+ minutes before tip-off), never a report from later that day.
- `update.py --season X` runs every step for that season, tracking included (kept for this season and last only). To fill
  past injury reports alone, use `--past-injuries`.
- Matching a player's name across sources (injury report, sportsbooks, box scores): use `injuries.name_key()`, which ignores
  accents, Jr./Sr./II/III and punctuation. `plain()` only folds accents and is also used on free text, so don't change it.
