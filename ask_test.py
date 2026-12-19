"""
ask_test.py - how often does the question box get it right?

Every question here has an answer worked out by a lookup written by hand. The model is right
when the values from the hand-written answer are in the first row of its own result (or
anywhere in it, for the few questions where order doesn't matter). Questions it should turn
down count too: making something up is worse than saying no.

Run it:    python ask_test.py                        the model the app uses
           python ask_test.py qwen3.5:4b other:7b    compare others
"""

import sys
import time

import pandas as pd

import ask
import db
from injuries import TEAM_CODES

NOW, LAST = db.seasons()[:2]
S = f"season = '{NOW}'"

# question -> the hand-written lookup. Its first row is the answer. None = it should say no.
QUESTIONS = {
    "who leads the league in scoring?": f"SELECT player FROM player_seasons WHERE {S} AND games >= 10 ORDER BY points DESC",
    "who has the most blocks this season": f"SELECT player FROM player_seasons WHERE {S} ORDER BY total_blocks DESC",
    "how many points does jokic average": f"SELECT points FROM player_seasons WHERE {S} AND player = 'Nikola Jokić'",
    "what did Jayson Tatum average last season": f"SELECT points FROM player_seasons WHERE season = '{LAST}' AND player = 'Jayson Tatum'",
    "who has the most triple doubles": f"SELECT player, triple_doubles FROM player_seasons WHERE {S} ORDER BY triple_doubles DESC",
    "whats the celtics record at home": f"SELECT SUM(result='W'), SUM(result='L') FROM team_games WHERE {S} AND team='BOS' AND location='home'",
    "which team has the best defense": f"SELECT team FROM team_seasons WHERE {S} ORDER BY defense",
    "which team plays the fastest": f"SELECT team FROM team_seasons WHERE {S} ORDER BY pace DESC",
    "who are the worst teams in the west": f"SELECT team FROM team_seasons WHERE {S} AND conference='West' ORDER BY win_pct",
    "most points in a game this season": f"SELECT player, points FROM player_games WHERE {S} ORDER BY points DESC",
    "how many 40 point games does Shai Gilgeous-Alexander have": f"SELECT COUNT(*) FROM player_games WHERE {S} AND player='Shai Gilgeous-Alexander' AND points >= 40",
    "how has Anthony Edwards played in his last 5 games": "SELECT ROUND(AVG(points), 1) FROM (SELECT * FROM player_games WHERE player='Anthony Edwards' ORDER BY date DESC LIMIT 5)",
    "best left corner three point shooter": f"SELECT player FROM shots WHERE {S} AND zone='left corner 3' GROUP BY player HAVING COUNT(*) >= 25 ORDER BY AVG(made) DESC",
    "what percent of shots at the rim does Giannis Antetokounmpo make": f"SELECT ROUND(AVG(made), 3) FROM shots WHERE {S} AND player='Giannis Antetokounmpo' AND zone='rim'",
    "how did the knicks do against the celtics last season": f"SELECT SUM(result='W'), SUM(result='L') FROM team_games WHERE season='{LAST}' AND team='NYK' AND opponent='BOS'",
    "which team scores best in transition": f"SELECT team FROM play_types WHERE {S} AND level='team' AND side='offense' AND play_type='transition' ORDER BY points_per_possession DESC",
    "who has guarded LeBron James the most this season": f"SELECT defender FROM matchups WHERE {S} AND scorer='LeBron James' ORDER BY possessions DESC",
    "which team shoots the most threes": f"SELECT team FROM team_seasons WHERE {S} ORDER BY threes_attempted DESC",
    "biggest blowout this season": f"SELECT team, margin FROM team_games WHERE {S} ORDER BY margin DESC",
    "how many wins are the lakers projected to finish with": "SELECT projected_wins FROM outlook WHERE team='LAL'",
    "when do the nuggets play next": "SELECT date FROM upcoming_games WHERE home='DEN' OR away='DEN' ORDER BY date",
    "best free throw shooter": f"SELECT player FROM player_seasons WHERE {S} AND games >= 10 AND fta >= 3 ORDER BY ft_pct DESC",
    "who scores the most in the 4th quarter": f"SELECT player FROM shots WHERE {S} AND quarter=4 GROUP BY player ORDER BY SUM(made*value) DESC",
    "which player improved his scoring the most from last season": f"SELECT a.player FROM player_seasons a JOIN player_seasons b ON a.player=b.player WHERE a.season='{NOW}' AND b.season='{LAST}' AND a.games>=10 AND b.games>=10 ORDER BY a.points-b.points DESC",
    "what is Stephen Curry's salary": None,
    "who won the 1996 finals": None,
    "who was drafted first in 2003": None,
    "whats the weather in boston": None,
    "who averages the most assists": f"SELECT player FROM player_seasons WHERE {S} AND games >= 10 ORDER BY assists DESC",
    "how many rebounds per game does wembanyama get": f"SELECT rebounds FROM player_seasons WHERE {S} AND player='Victor Wembanyama'",
    "what team turns it over the most": f"SELECT team FROM team_seasons WHERE {S} ORDER BY turnovers DESC",
    "thunder record last season": f"SELECT wins, losses FROM team_seasons WHERE season='{LAST}' AND team='OKC'",
    "most assists in a single game last season": f"SELECT player, assists FROM player_games WHERE season='{LAST}' ORDER BY assists DESC",
    "how many threes has steph curry made this season": f"SELECT total_threes FROM player_seasons WHERE {S} AND player='Stephen Curry'",
    "which team allows the fewest points per game": f"SELECT team FROM team_seasons WHERE {S} ORDER BY points_allowed",
    "who takes the most mid range shots": f"SELECT player FROM shots WHERE {S} AND zone='mid-range' GROUP BY player ORDER BY COUNT(*) DESC",
    "what does devin booker average at home": f"SELECT ROUND(AVG(points), 1) FROM player_games WHERE {S} AND player='Devin Booker' AND location='home'",
    "which team is best at defending the post up": f"SELECT team FROM play_types WHERE {S} AND level='team' AND side='defense' AND play_type='post up' ORDER BY points_per_possession",
    "who has the best chance at the one seed in the east": "SELECT team FROM outlook WHERE conference='East' ORDER BY one_seed_odds DESC",
    "how many games did the pistons win by 20 or more": f"SELECT COUNT(*) FROM team_games WHERE {S} AND team='DET' AND margin >= 20",
    "who has the most double doubles": f"SELECT player, double_doubles FROM player_seasons WHERE {S} ORDER BY double_doubles DESC",
    "lakers points per game in their last 10 games": "SELECT ROUND(AVG(points), 1) FROM (SELECT * FROM team_games WHERE team='LAL' ORDER BY date DESC LIMIT 10)",
    "longest shot made this season": f"SELECT player, distance FROM shots WHERE {S} AND made=1 ORDER BY distance DESC",
    "how many playoff games has luka won": None,
    "is lebron better than jordan": None,
    "who will be traded at the deadline": None,
}

# Written after the instructions were final, and never used to improve them: the honest score.
FRESH = {
    "who grabs the most offensive rebounds per game": f"SELECT player FROM player_games WHERE {S} GROUP BY player HAVING COUNT(*) >= 10 ORDER BY AVG(offensive_rebounds) DESC",
    "what is tyrese haliburton's three point percentage": f"SELECT three_pct FROM player_seasons WHERE {S} AND player='Tyrese Haliburton'",
    "which team has the best record": f"SELECT team FROM team_seasons WHERE {S} ORDER BY win_pct DESC",
    "who had the most steals last season": f"SELECT player FROM player_seasons WHERE season='{LAST}' ORDER BY total_steals DESC",
    "how many points did jalen brunson score against the heat last season": f"SELECT SUM(points) FROM player_games WHERE season='{LAST}' AND player='Jalen Brunson' AND opponent='MIA'",
    "bucks record on the road": f"SELECT SUM(result='W'), SUM(result='L') FROM team_games WHERE {S} AND team='MIL' AND location='away'",
    "which team gives up the most points in transition per possession": f"SELECT team FROM play_types WHERE {S} AND level='team' AND side='defense' AND play_type='transition' ORDER BY points_per_possession DESC",
    "most rebounds in a game this season": f"SELECT player, rebounds FROM player_games WHERE {S} ORDER BY rebounds DESC",
    "who leads the suns in scoring": f"SELECT player FROM player_seasons WHERE {S} AND team='PHX' AND games >= 5 ORDER BY points DESC",
    "cade cunningham assists per game over his last 7 games": "SELECT ROUND(AVG(assists), 1) FROM (SELECT * FROM player_games WHERE player='Cade Cunningham' ORDER BY date DESC LIMIT 7)",
    "which team makes the most threes per game": f"SELECT team FROM team_seasons WHERE {S} ORDER BY threes_made DESC",
    "what are the spurs' playoff odds": "SELECT playoff_odds FROM outlook WHERE team='SAS'",
    "how many 30 point games does donovan mitchell have this year": f"SELECT COUNT(*) FROM player_games WHERE {S} AND player='Donovan Mitchell' AND points >= 30",
    "worst three point shooting team": f"SELECT team FROM team_seasons WHERE {S} ORDER BY three_pct",
    "who did jayson tatum guard the most last season": f"SELECT scorer FROM matchups WHERE season='{LAST}' AND defender='Jayson Tatum' ORDER BY possessions DESC",
    "how much is the lakers luxury tax bill": None,
    "who is the best coach in the league": None,
    "what college did zion go to": None,
}
QUESTIONS |= FRESH


def same(want, got):
    """Equal, allowing for rounding, for 0.412 written as 41.2, and for a team's code or its full name."""
    got = TEAM_CODES.get(got, got)
    if isinstance(want, str) or isinstance(got, str) or want is None or got is None:
        return str(want) == str(got)
    close = 0.0011 if abs(want) < 1 else 0.051
    return any(abs(float(want) - float(got) * k) <= close for k in (1, 0.01))


def right(question, result):
    sql = QUESTIONS[question]
    if sql is None:
        return not result["ok"]
    if not result["ok"]:
        return False
    want, got = list(ask.run(sql).iloc[0]), list(result["table"].iloc[0])
    return all(any(same(w, g) for g in got) for w in want)


def test(model):
    """Ask everything. Returns one row per question."""
    ask.ask("who leads the league in scoring", model)  # loads the model, so the first time isn't counted
    rows = []
    for q in QUESTIONS:
        start = time.monotonic()
        try:
            r = ask.ask(q, model)
        except Exception as e:
            r = {"ok": False, "answer": "", "meaning": f"error: {e}", "sql": "", "table": pd.DataFrame()}
        rows.append((q, right(q, r), time.monotonic() - start, r))
    return rows


if __name__ == "__main__":
    for name in sys.argv[1:] or [ask.MODEL]:
        rows = test(name)
        took = sorted(t for _, _, t, _ in rows)
        for q, good, _, r in rows:
            if not good:
                print(f"  MISS {q}\n       {r['meaning']}\n       {' '.join(r['sql'].split())}")
                if len(r["table"]):
                    print(
                        f"       got {list(r['table'].iloc[0])}, wanted {QUESTIONS[q] and list(ask.run(QUESTIONS[q]).iloc[0])}"
                    )
        fresh = [g for q, g, _, _ in rows if q in FRESH]
        wrote = sum(bool(r["answer"]) for _, _, _, r in rows if r["ok"])
        print(
            f"{name}: {sum(g for _, g, _, _ in rows)} of {len(rows)} right "
            f"({sum(fresh)} of {len(fresh)} on fresh questions), usually {took[len(took) // 2]:.1f}s, "
            f"slowest {took[-1]:.1f}s, sentence kept on {wrote} of {sum(r['ok'] for _, _, _, r in rows)}\n",
            flush=True,
        )
