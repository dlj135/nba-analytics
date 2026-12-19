"""
lineups.py - figure out which five players were on the floor for every play.

NBA.com's play-by-play doesn't say who's on the court. It only logs
substitutions ("SUB: Pritchard FOR White"). So we rebuild it:

1. Period starters: anyone who shows up in a play before being subbed in
   must have started that period.
2. Walk through the plays in order. Each sub swaps one player out, one in.

The one blind spot: a player who starts a period and does nothing (no shot,
rebound, foul, assist, sub) until it ends won't be found. Those plays get
fewer than 5 players, and `complete` is False so they're easy to filter out.

Use from a notebook in notebooks/:
    import sys; sys.path.append("..")
    from lineups import build_lineups
"""

import re
import unicodedata

import pandas as pd

ASSIST = re.compile(r"\(([^()]+?) \d+ AST\)")
SUB = re.compile(r"SUB: (.+?) FOR (.+)$")


def _plain(name):
    """'Gonz\u00e1lez' -> 'Gonzalez'. NBA.com writes accents in some places and not others."""
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()


class _Names(dict):
    """Last name -> player ID lookup that ignores accents."""

    def get(self, name, default=None):
        return super().get(_plain(name), default)

    def __contains__(self, name):
        return super().__contains__(_plain(name))

    def __getitem__(self, name):
        return super().__getitem__(_plain(name))


def _name_to_id(pbp, team_id):
    """Last name (as NBA.com writes it) -> player ID, from every play we have."""
    rows = pbp[(pbp["teamId"] == team_id) & (pbp["personId"] > 0)]
    rows = rows.drop_duplicates("personId")
    return _Names({_plain(n): pid for n, pid in zip(rows["playerName"], rows["personId"])})


def _players_in_play(row, team_id, names):
    """IDs of this team's players who took part in one play (not counting subs)."""
    ids = []
    if row["teamId"] == team_id and row["personId"] > 0:
        ids.append(row["personId"])
    m = ASSIST.search(row["description"] or "")
    if m and row["teamId"] == team_id and m.group(1) in names:
        ids.append(names[m.group(1)])
    return ids


def _period_starters(plays, team_id, names):
    """Who was on the floor when this period started."""
    starters, entered = [], set()
    for _, row in plays.iterrows():
        if row["actionType"] == "Substitution" and row["teamId"] == team_id:
            out_id = row["personId"]
            m = SUB.match(row["description"] or "")
            in_id = names.get(m.group(1)) if m else None
            if out_id not in entered and out_id not in starters:
                starters.append(out_id)
            if in_id is not None:
                entered.add(in_id)
        else:
            for pid in _players_in_play(row, team_id, names):
                if pid not in entered and pid not in starters:
                    starters.append(pid)
        if len(starters) == 5:
            break
    return starters[:5]


def build_lineups(pbp, team_id):
    """
    One row per play in `pbp` (any number of games) with the five players
    `team_id` had on the floor at that moment.

    Columns: gameId, actionId, period, LINEUP_IDS (tuple, sorted),
             LINEUP (names joined with " / "), complete (True if 5 players)
    """
    names = _name_to_id(pbp, team_id)
    id_to_name = {v: k for k, v in dict.items(names)}

    out = []
    for game_id, game in pbp.groupby("gameId"):
        game = game.sort_values(["period", "actionId"])  # actionId = order of plays
        for period, plays in game.groupby("period"):
            on_court = set(_period_starters(plays, team_id, names))
            for _, row in plays.iterrows():
                ids = tuple(sorted(on_court))
                out.append(
                    {
                        "gameId": game_id,
                        "actionId": row["actionId"],
                        "period": period,
                        "LINEUP_IDS": ids,
                        "LINEUP": " / ".join(sorted(id_to_name.get(i, str(i)) for i in ids)),
                        "complete": len(ids) == 5,
                    }
                )
                # apply the sub AFTER recording, so the sub row shows who was on before it
                if row["actionType"] == "Substitution" and row["teamId"] == team_id:
                    m = SUB.match(row["description"] or "")
                    on_court.discard(row["personId"])
                    if m and m.group(1) in names:
                        on_court.add(names[m.group(1)])
    return pd.DataFrame(out)
