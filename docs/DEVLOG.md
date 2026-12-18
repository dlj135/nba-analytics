# Devlog

What happened each session: what got built, what I found, what bit me.
Newest at the top.

---

## 2026-12-18: Day one

**Built**
- Created the repo, set up the work Mac from zero (Git, Python 3.15, venv).
- `first_pull.py`: first real data. Celtics' last 10 games, straight from NBA.com.
- `notebooks/home_vs_road.ipynb`: first actual question answered.
- `update.py`: the collector. Every game for every team goes into `data/nba.db`.
- These docs: README, ROADMAP, DEVLOG, CHEATSHEET.

**Found**
- Boston is 19-8 through 27 games and was on an 8-game win streak.
- Home: 9-2, +11.7 per game. Road: 10-6, +7.7. Good everywhere, great at home.
- Only 11 home games though. One more loss drops the home win % from .818 to ~.730.
  Small sample, not a conclusion yet.

**Gotchas**
- `git push` wants a **token**, not my GitHub password. Fine-grained token,
  Contents: Read and write. Mac saves it in Keychain after the first time.
- Pasting code into `nano` from chat broke it (invisible "smart" characters).
  Fix: have the file written directly, or paste from a plain-text source.
- `>` overwrites a file, `>>` adds to the end. Almost wiped GitHub's `.gitignore`.
- "SAS @ BOS" on Dec 11 vanished when I filtered to Regular Season. Most likely
  an NBA Cup knockout game, which doesn't count in the standings.
  Lesson: when a row looks weird, find out why.
- `MIN` = 240 in team stats is 5 players x 48 minutes.

**Next**
- Run `update.py` for the first time.
- Set up the home PC.
- Shot charts.
