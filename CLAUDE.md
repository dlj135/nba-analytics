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
  explanations, predictions, and a plain-English question box.
- **Honest numbers:** sample sizes shown, small samples flagged, makes-only data called out.
- **Original analysis:** measures and combinations nobody else builds from the same data: tracking, matchups and play
  types read together to name schemes, find what's being abused, and project what box scores can't. Creative, then tested.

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
| Research | Answer one basketball question at a time | Corner three case studies, threes at home and on the road, good vs. bad teams, back-to-backs, the starters' right corner, lost leads | New questions as they come up | `type: research` |
| Data | Collect and store every team, player and game | Six seasons (2021-22 on), collector, play-by-play, shots, lineups, box scores, camera-tracking stats (passes, touches, drives), who guarded whom each game, daily runs, fast loads | More history | `area: data` |
| App | Make it all easy to see and use | Every page, dark theme, Home / Props / Overview from the mockups, exports | Headline-first pages | `area: app` |
| Scouting | Prepare for an opponent | Scouting report, lineups, schemes; from who guarded whom: defenders offenses attack, stoppers, hidden players, switch-like defenses (not in the app yet) | Zone vs. man, what's being abused, switching, sets from tracking (`topic: tracking`); opponent lineups | `area: scouting` |
| Predictions | Who wins, by how much, how often it's right | Win probability, game picks, season outlook, live grading, matchup model profiles (team styles tested: no help picking winners) | Tune from live results, new inputs from the tracking ideas (`topic: tracking`) | `area: predictions` |
| Props | Player projections, checked against the market | Projections, injuries, sportsbook lines, grading (live hit rate by gap size and stat), fewer minutes in the first games back and for starters in expected blowouts; tested who picks up a missing teammate's shots (finishers, too small to use) and the defender a scorer draws (his total doesn't move); miss review done: threes chances, late-season minutes are next (#164, #165); opponent paint touches tested, too small for one player (#166) | First honest read vs. the market; assists, threes, rebounds and defender-adjusted props from tracking | `area: props` |
| Beyond the game | The league around the games | Official injury report (and past reports back to 2024-25), fantasy page, award races, salaries, draft history, all-time lists, pick value, prospects with college stats, transactions | More history | `area: league` |
| AI | Ask in plain English | Question box on a free local model | Follow-up questions, more accuracy | `area: ai` |
| Video | Positioning and spacing from game footage | Finds players in real NBA clips (86%) and puts them on a 2D court, about a third of a foot off; keeping the right number on each is still shaky (52%). Measures spacing and speed. Behind the scenes only: a hidden check page (`?page=video`) | Parked until there's legal footage of recent games (#99, #109): live video and NBA.com clips are out. The NBA's own camera data stands in meanwhile | `area: video` |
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
  `status: blocked` = waiting on something (say what in the issue). A theme that spans many issues gets a `topic:` label
  (`topic: tracking`), not an index issue: every issue has to be closable by a pull request.
- **GitHub lookups go to the `github-check` helper** (`.claude/agents/`: Haiku, low effort), never the main agent: issues, pull requests,
  comments, checks. If that agent type isn't available, use a general one with `model: haiku`, `effort: low`. The main agent still
  writes: creating issues, comments and pull requests.
- **Between issues, look for new ones.** Before starting an issue and after opening its pull request, have `github-check` list open issues
  Claude didn't create since the last check, and tell the owner about any before moving on. Label every issue Claude opens `by: claude`:
  it's one shared account, so that label is the only way to tell.
- **Issues are closed by their pull request.** Work on a branch, open a PR into `main`, and put
  `Closes #12` in the PR description (one `Closes` per issue). Merging closes the issue; don't
  close finished work by hand. If a PR only does part of an issue, write `Part of #12` instead.
- **Docs stay current in the same PR:** this file, `docs/DEVLOG.md` (new entry at the top), and `docs/DATA.md` (if a table
  or column changed). In this file, every PR that changes what's built, what's known or what's next also updates
  "Current state" (date, the lines it touches, "Next up") and the area table row, not just the architecture table.
- **Use existing libraries, don't reinvent existing technology.** Before writing something
  by hand, check whether a well-known package already does it (pandas, nba_api, plotly,
  pdfplumber...). Add new ones to `requirements.txt`.
- **Format and check after every change:** `ruff format .` then `ruff check .` (settings in
  `ruff.toml`). Both must pass before handing code over or committing.
- **Read small.** Use the `context` tools before reading a file: `changes()`, `outline(path)`, `show(path, name)`, `find(text)`. Open a whole file
  only when most of it matters. When asking Codex something, name the spot (`contracts.py`, `match`) instead of pasting code.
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
- **Think before coding.** Say what's being assumed. If a request could mean two things, or there's a simpler way, say so first.
- **Creative with the numbers, tidy with the code.** NBA Lab's edge is what it asks of the same public data: new measures,
  sources combined, schemes, matchups, what's being abused, things no box score shows. Bring ideas without being asked,
  chase the second and third angle, and keep them on the research list (#123, or issues labeled `idea`). Never drop an
  idea for being harder. What stays plain is the code: readable, no layers or options nobody uses.
- **A "no" closes one door, not the room.** When a test fails, say exactly what was tested, on what, and list what's still
  untested. Never generalize a narrow result ("tracking doesn't help") or call a test the last one.
- **Small, focused changes.** Every changed line traces back to the request. Mention unrelated problems, don't fix them quietly.
- **Decide what "done" looks like first, then check it.** For a bug: reproduce it, fix it, show the same steps now pass.
- **Writing style for docs:** project-focused (not personal), casual and direct, short
  sentences, plain words.
- **No personal info in the repo:** no names, usernames, home paths, emails or anything that
  identifies the owner in code or docs. The repo is public.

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
| `docs/` | DEVLOG, DATA (data dictionary), CHEATSHEET. |

Data sources: NBA.com stats via `nba_api` (regular season); the NBA's official injury report
(public PDF, one per run); The Odds API for lines (optional, free key); Basketball-Reference for
salaries (weekly, private use only); Ultimate Big Board for draft prospects (private use, credit them); CollegeBasketballData for college stats (optional, free key). NBA.com blocks cloud
servers, so collection runs from a home or work machine, never a cloud host.

## Current state (update this section every session)

*Last updated: 2026-12-21*

- **Data:** 2024-25, 2025-26, 2026-27 (to date) on both machines; the home PC also has 2021-22 to 2023-24 (box scores, no
  play-by-play, #157). Home PC backfill checked 2026-12-19 and 2026-12-20: 1,230 games per past season, 82 per team, no gaps or duplicates, player points add up to team points.
  **Tracking (home PC):** `tracking` (passes, touches, drives) and `game_matchups` (who guarded whom) for 2025-26 and
  2026-27; assists match the box score exactly, matchup points correlate 0.995 with box points. Six games NBA.com only
  sends stubs for are left out and retried each run (#145). **Injury reports:** two per game day back to 2024-25 (#156). The Mac gets them on its
  next update (last season needs `update.py --season 2025-26`). Kept for this season and last only (owner's rule).
- **App:** 23 pages, search, any team, any season, player pages, exports, recaps, glossary,
  win probability (v2), Predictions, Home tab with standings / leaders / upcoming games,
  box scores and player game logs. Video lab is hidden (`?page=video`): video stays behind the scenes.
- **Models:** game picks got 65.8% of winners on 6,127 past games since 2021-22 (always picking home: 55.1%; older seasons were
  harder to call, so the figure dropped when they were added, #157). Picks learn from every season, props from the last 3. Props are about as accurate as a
  season average, with honest over/under chances. How each was tested: `.claude/rules/props.md`.
  **Tracking tested so far (all narrow):** team style edges don't improve picks (#120); re-splitting a missing teammate's
  shots by ball-handling role points the right way (finishers gain) but is too small (#121). Everything else is untested.
  **Miss review (#150):** picks show no pattern (calibrated, no team stays misjudged). Props minutes run high for heavy-minute
  players in expected blowouts and for players back from missed games: fixed in props-v4 (#151) and v3 (#152).
  Round 2: points, rebounds and assists chances are calibrated; no player or opponent stays misjudged. Three patterns held,
  each its own issue: threes chances too confident (#164), late-season minutes on losing teams (#165), and opponents that
  allow paint touches giving up more than projected (#166: tested, shows in team totals but too small and unsteady for one
  player, so not in props; team totals are #174).
  **Honest check (#156):** built from the injury report before tip-off instead of who sat, picks are 67.3% (not 67.5%)
  and props points miss 4.837 (not 4.830): the track record barely flatters itself.
  **Defense from who guarded whom (described, not yet tested in a model):** which defenders offenses attack repeats season
  to season (0.69), and so do switch-like defenses (cross-size matchups, 0.80). Zone vs. man isn't readable yet. The
  defenders a scorer draws don't change his points or threes, even in hindsight (#130).
- **Collecting live:** every `update.py` run saves game picks, props projections, sportsbook lines, the season outlook,
  tracking (published the next day) and who guarded whom (2+ days later, #119). The app grades the picks, with separate live records for game picks and props (#176). First 3 nights of props: 48% right on 574, and
  bigger gaps to the books weren't right more often, so there is no "strong pick" cutoff yet. How far to trust a gap is one number on the Track record page (#178): -0.18, range
  -0.69 to 0.32, so no sign yet that our gaps add to the books' number. Display only. Fine-tuning waits
  for ~200+ graded games; read the market scoreboard after a few weeks.
- **Next up (owner picks; details in the issues):** the two fixes left from the miss review (#164, #165), then the tracking ideas (`topic: tracking`). In progress: what's being abused
  (#125: measured; no help in props, #130; next, a team's exposure in picks) and zone vs. man (#126: switching found, zone needs a check); #138 collects what rebounding, threes, hustle and
  defense ideas need. Video is parked until there's legal footage. The homelab (Windows) happens whenever there's time for
  hands-on setup.

## Audiences (who it's for)

Fans (stories, recaps), analysts (efficiency, lineups, honest samples), coaches (scouting),
fantasy and prediction players (who wins, by how much, how often the model is right).
Predictions and props are framed as analysis and fun, never betting advice, and always show their
track record (props: vs. the market too).

## Rules that always apply

- Tables hold every team and season: always filter by team and season.
- NBA.com lists games while they're in progress (WL empty, partial stats). `update.py` skips them and `repair_unfinished()` cleans any that slipped in; every read filters `WL IS NOT NULL`. Keep it that way.
- Two programs writing `nba.db` at once can lock or damage it. `update.main()` takes `data/update.lock` and returns False if another run has it: never write around it.
- **No paid services.** Anything new has to be free to run (free tiers count).
- Never change `address = "localhost"` to reach the app from a phone, and never use `tailscale funnel` (that one is public). Streamlit also refuses pages from names it doesn't know: `phone.py` passes the Tailscale name in `server.corsAllowedOrigins`.
- Odds API credits are limited (500/month free). Never add a call without checking `odds.daily_budget`; lines skip if pulled <3 hours ago.
- Basketball-Reference's terms: credit them, go slow, never give their data to an AI (the question box blocks `contracts`; test with made-up
  salaries and print only counts), and get permission or another source before any public release (#44). Ultimate Big Board has no open
  license either: credit it, and same rule before a release.
- **Coding goes to Codex first** (free ChatGPT plan, its own monthly allowance; a small task is about 0.2%):
  `py ~/.claude/tools/codex_task.py "<brief>"` from the repo. Codex works in a locked copy (no `.env`, no `data/`, no
  internet; it writes only inside the copy and can run the project's Python and ruff) and hands back a diff. Claude
  reads every line, sends it back (`--reply`) or applies it with `git apply`, then runs the checks and real-data tests
  itself. Briefs name the spot (file, function, line) and what "done" is. Claude keeps analysis, model decisions,
  anything that needs the database, and edits too small to brief.
- Codex reviews (`codex_review.py`): for risky changes (predictions, new tables, shared code). Test its claims before
  acting on them. Never loosen either lock, use an API key, or paste `data/` contents or salaries into a message.
- Secrets (the Odds API and CollegeBasketballData keys) live in `.env`, which `.gitignore` covers. Never paste a key into code or docs.
- The phone copy runs from this same folder, so whatever branch is checked out is what the phone shows.
- Cards are HTML (`st.html` + `ui.py`). Anything from data goes through `ui.esc`.
- A finished season has no games left: check `games_left(schedule)` before anything about upcoming games, and test past seasons too.

## Detailed rules, by area

These load by themselves when a matching file is opened. **If one hasn't loaded, read it before changing that area.**
New gotchas go in the matching file; only ones that matter everywhere go in the list above.

| Before touching | Read |
|---|---|
| Data and stats: `update.py`, `daily.py`, `db.py`, `lineups.py`, `metrics.py`, `winprob.py`, `awards.py`, `contracts.py`, `draft_value.py`, `prospects.py`, `moves.py`, `season.py`, `first_pull.py`, `notebooks/**`, `docs/DATA.md` | `.claude/rules/data.md` |
| The app's pages and look: `app.py`, `ui.py`, `court.py`, `.streamlit/**`, `static/**` | `.claude/rules/app.md` |
| The question box: `ask.py`, `ask_test.py` | `.claude/rules/ask.md` |
| Props, predictions, odds and injuries: `projections.py`, `predict.py`, `odds.py`, `injuries.py`, `availability.py`, `fantasy.py` | `.claude/rules/props.md` |
| Desktop window, phone copy and setup: `desktop.py`, `phone.py`, `daily.py`, `setup_windows.ps1` | `.claude/rules/desktop-phone.md` |
