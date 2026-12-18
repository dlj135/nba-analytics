# celtics-analytics

My basketball analytics lab. Real NBA data, my own questions, my own tools.

## Why this exists

Google can tell me the Celtics' record. It can't tell me which lineup defends
the pick-and-roll best, or whether the bench keeps blowing leads in the
second quarter, or a stat I invented myself. That's the point of this repo:
**answer the questions nobody's already answered.**

The bigger dream is that this grows into something a front office or a
basketball game studio would look at and go "who built this?" Pipe dream
maybe, but every piece here teaches me something real along the way:
data, Python, automation, AI, and a lot more basketball.

## Where things stand

- **What's done, what's next, where it's going:** [ROADMAP.md](ROADMAP.md)
- **What happened each session (wins, gotchas, findings):** [docs/DEVLOG.md](docs/DEVLOG.md)
- **Commands and concepts I keep needing:** [docs/CHEATSHEET.md](docs/CHEATSHEET.md)

## What's in here

| Path | What it is |
|---|---|
| `update.py` | **The collector.** Pulls games and shots (all 30 teams), Celtics play-by-play, Synergy play types, and who-guarded-whom matchups into `data/nba.db`. Run it whenever. |
| `app.py` | **The dashboard.** Point-and-click Celtics Lab: Season, Game, Shot Chart, Lineups, Schemes, Scouting, Defense, Players, Compare, plus a clutch-only switch. `streamlit run app.py` |
| `metrics.py` | Analyst math: possessions, offensive/defensive/net rating per lineup, score flow per game. |
| `lineups.py` | Rebuilds who was on the floor for every play from the substitution log. |
| `court.py` | Draws an NBA court and shot charts. Any notebook can import it. |
| `first_pull.py` | My very first script. Prints the Celtics' last 10 games. Kept for nostalgia. |
| `notebooks/` | Jupyter notebooks. This is the lab, where I explore questions. |
| `data/` | The local database. **Not on GitHub on purpose**: `update.py` can rebuild it anytime. |
| `requirements.txt` | Every Python package this project needs, with exact versions. |

## Setting up a new computer

You do this once per machine.

1. Install **Git** and **Python 3** (python.org).
2. Clone the repo and go into it:
   ```
   git clone https://github.com/dlj135/celtics-analytics.git
   cd celtics-analytics
   ```
3. Make the project's private Python environment and install everything:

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
4. Build the database: `python update.py`

The first `git push` on a new machine asks for a username and password.
The password is a **GitHub personal access token**, not my real password
(GitHub > Settings > Developer settings > Fine-grained tokens, Contents: Read and write).

## Every session

```
cd ~/Projects/celtics-analytics      # get into the project
git pull                             # grab whatever I pushed from the other computer
source .venv/bin/activate            # turn on the environment (Windows: .venv\Scripts\activate)
python update.py                     # refresh the data
streamlit run app.py                 # open the dashboard (point and click)
jupyter lab                          # or open the lab (notebooks, for digging deeper)
```

And before I walk away:

```
git add .
git commit -m "what I did"
git push                             # don't forget this one
```

## Data source

Everything comes from NBA.com's stats site through the
[`nba_api`](https://github.com/swar/nba_api) Python package. Free, no key
needed. It can be slow or flaky sometimes, so if a pull times out, run it again.
