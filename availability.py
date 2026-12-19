"""
availability.py - who's missing, and how much it matters.

Used by predict.py (team strength when players sit) and projections.py (minutes and
shots shifting to teammates).

Two sources:
  past games      a team's REGULAR (played 5+ of its last 10 games, 15+ minutes a night)
                  who didn't play, but suited up for the same team again later. The "again
                  later" part skips trades and season-ending injuries, which the team's
                  recent results already reflect.
  upcoming games  regulars listed Out or Doubtful on the newest official injury report
                  (Questionable counts as a 30% chance of missing).

How much a player matters = his Game Score (one-number box score summary, John Hollinger's
formula) above what a replacement-level player would give in the same minutes.
"""

import numpy as np
import pandas as pd

WINDOW = 10  # team games to look back for "regulars"
MIN_APPS = 5  # appearances in that window to count as a regular
MIN_MINUTES = 15.0  # average minutes in those appearances
REPLACEMENT = 0.20  # Game Score per minute of a replacement-level player (~end of bench)
STATUS_WEIGHT = {"Out": 1.0, "Doubtful": 0.8, "Questionable": 0.3}


def game_score(pg):
    """Hollinger's Game Score: points plus everything else, weighted. ~10 average, 20+ great, 30+ huge."""
    return (
        pg["PTS"]
        + 0.4 * pg["FGM"]
        - 0.7 * pg["FGA"]
        - 0.4 * (pg["FTA"] - pg["FTM"])
        + 0.7 * pg["OREB"]
        + 0.3 * pg["DREB"]
        + pg["STL"]
        + 0.7 * pg["AST"]
        + 0.7 * pg["BLK"]
        - 0.4 * pg["PF"]
        - pg["TOV"]
    )


def _prep(player_games):
    pg = player_games.copy()
    pg["MIN"] = pd.to_numeric(pg["MIN"], errors="coerce").fillna(0)
    pg = pg[pg["MIN"] > 0]
    pg["GMSC"] = game_score(pg)
    pg["USG"] = pg["FGA"] + 0.44 * pg["FTA"] + pg["TOV"]  # possessions a player used
    return pg


def _team_order(team_games):
    tg = team_games[["SEASON_ID", "GAME_ID", "TEAM_ABBREVIATION", "GAME_DATE"]].copy()
    tg["DATE"] = pd.to_datetime(tg["GAME_DATE"])
    return tg.sort_values("DATE")


def regulars_window(pv, i):
    """Regulars going into game i of a team's pivot table (rows = games, columns = players)."""
    win = pv["MIN"].iloc[max(0, i - WINDOW) : i]
    apps = win.notna().sum()
    avg_min = win.mean()
    return apps.index[(apps >= MIN_APPS) & (avg_min >= MIN_MINUTES)]


def _summary(pv, i, players):
    lo = max(0, i - WINDOW)
    out = pd.DataFrame(
        {
            "MIN": pv["MIN"].iloc[lo:i][players].mean(),
            "GMSC": pv["GMSC"].iloc[lo:i][players].mean(),
            "USG": pv["USG"].iloc[lo:i][players].mean(),
            # share of the team's last 5 games he played: if he's already been out a while,
            # teammates' recent minutes already include his, so only the rest is "new" missing
            "RECENT": pv["MIN"].iloc[max(0, i - 5) : i][players].notna().mean(),
        }
    )
    out["VALUE"] = (out["GMSC"] - REPLACEMENT * out["MIN"]).clip(lower=0)
    return out


def _sum_before(table, n):
    """For each game (row), the sum over the n team games BEFORE it. The first game has none."""
    total = np.vstack([np.zeros(table.shape[1]), table.cumsum(axis=0)])
    row = np.arange(len(table))
    return total[row] - total[np.maximum(row - n, 0)]


def past_absences(player_games, team_games):
    """Every regular who missed a game: GAME_ID, TEAM_ABBREVIATION, PLAYER_ID, MIN, GMSC, USG, VALUE."""
    pg = _prep(player_games)
    order = _team_order(team_games)
    names = pg.drop_duplicates("PLAYER_ID").set_index("PLAYER_ID")["PLAYER_NAME"]
    by_team = dict(list(pg.groupby(["SEASON_ID", "TEAM_ABBREVIATION"])))
    rows = []
    for (season, team), games in order.groupby(["SEASON_ID", "TEAM_ABBREVIATION"]):
        ids = games["GAME_ID"].to_numpy()
        p = by_team.get((season, team), pg.iloc[:0])
        p = p[p["GAME_ID"].isin(ids)]
        if p.empty:
            continue
        # every team game at once (rows = games, columns = players)
        game = pd.Index(ids).get_indexer(p["GAME_ID"])
        players, player = np.unique(p["PLAYER_ID"], return_inverse=True)
        stats = {c: np.zeros((len(ids), len(players))) for c in ["MIN", "GMSC", "USG"]}
        for c, table in stats.items():
            np.add.at(table, (game, player), p[c].to_numpy(float))
        played = stats["MIN"] > 0
        apps = _sum_before(played, WINDOW)
        with np.errstate(invalid="ignore"):  # nobody to average yet: 0 / 0
            before = {c: _sum_before(table, WINDOW) / apps for c, table in stats.items()}
        recent = _sum_before(played, 5) / np.minimum(np.arange(len(ids)), 5).clip(1)[:, None]
        plays_later = played[::-1].cumsum(axis=0)[::-1] - played > 0  # appears again after this game
        missed = (apps >= MIN_APPS) & (before["MIN"] >= MIN_MINUTES) & ~played & plays_later
        game_i, player_i = missed.nonzero()
        if not len(game_i):
            continue
        s = pd.DataFrame({"PLAYER_ID": players[player_i]})
        for c in ["MIN", "GMSC", "USG"]:
            s[c] = before[c][game_i, player_i]
        s["RECENT"] = recent[game_i, player_i]  # see _summary
        s["VALUE"] = (s["GMSC"] - REPLACEMENT * s["MIN"]).clip(lower=0)
        s["GAME_ID"] = ids[game_i]
        s["TEAM_ABBREVIATION"] = team
        rows.append(s)
    if not rows:
        return pd.DataFrame(columns=["GAME_ID", "TEAM_ABBREVIATION", "PLAYER_ID", "MIN", "GMSC", "USG", "VALUE"])
    out = pd.concat(rows, ignore_index=True)
    out["PLAYER_NAME"] = out["PLAYER_ID"].map(names)
    out["WEIGHT"] = 1.0
    return out


def games_missed(player_games, team_games, team, min_minutes=15, min_games=5):
    """
    For one team and season: each rotation player's missed games, and how the team did with and
    without him. Counts from his first game with the team; if he's since played for someone
    else, only up to his last one. Why he missed isn't in the box score (injury, rest, coach).
    """
    tg = team_games[team_games["TEAM_ABBREVIATION"] == team].sort_values(["GAME_DATE", "GAME_ID"])
    order = {gid: i for i, gid in enumerate(tg["GAME_ID"])}
    won, margin = (tg["WL"] == "W").to_numpy(), tg["PLUS_MINUS"].astype(float).to_numpy()
    last_team = player_games.sort_values("GAME_DATE").groupby("PLAYER_ID")["TEAM_ABBREVIATION"].last()
    mine = player_games[(player_games["TEAM_ABBREVIATION"] == team) & player_games["GAME_ID"].isin(order)]
    mine = mine[mine["MIN"].astype(float) > 0]
    rows = []
    for pid, p in mine.groupby("PLAYER_ID"):
        if len(p) < min_games or p["MIN"].astype(float).mean() < min_minutes:
            continue
        there = np.zeros(len(tg), dtype=bool)
        there[p["GAME_ID"].map(order)] = True
        span = np.flatnonzero(there)
        end = len(tg) if last_team[pid] == team else span[-1] + 1
        out = ~there
        out[: span[0]] = out[end:] = False
        row = {"PLAYER_ID": pid, "PLAYER_NAME": p["PLAYER_NAME"].iloc[-1], "MIN": p["MIN"].astype(float).mean()}
        row |= {"PLAYED": int(there.sum()), "MISSED": int(out.sum())}
        for tag, mask in [("WITH", there), ("WITHOUT", out)]:
            row[f"W_{tag}"], row[f"L_{tag}"] = int(won[mask].sum()), int((~won[mask]).sum())
            row[f"MARGIN_{tag}"] = margin[mask].mean() if mask.any() else np.nan
        row["OUT_NOW"] = bool(end == len(tg) and not there[-1])
        rows.append(row)
    out = pd.DataFrame(rows)
    return out.sort_values(["MISSED", "MIN"], ascending=False, ignore_index=True) if len(out) else out


def upcoming_absences(player_games, team_games, injuries):
    """Regulars on the newest injury report, per team, weighted by how likely they are to sit."""
    from injuries import plain

    cols = [
        "TEAM_ABBREVIATION",
        "PLAYER_ID",
        "PLAYER_NAME",
        "MIN",
        "GMSC",
        "USG",
        "RECENT",
        "VALUE",
        "WEIGHT",
        "STATUS",
    ]
    if injuries is None or len(injuries) == 0:
        return pd.DataFrame(columns=cols)
    pg = _prep(player_games)
    season = team_games["SEASON_ID"].max()
    order = _team_order(team_games[team_games["SEASON_ID"] == season])
    status = injuries.drop_duplicates("player", keep="last")
    status = status[status["status"].isin(STATUS_WEIGHT)].assign(KEY=lambda d: d["player"].map(plain))
    status = status.set_index("KEY")["status"]
    rows = []
    for team, games in order.groupby("TEAM_ABBREVIATION"):
        ids = games["GAME_ID"].tolist()
        p = pg[(pg["TEAM_ABBREVIATION"] == team) & pg["GAME_ID"].isin(ids)]
        if p.empty:
            continue
        pv = {
            c: p.pivot_table(index="GAME_ID", columns="PLAYER_ID", values=c, aggfunc="sum").reindex(ids)
            for c in ["MIN", "GMSC", "USG"]
        }
        regs = regulars_window(pv, len(ids))
        if len(regs) == 0:
            continue
        s = _summary(pv, len(ids), list(regs))
        s["PLAYER_NAME"] = s.index.map(p.drop_duplicates("PLAYER_ID").set_index("PLAYER_ID")["PLAYER_NAME"])
        s["STATUS"] = s["PLAYER_NAME"].map(plain).map(status)
        s = s.dropna(subset=["STATUS"])
        if len(s):
            s["WEIGHT"] = s["STATUS"].map(STATUS_WEIGHT)
            rows.append(s.reset_index().rename(columns={"index": "PLAYER_ID"}).assign(TEAM_ABBREVIATION=team))
    return pd.concat(rows, ignore_index=True)[cols] if rows else pd.DataFrame(columns=cols)


def team_missing(absences):
    """
    Per team(-game): total value missing, plus the minutes and possessions that are newly
    missing (scaled by RECENT, so a player out for two weeks adds little: his minutes are
    already spread around in everyone's recent numbers).
    """
    if absences is None or absences.empty:
        return pd.DataFrame(columns=["MISSING_VALUE", "MISSING_MIN", "MISSING_USG", "MISSING_NAMES"])
    a = absences.assign(
        V=lambda d: d["VALUE"] * d["WEIGHT"],
        M=lambda d: d["MIN"] * d["WEIGHT"] * d["RECENT"],
        U=lambda d: d["USG"] * d["WEIGHT"] * d["RECENT"],
    )
    keys = ["GAME_ID", "TEAM_ABBREVIATION"] if "GAME_ID" in a else ["TEAM_ABBREVIATION"]
    g = a.sort_values("V", ascending=False).groupby(keys)
    return pd.DataFrame(
        {
            "MISSING_VALUE": g["V"].sum(),
            "MISSING_MIN": g["M"].sum(),
            "MISSING_USG": g["U"].sum(),
            "MISSING_NAMES": g["PLAYER_NAME"].apply(lambda s: ", ".join(map(str, s))),
        }
    )
