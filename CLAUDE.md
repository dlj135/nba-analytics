# CLAUDE.md: project brief

**Read this first.** This file is the single source of truth for what this project is,
where it's going, and how we work on it. It's written for Claude (or any collaborator)
picking the project up cold, possibly weeks later. Keep it current: it gets updated in
the same session as any change that affects it.

Read next, in order: [GitHub issues](https://github.com/dlj135/nba-analytics/issues) (what's next),
[docs/DEVLOG.md](docs/DEVLOG.md) (newest entries first: what changed and why),
[docs/DATA.md](docs/DATA.md) (every table and column).

---

## The vision

**NBA Lab is meant to be the one place to go for basketball knowledge.** The goal is a tool so
useful, clear and good-looking that there's no reason to google a stat or open a box score
anywhere else.

That means:
- **Everything about the game:** every team, every player, every game, multiple seasons.
- **Beyond the game too:** salaries and contracts, the draft (prospects, picks, history),
  fantasy-relevant numbers, injuries, transactions. Anything around the league that public
  data can support.
- **Answers, not just tables:** recaps, scouting reports, "keys to the game", plain-English
  explanations, and eventually predictions and a plain-English question box.
- **Honest numbers:** sample sizes shown, small samples flagged, makes-only data called out.

The goal is for it to become a downloadable **app (desktop and mobile), not a website**, maybe shipped one day
with a download page (issues labeled `area: shipping`). Posting it publicly is **not** the main goal. Growing it into the most complete, useful tool
it can be is. It's also a learning project: Python, data, SQL, automation, homelab, and AI tools.

## Project scope (the big picture)

How it fits together: the **lab** (notebooks, where good questions get found) feeds the
**factory** (automation that keeps answering them), which feeds the **showcase** (the app).

This table is the high-level view: what each area is for and where it stands. The individual
tasks are GitHub issues, grouped by the label shown. Update a row when an area's scope or
status really changes, not for every task.

| Area | What it's for | Built so far | Where it's headed | Issues |
|---|---|---|---|---|
| Research | Answer one basketball question at a time | Corner three case studies | Home/road, good vs. bad teams, back-to-backs | `type: research` |
| Data | Collect and store every team, player and game | Collector, play-by-play, shots, lineups, box scores, daily runs | Faster loads | `area: data` |
| App | Make it all easy to see and use | Every page, dark theme, Home / Props / Overview from the mockups, exports | Headline-first pages | `area: app` |
| Scouting | Prepare for an opponent | Scouting report, lineups, schemes | Opponent lineups, play types by player | `area: scouting` |
| Predictions | Who wins, by how much, how often it's right | Win probability, game picks, season outlook, live grading | Tune from live results, better inputs | `area: predictions` |
| Props | Player projections, checked against the market | Projections, injuries, sportsbook lines, grading | First honest read vs. the market | `area: props` |
| Beyond the game | The league around the games | Official injury report, fantasy page, award races | Salaries, draft, transactions, all-time comparisons | `area: league` |
| AI | Ask in plain English | Question box on a free local model | Follow-up questions, more accuracy | `area: ai` |
| Video | Positioning and spacing from game footage | Not started | Detect players, map the court, track spacing | `area: video` |
| Shipping | A real app on desktop and phone | Desktop window + icon on Windows, daily update, iPhone access over Tailscale | Standalone `.exe`, homelab, then maybe public | `area: shipping` |

The order of work is under "Next up" in [Current state](#current-state-update-this-section-every-session).

## Product principles (how to decide things)

1. **User-friendly first.** Point and click. No code needed to use it. Every number either
   explains itself or links to the Glossary.
2. **Visually appealing.** Clean charts, consistent colors (green good / red bad, flipped for
   defense), hover details, exportable images.
3. **Accessible.** Works for a casual fan and an analyst. Plain words before jargon.
4. **Fast.** Load one team / season / player at a time (`db.py`). Pre-compute heavy things
   when data grows.
5. **Public data, collected responsibly.** Prefer official/public APIs and published datasets.
   When scraping a site, check its terms and robots.txt, go slow (sleep between requests),
   and never republish someone else's data wholesale.

## Working agreement (how we work)

- **GitHub issues are the roadmap.** Planned work lives there, not in a file. Every issue gets
  one `type:` label and, when one fits, an `area:` label. `priority: next` = up next,
  `status: blocked` = waiting on something (say what in the issue).
- **Issues are closed by their pull request.** Work on a branch, open a PR into `main`, and put
  `Closes #12` in the PR description (one `Closes` per issue). Merging closes the issue; don't
  close finished work by hand. If a PR only does part of an issue, write `Part of #12` instead.
- **Docs stay current in the same PR:** this file (if scope or architecture changed),
  `docs/DEVLOG.md` (new entry at the top), and `docs/DATA.md` (if a table or column changed).
- **Use existing libraries, don't reinvent existing technology.** Before writing something
  by hand, check whether a well-known package already does it (pandas, nba_api, plotly,
  pdfplumber...). Add new ones to `requirements.txt`.
- **Format and check after every change:** `ruff format .` then `ruff check .` (settings in
  `ruff.toml`). Both must pass before handing code over or committing.
- **Explain the why, in small steps.** Every change should leave the code and the docs easier
  to understand, not just working.
- **Test on real data before handing over.** Check numbers against official totals when
  possible (e.g., rebuilt player points matched box scores 54/54).
- **Never hand-edit the database.** Everything in `data/` is rebuildable with `update.py`.
- **Ideas become issues labeled `idea` first**, then get scheduled (swap `idea` for an `area:`
  or `priority: next` label). Finish what's open before starting something new.
- **One question per notebook.** If a notebook starts answering two things, split it.
- **Check the sample size** before believing a number, and when a row looks weird, find out why
  before working around it.
- **Writing style for docs:** project-focused (not personal), casual and direct, short
  sentences, plain words.
- **No personal info in the repo:** no names, usernames, home paths, emails or anything that
  identifies the owner in code or docs. The repo may be public.

## Where it runs

| Machine | Path | Notes |
|---|---|---|
| Mac (Intel, macOS) | `~/Projects/nba-analytics` | Weekdays. Has 3 seasons of data. |
| Home PC (Windows) | `%USERPROFILE%\nba-analytics` | Runs the daily update (10:00) until the Dell is ready. Uses `py`, `.venv\Scripts\activate`. |
| Dell Latitude (idle) | — | Planned homelab box, on Windows (wiped, on Wi-Fi). Takes over the daily update from the home PC. The Mac keeps its own database. |

- Code syncs through GitHub: `github.com/dlj135/nba-analytics`.
- **The database does not sync** (too big for GitHub). Each machine has its own
  `data/nba.db`; copy the file or rebuild with `update.py`.
- Python 3.15. The dashboard is locked to `localhost` (`.streamlit/config.toml`).

## Architecture (one line each)

| File | Job |
|---|---|
| `update.py` | Collector: NBA.com → `data/nba.db`. `--season YYYY-YY` for history, `--skip-pbp` for fast. Only adds what's new. |
| `daily.py` | The unattended daily update: runs `update.main()`, logs to `data/logs/`, exits with an error if a step failed. |
| `setup_windows.ps1` | Schedules `daily.py` and makes the desktop icon. `-Phone` sets up iPhone access. `-NoDaily`, `-At`, `-Remove`. |
| `awards.py` | Award races (MVP, Defensive Player, Rookie, Sixth Man, Most Improved): one formula each in `RACES`, the 65-game rule, and a check against real votes (`python awards.py test`). |
| `ask.py` | The question box. A local model (Ollama, `qwen3.5:9b`) writes one SQL lookup on simple views; `check()` sends back known silent mistakes, `run()` is read-only, and the sentence is dropped if it has a number or player that isn't in the result. |
| `ask_test.py` | Scores it on 64 questions with hand-written answers. Run it after touching `ask.py`'s instructions or model. |
| `phone.py` | The copy of the app the iPhone opens: fixed port 8765, still localhost only, passed to the owner's own devices by `tailscale serve`. `python phone.py link` prints the address. |
| `desktop.py` | NBA Lab in its own window (pywebview over a hidden Streamlit on a free port). |
| `db.py` | All database reads, scoped to one team / season / player. |
| `fantasy.py` | Fantasy points by format, 7-day projections, 9-category values, opponent generosity. `python fantasy.py` prints the test. |
| `lineups.py` | Rebuilds the five players on the floor for every play from the sub log. |
| `projections.py` | Player prop projections (PTS/REB/AST/3PM): minutes x rate x opponent x pace x home, over/under chances from the real shape of past misses, walk-forward backtest, grading vs. sportsbook lines. `python projections.py` prints the track record. |
| `injuries.py` | Reads the NBA's official injury report PDF (pdfplumber). `python injuries.py` prints the newest one. |
| `odds.py` | Sportsbook lines from The Odds API (free key in `.env`, never committed). Credit-budgeted. |
| `availability.py` | Who's missing: past absences of regulars + the injury report, valued by Game Score above replacement. Feeds predictions and props. `games_missed()` = a team's record with and without each player. |
| `season.py` | Season outlook: simulates the rest of the schedule 10,000x → projected records, playoff and play-in odds. `python season.py` prints it. |
| `predict.py` | Pregame predictions: win chance (logistic) + projected margin (linear), with common-sense priors; walk-forward backtest. `python predict.py` prints the track record. |
| `metrics.py` | Possessions, off/def/net rating, on/off, clutch, game flow, season Four Factors, luck. |
| `winprob.py` | Win probability model (logistic regression on every play). `python winprob.py` trains + reports accuracy; `update.py` retrains it each run. |
| `app.py` | Streamlit dashboard "NBA Lab", soft dark theme with a grouped sidebar menu (League: Home, Games & picks, Props, Playoff race, Fantasy / Teams / Players / Learn: Track record, Glossary; only the open page runs; team pages have their own team picker): Home (game of the night, results, standings, leaders, upcoming games), Predictions (track record, upcoming picks with who's out, projected scores, why, season outlook), Props (player projections, model vs. lines, check a line, injury report),  Overview (+Four Factors, luck, comebacks/collapses), Game (+win probability, recap, box score), Shot Chart, Lineups, Schemes, Scouting (+download), Defense, Roster (+per game, games missed), Player (+card, game log), Compare, Glossary. |
| `ui.py` | The look: HTML cards and rows, table colors for the dark theme, plain column names. No data loading, no Streamlit. |
| `court.py` | Court drawing for notebooks (matplotlib). |
| `ruff.toml` | Formatter + linter settings (`ruff format .`, `ruff check .`). |
| `notebooks/` | One-question investigations (Celtics case studies). |
| `docs/` | DEVLOG, DATA (data dictionary), CHEATSHEET. |

Data sources: NBA.com stats via `nba_api` (regular season); the NBA's official injury report
(public PDF, one per run); The Odds API for lines (optional, free key). NBA.com blocks cloud
servers, so collection runs from a home or work machine, never a cloud host.

## Current state (update this section every session)

*Last updated: 2026-12-19*

- **Data:** 2024-25, 2025-26, 2026-27 (to date) on both machines. Home PC backfill checked 2026-12-19:
  1,230 games per past season, 82 per team, no gaps or duplicates, player points add up to team points.
- **App:** 19 pages, search, any team, any season, player pages, exports, recaps, glossary,
  win probability (v1), Predictions, Home tab with standings / leaders / upcoming games,
  box scores and player game logs.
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
- **Visual overhaul done (phase 1 2026-12-18, phases 2-4 2026-12-19):** dark theme, sidebar, Home, Props rows, Overview cards, tables.
- **Next up (in order; details in the `priority: next` issues):** more "beyond the game" data (salaries, draft,
  transactions) → speed → video tracking. The homelab (Windows) happens whenever there's time for hands-on setup.
  Win probability v2 (possession, timeouts) when there's a reason.

## Audiences (who it's for)

Fans (stories, recaps), analysts (efficiency, lineups, honest samples), coaches (scouting),
fantasy and prediction players (who wins, by how much, how often the model is right).
Predictions and props are framed as analysis and fun, never betting advice, and always show their
track record (props: vs. the market too).

## Known gotchas

- Play-by-play `actionNumber` isn't unique; `actionId` is.
- Sub rows list the player going **out**; the player coming in is only in the text.
- Names drop accents in sub text ("Gonzalez") but not in `playerName` ("González").
- Synergy spells `PRRollMan` / `PRRollman` both ways: compare lowercase.
- Tables hold every team and season: always filter by team and season.
- `MATCHUP` is usually `BOS vs. NYK` = home, but sometimes the home row reads `NYK @ BOS`.
  Use `winprob.is_home()`, which checks both.
- A `.venv` breaks if the folder moves: delete and rebuild it.
- app.py pages are `if PAGE == "key":` blocks (menu in `PAGES`). Only one runs, so a variable made in one page's block doesn't exist in another: shared things go above the pages.
- Scroll-to-top on page change uses `st.components.v1.html` (deprecated; `st.html` can't reach the page scroll). Check it if Streamlit is upgraded past 1.68.
- Heavy tests run in `update.py`, not the app: the props report card is saved to `props_model.json`; the app reads it. Props only load the latest season.
- Table colors: use `ui.DIVERGE` (good/bad), `ui.DIVERGE_R` (low is good) or `ui.GOOD`, not stock colormaps: those glare on dark.
- Cards are HTML (`st.html` + `ui.py`). Anything from data goes through `ui.esc`.
- A finished season has no games left: check `games_left(schedule)` before anything about upcoming games, and test past seasons too.
- Charts use the `nbalab` Plotly template and `theme=None` (so Streamlit's theme doesn't override it). Colors for the dark background: `GREEN`, `RED`, `INK` (light), `GOLD`, `BLUE`, `TEAM_COLORS`.
- NBA.com lists games while they're in progress (WL empty, partial stats). `update.py` skips them and `repair_unfinished()` cleans any that slipped in; every read filters `WL IS NOT NULL`. Keep it that way.
- Two programs writing `nba.db` at once can lock or damage it. `update.main()` takes `data/update.lock` and returns False if another run has it: never write around it.
- `update.py` steps swallow errors and print FAILED: `daily.py` looks for that in the log.
- **League pages never depend on a chosen team.** Team data (`T`, `games`, `shots`, `ACCENT`...) only exists on `TEAM_PAGES`. A league page that needs to narrow down uses `team_filter()`.
- Streamlit forgets a box when its page closes. The chosen team and player live in `st.session_state.team` / `.player`; `team_picker()` copies them into the box. Set those, not the box's own key, and don't give the boxes an `index=`.
- `PHONE` (from the browser's user agent) handles what CSS can't: chart heights, column order. Test phone layouts with a real phone user agent, not just a narrow window.
- Awards: the NBA Cup final counts toward the 65-game rule but its stats aren't in `player_games`; its minutes are in `player_roles.CUP_FINAL_MIN`. League exceptions are typed into `awards.EXCEPTIONS` by hand.
- `PlayerIndex` for a past season leaves out everyone still playing. Use `historical_nullable="1"` (the `players` table does).
- The question box: new questions go in `ask_test.py` with a hand-written answer *before* tuning. `FRESH` questions are never used for tuning; once you've tuned on them, move them up and write new ones.
- The views in `ask.py` are what the model sees. A new table needs a view and a line in `TABLES`.
- Streamlit only notices changed files while a page is open, so a long-running copy can mix new `app.py` with old modules. `forget_old_code()` at the top of `app.py` reloads them: keep it above the project imports. (`phone.py` itself still needs a restart.)
- The phone copy runs from this same folder, so whatever branch is checked out is what the phone shows.
- **No paid services.** Anything new has to be free to run (free tiers count).
- Never change `address = "localhost"` to reach the app from a phone, and never use `tailscale funnel` (that one is public). Streamlit also refuses pages from names it doesn't know: `phone.py` passes the Tailscale name in `server.corsAllowedOrigins`.
- On a phone the open menu covers the page: the script after the sidebar closes it on every page change.
- In `desktop.py`, wait for `window.events.shown` before touching `window.native`.
- Odds API credits are limited (500/month free). Never add a call without checking `odds.daily_budget`; lines skip if pulled <3 hours ago.
- Secrets (the Odds API key) live in `.env`, which `.gitignore` covers. Never paste a key into code or docs.
- Stat lines are lopsided (median under the mean), so a bell curve overrates the over.
  `projections.prob_over` uses the empirical miss shape instead.
- The injury PDF must be read by word position (`x_tolerance=1`); plain text squashes spaces and scrambles wrapped cells.
- The injury report spells names "Last, First" and with accents; match with `injuries.plain()`.
  Team names map to codes with `injuries.TEAM_CODES` (also used for sportsbook team names).
