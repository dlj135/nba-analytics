"""
fantasy.py - turns box scores into fantasy numbers.

Everything comes from tables we already have: player_games (box scores), schedule, injuries.

  points()       fantasy points for every box score line, in any scoring format
  players()      one row per player: season, last 5, consistency, and the next 7 days
  categories()   for category leagues: how far above average a player is in each of the 9 categories
  allowed()      how many fantasy points each team gives up, compared with the league
  backtest()     which mix of season average and recent games best predicts the next week

The projection is FANTASY POINTS PER GAME (a mix of season average and last 5 games) x games
in the next 7 days x how generous those opponents are.

Run it:   python fantasy.py     prints the test behind the mix
"""

import json

import numpy as np
import pandas as pd

import db

STATS = ["PTS", "FGM", "FGA", "FTM", "FTA", "FG3M", "REB", "AST", "STL", "BLK", "TOV"]

# Points per stat. DD / TD = double-double and triple-double bonuses (DraftKings pays both).
# These are each site's published defaults; leagues can change them, so the app has a custom option.
FORMATS = {
    "Standard": {"PTS": 1, "REB": 1.2, "AST": 1.5, "STL": 3, "BLK": 3, "TOV": -1},
    "ESPN": {
        **{"PTS": 1, "FG3M": 1, "FGM": 2, "FGA": -1, "FTM": 1, "FTA": -1},
        **{"REB": 1, "AST": 2, "STL": 4, "BLK": 4, "TOV": -2},
    },
    "DraftKings": {
        **{"PTS": 1, "FG3M": 0.5, "REB": 1.25, "AST": 1.5, "STL": 2, "BLK": 2, "TOV": -0.5},
        **{"DD": 1.5, "TD": 3},
    },
}
RECENT_GAMES = 5
RECENT_WEIGHT = 0.3  # share of the projection from the last 5 games; see backtest()
OPP_TRUST = 0.5  # how much of an opponent's generosity to believe (the rest is noise)
CATEGORIES = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "FG%", "FT%", "TOV"]
LEAGUE_FILE = db.DB_PATH.parent / "my_league.json"  # your league's scoring, saved by the app


def load_league():
    """Your league's scoring, or Standard until you've set it."""
    try:
        saved = json.loads(LEAGUE_FILE.read_text())
        return {k: float(v) for k, v in saved.items() if k in [*STATS, "DD", "TD"]}
    except (OSError, ValueError, AttributeError, TypeError):
        return dict(FORMATS["Standard"])


def save_league(weights):
    if weights != load_league():
        LEAGUE_FILE.write_text(json.dumps(weights))


def points(pg, weights):
    """Fantasy points for each box score line."""
    total = sum(pg[s].astype(float) * w for s, w in weights.items() if s in STATS)
    if weights.get("DD") or weights.get("TD"):
        tens = (pg[["PTS", "REB", "AST", "STL", "BLK"]] >= 10).sum(axis=1)
        total = total + (tens >= 2) * weights.get("DD", 0) + (tens >= 3) * weights.get("TD", 0)
    return total


def allowed(pg, fp):
    """Fantasy points each team allows per game / the league average. 1.05 = gives up 5% more."""
    opp = pg["MATCHUP"].str[-3:].where(pg["MATCHUP"].str[-3:] != pg["TEAM_ABBREVIATION"], pg["MATCHUP"].str[:3])
    per_game = fp.groupby([opp.rename("OPP"), pg["GAME_ID"]]).sum().groupby("OPP").mean()
    return per_game / per_game.mean()


def week(sched, start, days=7):
    """Regular-season games from `start` (a date) for `days` days: one row per team per game."""
    if sched.empty or "homeTeam_teamTricode" not in sched:
        return pd.DataFrame(columns=["DATE", "TEAM", "OPP", "HOME"])
    s = sched[sched["gameId"].astype(str).str.startswith("002") & (sched["gameStatus"].astype(int) == 1)]
    day = pd.to_datetime(s["gameDateEst"].astype(str).str[:10])
    first = pd.Timestamp(start)
    keep = (day >= first) & (day < first + pd.Timedelta(days=days))
    s, day = s[keep], day[keep]
    home, away = s["homeTeam_teamTricode"], s["awayTeam_teamTricode"]
    return pd.concat(
        [
            pd.DataFrame({"DATE": day, "TEAM": home, "OPP": away, "HOME": True}),
            pd.DataFrame({"DATE": day, "TEAM": away, "OPP": home, "HOME": False}),
        ]
    ).sort_values(["DATE", "TEAM"], ignore_index=True)


def players(pg, weights, games):
    """
    One row per player. games = week(...). Columns: AVG, LAST5, MIN, MIN5, SPREAD (typical
    swing from night to night), PER_GAME (projection), GAMES, OPP (their opponents' average
    generosity) and WEEK (projected total).
    """
    d = pg[["PLAYER_ID", "PLAYER_NAME", "TEAM_ABBREVIATION", "GAME_DATE", "MIN"]].copy()
    d["FP"] = points(pg, weights)
    d["MIN"] = d["MIN"].astype(float)
    d = d.sort_values("GAME_DATE")
    g = d.groupby("PLAYER_ID")
    out = g.agg(
        PLAYER_NAME=("PLAYER_NAME", "last"),
        TEAM=("TEAM_ABBREVIATION", "last"),
        GP=("FP", "size"),
        LAST_PLAYED=("GAME_DATE", "last"),
        MIN=("MIN", "mean"),
        AVG=("FP", "mean"),
        SPREAD=("FP", "std"),
    )
    last = d[g.cumcount(ascending=False) < RECENT_GAMES].groupby("PLAYER_ID")
    out["LAST5"], out["MIN5"] = last["FP"].mean(), last["MIN"].mean()
    out["PER_GAME"] = (1 - RECENT_WEIGHT) * out["AVG"] + RECENT_WEIGHT * out["LAST5"]

    soft = 1 + (allowed(pg, d["FP"].reindex(pg.index)) - 1) * OPP_TRUST
    by_team = (
        games.assign(F=games["OPP"].map(soft).fillna(1.0).astype(float)).groupby("TEAM")["F"].agg(["size", "mean"])
    )
    out["GAMES"] = out["TEAM"].map(by_team["size"]).fillna(0).astype(int)
    out["OPP"] = out["TEAM"].map(by_team["mean"]).fillna(1.0).astype(float)
    out["WEEK"] = out["PER_GAME"] * out["GAMES"] * out["OPP"]
    return out


def categories(pg, min_games=1, pool=150):
    """
    9-category value. Each number = how many standard deviations better than the typical
    rostered player (the `pool` best). Percentages count volume: 90% on 8 free throws a game
    helps a team far more than 90% on one. Turnovers are flipped, so plus is always good.
    """
    g = pg.groupby("PLAYER_ID")
    out = g.agg(PLAYER_NAME=("PLAYER_NAME", "last"), TEAM=("TEAM_ABBREVIATION", "last"), GP=("GAME_ID", "size"))
    avg = g[STATS].mean()[out["GP"] >= min_games]
    out = out.loc[avg.index]

    def score(members):
        base = avg.loc[members]
        fg, ft = base["FGM"].sum() / base["FGA"].sum(), base["FTM"].sum() / base["FTA"].sum()
        raw = avg[["PTS", "REB", "AST", "STL", "BLK", "FG3M"]].copy()
        raw["FG%"] = avg["FGM"] - fg * avg["FGA"]  # makes above what an average shooter would have
        raw["FT%"] = avg["FTM"] - ft * avg["FTA"]
        raw["TOV"] = -avg["TOV"]
        raw = raw[CATEGORIES]
        return (raw - raw.loc[members].mean()) / raw.loc[members].std()

    # who counts as "rostered" depends on the scores, so start from everyone and narrow down
    members = avg.index
    for _ in range(5):
        z = score(members)
        members = z.sum(axis=1).nlargest(min(pool, len(z))).index
    return out.join(z).assign(TOTAL=z.sum(axis=1)).sort_values("TOTAL", ascending=False)


def backtest(pg, weights, min_games=10, min_avg=15.0):
    """
    For every player on every Monday: predict his average over the next 7 days from what was
    known that morning, with different shares of the last 5 games. Returns the average miss.
    """
    d = pg[["PLAYER_ID"]].assign(FP=points(pg, weights), DATE=pd.to_datetime(pg["GAME_DATE"])).sort_values("DATE")
    rows = []
    for monday in pd.date_range(d["DATE"].min(), d["DATE"].max(), freq="W-MON"):
        past, nxt = d[d["DATE"] < monday], d[(d["DATE"] >= monday) & (d["DATE"] < monday + pd.Timedelta(days=7))]
        g = past.groupby("PLAYER_ID")["FP"]
        r = pd.DataFrame({"N": g.size(), "AVG": g.mean()})
        r["LAST"] = past[g.cumcount(ascending=False) < RECENT_GAMES].groupby("PLAYER_ID")["FP"].mean()
        rows.append(r.join(nxt.groupby("PLAYER_ID")["FP"].mean().rename("NEXT"), how="inner"))
    r = pd.concat(rows)
    r = r[(r["N"] >= min_games) & (r["AVG"] >= min_avg)]
    shares = np.arange(0, 1.01, 0.1).round(1)
    miss = [float(((1 - s) * r["AVG"] + s * r["LAST"] - r["NEXT"]).abs().mean()) for s in shares]
    return pd.Series(miss, index=shares, name="miss"), len(r)


if __name__ == "__main__":
    for season in db.seasons():
        miss, n = backtest(db.player_games(season), FORMATS["Standard"])
        print(f"\n{season}: {n:,} player-weeks. Average miss per game, by share of the last {RECENT_GAMES} games")
        print("  ".join(f"{s:.0%}: {m:.2f}" for s, m in miss.items()))
        print(f"best: {miss.idxmin():.0%}")
