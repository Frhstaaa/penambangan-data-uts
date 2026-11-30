"""Entrypoint utama pipeline ETL Data Warehouse PLTS (Non-OLTP -> Star Schema SQLite)."""

import argparse
import logging

from src.extract import (
    extract_iot_telemetry,
    extract_reference_metadata,
    extract_weather_irradiance,
)
from src.load import export_tables_to_csv, generate_olap_report, load_star_schema
from src.transform import transform_to_star_schema


def run_pipeline(use_live_api: bool = True) -> dict[str, int]:
    """Menjalankan seluruh tahapan Extract -> Transform -> Load -> Export & Report."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger("etl_pipeline")
    logger.info("Memulai pipeline ETL Data Warehouse PLTS...")

    reference_records = extract_reference_metadata()
    telemetry_records = extract_iot_telemetry()
    weather_by_site = extract_weather_irradiance(reference_records, use_live_api=use_live_api)

    star_data = transform_to_star_schema(reference_records, telemetry_records, weather_by_site)
    counts = load_star_schema(star_data)
    export_tables_to_csv()
    generate_olap_report()

    logger.info("Pipeline ETL selesai dengan sukses.")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ETL Pipeline Data Warehouse PLTS Non-OLTP")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Gunakan data cuaca fallback tanpa memanggil Open-Meteo API live.",
    )
    args = parser.parse_args()
    run_pipeline(use_live_api=not args.offline)
