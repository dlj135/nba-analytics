---
paths:
  - "projections.py"
  - "predict.py"
  - "odds.py"
  - "injuries.py"
  - "availability.py"
  - "fantasy.py"
---

# Props, predictions, odds and injuries

- Stat lines are lopsided (median under the mean), so a bell curve overrates the over.
  `projections.prob_over` uses the empirical miss shape instead.
- Projected minutes are pulled onto a straight line learned from past games (`fit_minutes`, saved as `min_line`): without it, starters run
  about a minute high. It's applied last, after absences. Projections saved before 2026-12-19 don't have it, so grade those separately.
- The injury PDF must be read by word position (`x_tolerance=1`); plain text squashes spaces and scrambles wrapped cells.
- The injury report spells names "Last, First" and with accents; match with `injuries.plain()`.
  Team names map to codes with `injuries.TEAM_CODES` (also used for sportsbook team names).

## How the models were built and tested

- **Learning from itself (2026-12-18):** every `update.py` run freezes game picks (`predictions_log`),
  props projections and the season outlook; the Predictions tab grades live picks. Fine-tuning waits
  for ~200+ graded games. Odds credits tracked in `api_usage` (sidebar).
- **Predictions v2 + season outlook (2026-12-18):** who's out is a model feature. With three seasons loaded the test
  covers 2,571 games: 67.4% winners vs. 54.0% for always picking home (2026-27 alone: 63.3% of 362); 10,000-season simulation for playoff odds. Props learn minutes share (~42%) and a usage bump
  from past absences; extra prop markets within a daily credit budget.
- **Props (Phase 4.8):** projections, injuries and lines all built. Projections tested on
  box scores rebuilt from play-by-play (2026-27): about as accurate as a season average on
  average, over/under chances well calibrated. Real test = vs. sportsbook lines, which
  starts once an Odds API key is in `.env`.
- **Verified live (2026-12-18):** `player_games`, `schedule`, `lines` (Odds API key set up
  on the PC), and the injury parser (rebuilt to read word positions after the first run
  came out garbled; 163/163 rows on a real report). Lines and projections now collect
  every `update.py` run; read the market scoreboard after a few weeks.
