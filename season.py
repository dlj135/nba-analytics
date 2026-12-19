"""
season.py - projected final records and playoff odds.

Plays out the rest of the regular season 10,000 times with the pregame model (predict.py):
every remaining game gets a win chance from both teams' strength, home court, rest and
back-to-backs, then a coin weighted by that chance decides it.

Each simulated season also redraws how good every team "really" is. A team's average
margin after 25 games is an estimate, not the truth, so each run nudges it up or down by
a realistic amount (less as the season goes on). Without that, the odds come out too sure.

After each simulated season:
  - seeds 1-6 in each conference go straight to the playoffs
  - 7-10 play the play-in: 7 vs 8 (winner = 7 seed), 9 vs 10, then the 7/8 loser hosts
    the 9/10 winner for the 8 seed
Ties are broken by a coin flip (the real tiebreakers need head-to-head records).

Run it:   python season.py      prints the projected standings
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

import predict

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
SIMS = 10_000
GAME_SD = 13.0  # how much single-game margins bounce around (points)

CONFERENCE = {
    **dict.fromkeys(
        ["ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DET", "IND", "MIA", "MIL", "NYK", "ORL", "PHI", "TOR", "WAS"],
        "East",
    ),
    **dict.fromkeys(
        ["DAL", "DEN", "GSW", "HOU", "LAC", "LAL", "MEM", "MIN", "NOP", "OKC", "PHX", "POR", "SAC", "SAS", "UTA"],
        "West",
    ),
}


def current_records(team_games, season_id):
    tg = team_games[team_games["SEASON_ID"] == season_id]
    g = tg.groupby("TEAM_ABBREVIATION")
    return pd.DataFrame(
        {
            "W": g["WL"].apply(lambda s: (s == "W").sum()),
            "L": g["WL"].apply(lambda s: (s == "L").sum()),
            "GP": g.size(),
            "MARGIN": g["PLUS_MINUS"].mean(),
        }
    )


def simulate(team_games, schedule, season_id, win_coef=None, sims=SIMS, seed=7, missing=None):
    """Returns (team summary table, wins matrix [sims x teams], team list)."""
    rec = current_records(team_games, season_id)
    teams = sorted(set(rec.index) | set(CONFERENCE) & set(rec.index))
    idx = {t: i for i, t in enumerate(teams)}
    if win_coef is None:
        win_coef, _, _ = predict.train(team_games, missing)

    # every game not in the books yet, including any in progress right now
    sch = schedule.copy()
    if len(sch):
        sch = sch[~sch["gameId"].astype(str).isin(set(team_games["GAME_ID"].astype(str)))]
        sch["gameStatus"] = 1
    up = predict.upcoming_rows(sch, team_games, season_id, missing)
    up = up[up["HOME_TEAM"].isin(idx) & up["AWAY_TEAM"].isin(idx)] if len(up) else up
    rng = np.random.default_rng(seed)
    n_t = len(teams)

    # how unsure we are about each team's true strength: margin spread / sqrt(games + 5)
    sd = GAME_SD / np.sqrt(rec.reindex(teams)["GP"].fillna(0).to_numpy() + 5)
    true_shift = rng.normal(0, 1, (sims, n_t)) * sd  # (sims x teams), in points of strength

    wins = np.tile(rec.reindex(teams)["W"].fillna(0).to_numpy(float), (sims, 1))
    if len(up):
        far = (up["DATE"] - up["DATE"].min()).dt.days > 14
        up = up.copy()
        up.loc[far, "form_gap"] = 0.0  # hot/cold streaks don't last; far-off games use strength only
        base = predict.win_chance(up, win_coef)
        logit = np.log(base / (1 - base))
        h = up["HOME_TEAM"].map(idx).to_numpy()
        a = up["AWAY_TEAM"].map(idx).to_numpy()
        logit = logit[None, :] + win_coef["strength_gap"] * (true_shift[:, h] - true_shift[:, a])
        home_won = rng.random(logit.shape) < 1 / (1 + np.exp(-logit))
        # (sims x games) times (games x teams) adds up each team's wins, much faster than np.add.at
        each_team = np.eye(n_t)
        wins += home_won.astype(float) @ each_team[h] + (~home_won).astype(float) @ each_team[a]

    strength = rec.reindex(teams)["MARGIN"].fillna(0).to_numpy() + true_shift  # for play-in games

    def p_home(hi, ai, rows):
        gap = strength[rows, hi] - strength[rows, ai]
        z = win_coef["home"] + win_coef["strength_gap"] * gap
        return 1 / (1 + np.exp(-z))

    seed_of = np.zeros((sims, n_t), int)
    made = np.zeros((sims, n_t), bool)
    rows = np.arange(sims)
    for conf in ["East", "West"]:
        members = np.array([idx[t] for t in teams if CONFERENCE.get(t) == conf])
        if len(members) < 10:
            continue
        key = wins[:, members] + rng.random((sims, len(members))) * 0.1  # coin-flip tiebreak
        order = members[np.argsort(-key, axis=1)]  # (sims x 15) team index by seed
        for s in range(len(members)):
            seed_of[rows, order[:, s]] = s + 1
        made[rows[:, None], order[:, :6]] = True
        s7, s8, s9, s10 = order[:, 6], order[:, 7], order[:, 8], order[:, 9]
        g1 = rng.random(sims) < p_home(s7, s8, rows)  # 7 vs 8 at 7
        w78, l78 = np.where(g1, s7, s8), np.where(g1, s8, s7)
        g2 = rng.random(sims) < p_home(s9, s10, rows)  # 9 vs 10 at 9
        w910 = np.where(g2, s9, s10)
        g3 = rng.random(sims) < p_home(l78, w910, rows)  # loser of 7/8 hosts winner of 9/10
        made[rows, w78] = True
        made[rows, np.where(g3, l78, w910)] = True

    out = pd.DataFrame(index=teams)
    out["Conf"] = [CONFERENCE.get(t, "?") for t in teams]
    out["W"], out["L"] = rec.reindex(teams)["W"], rec.reindex(teams)["L"]
    total = 82
    out["Proj W"] = wins.mean(axis=0)
    out["Proj L"] = total - out["Proj W"]
    out["W low"], out["W high"] = np.percentile(wins, 10, axis=0), np.percentile(wins, 90, axis=0)
    out["Playoffs"] = made.mean(axis=0)
    out["Top 6"] = (seed_of <= 6).mean(axis=0)
    out["Play-in"] = ((seed_of >= 7) & (seed_of <= 10)).mean(axis=0)
    out["1 seed"] = (seed_of == 1).mean(axis=0)
    out["Avg seed"] = seed_of.mean(axis=0)
    out["Games left"] = total - out["W"] - out["L"]
    return out.sort_values(["Conf", "Proj W"], ascending=[True, False]), wins, teams


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    sid = tg["SEASON_ID"].max()
    sch = pd.read_sql("SELECT * FROM schedule WHERE SEASON_ID = ?", conn, params=(sid,))
    conn.close()
    table, _, _ = simulate(tg, sch, sid)
    pd.set_option("display.width", 160)
    for conf, t in table.groupby("Conf"):
        print(f"\n{conf} ({SIMS:,} simulated seasons)")
        show = t[["W", "L", "Proj W", "Proj L", "Playoffs", "Top 6", "Play-in", "1 seed"]].copy()
        print(
            show.to_string(
                formatters={
                    "Proj W": "{:.1f}".format,
                    "Proj L": "{:.1f}".format,
                    **{c: "{:.0%}".format for c in ["Playoffs", "Top 6", "Play-in", "1 seed"]},
                }
            )
        )
