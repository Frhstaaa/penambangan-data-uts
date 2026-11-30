"""Konfigurasi path dan endpoint API non-OLTP untuk pipeline ETL Data Warehouse PLTS."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_TELEMETRY_PATH = DATA_DIR / "raw" / "inverter_telemetry.ndjson"
FALLBACK_WEATHER_PATH = DATA_DIR / "raw" / "open_meteo_fallback.json"
REFERENCE_CSV_PATH = DATA_DIR / "reference" / "plts_sites_and_inverters.csv"

SQL_SCHEMA_PATH = BASE_DIR / "sql" / "01_create_dwh_schema.sql"
DWH_DB_PATH = BASE_DIR / "warehouse" / "dwh_plts.db"
EXPORT_DIR = BASE_DIR / "warehouse" / "exports"
REPORT_PATH = BASE_DIR / "reports" / "laporan_eksekutif_dwh.md"

OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
API_TIMEOUT_SECONDS = 10
SUN_HOURS_PER_SAMPLE = 2.5  # Interval representatif per sampel telemetri (10 jam operasi / 4 sampel)
