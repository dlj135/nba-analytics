"""
moves.py - trades, signings and waivers, and how players did after changing teams.

Source: NBA.com's own transactions file, every move since July 2015 in one request.

Run it:    python moves.py      checks the moves against the box scores: did everyone who switched teams have a move?
"""

import pandas as pd
import requests

import db
from availability import game_score
from injuries import HEADERS

URL = "https://stats.nba.com/js/data/playermovement/NBA_Player_Movement.json"
NAMES = {"Waive": "Waiver", "AwardOnWaivers": "Claim", "ContractConverted": "Conversion"}
PLAYER = r"(?:signed|waived|claimed|received|contract of)\s+(?:(?:guard|forward|center)\s+)?(.+?)"
PLAYER += r"(?: to an? .+| off waivers| from .+)?\.?$"
SPAN = 30  # games to look at on each side of a move
FEW = 10  # fewer games than this on either side is a small sample
SUMS = ["MIN", "PTS", "REB", "AST", "FGA", "FTA", "GMSC"]


def fetch():
    """Every transaction since July 2015, one row per player (or pick) that moved. One request."""
    r = requests.get(URL, headers=HEADERS, timeout=60)
    r.raise_for_status()
    raw = pd.DataFrame(r.json()["NBA_Player_Movement"]["rows"])
    if raw.empty:
        return raw
    day, text = pd.to_datetime(raw["TRANSACTION_DATE"]), raw["TRANSACTION_DESCRIPTION"]
    df = pd.DataFrame(
        {
            "SEASON_ID": "2" + (day.dt.year - (day.dt.month < 7)).astype(str),  # the league's year starts July 1
            "DATE": day.dt.strftime("%Y-%m-%d"),
            "TYPE": raw["Transaction_Type"].replace(NAMES),
            "DEAL_ID": raw["GroupSort"],
            "TEAM_ID": raw["TEAM_ID"].astype(int),
            "FROM_TEAM_ID": raw["Additional_Sort"].astype(int),  # trades only, 0 otherwise
            "PLAYER_ID": raw["PLAYER_ID"].astype(int),  # 0 = draft picks or cash, not a player
            "PLAYER_NAME": text.str.extract(PLAYER)[0],
            "DETAIL": text.str.replace(r"\s+", " ", regex=True).str.replace("..", ".", regex=False),
        }
    )
    if df["PLAYER_NAME"].isna().any():
        raise ValueError("couldn't read every transaction: the file may have changed")
    return df


def trades(moves):
    """One entry per trade, newest first: (date, {team that got something: [(what, team it came from), ...]})."""
    deals = []
    for _, deal in moves[moves["TYPE"] == "Trade"].groupby("DEAL_ID"):
        got = {}
        for r in deal.sort_values("PLAYER_ID", ascending=False).itertuples():
            got.setdefault(r.TEAM_ID, []).append((r.PLAYER_NAME, r.FROM_TEAM_ID))
        deals.append((deal["DATE"].iloc[0], got))
    return sorted(deals, key=lambda d: d[0], reverse=True)


def _average(games):
    total = games[SUMS].sum()
    shots = 2 * (total["FGA"] + 0.44 * total["FTA"])
    per_game = total[["MIN", "PTS", "REB", "AST", "GMSC"]] / len(games)
    return {"GP": len(games), **per_game, "TS": total["PTS"] / shots if shots else float("nan")}


def before_after(moves, player_games):
    """
    Everyone who changed teams and has played since: his last 30 games before, and his first 30 with the new team.
    Counts the regular season only, and only the games in the database.
    """
    # conversions count because the file skips some training camp deals: the first sign of those is the contract changing
    came = moves[moves["TYPE"].isin(["Trade", "Signing", "Claim", "Conversion"]) & (moves["PLAYER_ID"] > 0)]
    came = came[~came["DETAIL"].str.contains("Extension")]  # he's already there
    pg = player_games[player_games["PLAYER_ID"].isin(came["PLAYER_ID"]) & (player_games["MIN"] > 0)]
    pg = pg.assign(GMSC=game_score(pg)).sort_values("GAME_DATE")
    logs = dict(list(pg.groupby("PLAYER_ID")))
    found = {}
    for m in came.sort_values("DATE").itertuples():
        log = logs.get(m.PLAYER_ID)
        if log is None:
            continue
        # he can play for his old team on the day he's traded, or for the new one on the day he signs
        old = log[(log["GAME_DATE"] < m.DATE) | ((log["GAME_DATE"] == m.DATE) & (log["TEAM_ID"] != m.TEAM_ID))]
        new = log.drop(old.index)
        if old.empty or new.empty or old["TEAM_ID"].iloc[-1] == m.TEAM_ID or new["TEAM_ID"].iloc[0] != m.TEAM_ID:
            continue  # nothing to compare, the same team again, or he moved on before playing
        left = (new["TEAM_ID"] != m.TEAM_ID).cumsum()
        new = new[left == 0]
        key = (m.PLAYER_ID, new["GAME_ID"].iloc[0])
        if m.TYPE == "Conversion" and key in found:
            continue  # the signing before it says more
        row = {"PLAYER_ID": m.PLAYER_ID, "PLAYER_NAME": new["PLAYER_NAME"].iloc[0], "DATE": m.DATE, "TYPE": m.TYPE}
        row |= {"OLD_TEAM": old["TEAM_ABBREVIATION"].iloc[-1], "NEW_TEAM": new["TEAM_ABBREVIATION"].iloc[0]}
        row |= {f"{k}_OLD": v for k, v in _average(old.tail(SPAN)).items()}
        row |= {f"{k}_NEW": v for k, v in _average(new.head(SPAN)).items()}
        found[key] = row  # cut and signed again before playing: the last move counts
    out = pd.DataFrame(list(found.values()))
    if len(out):
        out["CHANGE"] = out["GMSC_NEW"] - out["GMSC_OLD"]
        out["SMALL"] = out[["GP_OLD", "GP_NEW"]].min(axis=1) < FEW
    return out


if __name__ == "__main__":
    all_moves, games = db.transactions(), db.player_lines()
    if all_moves.empty:
        print("No transactions saved yet. Run python update.py")
    else:
        compared = before_after(all_moves, games)
        log = games[games["MIN"] > 0].sort_values("GAME_DATE")
        last = log.groupby("PLAYER_ID")["TEAM_ID"].shift()
        switched = log[last.notna() & (last != log["TEAM_ID"])]
        known = set(zip(compared["PLAYER_ID"], compared["NEW_TEAM"]))
        lost = switched[[k not in known for k in zip(switched["PLAYER_ID"], switched["TEAM_ABBREVIATION"])]]
        print(f"{len(all_moves):,} moves, {all_moves['DATE'].min()} to {all_moves['DATE'].max()}")
        print(f"{len(switched)} times a player turned up on a new team. {len(compared)} matched to a move.")
        print(f"No move found: {', '.join(lost['PLAYER_NAME'] + ' ' + lost['GAME_DATE']) or 'none'}")
