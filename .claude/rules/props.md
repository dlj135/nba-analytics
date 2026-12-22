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

- **Tracking style edges don't help pick winners (2026-12-20, `matchup.py`):** drives, near-assists, the pass before the
  assist, paint touches, passes and points per drive, as home-vs-away edges, on 1,397 games: none beat the current picks
  (all |t| < 1; all together 67.4% vs. 67.9%). They do lean toward the winner, but they mostly describe good teams (r ~0.5
  with the season-strength gap), which point margins already capture. Not in the picks. Try them for props and for
  "why" text instead.
- **Who picks up a missing teammate's shots (2026-12-20, `matchup.py props`):** after the extra minutes, the per-minute bump is
  about 0 and swings by period (projections ran high Oct-Feb 2025-26, low after). Finishers (least time on the ball) beat their
  projection by ~5% more than ball-handlers per 10% of usage out, in both halves, but re-splitting by role moved the miss by
  ~0.001 per player-game (t -0.03 to -1.6 on 8,488). Not in props.

- **Learning from itself (2026-12-18):** every `update.py` run freezes game picks (`predictions_log`),
  props projections and the season outlook; the Predictions tab grades live picks. Fine-tuning waits
  for ~200+ graded games. Odds credits tracked in `api_usage` (sidebar).
- **Predictions v2 + season outlook (2026-12-18):** who's out is a model feature. With three seasons loaded the test
  covered 2,571 games: 67.4% winners vs. 54.0% for always picking home (2026-27 alone: 63.3% of 362); since #157 it covers
  6,127 games from 2021-22: 65.8% vs. 55.1%; 10,000-season simulation for playoff odds. Props learn minutes share (~42%) and a usage bump
  from past absences; extra prop markets within a daily credit budget.
- **Props (Phase 4.8):** projections, injuries and lines all built. Projections tested on
  box scores rebuilt from play-by-play (2026-27): about as accurate as a season average on
  average, over/under chances well calibrated. Real test = vs. sportsbook lines, which
  starts once an Odds API key is in `.env`.
- **Verified live (2026-12-18):** `player_games`, `schedule`, `lines` (Odds API key set up
  on the PC), and the injury parser (rebuilt to read word positions after the first run
  came out garbled; 163/163 rows on a real report). Lines and projections now collect
  every `update.py` run; read the market scoreboard after a few weeks.
- **Defender a scorer draws (2026-12-20, `matchup.py defenders`, #130):** likely defenders' earlier record vs. the ones he
  usually faces doesn't improve points or threes (corr ~0 on 13,410 later player-games). Even the defenders he actually
  faced only correlate 0.03 with the miss: his total doesn't move with his defender. Not in props.
- **Paint touches allowed (2026-12-20, `matchup.py paint`, #166):** added to the opponent step, learned weekly from earlier
  weeks: points miss 4.7706 -> 4.7700 (t -1.1), assists 1.4216 -> 1.4212 (-0.8), threes 0.9525 -> 0.9522 (-1.6) on 21,428
  player-games, and points / assists got worse in 2026-27. Not in props. Added up per team it does show (assists t -2.7, points
  -2.0): untested as a team-total input (#174). Use whole games for t: teammates share an opponent.
- **Miss review (2026-12-20, `misses.py`, #150):** props minutes run high for 32+ minute players (~1 min, 2.5 in expected
  11+ point games) and for players back from missed games (1.5-3.3 min, first game back worst). Both in both halves; tests in
  #151, #152. Game picks showed no pattern.
- **First games back (props-v3, #152):** projected minutes are cut after an absence (`return_labels`, `fit_return`,
  `return_adjust`; learned from totals, not an average of ratios). Missed games are counted per team. `fitted_backtest` is
  the one place the live steps are chained: `train()`, `misses.py` and anything else that needs "props as they run live"
  should call it, not rebuild the steps.
- **Expected blowouts (props-v4, #151):** starters' minutes are cut by the pick's expected margin (`set_spread`,
  `blowout_x`, `fit_blowout`, `blowout_adjust`). Backtests must use the walk-forward pick margins (`predict.backtest`), never
  the final score. Live: `update.py` passes `predict.upcoming_margins`; the app passes the newest saved pick (can be a day
  old, kept for speed). No margins = no cut.
- **Backtest honesty (2026-12-20, `misses.py honest`, #156):** built from the injury report before tip-off instead of who sat,
  picks go 67.5% -> 67.3% (Brier 0.2061 -> 0.2074), props points 4.830 -> 4.837. Questionable regulars sit 47%, Doubtful
  99% (`STATUS_WEIGHT` says 30% / 80%), but learned rates didn't help on later games: weights unchanged.
- **More history (2026-12-20, #157):** on the same 1,548 games from 2025-26 on, picks trained with 6 seasons got 68.2% vs.
  67.4% with 3 (Brier 0.2056 vs. 0.2058, t -0.5: no real difference, kept). Props with 6: minutes 4.689 -> 4.685, but points
  4.798 -> 4.800, assists 1.424 -> 1.425, threes 0.954 -> 0.954 worse (t +5 to +10): props learn from the last 3 seasons
  (`projections.PROPS_SEASONS`). Picks by season: 2021-22 65.7%, 2022-23 61.3%, 2023-24 65.4%, 2024-25 67.5%, 2025-26 69.1%.
- **Miss review round 2 (2026-12-20, `misses.py more`, #150):** shape learned on the earlier half, graded on the later.
  Points / rebounds / assists over-under chances are calibrated; threes aren't (says <30%, happens 19%: #164). Player misses
  don't repeat (early vs. late correlation 0.01-0.05), opponent misses barely (assists 0.30, the rest ~0.1). April minutes
  +1.1-1.5 in both halves, mostly losing teams' bench (#165). Opponent paint touches allowed correlate with the team's points,
  assists and threes misses in both halves (0.06-0.12, #166). Picks: no month pattern holds (October home teams beat the
  pick in both halves, but only 156 games).
- **Gap to the books (#178):** don't train on hit rates per gap range (too few props at the top). `gap_trust` fits one number on all
  graded props, by game. Before any projection uses it, test it on later nights than it learned from.
