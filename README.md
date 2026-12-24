# nba-analytics

A basketball analytics lab built on real NBA data. It pulls every shot, play,
lineup and matchup from NBA.com for all 30 teams, stores it locally, and turns
it into a point-and-click dashboard for digging into how teams and players
actually play. (It started as a Celtics project, so Boston is the default team
and the notebooks are Celtics case studies.)

## Why

Box scores and standings are easy to find. The interesting stuff isn't:
which lineups actually win their minutes, where a team gets its best looks,
what a team does in close games, how two teams match up action by action.
This project is built to answer those questions directly from the raw data,
and to grow into the one place to go for everything around the league:
salaries, the draft, fantasy, injuries and more.

## What you can do with it

Run `streamlit run app.py` and you get **NBA Lab**: a calm dark dashboard with a
menu in the sidebar (League, Teams, Players, Learn). League pages cover everyone. Team pages have
a **team picker** at the top and take on that team's color. The **season** is in the sidebar:

| Tab | What it shows |
|---|---|
| 🏠 Home | Latest results, top performances, standings, league leaders, upcoming games with win chances |
| 🔮 Predictions | Upcoming games: who wins, win chance, projected score, spread, who's out, why, the model's track record, and a **season outlook** (projected records, playoff and play-in odds from 10,000 simulated seasons) |
| 🏆 Playoff race | Projected records and playoff, play-in and 1-seed odds for every team, from 10,000 simulated seasons |
| ✅ Track record | Where the app grades itself: game picks and props, tested on past games and live, with plain-English explanations |
| 🎲 Props | Projected points, rebounds, assists and threes for upcoming games, adjusted for injuries, opponent and pace. Check any line (chance of the over, hit rates), compare to sportsbook lines, read the official injury report. Model estimates, not guarantees |
| 📊 Overview | Record, home/road, offensive/defensive/net rating, the Four Factors with league ranks, a luck check, form, who drives it |
| 🏀 Game | Any game's **win probability** or lead over all 48 minutes, an auto-written **recap** (scorers, biggest run, comebacks, stat of the night), the **box score**, both teams' shot charts, lineup +/- |
| 🎯 Shot Chart | Every shot, filterable by player, quarter, 2s/3s, home/road, dates. Hover for details. Zone breakdown vs. the league |
| 👥 Lineups | Net rating for every five-man group, plus an on/off explorer (who's on, who's off, what happens) |
| 🧠 Schemes | Play types (pick-and-roll, spot-up, isolation...) on offense and defense vs. the league, who runs what, who guards whom |
| 📋 Scouting | Pick an opponent: ratings and NBA ranks, keys to the game, biggest danger, how they shoot. **Downloadable report** |
| 🛡️ Defense | Every shot opponents took against the team, zone by zone vs. the league |
| 🏆 Fantasy | Rankings in any scoring format (or your league's own), 9-category values, players on the rise, and who plays most over the next 7 days |
| 🎓 Draft | Every pick since 1947: who took him, where he came from, and what his career became. Plus what each pick is worth, the biggest steals and misses, and the next class of prospects |
| 🔁 Transactions | Trades, signings and cuts, and how players did after changing teams |
| 💰 Salaries | Every team's payroll against the cap, luxury tax and aprons, room under the cap, and every player's contract |
| 🧑 Roster | Per-game numbers and shooting profiles for everyone on the team, plus games missed and how the team did without each player |
| 🔎 Player | A page for any player in the league: per-game averages, game log, shot chart, zones vs. league, percentile, trends, play types, who guards him / who he guards, on/off, season-by-season history |
| ⚔️ Compare | Any two players in the league side by side |
| 📖 Glossary | Plain-English definitions of every stat in the app |

**Search** at the top of the sidebar jumps to any player or team. Shots, Lineups and Roster have a **clutch switch** (last 5 minutes, within 5 points).
There's also a **Pull latest games** button to refresh the data without leaving the app.
Every page also fits a phone screen: see [On your iPhone](#on-your-iphone).

**Sharing:** on a computer, every chart has a camera icon that downloads a branded, high-res PNG.
Player pages have a one-image **player card**, the Scouting tab exports a full report
(HTML, works offline, print to PDF from the browser), and game recaps export as text.

## Project docs

- **[CLAUDE.md](CLAUDE.md):** how we work: principles, rules, where it runs. Rules for each area are in `.claude/rules/`.
- **[docs/PROJECT.md](docs/PROJECT.md):** vision, scope, current state and audiences
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md):** what each file does, and the data sources
- **[GitHub issues](https://github.com/dlj135/nba-analytics/issues):** what's next and where it's headed, sorted by label
- **[docs/DEVLOG.md](docs/DEVLOG.md):** session-by-session notes: what got built, what got found, what went wrong
- **[docs/DATA.md](docs/DATA.md):** every table in the database, what's in it, and how it gets updated
- **[docs/CHEATSHEET.md](docs/CHEATSHEET.md):** Git, Python, Jupyter and pandas basics used in this project

## What's in here

| Path | What it is |
|---|---|
| `update.py` | **The collector.** Pulls games, shots, play-by-play, Synergy play types and who-guarded-whom matchups for all 30 teams into `data/nba.db`. Safe to run anytime: it only adds what's new. `--season 2025-26` backfills a past season. |
| `db.py` | Reads from the database one team / season / player at a time, so the app stays fast as the data grows. |
| `app.py` | **The dashboard.** NBA Lab, run with `streamlit run app.py`. |
| `context_mcp.py` | For developing: lets AI tools read one part of the code at a time, which is cheaper. |
| `codex_review.py` | For developing: gets a second opinion on a change from OpenAI's Codex. |
| `ui.py` | The look: cards, rows, table colors, column names. |
| `desktop.py` | Opens NBA Lab in its own window, no browser or terminal. |
| `fantasy.py` | Fantasy points, projections and category values. `python fantasy.py` prints the test behind them. |
| `daily.py` | The unattended morning update. Writes logs to `data/logs/`. |
| `awards.py` | The award races and the 65-game rule. |
| `draft_value.py` | What a draft pick is worth. `python draft_value.py` checks it against a published study. |
| `moves.py` | Trades, signings and waivers, and how players did after changing teams. |
| `prospects.py` | The next draft class: ranking from Ultimate Big Board, college stats from CollegeBasketballData. |
| `contracts.py` | Salaries, contracts and team payrolls, from Basketball-Reference. |
| `ask.py` | The question box: plain English in, a checked database lookup out. `ask_test.py` scores it. |
| `phone.py` | Runs the copy of the app your phone opens, over Tailscale. |
| `setup_windows.ps1` | Windows: adds the desktop icon, schedules the daily update, turns on phone access (`-Phone`). |
| `predict.py` | Pregame predictions. `python predict.py` prints how often it's been right. |
| `availability.py` | Who's missing each game, and how much it matters. |
| `season.py` | Season outlook. `python season.py` prints projected standings and playoff odds. |
| `projections.py` | Player prop projections. `python projections.py` prints how close they land. |
| `injuries.py` | Reads the NBA's official injury report. `python injuries.py` prints the newest one. |
| `odds.py` | Sportsbook lines from The Odds API (optional, free key). |
| `winprob.py` | Win probability model. `python winprob.py` trains it and prints how accurate it is. |
| `metrics.py` | The analyst math: possessions, offensive/defensive/net rating per lineup, score flow, clutch situations. |
| `lineups.py` | Rebuilds which five players were on the floor for every play, using the substitution log. |
| `court.py` | Draws an NBA court and shot charts for the notebooks. |
| `notebooks/` | Jupyter notebooks for deeper, one-question investigations (like the corner three mystery). |
| `first_pull.py` | The project's very first script. Prints the Celtics' last 10 games. |
| `data/` | The local database. **Not on GitHub on purpose:** `update.py` rebuilds it anytime. |
| `requirements.txt` | Every Python package the project needs, with exact versions. |

## Setup

Once per computer.

1. Install **Git** and **Python 3** (python.org).
2. Clone the repo and go into it:
   ```
   git clone https://github.com/dlj135/nba-analytics.git
   cd nba-analytics
   ```
3. Create the project's Python environment and install everything:

   **Mac**
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
   **Windows**
   ```
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Build the database: `python update.py` (around 10 minutes the first time)
5. Optional, for sportsbook lines: get a free key at [the-odds-api.com](https://the-odds-api.com)
   and put `ODDS_API_KEY=your_key` in a file named `.env` in the project folder. It stays on
   your computer (`.env` is in `.gitignore`). For prospects' college stats, do the same with
   `CBBD_API_KEY=your_key` from [collegebasketballdata.com](https://collegebasketballdata.com/key)
6. Optional, for history: `python update.py --season 2025-26` for each past season you want
   (about 20 minutes each, or add `--skip-pbp` for a 2-minute version without lineups)

7. Optional, Windows: a desktop icon and an automatic update every morning at 10:
   ```
   powershell -ExecutionPolicy Bypass -File setup_windows.ps1
   ```
   Only one computer should do the daily update. On the others add `-NoDaily` for just the icon.
   `-At 11:30am` changes the time, `-Remove` undoes it all.

The first `git push` from a new machine asks for a username and password.
The password is a **GitHub personal access token**, not an account password
(GitHub > Settings > Developer settings > Fine-grained tokens, Contents: Read and write).

## Ask a question

The **Ask a question** page answers things like "best left corner three point shooter" in plain English. It's free and
private: the AI model runs on your own computer. It wants a graphics card with about 8 GB of memory.

1. Install [Ollama](https://ollama.com/download).
2. Run `ollama pull qwen3.5:9b` once (6.6 GB).

It starts with the computer, so there's nothing to run after that. It can be wrong, so every answer shows its table and
how it was looked up.

## On your iPhone

Free and private. The app stays on the computer, and only devices signed in to your Tailscale account can open it.
The computer has to be on, awake and logged in.

1. On the computer: install [Tailscale](https://tailscale.com/download) and sign in (the free Personal plan).
2. On the iPhone: install **Tailscale** from the App Store, sign in with the **same account**, and allow the VPN.
3. On the computer: open **Terminal as administrator** (right-click the Start button), go to the project folder, and run
   ```
   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -Phone
   ```
   It prints an address and a QR code. If it prints a Tailscale link first, open that and approve it.
4. On the iPhone: scan the code with the camera so it opens in **Safari**. Then **Share > Add to Home Screen**.

From then on, tap the icon. If it won't load, check that Tailscale is on and the computer is awake.

## Day to day

```
cd ~/Projects/nba-analytics          # into the project
git pull                             # grab changes pushed from another computer
source .venv/bin/activate            # turn on the environment (Windows: .venv\Scripts\activate)
python update.py                     # refresh the data
python desktop.py                    # open NBA Lab in its own window (or use the desktop icon)
streamlit run app.py                 # or open it in the browser
jupyter lab                          # or open the notebooks for deeper digging
```

Before closing up:

```
git add .
git commit -m "what changed"
git push
```

## Data

Stats come from NBA.com's stats site through the
[`nba_api`](https://github.com/swar/nba_api) Python package. Free, no key
needed. NBA.com can be slow or flaky, so if a pull times out, just run it again.
Injuries come from the league's official injury report (a public PDF, one per run).
Sportsbook lines are optional, from The Odds API's free plan.

Props and predictions are model estimates, not guarantees. You can lose money.
Only bet what you can afford to lose, and only where it's legal for you. Need
help? Call 1-800-GAMBLER (US). Every model in the app shows its track record,
and sportsbooks are hard to beat.

A note on what public data can and can't do: shot locations, play-by-play,
play types and matchups are all public. Full player positioning and spacing
(where all 10 players are on every frame) comes from optical tracking that
isn't public. That piece is planned as a computer vision project.
