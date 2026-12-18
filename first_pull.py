from nba_api.stats.static import teams
from nba_api.stats.endpoints import leaguegamefinder

# Look up the Celtics' team ID
celtics = teams.find_team_by_abbreviation("BOS")
print(f"Found: {celtics['full_name']} (ID {celtics['id']})")

# Ask the NBA stats site for every Celtics game this season
finder = leaguegamefinder.LeagueGameFinder(
    team_id_nullable=celtics["id"],
    season_nullable="2026-27",
)
games = finder.get_data_frames()[0]

# Show the 10 most recent games
cols = ["GAME_DATE", "MATCHUP", "WL", "PTS", "PLUS_MINUS"]
print(games[cols].head(10))
