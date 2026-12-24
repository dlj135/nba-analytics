# CLAUDE.md: project brief

**Read this first.** How we work on NBA Lab. Written for Claude (or any collaborator) picking it up cold.

Read the issue you're working on, then only the code it touches. Never read [docs/DEVLOG.md](docs/DEVLOG.md) whole.

- [docs/PROJECT.md](docs/PROJECT.md) (vision, scope, current state, audiences): read only when the job needs it.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (what each file does, data sources): read only when the job needs it.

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
- **GitHub lookups:** run `gh` directly, asking only for the fields needed. Label every issue Claude opens `by: claude`:
  it's one shared account, so that label is the only way to tell.
- **One job per session.** The owner merges pull requests, not Claude.
- **Issues are closed by their pull request.** Work on a branch, open a PR into `main`, and put
  `Closes #12` in the PR description (one `Closes` per issue). Merging closes the issue; don't
  close finished work by hand. If a PR only does part of an issue, write `Part of #12` instead.
- **Docs stay current in the same PR:** a few lines in `docs/DEVLOG.md` (new entry at the top) per finished job,
  `docs/PROJECT.md` when scope or status changes, `docs/DATA.md` when a table or column changes, this file only when a rule changes.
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
- **Claude codes by default.** Codex (free ChatGPT plan) only for large self-contained jobs with a short result:
  `py ~/.claude/tools/codex_task.py "<brief>"` from the repo. Codex works in a locked copy (no `.env`, no `data/`, no
  internet; it writes only inside the copy and can run the project's Python and ruff) and hands back a diff. Claude
  reads every line, sends it back (`--reply`) or applies it with `git apply`, then runs the checks and real-data tests
  itself. Briefs name the spot (file, function, line) and what "done" is. Claude keeps analysis, model decisions and
  anything that needs the database.
- Codex reviews (`codex_review.py`): for risky changes (predictions, new tables, shared code). Test its claims before
  acting on them. Never loosen either lock, use an API key, or paste `data/` contents or salaries into a message.
- Secrets (the Odds API and CollegeBasketballData keys) live in `.env`, which `.gitignore` covers. Never paste a key into code or docs.
- The phone copy runs from this same folder, so whatever branch is checked out is what the phone shows.
- Betting guidance on props and games is allowed. Always label it a model estimate, show the live record against
  break-even beside it, and never promise profit. No "strong pick" or "best bet" label until the live record supports it.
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
