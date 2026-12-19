"""
awards.py - the award races: MVP, Defensive Player, Rookie, Sixth Man, Most Improved.

Each race is one short formula, written out in RACES so anyone can argue with it. They're
meant to follow how voters have voted, not to say who should win. Voters also go by the
eye test, the story and the season so far, which no box score has.

The 65-game rule (MVP, Defensive Player, Most Improved): a game counts with 20+ minutes, up
to two games of 15-19 minutes count too, and so does the NBA Cup final, even though its
stats don't. The league can grant exceptions.

Run it:   python awards.py            this season's races
          python awards.py test       the formulas against the real votes
"""

import sys

import pandas as pd

import availability
import db
from metrics import _with_opponent

NEEDED = 65  # games to qualify
BENCH_MIN = 0.4  # sixth man: has to have played this share of his team's games

RACES = {
    "MVP": "Game Score above a bench player's, times the share of games played, plus 10 x the team's win %.",
    "Defensive Player": "Steals + 1.5 x blocks + 0.3 x defensive rebounds + 0.15 x how much better than average the "
    "team's defense is (points per 100 possessions), times the share of games played. At least 25 minutes a game.",
    "Rookie": "Points + Game Score per game, times the share of games played.",
    "Sixth Man": "Game Score per game, times the share of games played, plus 5 x the team's win %. Only players who "
    "came off the bench more than they started.",
    "Most Improved": "Points per game compared with last season. At least 25 games last season, and not a rookie then.",
}
RULE_65 = ["MVP", "Defensive Player", "Most Improved"]

# Players the league let in despite the 65-game rule.
EXCEPTIONS = {"2025-26": ["Luka Dončić", "Cade Cunningham"]}

# The real votes, winner first, as far as they're known here. Only used by test().
VOTES = {
    "2024-25": {
        "MVP": ["Shai Gilgeous-Alexander", "Nikola Jokić", "Giannis Antetokounmpo", "Jayson Tatum"],
        "Defensive Player": ["Evan Mobley", "Dyson Daniels", "Draymond Green"],
        "Rookie": ["Stephon Castle", "Zaccharie Risacher", "Jaylen Wells"],
        "Sixth Man": ["Payton Pritchard", "Malik Beasley", "Ty Jerome"],
    },
    "2025-26": {
        "MVP": [
            "Shai Gilgeous-Alexander",
            "Nikola Jokić",
            "Victor Wembanyama",
            "Luka Dončić",
            "Cade Cunningham",
        ],
        "Defensive Player": ["Victor Wembanyama", "Chet Holmgren", "Ausar Thompson"],
        "Rookie": ["Cooper Flagg", "Kon Knueppel", "VJ Edgecombe"],
        "Sixth Man": ["Keldon Johnson"],
        "Most Improved": ["Nickeil Alexander-Walker", "Deni Avdija", "Jalen Duren"],
    },
}


def team_defense(all_games):
    """Points allowed per 100 possessions, as points better than the league average (+ is good)."""
    both = _with_opponent(all_games, ["PTS", "FGA", "OREB", "TOV", "FTA"])
    t = both.groupby("TEAM_ABBREVIATION")[["OPP_PTS", "OPP_FGA", "OPP_OREB", "OPP_TOV", "OPP_FTA"]].sum().astype(float)
    allowed = 100 * t["OPP_PTS"] / (t["OPP_FGA"] - t["OPP_OREB"] + t["OPP_TOV"] + 0.44 * t["OPP_FTA"])
    return allowed.mean() - allowed


def qualifying(minutes):
    """How many of these games count toward the 65-game rule."""
    return int((minutes >= 20).sum() + min(2, ((minutes >= 15) & (minutes < 20)).sum()))


def players(season):
    """One row per player: averages, games, his team's record and defense, starts, rookie, 65-game status."""
    pg, games = db.player_games(season), db.all_games(season)
    if pg.empty or games.empty:
        return pd.DataFrame()
    pg = availability._prep(pg).sort_values("GAME_DATE")
    stats = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "DREB", "GMSC"]
    by = pg.groupby("PLAYER_ID")
    t = by[stats].mean()
    t["PLAYER_NAME"], t["TEAM"], t["GP"] = by["PLAYER_NAME"].last(), by["TEAM_ABBREVIATION"].last(), by.size()

    team = games.groupby("TEAM_ABBREVIATION")
    t["TEAM_GP"] = t["TEAM"].map(team.size())
    t["WIN_PCT"] = t["TEAM"].map(team["WL"].apply(lambda r: (r == "W").mean()))
    t["TEAM_DEF"] = t["TEAM"].map(team_defense(games))
    t["SHARE"] = (t["GP"] / t["TEAM_GP"]).clip(upper=1)  # a traded player can pass his new team's games

    roles = db.read(
        "SELECT PLAYER_ID, STARTS, CUP_FINAL_MIN FROM player_roles WHERE SEASON_ID = ?", (db.season_id(season),)
    )
    roles = roles.set_index("PLAYER_ID").reindex(t.index) if len(roles) else pd.DataFrame(index=t.index)
    t["STARTS"] = roles["STARTS"].fillna(0) if "STARTS" in roles else float("nan")
    first = db.read("SELECT PERSON_ID, FROM_YEAR FROM players")
    t["ROOKIE"] = (
        t.index.isin(first.loc[first["FROM_YEAR"].astype(str) == season[:4], "PERSON_ID"]) if len(first) else False
    )

    cup = roles["CUP_FINAL_MIN"].fillna(0) if "CUP_FINAL_MIN" in roles else 0
    t["COUNTED"] = by["MIN"].apply(qualifying) + (cup >= 20)
    t["CAN_MISS"] = t["COUNTED"] + (82 - t["TEAM_GP"]) - NEEDED  # below 0 = can't get there any more
    t.loc[t["PLAYER_NAME"].isin(EXCEPTIONS.get(season, [])), "CAN_MISS"] = 0
    return t


def races(season, before=None):
    """
    Every race that season, best first: {award: table}. before = the season before, for Most
    Improved (left out if there isn't one). SCORE is 100 for the leader.
    """
    t = players(season)
    if t.empty:
        return {}
    value = t["GMSC"] - availability.REPLACEMENT * t["MIN"]
    out = {
        "MVP": t.assign(S=value * t["SHARE"] + 10 * t["WIN_PCT"]),
        "Defensive Player": t.assign(
            S=(t["STL"] + 1.5 * t["BLK"] + 0.3 * t["DREB"] + 0.15 * t["TEAM_DEF"]) * t["SHARE"]
        )[t["MIN"] >= 25],
    }
    if t["ROOKIE"].any():
        out["Rookie"] = t.assign(S=(t["PTS"] + t["GMSC"]) * t["SHARE"])[t["ROOKIE"]]
    if t["STARTS"].notna().any():
        bench = (t["STARTS"] < t["GP"] / 2) & (t["SHARE"] >= BENCH_MIN)
        out["Sixth Man"] = t.assign(S=t["GMSC"] * t["SHARE"] + 5 * t["WIN_PCT"])[bench]
    old = players(before) if before else pd.DataFrame()
    if len(old):
        old = old[(old["GP"] >= 25) & ~old["ROOKIE"]]
        both = t[t["SHARE"] >= 0.5].join(old[["PTS"]].rename(columns={"PTS": "PTS_BEFORE"}), how="inner")
        out["Most Improved"] = both.assign(S=both["PTS"] - both["PTS_BEFORE"])
    for award, table in out.items():
        if award in RULE_65:
            table = table[table["CAN_MISS"] >= 0]
        table = table.sort_values("S", ascending=False)
        out[award] = table.assign(SCORE=100 * table["S"] / table["S"].iloc[0]) if len(table) else table
    return {award: out[award] for award in RACES if award in out and len(out[award])}


def test():
    """Where the real winner and the other top vote-getters land in our order. Returns one row per award."""
    rows = []
    for season, votes in VOTES.items():
        before = f"{int(season[:4]) - 1}-{season[2:4]}"
        found = races(season, before if before in db.seasons() else None)
        for award, real in votes.items():
            if award in found:
                ours = list(found[award]["PLAYER_NAME"])
                place = [ours.index(n) + 1 if n in ours else None for n in real]
                rows.append(
                    {
                        "Season": season,
                        "Award": award,
                        "Winner": real[0],
                        "Our rank": place[0],
                        "Our pick": ours[0],
                        "Top 5 hits": f"{sum(p is not None and p <= 5 for p in place)} of {len(real)}",
                    }
                )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["test"]:
        print(test().to_string(index=False))
    else:
        newest = db.seasons()
        for award, table in races(newest[0], newest[1] if len(newest) > 1 else None).items():
            print(f"\n{award}")
            cols = ["PLAYER_NAME", "TEAM", "GP", "PTS", "REB", "AST", "STL", "BLK", "CAN_MISS", "SCORE"]
            print(table[cols].head(5).round(1).to_string(index=False))
