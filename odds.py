"""
odds.py - sportsbook lines from The Odds API (the-odds-api.com).

Why lines at all: a projection only means something next to the market's number. Storing
lines every day also builds our own history, so over time we can check the model against
the closing line (the market's final, sharpest number). Historical odds from the API
itself cost money; collecting them going forward is free.

Setup (one time):
  1. Get a free key at https://the-odds-api.com (Starter plan: 500 credits a month).
  2. Put it in a file named `.env` in the project folder:
         ODDS_API_KEY=your_key_here
     `.env` is in .gitignore, so the key never goes to GitHub.

Credit budget (free plan = 500 credits/month, resets on the 1st):
  - game lines (moneyline, spread, total) for the whole slate: 3 credits per run
  - player props: 1 credit per market per game
  - points props: every game, every day (~8-10 credits)
  - rebounds / assists / threes: only with credits to spare. Each run works out a daily
    budget (credits left / days left in the month) and adds the extra markets for as many
    games as that allows, earliest games first. Early in the month that's usually some
    games; it never digs into the reserve.
  Optional: ODDS_DAILY_MAX=15 in .env caps the daily budget at 15, which limits the extra
  markets (game lines and points props still run, within the 25-credit reserve).
  Every response reports credits left; update.py prints it and saves it (api_usage table,
  shown in the app's sidebar). update.py also skips lines if
  they were pulled in the last 3 hours, so the app's refresh button can't burn credits.

Odds are stored as the books post them. Anything the app says about betting is a model
estimate, not a guarantee.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

BASE = "https://api.the-odds-api.com/v4/sports/basketball_nba"
PROP_MARKETS = ["player_points"]  # every game
EXTRA_MARKETS = ["player_rebounds", "player_assists", "player_threes"]  # when the budget allows
GAME_MARKETS = ["h2h", "spreads", "totals"]
REGION = "us"
MIN_CREDITS_LEFT = 25  # stop pulling props below this, so the month doesn't run dry

PROJECT_DIR = Path(__file__).parent


def setting(name):
    """A value from the environment or the project's .env file (NAME=value). None if not set."""
    if os.environ.get(name):
        return os.environ[name]
    env = PROJECT_DIR / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def api_key():
    """ODDS_API_KEY from the environment or .env. None if not set up."""
    return setting("ODDS_API_KEY")


def _get(url, params):
    try:
        r = requests.get(url, params=params, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        # the usual message has the whole address in it, key included, and it ends up in the log
        code = f" {e.response.status_code}" if e.response is not None else ""
        raise requests.HTTPError(f"The Odds API request failed:{code} {type(e).__name__}") from None
    left = r.headers.get("x-requests-remaining")
    return r.json(), (int(float(left)) if left is not None else None)


def _flatten(event, pulled_at):
    """One row per bookmaker x market x outcome."""
    rows = []
    for book in event.get("bookmakers", []):
        for market in book.get("markets", []):
            for o in market.get("outcomes", []):
                rows.append(
                    {
                        "event_id": event["id"],
                        "commence_time": event["commence_time"],
                        "home_team": event["home_team"],
                        "away_team": event["away_team"],
                        "bookmaker": book["key"],
                        "market": market["key"],
                        "name": o.get("name"),  # team, or Over/Under for props
                        "player": o.get("description"),  # player name for props
                        "price": o.get("price"),  # American odds, e.g. -110
                        "point": o.get("point"),  # spread / total / prop line
                        "last_update": market.get("last_update"),
                        "pulled_at": pulled_at,
                    }
                )
    return rows


def daily_budget(credits_left, today=None):
    """Credits we can spend today without running out before the 1st: (left - reserve) / days left."""
    import calendar

    today = today or datetime.now().date()
    days_left = calendar.monthrange(today.year, today.month)[1] - today.day + 1
    budget = max(credits_left - MIN_CREDITS_LEFT, 0) / days_left
    cap = setting("ODDS_DAILY_MAX")  # optional limit on extras, e.g. ODDS_DAILY_MAX=15 in .env
    return min(budget, float(cap)) if cap else budget


def fetch_lines(key, prop_markets=PROP_MARKETS, extra_markets=EXTRA_MARKETS, log=print):
    """Game lines for the whole slate, then props game by game. Returns (rows, credits_left)."""
    pulled_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    params = {"apiKey": key, "regions": REGION, "oddsFormat": "american"}

    games, left = _get(f"{BASE}/odds", params | {"markets": ",".join(GAME_MARKETS)})
    rows = [r for ev in games for r in _flatten(ev, pulled_at)]
    log(f"[odds] game lines for {len(games)} games, {left} credits left")

    # props only for games starting in the next 36 hours (that's when books post them)
    soon = [
        ev
        for ev in games
        if (pd.Timestamp(ev["commence_time"]) - pd.Timestamp.now(tz="UTC")).total_seconds() < 36 * 3600
    ]
    # how many games get the extra markets today, within the daily budget
    spare = (daily_budget(left) - len(soon) * len(prop_markets)) if left is not None else 0
    n_extra = int(max(spare, 0) // max(len(extra_markets), 1))
    if extra_markets:
        log(f"[odds] budget allows rebounds/assists/threes for {min(n_extra, len(soon))} of {len(soon)} games")
    soon = sorted(soon, key=lambda ev: ev["commence_time"])
    for i, ev in enumerate(soon):
        markets = prop_markets + (extra_markets if i < n_extra else [])
        if left is not None and left < MIN_CREDITS_LEFT + len(markets):
            log(f"[odds] stopping props: only {left} credits left this month")
            break
        try:
            data, left = _get(f"{BASE}/events/{ev['id']}/odds", params | {"markets": ",".join(markets)})
            rows += _flatten(data, pulled_at)
        except requests.HTTPError as e:
            log(f"[odds] props for {ev['away_team']} @ {ev['home_team']} failed ({e}), skipping")
    log(f"[odds] props for {len(soon)} games, {left} credits left")
    return pd.DataFrame(rows), left


# ---------- reading lines ----------


def implied_prob(american):
    """-110 -> 52.4%. The book's price turned into a probability (includes the book's cut)."""
    a = pd.to_numeric(american, errors="coerce")
    return (100 / (a + 100)).where(a > 0, -a / (-a + 100))


def latest_props(lines):
    """Most recent over/under line per player, with the vig removed (fair probability)."""
    p = lines[lines["market"].isin(["player_points", "player_rebounds", "player_assists", "player_threes"])].copy()
    if p.empty:
        return p
    p = p.sort_values("pulled_at").groupby(["event_id", "bookmaker", "market", "player", "name"]).tail(1)
    wide = p.pivot_table(
        index=["event_id", "commence_time", "home_team", "away_team", "bookmaker", "market", "player", "point"],
        columns="name",
        values="price",
        aggfunc="last",
    ).reset_index()
    if not {"Over", "Under"} <= set(wide.columns):
        return pd.DataFrame()
    wide = wide.dropna(subset=["Over", "Under"])
    io, iu = implied_prob(wide["Over"]), implied_prob(wide["Under"])
    wide["fair_over"] = io / (io + iu)  # remove the vig: scale both sides to add to 100%
    # consensus across books: median line and median fair probability
    cons = (
        wide.groupby(["event_id", "commence_time", "home_team", "away_team", "market", "player"])
        .agg(
            line=("point", "median"),
            over_price=("Over", "median"),
            under_price=("Under", "median"),
            fair_over=("fair_over", "median"),
            books=("bookmaker", "nunique"),
        )
        .reset_index()
    )
    return cons
