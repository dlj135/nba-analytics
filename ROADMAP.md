# Roadmap: nba-analytics

The big picture: **lab** (notebooks, where I find good questions) feeds the
**factory** (automation that keeps answering them without me), which feeds
the **showcase** (stuff people can see and use).

`[x]` done, `[ ]` not yet. Newest progress also goes in [docs/DEVLOG.md](docs/DEVLOG.md).

## Rules of the road

1. **Every session ends with a DEVLOG entry and a push.** Future me should never have to guess.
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
- [ ] Home PC set up (clone, venv, `pip install -r requirements.txt`)
- [ ] VS Code on both machines

## Phase 1: Explore (the lab)
- [x] First data pull: Celtics' last 10 games
- [x] Notebook: home vs. road
- [ ] Home vs. road three-point shooting (`FG3_PCT`)
- [x] Notebook reading from the database instead of NBA.com
- [ ] How Boston does against good teams vs. bad teams
- [ ] Back-to-backs: does the second night hurt?
- [x] Points per shot by zone (left corner 3 = 1.40, mid-range = 0.80)
- [ ] **The Corner Mystery** (`notebooks/corners.ipynb`): why is Boston 46.5% from the left corner but 36.1% from the right?
- [x] **Who Sets Up the Corners?** (`notebooks/assists.ipynb`): match shots to play-by-play, find the passer on every corner make
- [x] **The Pritchard Effect** (`notebooks/lineups.ipynb`): corner threes with each player on vs. off the floor. Verdict: not Pritchard, it's the starters' cold right corner
- [ ] Starters' right corner deep dive
- [ ] Draft post: "How I almost fooled myself" (corner mystery write-up)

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
- [ ] Shot chart polish: hexbin/heat map, league-average comparison, export as image for posting
- [x] Lineup comparison (net rating leaderboard)
- [ ] Rolling trends (last 10 games, not just season averages)

## Phase 4: The showcase
- [x] Streamlit dashboard v1 (`app.py`): Season, Shot Chart, Lineups on/off, Players tabs + a refresh button
- [x] Dashboard v2: **Game** tab (score flow, shots both teams, lineup +/-), **lineup net rating leaderboard**, **Schemes** tab (Synergy play types O/D vs league, opponent matchup preview, who runs what, who guards whom + switching), **Defense** tab (opponent shots vs Boston vs league), league-average comparison in every zone table
- [x] Clutch filter (sidebar switch: last 5 min of 4th/OT, within 5)
- [x] Player vs player side by side (Compare tab)
- [x] Rolling 10-game trends (Players tab)
- [x] Scouting report (pick an opponent: ratings + NBA ranks, keys to the game, biggest danger, how they shoot, who shoots)
- [ ] Export a scouting report as a PDF / image to share
- [ ] Opponent lineups and play types by player for scouting
- [ ] Auto-generated recap after every game
- [ ] Alerts (Discord/email) when something unusual happens
- [ ] First LinkedIn post

## Phase 4.5: League-wide (the big product moves)
- [x] **Any team:** team + season pickers, every tab works for all 30 teams
- [x] **History:** `update.py --season` backfills past seasons; season picker in the app
- [x] Renamed: celtics-analytics → **nba-analytics**, Celtics Lab → **NBA Lab**
- [x] Data dictionary (`docs/DATA.md`)
- [x] Backfill 2025-26 (full season: 1,230 games, checked)
- [x] Backfill 2024-25 (full season: 1,230 games, checked)
- [ ] Home PC: clone repo, copy `data/nba.db` over
- [x] Dashboard locked to this computer (`.streamlit/config.toml`)
- [x] **Player pages:** any player in the league, with percentile, trends, play types, matchups, on/off, season-by-season
- [x] **Shareable exports:** branded 2x PNG on every chart, player card image, downloadable scouting report (HTML/PDF), recap text
- [x] **Game recaps:** scorers, biggest run, comeback / blown lead, lead changes, stat of the night, best lineup
- [ ] Alerts when something unusual happens (needs automatic updates first)
- [ ] **Prediction:** win probability, simple projections
- [x] Glossary tab (net rating, eFG%, PPP, play types, zones, matchups, reading numbers honestly)
- [ ] League ranks/percentiles next to more numbers
- [ ] Pre-compute heavy stuff (lineups) so big seasons stay fast

## Phase 5: AI layer
- [ ] Ask questions in plain English, get answers from my own database
- [ ] Bring in Claude Code as a coding partner

## Phase 6: Video (true positioning and spacing, the stuff tracking cameras see)
- [ ] Detect players in broadcast footage (YOLO)
- [ ] Map them onto a 2D court (homography)
- [ ] Track spacing and movement on real possessions

---

## Idea parking lot
Ideas that aren't scheduled yet. Throw anything here.

- A stat I invent and name myself
- Bench lead protection: when do leads get lost and who's on the floor?
- Pick-and-roll defense by lineup
- Clutch performance (last 5 minutes, within 5 points)
- Connect it to the basketball deckbuilder: real player tendencies as card stats?
