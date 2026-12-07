"""Paths and data sources used across the pipeline."""

from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PIPELINE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "clutch.duckdb"
SQL_DIR = PIPELINE_DIR / "sql"
SEEDS_DIR = PIPELINE_DIR / "seeds"
REPORTS_DIR = PIPELINE_DIR / "reports"
# JSON the website reads (written by `make export`).
SITE_DATA_DIR = PIPELINE_DIR.parent / "site" / "data"

# Cricsheet ball-by-ball archives (JSON format). Each is unzipped into RAW_DIR/<key>/.
# Licensed under the Open Data Commons Attribution License: https://cricsheet.org
# The T20I archive holds every men's T20 international; seeds/competitions.csv keeps only
# the T20 World Cup.
SOURCES: dict[str, str] = {
    "ipl": "https://cricsheet.org/downloads/ipl_json.zip",
    "t20i": "https://cricsheet.org/downloads/t20s_male_json.zip",
}
