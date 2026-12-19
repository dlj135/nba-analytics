---
paths:
  - "update.py"
  - "daily.py"
  - "db.py"
  - "lineups.py"
  - "metrics.py"
  - "winprob.py"
  - "awards.py"
  - "season.py"
  - "first_pull.py"
  - "notebooks/**"
  - "docs/DATA.md"
---

# Data and stats

- Play-by-play `actionNumber` isn't unique; `actionId` is.
- Sub rows list the player going **out**; the player coming in is only in the text.
- Names drop accents in sub text ("Gonzalez") but not in `playerName` ("González").
- Synergy spells `PRRollMan` / `PRRollman` both ways: compare lowercase.
- `MATCHUP` is usually `BOS vs. NYK` = home, but sometimes the home row reads `NYK @ BOS`.
  Use `winprob.is_home()`, which checks both.
- `update.py` steps swallow errors and print FAILED: `daily.py` looks for that in the log.
- Heavy tests run in `update.py`, not the app: the props report card is saved to `props_model.json`; the app reads it. Props only load the latest season.
- Awards: the NBA Cup final counts toward the 65-game rule but its stats aren't in `player_games`; its minutes are in `player_roles.CUP_FINAL_MIN`. League exceptions are typed into `awards.EXCEPTIONS` by hand.
- `PlayerIndex` for a past season leaves out everyone still playing. Use `historical_nullable="1"` (the `players` table does).
