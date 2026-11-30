"""Unit & Integration Tests untuk Pipeline ETL Data Warehouse PLTS Non-OLTP."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.config import SQL_SCHEMA_PATH
from src.extract import (
    extract_iot_telemetry,
    extract_reference_metadata,
    extract_weather_irradiance,
)
from src.load import load_star_schema
from src.transform import transform_to_star_schema


class TestPltsDwhPipeline(unittest.TestCase):
    def test_extract_and_transform_dedup_and_imputation(self):
        ref = extract_reference_metadata()
        iot = extract_iot_telemetry()
        weather = extract_weather_irradiance(ref, use_live_api=False)

        self.assertEqual(len(ref), 6)
        # 49 baris di NDJSON termasuk 1 duplikat pada INV-CRT-A1 2026-11-28T12:00
        self.assertEqual(len(iot), 49)

        star = transform_to_star_schema(ref, iot, weather)
        # 6 inverter x 2 hari = 12 baris fakta
        self.assertEqual(len(star["fact_energi_harian"]), 12)
        self.assertEqual(len(star["dim_waktu"]), 2)
        self.assertEqual(len(star["dim_lokasi_plts"]), 3)
        self.assertEqual(len(star["dim_inverter"]), 6)

        # Pastikan INV-LKP-B2 pada 20261128 terdeteksi KRITIS - FAULT (45 menit fault)
        lkp_b2_day1 = [
            f
            for f in star["fact_energi_harian"]
            if f["inverter_id"] == "INV-LKP-B2" and f["date_key"] == 20261128
        ][0]
        self.assertEqual(lkp_b2_day1["durasi_fault_menit"], 45)
        self.assertEqual(lkp_b2_day1["status_kesehatan"], "KRITIS - FAULT")
        self.assertGreater(lkp_b2_day1["estimasi_carbon_offset_kg"], 0)

    def test_load_idempotency_into_sqlite(self):
        ref = extract_reference_metadata()
        iot = extract_iot_telemetry()
        weather = extract_weather_irradiance(ref, use_live_api=False)
        star = transform_to_star_schema(ref, iot, weather)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_dwh.db"
            counts_first = load_star_schema(star, db_path=db_path, schema_path=SQL_SCHEMA_PATH)
            counts_second = load_star_schema(star, db_path=db_path, schema_path=SQL_SCHEMA_PATH)

            self.assertEqual(counts_first["fact_energi_harian"], 12)
            self.assertEqual(counts_second["fact_energi_harian"], 12)

            conn = sqlite3.connect(db_path)
            try:
                anomalies = conn.execute("SELECT COUNT(*) FROM vw_deteksi_anomali_inverter").fetchone()[0]
                self.assertGreaterEqual(anomalies, 1)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
