"""
Historical snapshots: saves today's price/points for every player.

All other tables are rebuilt from scratch on every run (CREATE OR REPLACE),
so they only ever show the latest state. This table is different: it is
created once and then only APPENDED to, one batch of rows per day.
Over time it becomes a price history you can analyse.
"""
import os
import sys
from datetime import date, datetime, timezone

import duckdb

DB_PATH = os.path.join("data", "fpl.duckdb")

CREATE_SNAPSHOT_TABLE = """
    CREATE TABLE IF NOT EXISTS fact_player_snapshot (
        snapshot_date     DATE    NOT NULL,
        player_id         INTEGER NOT NULL,
        team_id           INTEGER NOT NULL,
        price_millions    DOUBLE  NOT NULL,
        total_points      INTEGER,
        ownership_percent DOUBLE,
        minutes_played    INTEGER,
        PRIMARY KEY (snapshot_date, player_id)  -- one row per player per day
    );
"""

# Compares each snapshot with the previous one for the same player.
CREATE_PRICE_CHANGE_VIEW = """
    CREATE OR REPLACE VIEW v_player_price_changes AS
    SELECT
        s.snapshot_date,
        s.player_id,
        p.full_name,
        p.position_code,
        s.price_millions,
        LAG(s.price_millions) OVER w AS previous_price,
        ROUND(s.price_millions - LAG(s.price_millions) OVER w, 1) AS price_change,
        s.ownership_percent
    FROM fact_player_snapshot s
    LEFT JOIN dim_player p ON s.player_id = p.player_id
    WINDOW w AS (PARTITION BY s.player_id ORDER BY s.snapshot_date);
"""


def take_snapshot(db_path: str = DB_PATH, snapshot_date: date | None = None) -> int:
    """Copies today's player stats into the history table. Returns rows written.

    Safe to run several times a day: it replaces today's rows instead of duplicating them.
    """
    snapshot_date = snapshot_date or datetime.now(timezone.utc).date()

    con = duckdb.connect(db_path)
    try:
        con.execute(CREATE_SNAPSHOT_TABLE)

        con.execute("BEGIN TRANSACTION")
        con.execute("DELETE FROM fact_player_snapshot WHERE snapshot_date = ?", [snapshot_date])
        con.execute("""
            INSERT INTO fact_player_snapshot
            SELECT ?, player_id, team_id, price_millions, total_points, ownership_percent, minutes_played
            FROM fact_player_season_stat
        """, [snapshot_date])
        con.execute("COMMIT")

        con.execute(CREATE_PRICE_CHANGE_VIEW)

        rows = con.execute(
            "SELECT COUNT(*) FROM fact_player_snapshot WHERE snapshot_date = ?", [snapshot_date]
        ).fetchone()[0]
        days = con.execute("SELECT COUNT(DISTINCT snapshot_date) FROM fact_player_snapshot").fetchone()[0]
        print(f"Saved {rows} player snapshots for {snapshot_date} ({days} day(s) of history in total)")
        return rows

    except Exception as e:
        print(f"Error while taking snapshot: {e}", file=sys.stderr)
        raise
    finally:
        con.close()


if __name__ == "__main__":
    take_snapshot()
