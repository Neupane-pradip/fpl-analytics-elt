# FPL Analytics ELT Pipeline

A Python and DuckDB learning project that turns a Fantasy Premier League API snapshot into relational tables for player and team analysis.

[![Tests](https://github.com/Neupane-pradip/fpl-analytics-elt/actions/workflows/tests.yml/badge.svg)](https://github.com/Neupane-pradip/fpl-analytics-elt/actions/workflows/tests.yml)
[![Daily pipeline](https://github.com/Neupane-pradip/fpl-analytics-elt/actions/workflows/scheduled_pipeline.yml/badge.svg)](https://github.com/Neupane-pradip/fpl-analytics-elt/actions/workflows/scheduled_pipeline.yml)

![Animated architecture: a daily GitHub Actions run restores yesterday's database, extracts the FPL API, loads raw tables, builds a star schema, passes a quality gate, appends a daily snapshot, and uploads the database for the next run](docs/architecture.svg)

```text
FPL bootstrap-static API
  → raw JSON
  → DuckDB raw tables
  → SQL dimensions and season-stat fact table
  → data-quality assertions
  → daily historical snapshot (price history)
```

## What it does

- Downloads the FPL bootstrap-static response with a 10-second request timeout.
- Saves the raw response to `data/raw/bootstrap_static.json`.
- Loads player, team, and gameweek arrays into DuckDB.
- Builds analytics tables with `sql/02_star_schema.sql`.
- Checks keys, required values, team references, prices, and minutes played.
- Appends a daily snapshot of every player's price, points, and ownership, building a price history over time.
- Provides example queries for expected goals, points per million, best players by position, and biggest price changes.

## Setup and run

Use Python 3.11, matching the configured GitHub Actions workflow.

```sh
git clone https://github.com/Neupane-pradip/fpl-analytics-elt.git
cd fpl-analytics-elt
python -m venv .venv
```

Activate the environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```sh
# macOS / Linux
source .venv/bin/activate
```

Install dependencies and run from the repository root:

```sh
python -m pip install -r requirements.txt
python main.py
python -m src.query_analytics
```

The main pipeline exits with status 1 if a stage raises an exception. Sample analytics queries run separately.

## Tables and outputs

| Artifact | Contents |
|---|---|
| `data/raw/bootstrap_static.json` | Latest downloaded response |
| `data/fpl.duckdb` | Local DuckDB database |
| `raw_elements`, `raw_teams`, `raw_events` | Source arrays expanded into tables |
| `dim_player`, `dim_team`, `dim_gameweek` | Player, team, and gameweek dimensions |
| `fact_player_season_stat` | Cumulative player statistics and current price/ownership |
| `fact_player_snapshot` | Append-only history: one row per player per day (price, points, ownership, minutes) |
| `v_player_price_changes` | View comparing each day's price with the player's previous snapshot |

Raw and analytics tables use `CREATE OR REPLACE TABLE`, so they always show the latest state. `fact_player_snapshot` is the exception: it is created once and appended to after the data-quality checks pass. Re-running on the same UTC day replaces that day's rows instead of duplicating them (primary key `snapshot_date, player_id`).

Example: players whose price changed most recently:

```sql
SELECT snapshot_date, full_name, previous_price, price_millions, price_change
FROM v_player_price_changes
WHERE price_change <> 0
ORDER BY snapshot_date DESC, ABS(price_change) DESC;
```

The code currently uses module constants for paths and the API URL. No `.env.example` is committed, and the pipeline does not read the environment settings shown in older documentation.

## Data-quality checks

Run checks against an existing transformed database:

```sh
python -m src.data_quality
```

Assertions cover:

- Unique player and team keys.
- Nonempty player names and non-null total points.
- Team references from the fact table.
- Prices greater than zero and at most 30 million.
- Nonnegative minutes played.

These checks raise an error on detected violations.

## Automated tests

Unit and integration tests in `tests/` run each pipeline stage against a small fake API response, so they need no internet access and give the same result every time:

```sh
python -m pytest -v
```

They cover API error handling (mocked HTTP), raw-table loading, transformation rules (price conversion, position mapping, type casting), snapshot history (no duplicates on re-runs, history survives a full rebuild), and confirm that the data-quality suite rejects bad data. The [`tests.yml`](.github/workflows/tests.yml) workflow runs them on every push and pull request.

## Automation

[`scheduled_pipeline.yml`](.github/workflows/scheduled_pipeline.yml) configures a daily run at **06:00 UTC** and a manual Actions trigger.

Each hosted runner starts empty, so the workflow carries the database between runs: it downloads `data/fpl.duckdb` from the last successful run, runs the pipeline (which appends today's snapshot), and uploads the database again as an artifact retained for 90 days. To analyse the history locally, download the `fpl-duckdb-database` artifact from the latest run and place it at `data/fpl.duckdb`. If no successful run happens for 90 days, the artifact expires and the history starts again.

A failure-notification step references the repository secret `SLACK_WEBHOOK_URL`. Notifications require that secret and a working webhook. This README does not assert that a scheduled run or notification has succeeded.

## Project files

| File | Responsibility |
|---|---|
| `main.py` | Five-stage pipeline orchestration |
| `src/snapshot.py` | Daily historical snapshot and price-change view |
| `src/extract.py` | HTTP extraction and raw JSON persistence |
| `src/load.py` | Raw-table loading |
| `src/transform.py` | Execute SQL transformations |
| `src/data_quality.py` | SQL assertions |
| `src/query_analytics.py` | Example analysis queries |
| `sql/02_star_schema.sql` | Dimension and fact definitions |

## Limitations

The pipeline depends on the external API's availability and response schema. It has no extraction retry loop or transaction spanning every stage, and history is kept at daily (not per-gameweek) granularity. A failed run can leave partially refreshed outputs. This is an independent learning project, not an official Fantasy Premier League service.

## AI assistance

Parts of this project were developed with help from Claude, Anthropic's AI coding assistant:

- the pytest test suite and its GitHub Actions workflow
- the daily price-history snapshots and the price-change query
- the best-players-by-position query
- GitHub Actions version updates
- the architecture diagram and parts of this README
