"""
matchup.py - the matchup model: how each team moves the ball and defends (from the NBA's camera tracking), and what that
says about one team against another.

Step 1, this file so far:
  - each team's tracking profile going INTO every game: drives, near-assists, the pass before the assist, paint
    touches and passes, per 100 possessions, plus points per drive. The same numbers counted against it = what its
    defense allows. Only earlier games of the same season count: rosters and schemes change between seasons.
  - "style edges" for one game: home offense against away defense, minus away offense against home defense.

Run it:   python matchup.py
          Tests whether the edges improve the game picks: predict.py's walk-forward test (train on earlier weeks,
          predict the next one) on the same games, with and without them. Only kept if they win.
"""

import sqlite3

import numpy as np
import pandas as pd

import availability
import predict

DB_PATH = predict.DB_PATH
RATES = {  # per 100 possessions
    "drives": "DRIVES",
    "potential_ast": "POTENTIAL_AST",
    "secondary_ast": "SECONDARY_AST",
    "paint_touches": "PAINT_TOUCHES",
    "passes": "PASSES_MADE",
}
SHRINK = 10  # games: early in a season a profile leans this hard on the league's average so far


def team_rows(tracking, team_games):
    """One row per team-game: the team's tracking totals and possessions, and the same for its opponent that night."""
    sums = tracking.groupby(["GAME_ID", "TEAM_ID"])[[*RATES.values(), "DRIVE_PTS"]].sum().reset_index()
    tg = team_games[["GAME_ID", "TEAM_ID", "SEASON_ID", "GAME_DATE", "FGA", "OREB", "TOV", "FTA"]].copy()
    tg["POSS"] = tg["FGA"] - tg["OREB"] + tg["TOV"] + 0.44 * tg["FTA"]
    us = tg.drop(columns=["FGA", "OREB", "TOV", "FTA"]).merge(sums, on=["GAME_ID", "TEAM_ID"])
    them = us.rename(columns={c: f"OPP_{c}" for c in us.columns if c not in ("GAME_ID", "SEASON_ID", "GAME_DATE")})
    both = us.merge(them, on=["GAME_ID", "SEASON_ID", "GAME_DATE"])
    return both[both["TEAM_ID"] != both["OPP_TEAM_ID"]].sort_values("GAME_DATE").reset_index(drop=True)


def _before(df, cols, keys):
    """For each row: the sum of `cols` over earlier dates in the same group (same-day games don't see each other)."""
    day = df.groupby([*keys, "GAME_DATE"])[cols].sum()
    upto = day.groupby(level=list(range(len(keys)))).cumsum() - day  # everything before that date
    return df[[*keys, "GAME_DATE"]].merge(upto.reset_index(), on=[*keys, "GAME_DATE"], how="left")[cols]


def profiles(tracking, team_games):
    """
    Each team's profile going into each game (GAME_ID, TEAM_ID): off_<rate> and allow_<rate> per 100 possessions, and
    off_/allow_drive_eff (points per drive). Built from earlier games this season, pulled toward the league so far.
    """
    t = team_rows(tracking, team_games)
    counts = [*RATES.values(), "DRIVE_PTS", "POSS"]
    allowed = [f"OPP_{c}" for c in counts]
    mine = _before(t.assign(G=1), [*counts, *allowed, "G"], ["SEASON_ID", "TEAM_ID"])
    league = _before(t, counts, ["SEASON_ID"])
    out = t[["GAME_ID", "TEAM_ID"]].copy()
    n = mine["G"].to_numpy()
    for side, prefix in (("off", ""), ("allow", "OPP_")):
        for name, col in [*RATES.items(), ("drive_eff", "DRIVE_PTS")]:
            per = "DRIVES" if name == "drive_eff" else "POSS"
            scale = 1 if name == "drive_eff" else 100
            lg = league[col] / league[per] * scale
            team = mine[prefix + col] / mine[prefix + per] * scale
            out[f"{side}_{name}"] = ((n * team.fillna(0) + SHRINK * lg) / (n + SHRINK)).fillna(lg).to_numpy()
            out[f"lg_{name}"] = lg.to_numpy()
    return out


def edges(tracking, team_games):
    """
    One row per game (indexed by GAME_ID): for each style, (home offense + away defense allowed) - (away offense + home
    defense allowed), above the league so far, scaled to one standard deviation. Positive = the style favors home.
    """
    p = profiles(tracking, team_games).set_index(["GAME_ID", "TEAM_ID"])
    tg = team_games.assign(HOME=predict._is_home(team_games))[["GAME_ID", "TEAM_ID", "HOME"]]
    home = tg[tg["HOME"]].set_index("GAME_ID")["TEAM_ID"]
    away = tg[~tg["HOME"]].set_index("GAME_ID")["TEAM_ID"]
    games = home.index.intersection(away.index)
    h = p.reindex(list(zip(games, home[games]))).set_axis(games)
    a = p.reindex(list(zip(games, away[games]))).set_axis(games)
    out = pd.DataFrame(index=games)
    for name in [*RATES, "drive_eff"]:
        lg = h[f"lg_{name}"]
        gap = (h[f"off_{name}"] - lg) + (a[f"allow_{name}"] - lg) - (a[f"off_{name}"] - lg) - (h[f"allow_{name}"] - lg)
        out[f"edge_{name}"] = gap / gap.std()  # the scale only, so each weight is pulled toward 0 equally hard
    return out.dropna()


# ---------- the test ----------


def compare(team_games, missing, extra, sets):
    """The current picks against the picks plus each set of edges: same games, same weeks."""
    base = predict.backtest(team_games, missing=missing, extra=extra)
    rows = []
    for label, more in [("current picks", []), *sets]:
        bt = (
            base
            if not more
            else predict.backtest(team_games, missing=missing, extra=extra, features=predict.FEATURES + more)
        )
        s = predict.summarize(bt)
        # paired: the same games both ways, so the noise mostly cancels; t > 2 is a real difference
        diff = (bt["P_HOME"] - bt["HOME_WON"]) ** 2 - (base["P_HOME"] - base["HOME_WON"]) ** 2
        t = diff.mean() / (diff.std() / np.sqrt(len(diff))) if more else 0.0
        rows.append(
            {
                "inputs": label,
                "games": s["games"],
                "right": s["accuracy"],
                "brier": s["brier"],
                "margin miss": s["margin_error"],
                "brier t": t,
            }
        )
    return pd.DataFrame(rows)


def load(conn):
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
    trk = pd.read_sql("SELECT * FROM tracking", conn)
    tg = tg[tg["SEASON_ID"].isin(trk["GAME_ID"].str[3:5].map(lambda y: f"2{2000 + int(y)}").unique())]
    return tg, pg[pg["GAME_ID"].isin(tg["GAME_ID"])], trk


if __name__ == "__main__":
    tg, pg, trk = load(sqlite3.connect(DB_PATH))
    missing = availability.team_missing(availability.past_absences(pg, tg))
    extra = edges(trk, tg)
    sets = [(f"+ {c[5:]}", [c]) for c in extra.columns] + [("+ all style edges", list(extra.columns))]
    report = compare(tg, missing, extra, sets)
    print(f"Seasons with tracking: {sorted(tg['SEASON_ID'].unique())}. Lower Brier and margin miss = better.")
    print("brier t: below -2 = clearly better than the current picks, above +2 = clearly worse.\n")
    print(report.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
