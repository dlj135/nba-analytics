# Cheatsheet: nba-analytics

Stuff I keep needing, plus the *why* so it actually sticks.

## Git: the loop

| Command | What it does |
|---|---|
| `git status` | "What's going on?" Run it whenever unsure. Red = changed but not staged. Green = staged. |
| `git add .` | Stage every change for the next snapshot. |
| `git commit -m "msg"` | Save a snapshot **on this computer only**. |
| `git push` | Upload my snapshots to GitHub. |
| `git pull` | Download the latest from GitHub. |

**Commit vs. push** is the big one. Commit = saving a file on my computer.
Push = uploading it to the cloud. Pull = downloading it on another computer.
If I commit at work and forget to push, home can't see it. **Push before leaving.**

`origin` = Git's nickname for the copy on GitHub. `main` = the main branch.

## Collecting data

| Command | What it does |
|---|---|
| `python update.py` | Refresh the current season (only grabs what's new) |
| `python update.py --season 2025-26` | Backfill a past season, one time (~20 min) |
| `python update.py --season 2024-25 --skip-pbp` | Past season without play-by-play (~2 min, no lineups) |
| `python desktop.py` | Open NBA Lab in its own window |
| `powershell -ExecutionPolicy Bypass -File setup_windows.ps1` | Windows: desktop icon + daily update at 10:00 (`-NoDaily`, `-At`, `-Remove`) |
| `powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -Phone` | iPhone access, once, in an administrator Terminal (needs Tailscale) |
| `python awards.py` | Print the award races (`python awards.py test` checks them against real votes) |
| `python draft_value.py` | What each draft pick is worth, next to a published study |
| `python moves.py` | Checks the saved transactions against the box scores |
| `python prospects.py` | The newest draft board |
| `python ask.py who leads the league in blocks` | Ask a question from the terminal |
| `python ask_test.py` | Score the question box on 64 questions with known answers (add model names to compare) |
| `python update_test.py` | Check that a failed save can't lose the rows already saved |
| `python phone.py link` | Show the phone address and QR code again |
| `python fantasy.py` | Test behind the fantasy projection |
| `python projections.py` | Prop projections track record (needs `player_games`) |
| `python injuries.py` | Print the newest official injury report (sanity check) |
| `python codex_review.py "question"` | Ask Codex to review the changes since `main` (`--reply` answers back) |
| `claude mcp list` | Is the `context` tool connected? (setup is at the top of `context_mcp.py`) |
| `python contracts.py` | Counts from the saved contracts, and any name it couldn't match |
| `python predict.py` | Game predictions track record (with and without injuries) |
| `python season.py` | Season outlook: projected standings + playoff odds |

**College stats key (optional):** the same `.env` file, with `CBBD_API_KEY=your_key` (free, from collegebasketballdata.com/key).

**Odds API key (optional):** make a file named `.env` in the project folder with one line,
`ODDS_API_KEY=your_key`. Optional second line: `ODDS_DAILY_MAX=15` to cap the extra prop markets.
It's in `.gitignore`, so `git add .` skips it. Check with
`git status`: `.env` should never show up.
| `streamlit run app.py` | Open the dashboard |

## Formatting and checking (ruff)

Run both after changing any code, before committing:

| Command | What it does |
|---|---|
| `ruff format .` | Tidies every Python file the same way (spacing, quotes, line breaks) |
| `ruff check .` | Catches real bugs: unused imports, undefined names, risky patterns |
| `ruff check . --fix` | Fixes the safe ones automatically |

Settings live in `ruff.toml`.

## If the project folder ever moves

A `.venv` remembers the exact folder it was created in, so after moving or renaming the
project folder, rebuild it:

```
rm -rf .venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Python environment

| Command | Why |
|---|---|
| `source .venv/bin/activate` | Turn on the project's private Python (Mac). `(.venv)` shows in the prompt. |
| `.venv\Scripts\activate` | Same, on Windows. |
| `pip install <package>` | Install into this project only. |
| `pip freeze > requirements.txt` | Record exact package versions so the other machine can match. |
| `pip install -r requirements.txt` | Rebuild the environment from that list. |

Why a venv: every project gets its own packages so they never conflict.
`.venv` is different on Mac vs. Windows, which is why it's in `.gitignore`
and each machine builds its own.

On Mac, outside a venv, it's `python3`. Inside, plain `python` works.

## Jupyter

- Start: `jupyter lab` (keep that Terminal window open).
- **Shift+Enter** runs a cell and moves on. Run > Run All Cells does everything.
- Stop: Ctrl+C in Terminal.
- Data stays in memory between cells, so I fetch once and explore a bunch.
- If things get confusing: Kernel > Restart, then Run All.

## pandas basics

```python
games.columns  # every column I can use
games.head(10)  # first 10 rows
games[["PTS", "WL"]]  # just these columns
games[games["WL"] == "W"]  # just the wins
games.groupby("HOME").agg(avg=("PTS", "mean"))  # split into groups, summarize each
```

In `.agg(new_name=("COLUMN", "how"))`: the name is my label, COLUMN is which
data, "how" is what to do (`mean`, `sum`, `size`, `max`...).

## Reading the database

```python
import sqlite3, pandas as pd

conn = sqlite3.connect("../data/nba.db")  # from inside notebooks/
games = pd.read_sql("SELECT * FROM team_games WHERE TEAM_ABBREVIATION = 'BOS' AND SEASON_ID = '22026'", conn)
```

The tables hold every team and season, so always say which ones you want.
Season codes: `SEASON_ID = '22026'` means 2026-27. Game IDs that season start with `00226`.
Or skip the SQL: `import db` (from the project folder) and use `db.team_shots(...)`, `db.player_shots(...)`.

## Terminal

| Command | What it does |
|---|---|
| `pwd` | Where am I? |
| `ls -a` | What's here (including hidden dot-files)? |
| `cd folder` | Go into a folder. `cd ..` goes up one. |
| `>` vs `>>` | `>` overwrites a file. `>>` adds to the end. |
| Ctrl+C | Stop whatever is running. |

## Stat glossary

| Column | Meaning |
|---|---|
| `PLUS_MINUS` | Point margin while on the floor (for a team: final margin) |
| `FG3_PCT` | Three-point percentage |
| `MIN` | Minutes. Team total is 240 (5 x 48), more with overtime |
| `vs.` / `@` in MATCHUP | Home / road |
