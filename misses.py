"""
misses.py - where the game picks and props go wrong (#150).

Every past prediction comes from the walk-forward tests (earlier games only): predict.backtest for picks,
projections.backtest for props. This lines each one up with what happened and groups the misses by situation.
A pattern counts only if it shows up in both the earlier and the later half of the games: one half alone is
usually noise. Patterns that hold get their own issue and a real test before anything changes in a model.

Run it:   python misses.py
          python misses.py honest   the same backtests built from what the injury report said before tip-off
                                    instead of who actually sat (#156): how much the track record flatters itself
          python misses.py more     round 2: over/under calibration, players and opponents the model keeps
                                    misjudging, time of season, opponent tracking after the fact
"""

import sqlite3

import numpy as np
import pandas as pd

import availability
import predict
import projections

DB_PATH = predict.DB_PATH


def pick_misses(team_games, missing):
    """One row per past game: the pick (home point of view), the result, and the miss (+ = home did better)."""
    bt = predict.backtest(team_games, missing=missing)
    bt["MISS"] = bt["MARGIN"] - bt["PRED_MARGIN"]
    return bt


def prop_misses(player_games, team_games, missing, picks):
    """One row per past player-game: projection (every live step included), result and misses, plus two situations known before the game:
    SPREAD (his team's projected margin, from the pick) and SAT_OUT (his team's games he missed just before)."""
    p, _ = projections.fitted_backtest(player_games, team_games, missing)  # the props as they run live
    spread = picks["PRED_MARGIN"].reindex(p["GAME_ID"]).to_numpy()
    p["SPREAD"] = np.where(p["MATCHUP"].str.contains("vs."), spread, -spread)
    for s in ["MIN", *projections.STATS]:
        p[f"{s}_MISS"] = p[s] - p[f"PROJ_{s}"]
    games = team_games[["SEASON_ID", "TEAM_ABBREVIATION", "GAME_DATE"]].drop_duplicates()
    games = games.assign(DATE=pd.to_datetime(games["GAME_DATE"])).sort_values("DATE")
    games["K"] = games.groupby(["SEASON_ID", "TEAM_ABBREVIATION"]).cumcount()  # the team's game number
    p = p.merge(games[["SEASON_ID", "TEAM_ABBREVIATION", "DATE", "K"]], on=["SEASON_ID", "TEAM_ABBREVIATION", "DATE"])
    p = p.sort_values("DATE")
    p["SAT_OUT"] = p["K"] - p.groupby(["SEASON_ID", "PLAYER_ID"])["K"].shift() - 1
    return p.dropna(subset=["SPREAD"])


def by_half(df, keys, cols):
    """Average miss per group, in the earlier and the later half of the games, with group sizes."""
    df = df.assign(HALF=np.where(df["DATE"] < df["DATE"].quantile(0.5), "early", "late"))
    g = df.groupby([*keys, "HALF"], observed=True)
    out = g[cols].mean().join(g.size().rename("n")).unstack("HALF")
    out.columns = [f"{c} {h}" for c, h in out.columns]
    return out.round(2)


def report(picks, props):
    print(f"Game picks: {len(picks)} games. MISS = actual home margin - predicted (+ = home did better).")
    picks = picks.assign(
        PREDICTED=pd.cut(picks["PRED_MARGIN"], [-40, -10, -5, -2, 2, 5, 10, 40]),
        CHANCE=pd.cut(picks["P_HOME"], [0, 0.2, 0.35, 0.5, 0.65, 0.8, 1]),
        REST=np.select(
            [picks["home_b2b"] > picks["away_b2b"], picks["away_b2b"] > picks["home_b2b"], picks["home_b2b"] == 1],
            ["home b2b", "away b2b", "both b2b"],
            "neither",
        ),
    )
    print("\nBy predicted margin:\n", by_half(picks, ["PREDICTED"], ["MISS"]))
    print("\nBy back-to-back:\n", by_half(picks, ["REST"], ["MISS"]))
    print("\nWin chance said vs. happened:\n", by_half(picks, ["CHANCE"], ["P_HOME", "HOME_WON"]))

    print(f"\nProps: {len(props)} player-games. *_MISS = actual - projected.")
    props = props.assign(
        ROLE=pd.cut(props["PROJ_MIN"], [0, 15, 25, 32, 48], labels=["<15 min", "15-25", "25-32", "32+"]),
        LOPSIDED=pd.cut(props["SPREAD"].abs(), [0, 3, 7, 11, 40], labels=["0-3", "3-7", "7-11", "11+"]),
        BACK=pd.cut(props["SAT_OUT"], [-1, 0, 2, 9, 99], labels=["played last game", "missed 1-2", "3-9", "10+"]),
    )
    print(
        "\nBy role and expected margin (either way):\n", by_half(props, ["ROLE", "LOPSIDED"], ["MIN_MISS", "PTS_MISS"])
    )
    print("\nBy games missed just before:\n", by_half(props, ["BACK"], ["MIN_MISS", "PTS_MISS"]))


def honesty(player_games, team_games, injuries):
    """Picks and props backtests two ways: who actually sat (what the tests use) and the last injury report before
    tip-off (what the live model knows). The gap is how much the track record flatters itself."""
    rows = []
    for name, absences in (
        ("who actually sat", availability.past_absences(player_games, team_games)),
        ("report before tip-off", availability.reported_absences(player_games, team_games, injuries)),
    ):
        missing = availability.team_missing(absences)
        s = predict.summarize(predict.backtest(team_games, missing=missing))
        p, _ = projections.fitted_backtest(player_games, team_games, missing)
        rows.append(
            {"built from": name, "games": s["games"], "picks right": s["accuracy"], "picks Brier": s["brier"]}
            | {f"{k} miss": (p[k] - p[f"PROJ_{k}"]).abs().mean() for k in ["MIN", *projections.STATS]}
        )
    return pd.DataFrame(rows).round(4)


def more(picks, props, conn):
    """Round 2 (#150). Over/under chances use a shape learned on the earlier half and are graded on the later half."""
    props = props.assign(HALF=np.where(props["DATE"] < props["DATE"].quantile(0.5), "early", "late"))
    spread = projections.fit_spread(props[props["HALF"] == "early"])
    late = props[props["HALF"] == "late"]
    for stat in projections.STATS:
        print(f"\nOver/under chances, {stat} (later half; test line = last-10 average):")
        print(projections.calibration(late, spread, stat).round(3).to_string())

    print(
        "\nDoes the model keep misjudging the same players? Average miss in the earlier vs. later half (20+ games each):"
    )
    for stat in ["MIN", *projections.STATS]:
        g = props.groupby(["PLAYER_ID", "HALF"])[f"{stat}_MISS"].agg(["mean", "size"]).unstack()
        g = g[(g["size"] >= 20).all(axis=1)]
        print(f"  {stat}: {len(g)} players, correlation {g['mean']['early'].corr(g['mean']['late']):.2f}")

    print("\nThe same opponents? Average miss against each opponent-season, Oct-Dec vs. Jan-Apr:")
    q = props.assign(KEY=props["SEASON_ID"] + props["OPP"].astype(str), FALL=props["DATE"].dt.month >= 10)
    for stat in projections.STATS:
        g = q.groupby(["KEY", "FALL"])[f"{stat}_MISS"].mean().unstack()
        print(f"  {stat}: correlation {g[True].corr(g[False]):.2f}")

    print("\nBy month:\n", by_half(picks.assign(MONTH=picks["DATE"].dt.month), ["MONTH"], ["MISS"]))
    print(by_half(props.assign(MONTH=props["DATE"].dt.month), ["MONTH"], ["MIN_MISS", "PTS_MISS"]))

    print("\nOpponent tracking profile (known before the game) vs. the team's total props miss, earlier / later half:")
    import matchup

    tg, _, trk = matchup.load(conn)
    prof = matchup.profiles(trk, tg)
    t = props[props["GAME_ID"].isin(tg["GAME_ID"])]
    t = t.assign(HALF=np.where(t["DATE"] < t["DATE"].quantile(0.5), "early", "late"))  # halves of the tracking games
    t = t.groupby(["GAME_ID", "TEAM_ID", "HALF"])[[f"{x}_MISS" for x in projections.STATS]].sum().reset_index()
    pairs = tg[["GAME_ID", "TEAM_ID"]].merge(tg[["GAME_ID", "TEAM_ID"]], on="GAME_ID", suffixes=("", "_OPP"))
    t = t.merge(pairs[pairs["TEAM_ID"] != pairs["TEAM_ID_OPP"]], on=["GAME_ID", "TEAM_ID"])
    t = t.merge(prof.rename(columns={"TEAM_ID": "TEAM_ID_OPP"}), on=["GAME_ID", "TEAM_ID_OPP"])
    allow = [c for c in t.columns if c.startswith("allow_")]
    for half, d in t.groupby("HALF"):
        print(f"  {half} ({len(d)} team-games, noise about {2 / np.sqrt(len(d)):.2f}):")
        print(
            d[allow]
            .corrwith(d["PTS_MISS"])
            .to_frame("PTS")
            .join(d[allow].corrwith(d["AST_MISS"]).rename("AST"))
            .join(d[allow].corrwith(d["FG3M_MISS"]).rename("FG3M"))
            .round(3)
            .to_string()
        )


if __name__ == "__main__":
    import sys

    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 20)
    conn = sqlite3.connect(DB_PATH)
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
    if sys.argv[1:] == ["honest"]:
        print(honesty(pg, tg, pd.read_sql("SELECT * FROM injuries", conn)).to_string(index=False))
        raise SystemExit
    missing = availability.team_missing(availability.past_absences(pg, tg))
    picks = pick_misses(tg, missing)
    rpg, rtg = projections.recent_seasons(pg), projections.recent_seasons(tg)  # props learn from the last 3 (#157)
    props = prop_misses(rpg, rtg, availability.team_missing(availability.past_absences(rpg, rtg)), picks)
    if sys.argv[1:] == ["more"]:
        more(picks, props, conn)
    else:
        report(picks, props)
