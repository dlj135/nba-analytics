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
Ties are broken with the NBA's tiebreakers: head-to-head, division winner, division and conference record.
Then the draft lottery is drawn, with the NBA's rules since the 2027 draft.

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
FIRST_321 = 2026  # the season the "3-2-1" lottery rules start with (2027 draft)
LOTTERY = {"In the lottery": 16, "No. 1 pick": 1, "Top 3": 3, "Top 5": 5, "Top 10": 10}  # column: pick or better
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
DIVISION = {
    **dict.fromkeys(["BOS", "BKN", "NYK", "PHI", "TOR"], "Atlantic"),
    **dict.fromkeys(["CHI", "CLE", "DET", "IND", "MIL"], "Central"),
    **dict.fromkeys(["ATL", "CHA", "MIA", "ORL", "WAS"], "Southeast"),
    **dict.fromkeys(["DEN", "MIN", "OKC", "POR", "UTA"], "Northwest"),
    **dict.fromkeys(["GSW", "LAC", "LAL", "PHX", "SAC"], "Pacific"),
    **dict.fromkeys(["DAL", "HOU", "MEM", "NOP", "SAS"], "Southwest"),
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


def head_to_head(team_games, season_id, teams):
    """beat[i, j] = how many times team i has beaten team j this season."""
    tg = team_games[team_games["SEASON_ID"] == season_id][["GAME_ID", "TEAM_ABBREVIATION", "WL"]]
    both = tg[tg["WL"] == "W"].merge(tg[tg["WL"] == "L"], on="GAME_ID")
    beat = pd.crosstab(both["TEAM_ABBREVIATION_x"], both["TEAM_ABBREVIATION_y"])
    return beat.reindex(index=teams, columns=teams, fill_value=0).to_numpy(np.int8)


def _share(won, played):
    """Win percentage. 0.5 where they never played."""
    return np.divide(won, played, out=np.full(np.broadcast_shapes(won.shape, played.shape), 0.5), where=played > 0)


def seed_order(beat, divisions, coin):
    """
    One conference's teams from 1st to last in every simulated season, ties broken like the NBA does:
      two teams:  head-to-head, division winner, division record (same division), conference record
      three or more:  division winner first, then head-to-head among them, then the same
    Whenever a step splits a tie, the teams still tied start over at the first step.
    beat = [sims, team, opponent] with the conference's teams first among the opponents. After that it's
    a coin flip: the last steps (record against playoff teams, point difference) hardly ever come up.
    """
    n = len(divisions)
    wins = beat.sum(axis=2)
    inside = beat[:, :, :n].astype(float)
    games = inside + inside.transpose(0, 2, 1)
    same_div = np.asarray(divisions)[:, None] == np.asarray(divisions)[None, :]
    conference = _share(inside.sum(axis=2), games.sum(axis=2))
    division = _share((inside * same_div).sum(axis=2), (games * same_div).sum(axis=2))

    # division winners have to be known before any other tie is broken
    among = (wins[:, :, None] == wins[:, None, :]) & same_div
    in_division = _share((inside * among).sum(axis=2), (games * among).sum(axis=2))
    leads = np.zeros(wins.shape)
    for d in set(divisions):
        m = np.flatnonzero(np.asarray(divisions) == d)
        best = np.lexsort([k[:, m] for k in (coin, conference, division, in_division, wins)], axis=1)[:, -1]
        leads[np.arange(len(wins)), m[best]] = 1

    place = wins.astype(int)  # higher = better; equal = still tied
    left = np.arange(len(wins))  # simulated seasons with a tie that might still be broken
    while len(left):
        now, ins, gms = place[left], inside[left], games[left]
        group = now[:, :, None] == now[:, None, :]  # everyone he's tied with, himself included
        size = group.sum(axis=2)
        among_tied = _share((ins * group).sum(axis=2), (gms * group).sum(axis=2))
        one_division = ~(group & ~same_div).any(axis=2)
        steps = [
            np.where(size == 2, among_tied, leads[left]),
            np.where(size == 2, leads[left], among_tied),
            np.where(one_division, division[left], 0),
            conference[left],
        ]
        score, split = np.zeros(now.shape), np.zeros(now.shape, dtype=bool)
        for step in steps:  # each tie is split by the first step where its teams differ
            theirs = np.broadcast_to(step[:, None, :], group.shape)
            differ = np.where(group, theirs, -1).max(axis=2) > np.where(group, theirs, 2).min(axis=2) + 1e-9
            use = differ & ~split
            score[use] = step[use]
            split |= use
        order = np.lexsort((score, now), axis=1)
        a, b = np.take_along_axis(now, order, axis=1), np.take_along_axis(score, order, axis=1)
        new = (np.diff(a, axis=1) != 0) | (np.diff(b, axis=1) > 1e-9)
        rank = np.hstack([np.zeros((len(left), 1), dtype=int), new.cumsum(axis=1)])
        np.put_along_axis(now, order, rank, axis=1)
        place[left] = now
        left = left[split.any(axis=1)]
    return np.lexsort((coin, place), axis=1)[:, ::-1]


def draw_lottery(balls, relegated, rng):
    """
    The pick every lottery team gets, under the NBA's "3-2-1" rules (2027 draft on): all 16 picks are drawn,
    and the three worst records ("relegated") can't fall below 12th. balls, relegated = [sims, 16 teams].
    """
    sims, n = balls.shape
    # sorting random waiting times, shorter with more balls, is the same as drawing balls one by one
    pick = (rng.exponential(size=balls.shape) / balls).argsort(axis=1).argsort(axis=1)  # 0 = first pick
    # when only as many picks are left up to 12th as there are relegated teams left, they get those
    worst = np.sort(np.where(relegated, pick, n), axis=1)[:, :3]
    held = np.minimum(worst, [9, 10, 11])
    taken = np.zeros((sims, n), dtype=bool)
    np.put_along_axis(taken, held, True, axis=1)
    free = np.argsort(taken, axis=1, kind="stable")  # the picks left over, in order, for everyone else
    in_line = np.where(relegated, n, pick).argsort(axis=1).argsort(axis=1)
    out = np.take_along_axis(free, in_line, axis=1)
    nth = np.where(relegated, pick, n).argsort(axis=1).argsort(axis=1).clip(max=2)
    return np.where(relegated, np.take_along_axis(held, nth, axis=1), out) + 1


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

    beat = np.repeat(head_to_head(team_games, season_id, teams)[:, :, None], sims, axis=2)  # [winner, loser, sim]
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
        for game, (home, away) in enumerate(zip(h, a)):
            beat[home, away] += home_won[:, game]
            beat[away, home] += ~home_won[:, game]
    beat = beat.transpose(2, 0, 1)
    wins = beat.sum(axis=2).astype(float)

    strength = rec.reindex(teams)["MARGIN"].fillna(0).to_numpy() + true_shift  # for play-in games

    def p_home(hi, ai, rows):
        gap = strength[rows, hi] - strength[rows, ai]
        z = win_coef["home"] + win_coef["strength_gap"] * gap
        return 1 / (1 + np.exp(-z))

    seed_of = np.zeros((sims, n_t), int)
    made = np.zeros((sims, n_t), bool)
    rows = np.arange(sims)
    lottery = []  # (team, balls) for each conference, see below
    for conf in ["East", "West"]:
        members = np.array([idx[t] for t in teams if CONFERENCE.get(t) == conf])
        if len(members) < 10:
            continue
        others = np.setdiff1d(np.arange(n_t), members)
        mine = beat[:, members][:, :, np.concatenate([members, others])]
        coin = rng.random((sims, len(members)))
        order = members[seed_order(mine, [DIVISION[teams[i]] for i in members], coin)]  # (sims x 15) by seed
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
        # balls: 3 for missing the play-in, 2 for seeds 9 and 10, 1 for losing the 7/8 game (even if they then get in)
        lottery.append((order[:, 10:], 3))
        lottery.append((order[:, 8:10], 2))
        lottery.append((l78[:, None], 1))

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
    if int(season_id[1:]) >= FIRST_321 and len(lottery) == 6:
        team = np.hstack([t for t, _ in lottery])
        balls = np.hstack([np.full(t.shape, b) for t, b in lottery])
        # the three worst records lose a ball. Ties are a coin flip: the NBA doesn't say how it breaks these
        record = np.where(balls == 3, np.take_along_axis(wins, team, axis=1) + rng.random(team.shape) * 0.1, np.inf)
        relegated = record.argsort(axis=1).argsort(axis=1) < 3
        pick = np.full((sims, n_t), 99)
        np.put_along_axis(pick, team, draw_lottery(balls - relegated, relegated, rng), axis=1)
        for name, last in LOTTERY.items():
            out[name] = (pick <= last).mean(axis=0)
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
