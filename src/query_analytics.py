import os
import duckdb
import pandas as pd

DB_PATH = os.path.join("data", "fpl.duckdb")


def run_sample_queries():
    con = duckdb.connect(DB_PATH)

    print("=== TOP 5 PLAYERS BY EXPECTED GOALS (xG) ===")
    query_xg = """
               SELECT
                   p.full_name,
                   t.short_name AS team,
                   p.position_code,
                   f.price_millions,
                   f.goals_scored,
                   f.expected_goals
               FROM fact_player_season_stat f
                        JOIN dim_player p ON f.player_id = p.player_id
                        JOIN dim_team t ON f.team_id = t.team_id
               ORDER BY f.expected_goals DESC
                   LIMIT 5; \
               """
    df_xg = con.execute(query_xg).df()
    print(df_xg.to_string(index=False))

    print("\n=== TOP 5 VALUE ASSETS (POINTS PER £ MILLION) ===")
    query_value = """
                  SELECT
                      p.full_name,
                      t.short_name AS team,
                      f.price_millions,
                      f.total_points,
                      ROUND(f.total_points / f.price_millions, 2) AS points_per_million
                  FROM fact_player_season_stat f
                           JOIN dim_player p ON f.player_id = p.player_id
                           JOIN dim_team t ON f.team_id = t.team_id
                  WHERE f.minutes_played > 90
                  ORDER BY points_per_million DESC
                      LIMIT 5; \
                  """
    df_value = con.execute(query_value).df()
    print(df_value.to_string(index=False))

    print("\n=== TOP 3 PLAYERS BY POSITION (TOTAL POINTS) ===")
    query_position = """
                     SELECT
                         p.position_code,
                         p.full_name,
                         t.short_name AS team,
                         f.price_millions,
                         f.total_points
                     FROM fact_player_season_stat f
                              JOIN dim_player p ON f.player_id = p.player_id
                              JOIN dim_team t ON f.team_id = t.team_id
                     QUALIFY ROW_NUMBER() OVER (
                         PARTITION BY p.position_code
                         ORDER BY f.total_points DESC
                     ) <= 3
                     ORDER BY
                         CASE p.position_code
                             WHEN 'GKP' THEN 1 WHEN 'DEF' THEN 2
                             WHEN 'MID' THEN 3 WHEN 'FWD' THEN 4 ELSE 5
                         END,
                         f.total_points DESC;
                     """
    df_position = con.execute(query_position).df()
    print(df_position.to_string(index=False))

    print("\n=== BIGGEST PRICE CHANGES SINCE FIRST SNAPSHOT ===")
    has_history = con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'fact_player_snapshot'"
    ).fetchone()[0]
    days = con.execute(
        "SELECT COUNT(DISTINCT snapshot_date) FROM fact_player_snapshot"
    ).fetchone()[0] if has_history else 0

    if days < 2:
        print(f"Not enough history yet ({days} day(s) saved). Price changes appear after 2+ daily runs.")
    else:
        query_price_changes = """
                              SELECT
                                  p.full_name,
                                  p.position_code,
                                  arg_min(s.price_millions, s.snapshot_date) AS first_price,
                                  arg_max(s.price_millions, s.snapshot_date) AS latest_price,
                                  ROUND(latest_price - first_price, 1)       AS change,
                                  MIN(s.snapshot_date)                       AS since
                              FROM fact_player_snapshot s
                                       JOIN dim_player p ON s.player_id = p.player_id
                              GROUP BY p.full_name, p.position_code
                              HAVING change <> 0
                              ORDER BY ABS(change) DESC, change DESC
                                  LIMIT 10;
                              """
        df_changes = con.execute(query_price_changes).df()
        if df_changes.empty:
            print(f"No price changes across {days} days of history.")
        else:
            print(df_changes.to_string(index=False))

    con.close()


if __name__ == "__main__":
    run_sample_queries()