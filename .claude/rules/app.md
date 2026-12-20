---
paths:
  - "app.py"
  - "ui.py"
  - "court.py"
  - ".streamlit/**"
  - "static/**"
---

# The app's pages and look

## What's on each page

Streamlit dashboard "NBA Lab", soft dark theme with a grouped sidebar menu (League: Home, Games & picks, Props, Playoff race, Fantasy / Teams / Players / Learn: Track record, Glossary; only the open page runs; team pages have their own team picker): Home (game of the night, results, standings, leaders, upcoming games), Predictions (track record, upcoming picks with who's out, projected scores, why, season outlook), Props (player projections, model vs. lines, check a line, injury report),  Overview (+Four Factors, luck, comebacks/collapses), Game (+win probability, recap, box score), Shot Chart (dots or heat map: `shots_view()`), Lineups, Schemes, Scouting (+download), Defense, Roster (+per game, games missed), Player (headline cards, last 10 games and shots on top; the rest in expanders), Compare, All-time (career lists, who's about to pass whom, careers side by side), Awards (five races, 65-game rule), Salaries (payrolls vs. the cap, room, player contracts), Draft (every pick since 1947 with career numbers; what each pick is worth, steals and misses; prospects), Transactions (trades as cards, signings and cuts, numbers before and after a move), Ask (the question box), Video lab (hidden: not in the menu, open it with `?page=video`, because video stays behind the scenes; the video experiment's replays and spacing numbers; reads `data/video/out/` files only, never runs the video code, and says so when they're missing), Glossary.

## Gotchas

- app.py pages are `if PAGE == "key":` blocks (menu in `PAGES`). Only one runs, so a variable made in one page's block doesn't exist in another: shared things go above the pages.
- Scroll-to-top on page change uses `st.components.v1.html` (deprecated; `st.html` can't reach the page scroll). Check it if Streamlit is upgraded past 1.68.
- Table colors: use `ui.DIVERGE` (good/bad), `ui.DIVERGE_R` (low is good) or `ui.GOOD`, not stock colormaps: those glare on dark.
- Charts use the `nbalab` Plotly template and `theme=None` (so Streamlit's theme doesn't override it). Colors for the dark background: `GREEN`, `RED`, `INK` (light), `GOLD`, `BLUE`, `TEAM_COLORS`.
- **League pages never depend on a chosen team.** Team data (`T`, `games`, `shots`, `ACCENT`...) only exists on `TEAM_PAGES`. A league page that needs to narrow down uses `team_filter()`.
- Streamlit forgets a box when its page closes. The chosen team and player live in `st.session_state.team` / `.player`; `team_picker()` copies them into the box. Set those, not the box's own key, and don't give the boxes an `index=`.
- A selectbox option can't be `None`: Streamlit reads it as "nothing picked" and goes back to the default. Use text like "All years".
- `PHONE` (from the browser's user agent) handles what CSS can't: chart heights, column order. Test phone layouts with a real phone user agent, not just a narrow window.
- On a phone the open menu covers the page: the script after the sidebar closes it on every page change.
- Streamlit only notices changed files while a page is open, so a long-running copy can mix new `app.py` with old modules. `forget_old_code()` at the top of `app.py` reloads them: keep it above the project imports. (`phone.py` itself still needs a restart.)

## History

- **Visual overhaul done (phase 1 2026-12-18, phases 2-4 2026-12-19):** dark theme, sidebar, Home, Props rows, Overview cards, tables.
