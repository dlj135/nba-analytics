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


def _team_names(pbp, team_id):
    """
    How to read and write this team's names: (last name -> ID, game -> {name: ID}, ID -> name to show).

    Plays give last names only, unless two teammates in that game share one. Then it's "J. Williams", or
    "Jal. Williams" if the initials match too. Which one it is changes from game to game, so for shared names
    we learn it per game, from the plays where NBA.com also gives the player's ID.
    """
    rows = pbp[(pbp["teamId"] == team_id) & (pbp["personId"] > 0)]
    people = rows.drop_duplicates("personId")
    last = people["playerName"].map(_plain)
    names = _Names(zip(last, people["personId"]))
    show = dict(zip(people["personId"], last))

    twice = people[last.duplicated(keep=False)]
    mine = rows[rows["personId"].isin(twice["personId"]) & (rows["actionType"] != "Jump Ball")]
    seen = []
    for game_id, pid, name, text in mine[["gameId", "personId", "playerName", "description"]].itertuples(index=False):
        text = _plain(text or "").split(" FOR ")[-1]  # in a sub, the ID is the player going out
        m = re.search(r"((?:[A-Z][\w'-]*\. )?" + re.escape(_plain(name)) + r")(?![\w-])", text)
        if m:
            seen.append((game_id, m.group(1), pid))
    by_game = {}
    if seen:
        seen = pd.DataFrame(seen, columns=["game", "name", "pid"])
        for (game_id, name), pid in seen.groupby(["game", "name"])["pid"].agg(lambda s: s.mode()[0]).items():
            by_game.setdefault(game_id, _Names(names))[name] = pid
        # show the shortest name nobody else on the team has been called
        own = seen.groupby("name")["pid"].nunique()
        own = seen[seen["name"].map(own).eq(1) & seen["name"].str.contains(". ", regex=False)]
        show.update(own.groupby("pid")["name"].agg(lambda s: s.mode()[0]).to_dict())
    for pid, initial in zip(twice["personId"], twice["playerNameI"]):
        if "." not in show[pid]:
            show[pid] = _plain(initial)
    return names, by_game, show


def _players_in_play(play, team_id, names):
    """IDs of this team's players who took part in one play (not counting subs)."""
    ids = []
    if play.teamId == team_id and play.personId > 0:
        ids.append(play.personId)
    m = ASSIST.search(play.description or "")
    if m and play.teamId == team_id and m.group(1) in names:
        ids.append(names[m.group(1)])
    return ids


def _period_starters(plays, team_id, names):
    """Who was on the floor when this period started."""
    starters, entered = [], set()
    for play in plays:
        if play.actionType == "Substitution" and play.teamId == team_id:
            out_id = play.personId
            m = SUB.match(play.description or "")
            in_id = names.get(m.group(1)) if m else None
            if out_id not in entered and out_id not in starters:
                starters.append(out_id)
            if in_id is not None:
                entered.add(in_id)
        else:
            for pid in _players_in_play(play, team_id, names):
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
    last_names, by_game, id_to_name = _team_names(pbp, team_id)

    out = []
    # only the columns we read, as plain tuples: iterrows() builds a whole table row per play and is far slower
    cols = ["gameId", "period", "actionId", "actionType", "teamId", "personId", "description"]
    plays_in_order = pbp[cols].sort_values(["gameId", "period", "actionId"])  # actionId = order of plays
    for (game_id, period), group in plays_in_order.groupby(["gameId", "period"]):
        plays = list(group.itertuples(index=False))
        names = by_game.get(game_id, last_names)
        on_court = set(_period_starters(plays, team_id, names))
        five = None  # worked out again only after a sub
        for play in plays:
            if five is None:
                ids = tuple(sorted(on_court))
                five = {
                    "LINEUP_IDS": ids,
                    "LINEUP": " / ".join(sorted(id_to_name.get(i, str(i)) for i in ids)),
                    "complete": len(ids) == 5,
                }
            out.append({"gameId": game_id, "actionId": play.actionId, "period": period, **five})
            # apply the sub AFTER recording, so the sub row shows who was on before it
            if play.actionType == "Substitution" and play.teamId == team_id:
                m = SUB.match(play.description or "")
                on_court.discard(play.personId)
                if m and m.group(1) in names:
                    on_court.add(names[m.group(1)])
                five = None
    return pd.DataFrame(out)
