"""
Tests for each pipeline step. Run them with:  python -m pytest
"""
from datetime import date

import duckdb
import pytest
import requests

from src import extract
from src.data_quality import run_data_quality_checks
from src.snapshot import take_snapshot
from tests.conftest import build_database


def query(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# EXTRACT: we replace the real HTTP call with a fake one, so no internet is needed
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


def test_extract_returns_api_json(monkeypatch):
    monkeypatch.setattr(extract.requests, "get", lambda url, timeout: FakeResponse({"teams": []}))
    assert extract.fetch_fpl_data() == {"teams": []}


def test_extract_raises_when_api_is_down(monkeypatch):
    monkeypatch.setattr(extract.requests, "get", lambda url, timeout: FakeResponse({}, status_code=503))
    with pytest.raises(requests.exceptions.HTTPError):
        extract.fetch_fpl_data()


# ---------------------------------------------------------------------------
# LOAD: the raw JSON arrays should become tables with one row per item
# ---------------------------------------------------------------------------
def test_load_creates_raw_tables_with_correct_row_counts(db_path):
    assert query(db_path, "SELECT COUNT(*) FROM raw_elements") == [(3,)]
    assert query(db_path, "SELECT COUNT(*) FROM raw_teams") == [(2,)]
    assert query(db_path, "SELECT COUNT(*) FROM raw_events") == [(2,)]


# ---------------------------------------------------------------------------
# TRANSFORM: check the business rules in sql/02_star_schema.sql
# ---------------------------------------------------------------------------
def test_price_is_converted_from_api_units_to_millions(db_path):
    # The API says now_cost = 157, which means £15.7m
    assert query(db_path, "SELECT price_millions FROM fact_player_season_stat WHERE player_id = 3") == [(15.7,)]


def test_position_codes_are_mapped_correctly(db_path):
    rows = query(db_path, "SELECT player_id, position_code FROM dim_player ORDER BY player_id")
    assert rows == [(1, "GKP"), (2, "DEF"), (3, "FWD")]


def test_full_name_is_first_plus_last_name(db_path):
    assert query(db_path, "SELECT full_name FROM dim_player WHERE player_id = 3") == [("Erling Haaland",)]


def test_expected_goals_text_is_cast_to_a_number(db_path):
    assert query(db_path, "SELECT expected_goals FROM fact_player_season_stat WHERE player_id = 1") == [(2.5,)]


# ---------------------------------------------------------------------------
# DATA QUALITY: good data must pass, bad data must be caught
# ---------------------------------------------------------------------------
def test_data_quality_passes_on_clean_data(db_path):
    run_data_quality_checks(db_path=db_path)  # raises if any check fails


def test_data_quality_catches_negative_price(tmp_path, fake_api_response):
    fake_api_response["elements"][0]["now_cost"] = -10
    bad_db = build_database(tmp_path, fake_api_response)
    with pytest.raises(ValueError, match="data quality"):
        run_data_quality_checks(db_path=bad_db)


def test_data_quality_catches_player_with_unknown_team(tmp_path, fake_api_response):
    fake_api_response["elements"][0]["team"] = 99  # team 99 does not exist
    bad_db = build_database(tmp_path, fake_api_response)
    with pytest.raises(ValueError, match="data quality"):
        run_data_quality_checks(db_path=bad_db)


# ---------------------------------------------------------------------------
# SNAPSHOTS: history must build up over days, without duplicates
# ---------------------------------------------------------------------------
DAY_1 = date(2026, 12, 1)
DAY_2 = date(2026, 12, 2)


def test_snapshot_saves_one_row_per_player(db_path):
    assert take_snapshot(db_path=db_path, snapshot_date=DAY_1) == 3


def test_running_twice_on_same_day_does_not_duplicate(db_path):
    take_snapshot(db_path=db_path, snapshot_date=DAY_1)
    take_snapshot(db_path=db_path, snapshot_date=DAY_1)
    assert query(db_path, "SELECT COUNT(*) FROM fact_player_snapshot") == [(3,)]


def test_history_survives_a_full_pipeline_rebuild(tmp_path, fake_api_response):
    db = build_database(tmp_path, fake_api_response)
    take_snapshot(db_path=db, snapshot_date=DAY_1)

    # Next day: Haaland's price rises from £15.7m to £15.9m, and the pipeline rebuilds everything
    fake_api_response["elements"][2]["now_cost"] = 159
    build_database(tmp_path, fake_api_response)
    take_snapshot(db_path=db, snapshot_date=DAY_2)

    assert query(db, "SELECT COUNT(DISTINCT snapshot_date) FROM fact_player_snapshot") == [(2,)]
    change = query(db, f"""
        SELECT previous_price, price_millions, price_change
        FROM v_player_price_changes
        WHERE player_id = 3 AND snapshot_date = '{DAY_2}'
    """)
    assert change == [(15.7, 15.9, 0.2)]
