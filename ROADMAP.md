# Roadmap: nba-analytics

**The goal:** NBA Lab becomes the one place to go for basketball knowledge: every team,
player and game, plus the business around it (salaries, the draft, fantasy). Useful, clear
and good-looking enough that there's no reason to google a stat or open a box score anywhere
else. Full vision and working agreement: [CLAUDE.md](CLAUDE.md).

How it fits together: the **lab** (notebooks, where good questions get found) feeds the
**factory** (automation that keeps answering them), which feeds the **showcase** (the app).

`[x]` done, `[ ]` not yet. Newest progress also goes in [docs/DEVLOG.md](docs/DEVLOG.md).

## Rules of the road

1. **Every session ends with the docs updated and a push:** DEVLOG entry, ROADMAP boxes, `CLAUDE.md` "Current state", `docs/DATA.md` if tables changed. Nobody should ever have to guess.
2. **One question per notebook.** If a notebook starts answering two things, split it.
3. **Data is never edited by hand.** Everything in `data/` can be rebuilt by running `update.py`.
4. **New ideas go to the parking lot first,** not straight into the build. Finish what's open.
5. **Check the sample size** before believing a number. How many games is this based on?
6. **When a row looks weird, find out why** before working around it.

---

## Phase 0: Setup
- [x] GitHub repo with README and Python `.gitignore`
- [x] Mac: Git, Python 3.15, `.venv`, `nba_api` + `pandas` + `matplotlib`
- [x] First commit and push (personal access token in Keychain)
- [x] Jupyter Lab installed
- [x] Home PC set up (clone, venv, `pip install -r requirements.txt`): 2026-12-18
- [ ] VS Code on both machines
- [x] ruff formatter + linter (`ruff.toml`), run after every change

## Phase 1: Explore (the lab)
- [x] First data pull: Celtics' last 10 games
- [x] Notebook: home vs. road
- [ ] Home vs. road three-point shooting (`FG3_PCT`)
- [x] Notebook reading from the database instead of NBA.com
- [ ] How Boston does against good teams vs. bad teams
- [ ] Back-to-backs: does the second night hurt?
- [x] Points per shot by zone (left corner 3 = 1.40, mid-range = 0.80)
- [x] **The Corner Mystery** (`notebooks/corners.ipynb`): why is Boston 46.5% from the left corner but 36.1% from the right? Verdict: a lead, not a conclusion
- [x] **Who Sets Up the Corners?** (`notebooks/assists.ipynb`): match shots to play-by-play, find the passer on every corner make
- [x] **The Pritchard Effect** (`notebooks/lineups.ipynb`): corner threes with each player on vs. off the floor. Verdict: not Pritchard, it's the starters' cold right corner
- [ ] Starters' right corner deep dive
- [ ] Write-up: "How I almost fooled myself" (corner mystery). Optional, not a priority

## Phase 2: Data foundation (the factory)
- [x] `update.py` collector: every team, every game, saved to SQLite, skips duplicates
- [ ] Player box scores for every game
- [x] Shot data with court x/y locations (all 30 teams)
- [x] Play-by-play (every game, every team, one request per new game)
- [x] Lineup data (5-man units): rebuilt from play-by-play subs in `lineups.py`, 100% complete
- [ ] Run `update.py` automatically every morning (homelab or Mac `launchd`)

## Phase 3: Visuals
- [x] Shot chart drawn on a real court diagram (`notebooks/shot_chart.ipynb`)
- [x] `court.py`: court drawing as a reusable module
- [x] League-average comparison + image export
- [ ] Heat maps (hexbin) as an option on shot charts
- [x] Lineup comparison (net rating leaderboard)
- [x] Rolling trends (Player page)

## Phase 4: The showcase
- [x] Streamlit dashboard v1 (`app.py`): Season, Shot Chart, Lineups on/off, Players tabs + a refresh button
- [x] Dashboard v2: **Game** tab (score flow, shots both teams, lineup +/-), **lineup net rating leaderboard**, **Schemes** tab (Synergy play types O/D vs league, opponent matchup preview, who runs what, who guards whom + switching), **Defense** tab (opponent shots vs Boston vs league), league-average comparison in every zone table
- [x] Clutch filter (sidebar switch: last 5 min of 4th/OT, within 5)
- [x] Player vs player side by side (Compare tab)
- [x] Rolling 10-game trends (Players tab)
- [x] Scouting report (pick an opponent: ratings + NBA ranks, keys to the game, biggest danger, how they shoot, who shoots)
- [x] Export a scouting report (HTML, print to PDF)
- [ ] Opponent lineups and play types by player for scouting
- [x] Auto-generated recap for every game (Game tab)
- [ ] Alerts (Discord/email) when something unusual happens

## Phase 4.5: League-wide (the big product moves)
- [x] **Any team:** team + season pickers, every tab works for all 30 teams
- [x] **History:** `update.py --season` backfills past seasons; season picker in the app
- [x] Renamed: celtics-analytics → **nba-analytics**, Celtics Lab → **NBA Lab**
- [x] Data dictionary (`docs/DATA.md`)
- [x] Backfill 2025-26 (full season: 1,230 games, checked)
- [x] Backfill 2024-25 (full season: 1,230 games, checked)
- [x] Home PC: repo cloned, collecting 2026-27
- [ ] Home PC: backfill 2025-26 and 2024-25 (overnight)
- [x] Dashboard locked to this computer (`.streamlit/config.toml`)
- [x] **Player pages:** any player in the league, with percentile, trends, play types, matchups, on/off, season-by-season
- [x] **Shareable exports:** branded 2x PNG on every chart, player card image, downloadable scouting report (HTML/PDF), recap text
- [x] **Game recaps:** scorers, biggest run, comeback / blown lead, lead changes, stat of the night, best lineup
- [ ] Alerts when something unusual happens (needs automatic updates first)
- [x] **Win probability v1:** score + time + home court + pregame strength, logistic regression (`winprob.py`); WP chart, recap lines, comebacks/collapses/drama
- [ ] Win probability v2: possession, timeouts, fouls (sharpens the last minute)
- [x] Pregame predictions for upcoming games (Home tab)
- [x] **Predictions tab** (`predict.py`): pregame win chance + projected score/spread using season strength, recent form, rest and back-to-backs; common-sense priors; walk-forward track record; "what's driving it" breakdown; recent picks ✅/❌
- [x] Predictions v2: who's out (`availability.py`: past absences + injury report, valued by Game Score above replacement)
- [ ] Predictions v3: travel, player-level strength, trades
- [x] **Season outlook** (`season.py`): 10,000 simulated seasons → projected record, win range, playoff / top-6 / play-in / 1-seed odds, play-in simulated
- [ ] Season outlook v2: real tiebreakers (head-to-head, division), lottery odds
- [x] Glossary tab (net rating, eFG%, PPP, play types, zones, matchups, reading numbers honestly)
- [ ] League ranks/percentiles next to more numbers
- [ ] Pre-compute heavy stuff (lineups) so big seasons stay fast

## Phase 4.6: Everyday use (make it the first place to look)
- [x] Home page: latest results, top performances, standings (East/West with GB, net, last 10, streak), league leaders, upcoming games with pregame win chances
- [x] Player box scores for every game (`player_games`), box score in the Game tab, game log + per-game averages on Player pages, per-game table on Roster
- [ ] Global search: type any player or team, jump straight to their page (Player tab search works today)
- [ ] Mobile-friendly layouts
- [ ] Faster loads as data grows (pre-computed tables)

## Phase 4.8: Props, injuries and the market
For people looking at player props and sportsbook lines. Analysis, never betting advice:
the track record vs. the market is always shown, and the books usually win.
- [x] **Step 1: player prop projections** (`projections.py`): points, rebounds, assists, threes
  from minutes x per-minute rate x opponent x pace x home; over/under chances from the real
  (lopsided) shape of past misses; walk-forward backtest vs. a season-average baseline
- [x] **🎲 Props tab:** projections for upcoming games, opponent factor, check any line (chance
  of over, hit rates last 5 / 10 / season, last-20 chart), context notes
- [x] **Step 2: injuries** (`injuries.py`): the league's official injury report PDF, saved each
  `update.py` run (`injuries` table); Out/Doubtful players dropped and their minutes shared out
- [x] Verify the injury PDF parser against a real report (rebuilt to read word positions: 163/163 rows)
- [x] **Step 3: sportsbook lines** (`odds.py`, The Odds API free plan): game lines + points props,
  vig removed, consensus across books; model vs. market table in the Props tab
- [x] Grading vs. the market: every run saves projections (`projections_log`); once games finish
  they're scored against the last line before tip-off (Brier: model vs. market)
- [x] Get a free Odds API key and put it in `.env` (lines collect every run)
- [ ] A few weeks of lines → first honest read on model vs. market
- [x] Teammates out: minutes share learned from past games (~42%), usage bump learned per stat (small so far), "already out a while" handled
- [ ] Blowout risk, back-to-back minutes
- [x] More prop markets: rebounds, assists, threes when the daily credit budget allows (`odds.daily_budget`); lines skip if pulled in the last 3 hours
- [x] Use injuries in the game predictions too (who's out → team strength)
- [ ] Team-level: model spread/total vs. the market's, line movement over the day

## Phase 4.9: Learning from itself
Every model already retrains on every new game. This phase adds the honest check: predictions
frozen before tip-off, graded after, and (once there's enough) tuned from what went wrong.
- [x] Save game picks every run (`predictions_log`), props projections (`projections_log`), season outlook (`season_log`)
- [x] Live track record in the Predictions tab: accuracy, Brier, margin miss, live vs. simulated test, calibration
- [x] Season outlook over time chart (playoff odds + projected wins by day)
- [x] Odds API credit tracker (sidebar), optional `ODDS_DAILY_MAX` cap
- [ ] ~200+ graded picks (about 3 weeks): first calibration check
- [x] Auto-tuning built: win chances recalibrated from live results (Platt scaling), switches itself on at 200 graded games, re-fit every update
- [ ] Next tuning steps: priors and blend weights from live data
- [ ] Props: grade vs. results AND lines; tune the minutes share / usage bump from live data
- [ ] Model versions side by side (when a change ships, compare old vs. new on the same games)

## Phase 4.10: Visual overhaul
Easier on the eyes, less wall-of-numbers. One tab at a time, mockup first.
- [x] Mockup: layout, typography, spacing, card style (Design canvas "NBA Lab visual overhaul": Home, My team, Props)
- [x] Phase 1: soft dark theme, Inter + Space Grotesk, grouped sidebar menu replacing 14 tabs (only the open page runs), team-tinted header band, one chart template, Deploy button hidden
- [x] Team colors as a soft accent (header band, `TEAM_COLORS` in app.py)
- [ ] Phase 2: Home as in the mockup (your team tonight, "what are you here for?", game cards with win bars)
- [ ] Phase 3: Props rows (line tick vs. projection dot), Team overview headline cards
- [x] Overview: schedule strength (+ adjusted net rating), rolling 10-game form, who drives it (on/off for the roster); margin bars removed
- [x] Game recaps: plays that decided it, Four Factors for the game, shot quality vs. shot making
- [ ] Overview ideas not picked yet: season Four Factors with ranks, luck check (record vs. point differential)
- [ ] Phase 4: the deeper pages, dataframe styling for dark (gradients), friendlier column names
- [ ] Headline-first pages: the 3-4 numbers that matter up top, details in expanders
- [x] Consistent chart style (one theme for every Plotly chart: `nbalab` template)
- [ ] Mobile-friendly layouts

## Phase 4.7: Beyond the game
Public data only, collected responsibly (check terms, go slow, don't republish wholesale).
- [ ] **Salaries and contracts:** player salaries, team payroll, cap space, contract length
- [ ] **Draft:** draft history by pick, prospects, mock-draft style tools, draft pick value
- [ ] **Fantasy:** fantasy points by scoring format, trends, waiver-wire risers, schedule strength
- [ ] **Injuries and availability:** who's out (official report: done, Phase 4.8), games missed, how teams play without them
- [ ] **Transactions:** trades, signings, waivers, with how the numbers changed after
- [ ] **Awards and history:** MVP/ROY races, all-time comparisons

## Phase 5: AI layer
- [ ] Ask questions in plain English, get answers from my own database
- [ ] Bring in Claude Code as a coding partner

## Phase 6: Video (true positioning and spacing, the stuff tracking cameras see)
- [ ] Detect players in broadcast footage (YOLO)
- [ ] Map them onto a 2D court (homography)
- [ ] Track spacing and movement on real possessions

## Phase 7: Ship it as an app (desktop + mobile)
The goal: an app you download, not a website. Maybe one day a small site with a download link.
Order matters: each step builds on the one before.
- [ ] **Homelab first** (Phase 2 item): one always-on machine that runs `update.py` and holds the database. Every later step reads from it.
- [ ] **Desktop app (personal):** the current app in its own window with an icon, no browser tab or terminal. Likely route: a small launcher (pywebview) packaged with PyInstaller into a Windows .exe / Mac .app.
- [ ] **Phone (personal):** phones can't run Python or collect data, so the phone app talks to the homelab privately (e.g. over Tailscale, nothing open to the internet). Route to decide: a real mobile app (React Native / Flutter) vs. a phone-friendly view of the desktop app.
- [ ] **A private data service on the homelab** (an API the apps read from) so desktop and phone show the same numbers.
- [ ] **Before shipping to anyone else:** data licensing (NBA.com stats and the Odds API have terms against redistribution/commercial use; a public app needs licensed data), app-store rules for betting-related content, privacy, cost of servers.
- [ ] **Landing page with a download link** (static page, e.g. GitHub Pages).

---

## Idea parking lot
Ideas that aren't scheduled yet. Throw anything here.

- A stat I invent and name myself
- Bench lead protection: when do leads get lost and who's on the floor?
- Pick-and-roll defense by lineup
- Connect it to the basketball deckbuilder: real player tendencies as card stats?
