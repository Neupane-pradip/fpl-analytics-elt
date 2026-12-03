"""
Shared test setup.

Instead of calling the real FPL API (slow, and the data changes every day),
the tests use a tiny fake API response with 2 teams and 3 players.
Because we know exactly what goes in, we know exactly what should come out.
"""
import json
from pathlib import Path

import pytest

from src.load import load_raw_json_to_duckdb
from src.transform import run_transformations

SQL_PATH = Path(__file__).resolve().parent.parent / "sql" / "02_star_schema.sql"


def make_player(player_id, first, last, team, element_type, now_cost, total_points, minutes=900):
    """Builds one fake player record shaped like the real FPL API."""
    return {
        "id": player_id,
        "first_name": first,
        "second_name": last,
        "web_name": last,
        "team": team,
        "element_type": element_type,
        "minutes": minutes,
        "goals_scored": 3,
        "assists": 2,
        "clean_sheets": 1,
        "goals_conceded": 5,
        "yellow_cards": 1,
        "red_cards": 0,
        "expected_goals": "2.50",  # the real API sends these as strings
        "expected_assists": "1.25",
        "expected_goal_involvements": "3.75",
        "total_points": total_points,
        "now_cost": now_cost,  # price x 10, e.g. 125 = £12.5m
        "selected_by_percent": "12.3",
    }


@pytest.fixture
def fake_api_response():
    return {
        "teams": [
            {"id": 1, "name": "Arsenal", "short_name": "ARS", "code": 3, "strength": 5},
            {"id": 2, "name": "Brighton", "short_name": "BHA", "code": 36, "strength": 4},
        ],
        "events": [
            {"id": 1, "name": "Gameweek 1", "deadline_time": "2026-08-15T17:30:00Z",
             "finished": True, "is_current": False, "is_next": False},
            {"id": 2, "name": "Gameweek 2", "deadline_time": "2026-08-22T10:00:00Z",
             "finished": False, "is_current": True, "is_next": False},
        ],
        "elements": [
            make_player(1, "David", "Raya", team=1, element_type=1, now_cost=62, total_points=65),
            make_player(2, "Maxim", "De Cuyper", team=2, element_type=2, now_cost=56, total_points=83),
            make_player(3, "Erling", "Haaland", team=1, element_type=4, now_cost=157, total_points=89),
        ],
    }


def build_database(tmp_path, api_response):
    """Runs the real Load + Transform steps on a fake response. Returns the DB path."""
    json_path = tmp_path / "bootstrap_static.json"
    json_path.write_text(json.dumps(api_response), encoding="utf-8")
    db_path = str(tmp_path / "test.duckdb")

    load_raw_json_to_duckdb(json_path=str(json_path), db_path=db_path)
    run_transformations(db_path=db_path, sql_path=str(SQL_PATH))
    return db_path


@pytest.fixture
def db_path(tmp_path, fake_api_response):
    """A fresh, fully built test database in a temporary folder (deleted after each test)."""
    return build_database(tmp_path, fake_api_response)
