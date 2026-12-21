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
          python matchup.py props
          Props when a teammate is out: does ball-handling role (time on the ball per minute) decide who picks up
          his shots, better than today's "everyone up by the same share"? (2026-12-20: right direction, too small.)
          python matchup.py defense
          Who offenses hunt and who teams hide, who gets beaten per play, and which defenses end up in cross-size
          matchups (switch-like), from who guarded whom. A description, not a test: see DEVLOG 2026-12-20.
          python matchup.py defenders
          Props: do the defenders a scorer is likely to draw tonight (their earlier record) improve points and threes
          projections? (2026-12-20: no. Even the defenders he actually faced barely move his total.)
          python matchup.py paint
          Props: do opponents that allow paint touches (and near-assists) give up more points, assists and threes than
          projected? (2026-12-20: a little for team totals, too small and unsteady for one player. Not in props.)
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


# ---------- props: who picks up a missing teammate's shots? ----------


def ball_role(tracking, player_games):
    """Per player-game: minutes of holding the ball per minute played, from his earlier games this season only."""
    t = tracking[["GAME_ID", "PLAYER_ID", "TIME_OF_POSS"]].merge(
        player_games[["GAME_ID", "PLAYER_ID", "SEASON_ID", "GAME_DATE", "MIN"]], on=["GAME_ID", "PLAYER_ID"]
    )
    t = t.sort_values("GAME_DATE")
    g = t.groupby(["SEASON_ID", "PLAYER_ID"])
    held = g["TIME_OF_POSS"].transform(lambda s: s.shift(1).cumsum())
    played = g["MIN"].transform(lambda s: s.shift(1).cumsum())
    return t.assign(ROLE=held / played.where(played >= 60))[["GAME_ID", "PLAYER_ID", "ROLE"]]  # 60+ minutes to say


def props_test(player_games, team_games, tracking, missing):
    """
    When a teammate is out, today's props bump everyone by the same share. Tracking says the players who hold the ball
    least (finishers) beat that, and ball-handlers fall short. Test: re-split, with the team's total unchanged:
        projection x (1 + c x (share of usage out / 10%) x z),  z = -log(his ball role / teammates'), centered per team.
    c is learned on the earlier half of the games with someone out (least squares) and scored on the later half,
    against today's bump (its size learned on the same earlier half). Returns one row per stat.
    """
    import projections

    base = projections.backtest(player_games, team_games, missing=missing)  # minutes adjusted, no usage bump yet
    base = base.merge(ball_role(tracking, player_games), on=["GAME_ID", "PLAYER_ID"], how="left")
    out = base[base["USG_SHARE_OUT"] > 0].copy()
    team = ["GAME_ID", "TEAM_ABBREVIATION"]
    rel = (out["ROLE"] / out.groupby(team)["ROLE"].transform("mean")).fillna(1.0)  # no tracking yet = an average role
    z = -np.log(rel.clip(0.1, 10))
    out["Z"] = z - z.groupby([out[c] for c in team]).transform("mean")  # centered: what one gains, others give up
    out["STEPS"] = out["USG_SHARE_OUT"] / 0.10
    cut = out["DATE"].quantile(0.5)
    early, late = out[out["DATE"] < cut], out[out["DATE"] >= cut]
    report = []
    for s in projections.STATS:
        y, proj = early[s], early[f"PROJ_{s}"]
        x = proj * early["USG_SHARE_OUT"]
        k = float(np.clip((x * (y - proj)).sum() / max((x * x).sum(), 1e-9), 0, 1.5))  # today's rule (fit_usage)
        today_e = proj * (1 + k * early["USG_SHARE_OUT"])
        xs = today_e * early["STEPS"] * early["Z"]
        c = float((xs * (y - today_e)).sum() / max((xs * xs).sum(), 1e-9))
        today = late[f"PROJ_{s}"] * (1 + k * late["USG_SHARE_OUT"])
        split = today * (1 + c * late["STEPS"] * late["Z"])
        a, b = (late[s] - today).abs(), (late[s] - split).abs()
        diff = b - a
        report.append(
            {
                "stat": s,
                "shift learned": c,
                "today's miss": a.mean(),
                "re-split miss": b.mean(),
                "paired t": diff.mean() / (diff.std() / np.sqrt(len(diff))),
                "player-games": len(late),
            }
        )
    return pd.DataFrame(report)


def heights(conn):
    """Player height in inches, from the players table ("6-11" -> 83)."""
    h = pd.read_sql("SELECT PERSON_ID, HEIGHT FROM players", conn).drop_duplicates("PERSON_ID")
    feet_inches = h["HEIGHT"].str.extract(r"^(\d+)-(\d+)$").astype(float)
    return pd.Series((feet_inches[0] * 12 + feet_inches[1]).values, index=h["PERSON_ID"])


def defense(conn, season, min_poss=600):
    """Each defender's season from who guarded whom, per 100 possessions he guarded.

    attacked: plays his man finished against him (shots + 0.44 free throws + turnovers), minus what those same scorers
              finish per possession against everyone. Plus = offenses go at him. Minus = they stay away: either he's
              too good to attack, or his team hides him on someone who won't shoot. per_play tells which.
    excess:   points allowed minus what those scorers usually score per possession.
    per_play: excess left after volume (attacked) is taken out: beaten (plus) or tough (minus) on the plays he faces.
    kind:     attacked (attacked > 3), stopper (attacked < -3 and per_play < -1), hidden (attacked < -3, per_play > -1).
    All three are compared with defenders of the same height: bigs get charged for rim finishes when they help, so raw
    numbers mostly say "tall". 2026-12-20, same defenders last season vs. this one: attacked repeats at 0.69, excess at
    0.64, per_play only 0.32, so stopper vs. hidden is a lead to check on film, not a verdict.
    """
    m = pd.read_sql(
        """SELECT OFF_PLAYER_ID o, DEF_PLAYER_ID d, DEF_TEAM_ID, partialPossessions p, playerPoints pts,
                  matchupFieldGoalsAttempted + 0.44 * matchupFreeThrowsAttempted + matchupTurnovers plays
           FROM game_matchups WHERE substr(GAME_ID, 4, 2) = ? AND DEF_TEAM_ID != 0""",
        conn,
        params=[str(season)[-2:]],
    )
    scorer = m.groupby("o")[["p", "pts", "plays"]].sum()
    m["exp_pts"] = m["p"] * m["o"].map(scorer["pts"] / scorer["p"])
    m["exp_plays"] = m["p"] * m["o"].map(scorer["plays"] / scorer["p"])
    d = m.groupby("d").agg(
        team=("DEF_TEAM_ID", "last"),
        p=("p", "sum"),
        pts=("pts", "sum"),
        exp_pts=("exp_pts", "sum"),
        plays=("plays", "sum"),
        exp_plays=("exp_plays", "sum"),
    )
    d["height"] = d.index.to_series().map(heights(conn)).clip(73, 85)
    d["attacked"] = (d["plays"] - d["exp_plays"]) / d["p"] * 100
    d["excess"] = (d["pts"] - d["exp_pts"]) / d["p"] * 100
    for col in ("attacked", "excess"):  # minus the size baseline, possession-weighted, neighbouring heights smoothed
        w = d.assign(x=d[col] * d["p"]).groupby("height")[["x", "p"]].sum()
        baseline = (w["x"] / w["p"]).rolling(3, center=True, min_periods=1).mean()
        d[col] -= d["height"].map(baseline).fillna(0)
    d["per_play"] = d["excess"] - d["attacked"] * m["pts"].sum() / m["plays"].sum()
    d["kind"] = np.select(
        [d["attacked"] > 3, (d["attacked"] < -3) & (d["per_play"] < -1), d["attacked"] < -3],
        ["attacked", "stopper", "hidden"],
        "",
    )
    return d[d["p"] >= min_poss].round(1)


def cross_size(conn, season):
    """Share of each defense's possessions spent 5+ inches from his man's height. High = switch-like.
    (NBA.com's switchesOn column is always 0, so switches can't be counted directly.)"""
    m = pd.read_sql(
        "SELECT OFF_PLAYER_ID o, DEF_PLAYER_ID d, DEF_TEAM_ID, partialPossessions p FROM game_matchups "
        "WHERE substr(GAME_ID, 4, 2) = ? AND DEF_TEAM_ID != 0",
        conn,
        params=[str(season)[-2:]],
    )
    h = heights(conn)
    m["cross"] = ((m["o"].map(h) - m["d"].map(h)).abs() >= 5) * m["p"]
    t = m.groupby("DEF_TEAM_ID")[["cross", "p"]].sum()
    return (t["cross"] / t["p"] * 100).round(1).sort_values(ascending=False)


def _earlier(df, key, cols):
    """Running totals per season and `key` over earlier dates only (same-day games left out)."""
    day = df.groupby(["season", key, "GAME_DATE"])[cols].sum().sort_index()
    return day.groupby(level=[0, 1]).cumsum() - day


def defender_input(conn):
    """
    For each scorer and game, from earlier games only: how much more (plus) or less his likely defenders tonight give up
    than the defenders he usually faces, in points (and threes) per game.
      - a defender's record: points allowed minus what those scorers usually score, per possession, shrunk toward 0
      - likely defenders: the opponent's defenders who played, weighted by their earlier possessions on scorers within
        2 inches of his height (who played stands in for the injury report)
      - x his usual possessions guarded per game. Also F_ACTUAL: the defenders he really faced (hindsight, upper bound).
    """
    m = pd.read_sql(
        """SELECT GAME_ID, GAME_DATE, OFF_PLAYER_ID o, DEF_PLAYER_ID d, DEF_TEAM_ID, partialPossessions p,
                  playerPoints pts, matchupThreePointersMade fg3m FROM game_matchups""",
        conn,
    )
    m["season"], m["GAME_DATE"] = m["GAME_ID"].str[3:5], pd.to_datetime(m["GAME_DATE"])
    stats = ["pts", "fg3m"]
    m["hb"] = m["o"].map(heights(conn)).round()
    m = m.join(_earlier(m, "o", ["p", *stats]).add_prefix("o_"), on=["season", "o", "GAME_DATE"])
    for c in stats:  # what this scorer usually gets per possession (100 possessions of league average mixed in)
        league = m[c].sum() / m["p"].sum()
        m[f"xs_{c}"] = m[c] - m["p"] * (m[f"o_{c}"] + 100 * league) / (m["o_p"] + 100)
    m = m.join(_earlier(m, "d", ["p", "xs_pts", "xs_fg3m"]).add_prefix("d_"), on=["season", "d", "GAME_DATE"])
    for c in stats:
        m[f"rec_{c}"] = (m[f"d_xs_{c}"] / (m["d_p"] + 300)).fillna(0)  # 300 possessions of "average" mixed in
        m[f"w_{c}"] = m["p"] * m[f"rec_{c}"]
    usual = _earlier(m, "o", ["p", "w_pts", "w_fg3m"])
    games = m.groupby(["season", "o", "GAME_DATE"])["GAME_ID"].nunique().groupby(level=[0, 1]).cumsum() - 1
    usual = pd.DataFrame(
        {f"usual_{c}": usual[f"w_{c}"] / usual["p"].replace(0, np.nan) for c in stats}
        | {"poss_pg": usual["p"] / games.reindex(usual.index).replace(0, np.nan)}
    )

    # likely defenders: weight = each defender's earlier possessions on scorers of about this height
    size = m.groupby(["season", "d", "hb", "GAME_DATE"])["p"].sum().sort_index()
    size = size.groupby(level=[0, 1, 2]).cumsum().rename("wt").reset_index().sort_values("GAME_DATE")
    scorers = m[["season", "GAME_ID", "GAME_DATE", "o", "hb", "DEF_TEAM_ID"]].drop_duplicates(["GAME_ID", "o"])
    played = m[["GAME_ID", "DEF_TEAM_ID", "d", "rec_pts", "rec_fg3m"]].drop_duplicates(["GAME_ID", "d"])
    pairs = scorers.merge(played, on=["GAME_ID", "DEF_TEAM_ID"])
    near = []
    for off in (-2, -1, 0, 1, 2):
        x = pairs.assign(hb=pairs["hb"] + off).sort_values("GAME_DATE")
        x = pd.merge_asof(x, size, on="GAME_DATE", by=["season", "d", "hb"], allow_exact_matches=False)
        near.append(x[["GAME_ID", "o", "d", "wt"]])
    wt = pd.concat(near).groupby(["GAME_ID", "o", "d"])["wt"].sum()
    pairs = pairs.join(wt, on=["GAME_ID", "o", "d"])
    for c in stats:
        pairs[f"x_{c}"] = pairs[f"rec_{c}"] * pairs["wt"]
    out = pairs.groupby(["season", "GAME_ID", "GAME_DATE", "o"])[["x_pts", "x_fg3m", "wt"]].sum()
    actual = m.groupby(["season", "GAME_ID", "GAME_DATE", "o"])[["w_pts", "p"]].sum()
    out = out.join(actual).reset_index().join(usual, on=["season", "o", "GAME_DATE"])
    for c in stats:
        out[f"F_{c.upper()}"] = (out[f"x_{c}"] / out["wt"].replace(0, np.nan) - out[f"usual_{c}"]) * out["poss_pg"]
    out["F_ACTUAL"] = (out["w_pts"] / out["p"] - out["usual_pts"]) * out["poss_pg"]
    return out.rename(columns={"o": "PLAYER_ID"})[["GAME_ID", "PLAYER_ID", "F_PTS", "F_FG3M", "F_ACTUAL"]]


def defender_test(conn, player_games, team_games, missing):
    """Today's points and threes projections, plus c x the likely-defender input (c learned on the earlier half of
    games, scored on the later half). Also the hindsight version for points: an upper bound."""
    import projections

    base = projections.backtest(player_games, team_games, missing=missing)
    d = base.merge(defender_input(conn), on=["GAME_ID", "PLAYER_ID"]).dropna(subset=["F_PTS", "F_FG3M", "F_ACTUAL"])
    cut = d["DATE"].quantile(0.5)
    early, late = d[d["DATE"] < cut], d[d["DATE"] >= cut]
    report = []
    for stat, col in (("PTS", "F_PTS"), ("FG3M", "F_FG3M"), ("PTS (hindsight)", "F_ACTUAL")):
        s = stat.split()[0]
        miss = early[s] - early[f"PROJ_{s}"]
        c = float((early[col] * miss).sum() / (early[col] ** 2).sum())
        a = (late[s] - late[f"PROJ_{s}"]).abs()
        b = (late[s] - late[f"PROJ_{s}"] - c * late[col]).abs()
        diff = b - a
        report.append(
            {
                "stat": stat,
                "c learned": c,
                "corr with miss": np.corrcoef(late[col], late[s] - late[f"PROJ_{s}"])[0, 1],
                "today's miss": a.mean(),
                "with defenders": b.mean(),
                "paired t": diff.mean() / (diff.std() / np.sqrt(len(diff))),
                "player-games": len(late),
            }
        )
    return pd.DataFrame(report)


def paint_test(player_games, team_games, tracking, missing, min_games=300):
    """
    Today's props x (1 + b x what tonight's opponent allows, above or below the league so far), for paint touches alone
    and with near-assists (#166). b is learned walk-forward: each week from the weeks before it, once there are
    `min_games` games. One row per stat and input: the miss per player and for the team's players added up, before and
    after, with t from whole games (teammates share an opponent, so player-games aren't separate evidence).
    """
    import projections

    bt, _ = projections.fitted_backtest(player_games, team_games, missing)  # the props as they run live
    prof = profiles(tracking, team_games)
    teams = team_games[["GAME_ID", "TEAM_ID"]]
    vs = teams.merge(teams, on="GAME_ID", suffixes=("", "_OPP")).query("TEAM_ID != TEAM_ID_OPP")
    d = bt.merge(vs, on=["GAME_ID", "TEAM_ID"]).merge(
        prof.rename(columns={"TEAM_ID": "TEAM_ID_OPP"}), on=["GAME_ID", "TEAM_ID_OPP"]
    )
    # no league average yet (the first day of a season) = no change
    gaps = {k: (d[f"allow_{k}"] / d[f"lg_{k}"] - 1).fillna(0) for k in ("paint_touches", "potential_ast")}
    week = d["DATE"].dt.to_period("W")
    first_seen = d.groupby("GAME_ID")["DATE"].min().dt.to_period("W")
    weeks = [w for w in sorted(week.unique()) if (first_seen < w).sum() >= min_games]

    def t_stat(diff):
        return diff.mean() / (diff.std() / np.sqrt(len(diff)))

    report = []
    for s in ("PTS", "AST", "FG3M"):
        for names in (["paint_touches"], ["paint_touches", "potential_ast"]):
            proj = d[f"PROJ_{s}"]
            x = np.column_stack([gaps[k] * proj for k in names])
            scale = 1 / np.sqrt(proj.clip(lower=0.3).to_numpy())  # big projections miss by more: count them less
            new = pd.Series(np.nan, index=d.index)
            for w in weeks:
                past, now = (week < w).to_numpy(), (week == w).to_numpy()
                y = (d[s] - proj).to_numpy()[past] * scale[past]
                b = np.linalg.lstsq(x[past] * scale[past, None], y, rcond=None)[0]
                new[now] = proj[now] + x[now] @ b
            e = d[["GAME_ID", "TEAM_ID", "SEASON_ID", s]].assign(OLD=proj, NEW=new).dropna(subset=["NEW"])
            e["DIFF"] = (e[s] - e["NEW"]).abs() - (e[s] - e["OLD"]).abs()
            team = e.groupby(["GAME_ID", "TEAM_ID"])[[s, "OLD", "NEW"]].sum()
            old_team, new_team = (team[s] - team["OLD"]).abs(), (team[s] - team["NEW"]).abs()
            report.append(
                {
                    "stat": s,
                    "added": " + ".join(names),
                    "player-games": len(e),
                    "today's miss": (e[s] - e["OLD"]).abs().mean(),
                    "new miss": (e[s] - e["NEW"]).abs().mean(),
                    "t": t_stat(e.groupby("GAME_ID")["DIFF"].mean()),
                    "team miss": old_team.mean(),
                    "new team miss": new_team.mean(),
                    "team t": t_stat((new_team - old_team).groupby(level="GAME_ID").mean()),
                }
                | {f"change {g[1:]}": v for g, v in e.groupby("SEASON_ID")["DIFF"].mean().items()}
            )
    return pd.DataFrame(report)


def load(conn):
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
    trk = pd.read_sql("SELECT * FROM tracking", conn)
    tg = tg[tg["SEASON_ID"].isin(trk["GAME_ID"].str[3:5].map(lambda y: f"2{2000 + int(y)}").unique())]
    return tg, pg[pg["GAME_ID"].isin(tg["GAME_ID"])], trk


if __name__ == "__main__":
    import sys

    conn = sqlite3.connect(DB_PATH)
    if sys.argv[1:2] == ["defense"]:
        season = int(sys.argv[2]) if len(sys.argv) > 2 else 2026  # season start year: 2026 = 2026-27
        names = pd.read_sql("SELECT PERSON_ID, PLAYER_FIRST_NAME || ' ' || PLAYER_LAST_NAME name FROM players", conn)
        d = defense(conn, season).join(names.drop_duplicates("PERSON_ID").set_index("PERSON_ID"))
        print(f"{len(d)} defenders with 600+ possessions guarded; per 100, compared with defenders of the same height.")
        for kind, col, top in [
            ("attacked", "attacked", True),
            ("stopper", "per_play", False),
            ("hidden", "per_play", True),
        ]:
            rows = d[d["kind"] == kind]
            rows = rows.nlargest(10, col) if top else rows.nsmallest(10, col)
            print(f"\n{kind.capitalize()} ({(d['kind'] == kind).sum()}):")
            print(rows[["name", "p", "attacked", "per_play"]].to_string(index=False))
        abbr = pd.read_sql("SELECT DISTINCT TEAM_ID, TEAM_ABBREVIATION FROM team_games", conn)
        sw = cross_size(conn, season).rename(
            index=abbr.drop_duplicates("TEAM_ID").set_index("TEAM_ID")["TEAM_ABBREVIATION"]
        )
        print("\nCross-size matchups, % of possessions (switch-like at the top):")
        print(sw.to_string())
        raise SystemExit
    tg, pg, trk = load(conn)
    if sys.argv[1:] == ["paint"]:
        import projections

        # every season props learn from, not only the ones with tracking: the projections must match the live ones
        all_tg = projections.recent_seasons(pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn))
        all_pg = projections.recent_seasons(pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn))
        missing = availability.team_missing(availability.past_absences(all_pg, all_tg))
        print("Props plus what the opponent allows (learned from earlier weeks). t below -2 = better.")
        print("change <season> = how the miss per player-game moved that season (minus = better).\n")
        report = paint_test(all_pg, all_tg, trk, missing)
        print(report.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
        raise SystemExit
    if sys.argv[1:] == ["defenders"]:
        print("Props plus the defenders a scorer is likely to draw. Later half of games; paired t below -2 = better.\n")
        missing = availability.team_missing(availability.past_absences(pg, tg))
        print(defender_test(conn, pg, tg, missing).to_string(index=False, float_format=lambda v: f"{v:.3f}"))
        raise SystemExit
    missing = availability.team_missing(availability.past_absences(pg, tg))
    if sys.argv[1:] == ["props"]:
        print(
            "When a teammate is out: today's bump (everyone up by the same share) vs. re-split by ball-handling role."
        )
        print("Average miss per player-game on the later half of games with someone out. paired t below -2 = better.\n")
        print(props_test(pg, tg, trk, missing).to_string(index=False, float_format=lambda v: f"{v:.3f}"))
        raise SystemExit
    extra = edges(trk, tg)
    sets = [(f"+ {c[5:]}", [c]) for c in extra.columns] + [("+ all style edges", list(extra.columns))]
    report = compare(tg, missing, extra, sets)
    print(f"Seasons with tracking: {sorted(tg['SEASON_ID'].unique())}. Lower Brier and margin miss = better.")
    print("brier t: below -2 = clearly better than the current picks, above +2 = clearly worse.\n")
    print(report.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
