# NBA Lab: the project

What it's for, how far each area has got, and who it's for. Update it when scope or status changes.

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

The order of work is under "Next up" in [Current state](#current-state).

## Current state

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
fantasy and prediction players (who wins, by how much, how often the model is right), prop bettors (where our
numbers differ from the books' lines, and how that has gone).
Betting guidance on props and games is allowed. It's always labelled a model estimate, with the live record against
break-even beside it, never promises profit, and uses no "strong pick" or "best bet" label until that record supports
it. Predictions and props always show their track record (props: vs. the market too).
