# CLAUDE.md: project brief

**Read this first.** This file is the single source of truth for what this project is,
where it's going, and how we work on it. It's written for Claude (or any collaborator)
picking the project up cold, possibly weeks later. Keep it current: it gets updated in
the same session as any change that affects it.

Read next, in order: [ROADMAP.md](ROADMAP.md) (what's done / next),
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

Posting it publicly is **not** the main goal. Growing it into the most complete, useful tool
it can be is. It's also a learning project: Python, data, SQL, automation, homelab, and AI tools.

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

- **Docs stay current every session:** this file (if scope or architecture changed),
  `ROADMAP.md` (check boxes, add items), `docs/DEVLOG.md` (new entry at the top), and
  `docs/DATA.md` (if a table or column changed). Then commit and push.
- **Explain the why, in small steps.** Every change should leave the code and the docs easier
  to understand, not just working.
- **Test on real data before handing over.** Check numbers against official totals when
  possible (e.g., rebuilt player points matched box scores 54/54).
- **Never hand-edit the database.** Everything in `data/` is rebuildable with `update.py`.
- **Ideas go to the ROADMAP parking lot first**, then get scheduled.
- **Writing style for docs:** project-focused (not personal), casual and direct, short
  sentences, plain words.

## Where it runs

| Machine | Path | Notes |
|---|---|---|
| Mac (Intel, macOS) | `~/Projects/nba-analytics` | Weekdays. Has 3 seasons of data. |
| Home PC (Windows) | `C:\Users\Computer Head\nba-analytics` | Set up 2026-12-18. Uses `py`, `.venv\Scripts\activate`. |
| Dell Latitude (idle) | — | Planned homelab box: always-on updates + one shared database. |

- Code syncs through GitHub: `github.com/dlj135/nba-analytics`.
- **The database does not sync** (too big for GitHub). Each machine has its own
  `data/nba.db`; copy the file or rebuild with `update.py`.
- Python 3.15. The dashboard is locked to `localhost` (`.streamlit/config.toml`).

## Architecture (one line each)

| File | Job |
|---|---|
| `update.py` | Collector: NBA.com → `data/nba.db`. `--season YYYY-YY` for history, `--skip-pbp` for fast. Only adds what's new. |
| `db.py` | All database reads, scoped to one team / season / player. |
| `lineups.py` | Rebuilds the five players on the floor for every play from the sub log. |
| `predict.py` | Pregame predictions: win chance (logistic) + projected margin (linear), with common-sense priors; walk-forward backtest. `python predict.py` prints the track record. |
| `metrics.py` | Possessions, off/def/net rating, on/off, clutch, game flow. |
| `winprob.py` | Win probability model (logistic regression on every play). `python winprob.py` trains + reports accuracy; `update.py` retrains it each run. |
| `app.py` | Streamlit dashboard "NBA Lab": Home (results, standings, leaders, upcoming games), Predictions (track record, upcoming picks, projected scores, why),  Season (+comebacks/collapses), Game (+win probability, recap, box score), Shot Chart, Lineups, Schemes, Scouting (+download), Defense, Roster (+per game), Player (+card, game log), Compare, Glossary. |
| `court.py` | Court drawing for notebooks (matplotlib). |
| `notebooks/` | One-question investigations (Celtics case studies). |
| `docs/` | DEVLOG, DATA (data dictionary), CHEATSHEET. |

Data source today: NBA.com stats via `nba_api` (regular season). NBA.com blocks cloud
servers, so collection runs from a home or work machine, never a cloud host.

## Current state (update this section every session)

*Last updated: 2026-12-18*

- **Data:** 2024-25, 2025-26, 2026-27 (to date) on the Mac. Home PC is collecting 2026-27
  now; past seasons to be backfilled overnight.
- **App:** 13 tabs (new: Predictions), any team, any season, player pages, exports, recaps, glossary,
  win probability (v1), Home tab with standings / leaders / upcoming games, box scores
  and player game logs.
- **Not yet verified against live NBA.com:** the new `player_games` and `schedule` steps
  (written and tested on simulated data). Check the first `update.py` run after 2026-12-18.
- **Next up (in order):** homelab + automatic daily updates (unlocks alerts; needs Dill
  hands-on with the Latitude and a Windows vs. Ubuntu choice; planned for 2026-12-19) →
  predictions v2 (injuries, travel) → search + mobile + speed → "beyond the game" data (salaries, draft,
  fantasy) → AI question box → video tracking. Win probability v2 (possession, timeouts)
  when there's a reason.

## Audiences (who it's for)

Fans (stories, recaps), analysts (efficiency, lineups, honest samples), coaches (scouting),
fantasy and prediction players (who wins, by how much, how often the model is right).
Predictions are framed as analysis and fun, never betting advice, and always show their
track record.

## Known gotchas

- Play-by-play `actionNumber` isn't unique; `actionId` is.
- Sub rows list the player going **out**; the player coming in is only in the text.
- Names drop accents in sub text ("Gonzalez") but not in `playerName` ("González").
- Synergy spells `PRRollMan` / `PRRollman` both ways: compare lowercase.
- Tables hold every team and season: always filter by team and season.
- `MATCHUP` is usually `BOS vs. NYK` = home, but sometimes the home row reads `NYK @ BOS`.
  Use `winprob.is_home()`, which checks both.
- A `.venv` breaks if the folder moves: delete and rebuild it.
- Two programs writing `nba.db` at once can lock or damage it: one `update.py` at a time.
