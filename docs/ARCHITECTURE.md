# NBA Lab: architecture

| File | Job |
|---|---|
| `update.py` | Collector: NBA.com → `data/nba.db`. `--season YYYY-YY` for history, `--skip-pbp` for fast. Only adds what's new. |
| `daily.py` | The unattended daily update: runs `update.main()`, logs to `data/logs/`, exits with an error if a step failed. |
| `setup_windows.ps1` | Schedules `daily.py` and makes the desktop icon. `-Phone` sets up iPhone access. `-NoDaily`, `-At`, `-Remove`. |
| `awards.py` | Award races (MVP, Defensive Player, Rookie, Sixth Man, Most Improved): one formula each in `RACES`, the 65-game rule, and a check against real votes (`python awards.py test`). |
| `draft_value.py` | What each draft pick is worth: Game Score above replacement over the first four seasons, 100 = typical first pick. `python draft_value.py` compares it with a published curve. |
| `moves.py` | Trades, signings and waivers from NBA.com, and a player's numbers before and after changing teams. `python moves.py` checks them against the box scores. |
| `prospects.py` | The next draft class: ranking from Ultimate Big Board's CSV download (every 3 days at most), college stats from CollegeBasketballData (free key in `.env`, one request per run). `python prospects.py` prints the newest board. |
| `contracts.py` | Salaries and contracts from Basketball-Reference (30 team pages, weekly), payrolls, and the cap lines (typed in each summer). `python contracts.py` prints counts and unmatched names. |
| `ask.py` | The question box. A local model (Ollama, `qwen3.5:9b`) writes one SQL lookup on simple views; `check()` sends back known silent mistakes, `run()` is read-only, and the sentence is dropped if it has a number or player that isn't in the result. |
| `ask_test.py` | Scores it on 64 questions with hand-written answers. Run it after touching `ask.py`'s instructions or model. |
| `phone.py` | The copy of the app the iPhone opens: fixed port 8765, still localhost only, passed to the owner's own devices by `tailscale serve`. `python phone.py link` prints the address. |
| `update_test.py` | Checks that a failed save can't lose the rows already saved, for every step that replaces rows. Temporary database, made-up numbers. Run it after touching how `update.py` saves. |
| `desktop.py` | NBA Lab in its own window (pywebview over a hidden Streamlit on a free port). |
| `db.py` | All database reads, scoped to one team / season / player. |
| `fantasy.py` | Fantasy points by format, 7-day projections, 9-category values, opponent generosity. `python fantasy.py` prints the test. |
| `lineups.py` | Rebuilds the five players on the floor for every play from the sub log. |
| `projections.py` | Player prop projections (PTS/REB/AST/3PM): minutes x rate x opponent x pace x home, with minutes cut in the first games back and for starters in expected blowouts, over/under chances from the real shape of past misses, walk-forward backtest, grading vs. sportsbook lines. `python projections.py` prints the track record. |
| `injuries.py` | Reads the NBA's official injury report PDF (pdfplumber), the newest one or past ones (`report_url_near`). `python injuries.py` prints the newest one. |
| `odds.py` | Sportsbook lines from The Odds API (free key in `.env`, never committed). Credit-budgeted. |
| `availability.py` | Who's missing: past absences of regulars + the injury report, valued by Game Score above replacement. Feeds predictions and props. `games_missed()` = a team's record with and without each player. |
| `season.py` | Season outlook: simulates the rest of the schedule 10,000x → projected records, playoff and play-in odds with the real tiebreakers, draft lottery odds. `python season.py` prints it. |
| `predict.py` | Pregame predictions: win chance (logistic) + projected margin (linear), with common-sense priors; walk-forward backtest. `python predict.py` prints the track record. |
| `matchup.py` | The matchup model (#113): each team's tracking profile going into every game (drives, near-assists, paint touches, passes; what its defense allows) and team-vs-team style edges. `python matchup.py` tests them against the game picks; `python matchup.py props` tests who picks up a missing teammate's shots; `python matchup.py defense` lists attacked / stopper / hidden defenders and switch-like defenses; `python matchup.py defenders` tests the defender a scorer draws in props; `python matchup.py paint` tests paint touches allowed in props. |
| `metrics.py` | Possessions, off/def/net rating, on/off, clutch, game flow, season Four Factors, luck. |
| `winprob.py` | Win probability model (logistic regression on every play: score, clock, who has the ball, home court, strength). `python winprob.py` trains + reports accuracy; `update.py` retrains it each run. |
| `app.py` | Streamlit dashboard "NBA Lab": every page, grouped sidebar menu. What's on each page: `.claude/rules/app.md`. |
| `context_mcp.py` | Developer tool: an MCP server that gives Claude and Codex one function, page or diff at a time. Read-only, and only files git tracks. Setup is in the file. |
| `codex_review.py` | Developer tool: asks Codex (free ChatGPT plan) to review a change. It only sees a locked copy without `.env` or `data/`. Chats stay in `data/codex/`. Coding tasks go through the owner's global `codex_task.py` instead (see Rules). |
| `ui.py` | The look: HTML cards and rows, table colors for the dark theme, plain column names. No data loading, no Streamlit. |
| `video.py` | Finds and follows players in broadcast clips and puts them on a 2D court. The hidden Video lab page (`?page=video`) only reads its finished files (`data/video/out/`). Own Python folder (`data/video/venv`, `requirements-video.txt`), needs the home PC's graphics card. Steps and sources are at the top of the file. |
| `spacing.py` | Spacing and speed from the spots `video.py` finds, checked against hand-marked players. |
| `court_net.py` | The court reader `video.py` uses: a network that finds 33 fixed court markings in a picture. |
| `misses.py` | Where picks and props go wrong: every past walk-forward prediction next to what happened, grouped by situation, early vs. late half. `python misses.py` prints it (#150); `python misses.py honest` checks how much the backtests flatter themselves (#156); `python misses.py more` is round 2: over/under calibration, repeat misses, time of season, opponent tracking. |
| `versions.py` | Each model against the version before it, on the same unseen games. `python versions.py` prints the table; the Track record page shows it. |
| `court.py` | Court drawing for notebooks (matplotlib). |
| `ruff.toml` | Formatter + linter settings (`ruff format .`, `ruff check .`). |
| `notebooks/` | One-question investigations (Celtics case studies). |
| `docs/` | PROJECT, ARCHITECTURE, DEVLOG, DATA (data dictionary), CHEATSHEET. |

Data sources: NBA.com stats via `nba_api` (regular season); the NBA's official injury report
(public PDF, one per run); The Odds API for lines (optional, free key); Basketball-Reference for
salaries (weekly, private use only); Ultimate Big Board for draft prospects (private use, credit them); CollegeBasketballData for college stats (optional, free key). NBA.com blocks cloud
servers, so collection runs from a home or work machine, never a cloud host.
