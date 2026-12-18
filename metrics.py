"""
metrics.py - turns play-by-play + lineups into analyst numbers.

    game_flow(pbp, team_tricode)       score margin over time, every game
    lineup_stats(pbp, lineups, team)   points, possessions, and net rating per 5-man unit

How possessions are counted (the standard estimate analysts use):
    possessions = FGA - offensive rebounds + turnovers + 0.44 x FTA
(0.44 because not every free throw ends a possession: and-ones, 3-shot fouls, techs.)

Net rating = (points scored - points allowed) per 100 possessions.
+5 is very good, +10 is elite, negative means the other team wins those minutes.
"""
import numpy as np
import pandas as pd


def _game_seconds(pbp):
    """Seconds since tip-off for every play. Quarters are 12 min, overtimes 5."""
    clock = pbp["clock"].str.extract(r"PT(\d+)M([\d.]+)S").astype(float)
    left_in_period = clock[0] * 60 + clock[1]
    period = pbp["period"]
    start = np.where(period <= 4, (period - 1) * 720, 4 * 720 + (period - 5) * 300)
    length = np.where(period <= 4, 720, 300)
    return start + (length - left_in_period)


def _with_scores(pbp, team):
    """Add running team / opponent scores and who-is-who columns to play-by-play."""
    df = pbp.sort_values(["gameId", "actionId"]).copy()
    df["T"] = _game_seconds(df)

    # Is our team home or away in this game? location 'h' / 'v' on our own plays tells us.
    side = (
        df[df["teamTricode"] == team].groupby("gameId")["location"]
        .agg(lambda s: s.mode().iloc[0])
    )
    df["WE_ARE_HOME"] = df["gameId"].map(side) == "h"

    for col in ["scoreHome", "scoreAway"]:
        df[col] = pd.to_numeric(df[col].replace("", np.nan), errors="coerce")
        df[col] = df.groupby("gameId")[col].ffill().fillna(0)
    df["US"] = np.where(df["WE_ARE_HOME"], df["scoreHome"], df["scoreAway"])
    df["THEM"] = np.where(df["WE_ARE_HOME"], df["scoreAway"], df["scoreHome"])
    df["OPP"] = df["gameId"].map(
        df[(df["teamTricode"] != team) & (df["teamTricode"] != "")]
        .groupby("gameId")["teamTricode"].agg(lambda s: s.mode().iloc[0])
    )
    return df


def game_flow(pbp, team):
    """One row per scoring change: game, seconds since tip, our score, their score, margin."""
    df = _with_scores(pbp, team)
    flow = df[["gameId", "OPP", "T", "period", "US", "THEM"]].copy()
    flow["MARGIN"] = flow["US"] - flow["THEM"]
    return flow.drop_duplicates(["gameId", "US", "THEM"])


def lineup_stats(pbp, lineups, team):
    """
    Net rating for every lineup our team used.

    Returns one row per lineup: minutes, points for/against, possessions,
    offensive / defensive / net rating, plus/minus.
    """
    df = _with_scores(pbp, team).merge(
        lineups[["gameId", "actionId", "LINEUP"]], on=["gameId", "actionId"], how="left"
    )
    ours = df["teamTricode"] == team
    theirs = (df["teamTricode"] != team) & (df["teamTricode"] != "")

    # points scored on each play (change in score)
    df["PTS_US"] = df.groupby("gameId")["US"].diff().fillna(df["US"]).clip(lower=0)
    df["PTS_THEM"] = df.groupby("gameId")["THEM"].diff().fillna(df["THEM"]).clip(lower=0)

    # time each lineup spent on the floor = gap until the next play
    df["SECS"] = (df.groupby("gameId")["T"].shift(-1) - df["T"]).clip(lower=0).fillna(0)

    # possession pieces
    is_fga = df["isFieldGoal"] == 1
    is_fta = df["actionType"] == "Free Throw"
    is_tov = df["actionType"] == "Turnover"
    is_reb = df["actionType"] == "Rebound"
    is_miss = (df["actionType"] == "Missed Shot") | (is_fta & df["description"].str.startswith("MISS"))
    # offensive rebound = same team that just missed gets the board
    last_miss_team = df["teamTricode"].where(is_miss).groupby(df["gameId"]).ffill()
    is_oreb = is_reb & (df["teamTricode"] == last_miss_team)

    df["POSS_US"] = (ours & is_fga) * 1.0 - (ours & is_oreb) + (ours & is_tov) + 0.44 * (ours & is_fta)
    df["POSS_THEM"] = (theirs & is_fga) * 1.0 - (theirs & is_oreb) + (theirs & is_tov) + 0.44 * (theirs & is_fta)

    out = df.groupby("LINEUP").agg(
        MIN=("SECS", lambda s: s.sum() / 60),
        PTS_FOR=("PTS_US", "sum"),
        PTS_AGAINST=("PTS_THEM", "sum"),
        POSS_FOR=("POSS_US", "sum"),
        POSS_AGAINST=("POSS_THEM", "sum"),
        GAMES=("gameId", "nunique"),
    )
    poss = (out["POSS_FOR"] + out["POSS_AGAINST"]) / 2
    out["POSS"] = poss
    out["PLUS_MINUS"] = out["PTS_FOR"] - out["PTS_AGAINST"]
    out["OFF_RTG"] = out["PTS_FOR"] / out["POSS_FOR"].replace(0, np.nan) * 100
    out["DEF_RTG"] = out["PTS_AGAINST"] / out["POSS_AGAINST"].replace(0, np.nan) * 100
    out["NET_RTG"] = out["OFF_RTG"] - out["DEF_RTG"]
    return out.drop(columns=["POSS_FOR", "POSS_AGAINST"]).reset_index()


def lineup_stats_by_game(pbp, lineups, team, game_id):
    """Same as lineup_stats, for one game."""
    one = pbp[pbp["gameId"] == game_id]
    return lineup_stats(one, lineups[lineups["gameId"] == game_id], team)
