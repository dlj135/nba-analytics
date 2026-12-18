# Devlog

What happened each session: what got built, what I found, what bit me.
Newest at the top.

---

## 2026-12-18: The Corner Mystery

**Found**
- Points per shot by zone: left corner 3 = **1.40**, restricted area 1.34, right corner 3 1.08,
  above the break 3 1.08, paint 0.88, mid-range **0.80**. 49% of Boston's shots are threes.
- Boston takes the same number of corner threes from each side (144 each) but hits
  **46.5%** from the left and **36.1%** from the right.
- Not one player: almost everyone is better from the left. Jordan Walsh lives in the left
  corner (26 vs 10 attempts) and hits 53.8% there.
- The gap is all in plain "Jump Shot" (mostly catch-and-shoot): .508 vs .345 on 120/119 attempts.
- Shuffle test: a gap this big happens by chance 9% of the time. Can't rule out luck.

**Verdict:** a lead, not a conclusion. Team-wide catch-and-shoot gap, maybe about how open
shooters are on each side. Full write-up in `notebooks/corners.ipynb`.

**Learned**
- Points per shot (FG% x shot value) is a better way to compare zones than FG% alone.
- Shuffle (permutation) test: check if a gap could be luck with zero formulas.
- Garden of forking paths: slice data enough ways and something always looks weird.
- Reusable code goes in `.py` files (`court.py`), not copied between notebooks.

**Next**
- Play-by-play collector, to see who assisted each corner three.
- Re-run the corners notebook every couple weeks and watch whether the gap holds.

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

**Later that morning**
- Ran `update.py` for the first time. `data/nba.db` exists.
- Collector v2: now also pulls **every Celtics shot** (made and missed, with court x/y)
  into a `shots` table. Key detail: NBA.com's shot endpoint skips misses unless you
  ask for `FGA`.
- `home_vs_road` now reads from my database instead of hitting NBA.com.
- New notebook: `shot_chart.ipynb`. Draws a real court and plots makes and misses,
  team-wide and per player, plus a shot zone breakdown.
- Added "Rules of the road" to the ROADMAP.

**Next**
- Set up the home PC (after 5).
- Look at the real shot chart and find something interesting in the zone table.
- Shot chart polish so it's ready to post.
