"""Modul Load: Memuat tabel Dimensi & Fakta ke SQLite Data Warehouse, ekspor CSV, dan buat laporan OLAP."""

import csv
import logging
import sqlite3
from pathlib import Path
from typing import Any

from src.config import DWH_DB_PATH, EXPORT_DIR, REPORT_PATH, SQL_SCHEMA_PATH

logger = logging.getLogger(__name__)


def init_dwh(conn: sqlite3.Connection, schema_path: Path = SQL_SCHEMA_PATH) -> None:
    """Menjalankan DDL Star Schema dan OLAP Views."""
    ddl_sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(ddl_sql)
    conn.commit()


def load_star_schema(
    star_data: dict[str, list[dict[str, Any]]],
    db_path: Path = DWH_DB_PATH,
    schema_path: Path = SQL_SCHEMA_PATH,
) -> dict[str, int]:
    """Memuat data secara idempotent ke dalam SQLite Data Warehouse."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        init_dwh(conn, schema_path)
        cur = conn.cursor()

        # 1. Load dim_waktu
        cur.executemany(
            """
            INSERT INTO dim_waktu (
                date_key, tanggal, tahun, kuartal, bulan, nama_bulan,
                hari, nama_hari, is_akhir_pekan, musim_indonesia
            ) VALUES (
                :date_key, :tanggal, :tahun, :kuartal, :bulan, :nama_bulan,
                :hari, :nama_hari, :is_akhir_pekan, :musim_indonesia
            )
            ON CONFLICT(date_key) DO UPDATE SET
                musim_indonesia = excluded.musim_indonesia
            """,
            star_data["dim_waktu"],
        )

        # 2. Load dim_lokasi_plts
        cur.executemany(
            """
            INSERT INTO dim_lokasi_plts (
                kode_site, nama_site, provinsi, latitude, longitude,
                kapasitas_total_mwp, faktor_emisi_grid
            ) VALUES (
                :kode_site, :nama_site, :provinsi, :latitude, :longitude,
                :kapasitas_total_mwp, :faktor_emisi_grid
            )
            ON CONFLICT(kode_site) DO UPDATE SET
                nama_site = excluded.nama_site,
                kapasitas_total_mwp = excluded.kapasitas_total_mwp,
                faktor_emisi_grid = excluded.faktor_emisi_grid
            """,
            star_data["dim_lokasi_plts"],
        )

        # 3. Load dim_inverter
        cur.executemany(
            """
            INSERT INTO dim_inverter (
                inverter_id, kode_site, blok_array, merek_inverter,
                kapasitas_kw, tipe_panel, luas_array_m2, efisiensi_panel
            ) VALUES (
                :inverter_id, :kode_site, :blok_array, :merek_inverter,
                :kapasitas_kw, :tipe_panel, :luas_array_m2, :efisiensi_panel
            )
            ON CONFLICT(inverter_id) DO UPDATE SET
                kapasitas_kw = excluded.kapasitas_kw,
                efisiensi_panel = excluded.efisiensi_panel
            """,
            star_data["dim_inverter"],
        )

        # 4. Load dim_kondisi_cuaca
        cur.executemany(
            """
            INSERT INTO dim_kondisi_cuaca (
                kode_kondisi, kategori_iradiasi, kategori_awan, kategori_suhu_udara
            ) VALUES (
                :kode_kondisi, :kategori_iradiasi, :kategori_awan, :kategori_suhu_udara
            )
            ON CONFLICT(kode_kondisi) DO NOTHING
            """,
            star_data["dim_kondisi_cuaca"],
        )

        # Resolve surrogate keys untuk fact table
        lokasi_keys = dict(cur.execute("SELECT kode_site, lokasi_key FROM dim_lokasi_plts").fetchall())
        inverter_keys = dict(cur.execute("SELECT inverter_id, inverter_key FROM dim_inverter").fetchall())
        cuaca_keys = dict(cur.execute("SELECT kode_kondisi, cuaca_key FROM dim_kondisi_cuaca").fetchall())

        fact_payload = []
        for row in star_data["fact_energi_harian"]:
            fact_payload.append(
                {
                    "date_key": row["date_key"],
                    "lokasi_key": lokasi_keys[row["kode_site"]],
                    "inverter_key": inverter_keys[row["inverter_id"]],
                    "cuaca_key": cuaca_keys[row["kode_kondisi_cuaca"]],
                    "energi_aktual_kwh": row["energi_aktual_kwh"],
                    "energi_teoritis_kwh": row["energi_teoritis_kwh"],
                    "performance_ratio_pct": row["performance_ratio_pct"],
                    "iradiasi_avg_wm2": row["iradiasi_avg_wm2"],
                    "suhu_udara_avg_c": row["suhu_udara_avg_c"],
                    "suhu_modul_avg_c": row["suhu_modul_avg_c"],
                    "tutupan_awan_avg_pct": row["tutupan_awan_avg_pct"],
                    "durasi_fault_menit": row["durasi_fault_menit"],
                    "estimasi_carbon_offset_kg": row["estimasi_carbon_offset_kg"],
                    "status_kesehatan": row["status_kesehatan"],
                    "loaded_at_utc": row["loaded_at_utc"],
                }
            )

        # 5. Load fact_energi_harian (idempotent upsert per date_key + inverter_key)
        cur.executemany(
            """
            INSERT INTO fact_energi_harian (
                date_key, lokasi_key, inverter_key, cuaca_key,
                energi_aktual_kwh, energi_teoritis_kwh, performance_ratio_pct,
                iradiasi_avg_wm2, suhu_udara_avg_c, suhu_modul_avg_c,
                tutupan_awan_avg_pct, durasi_fault_menit, estimasi_carbon_offset_kg,
                status_kesehatan, loaded_at_utc
            ) VALUES (
                :date_key, :lokasi_key, :inverter_key, :cuaca_key,
                :energi_aktual_kwh, :energi_teoritis_kwh, :performance_ratio_pct,
                :iradiasi_avg_wm2, :suhu_udara_avg_c, :suhu_modul_avg_c,
                :tutupan_awan_avg_pct, :durasi_fault_menit, :estimasi_carbon_offset_kg,
                :status_kesehatan, :loaded_at_utc
            )
            ON CONFLICT(date_key, inverter_key) DO UPDATE SET
                cuaca_key = excluded.cuaca_key,
                energi_aktual_kwh = excluded.energi_aktual_kwh,
                energi_teoritis_kwh = excluded.energi_teoritis_kwh,
                performance_ratio_pct = excluded.performance_ratio_pct,
                iradiasi_avg_wm2 = excluded.iradiasi_avg_wm2,
                suhu_udara_avg_c = excluded.suhu_udara_avg_c,
                suhu_modul_avg_c = excluded.suhu_modul_avg_c,
                tutupan_awan_avg_pct = excluded.tutupan_awan_avg_pct,
                durasi_fault_menit = excluded.durasi_fault_menit,
                estimasi_carbon_offset_kg = excluded.estimasi_carbon_offset_kg,
                status_kesehatan = excluded.status_kesehatan,
                loaded_at_utc = excluded.loaded_at_utc
            """,
            fact_payload,
        )
        conn.commit()

        counts = {}
        for table in (
            "dim_waktu",
            "dim_lokasi_plts",
            "dim_inverter",
            "dim_kondisi_cuaca",
            "fact_energi_harian",
        ):
            counts[table] = cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

        logger.info("Load DWH selesai. Ringkasan baris: %s", counts)
        return counts
    finally:
        conn.close()


def export_tables_to_csv(db_path: Path = DWH_DB_PATH, export_dir: Path = EXPORT_DIR) -> None:
    """Mengekspor seluruh tabel Star Schema ke CSV untuk kebutuhan BI / Looker Studio."""
    export_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        tables = (
            "dim_waktu",
            "dim_lokasi_plts",
            "dim_inverter",
            "dim_kondisi_cuaca",
            "fact_energi_harian",
        )
        for table in tables:
            cur = conn.execute(f"SELECT * FROM {table}")
            headers = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            out_file = export_dir / f"{table}.csv"
            with out_file.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(headers)
                writer.writerows(rows)
        logger.info("Ekspor CSV Star Schema selesai ke: %s", export_dir)
    finally:
        conn.close()


def generate_olap_report(db_path: Path = DWH_DB_PATH, report_path: Path = REPORT_PATH) -> None:
    """Membuat laporan analitik otomatis dari OLAP Views di Data Warehouse."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        site_rows = conn.execute("SELECT * FROM vw_performa_site_bulanan").fetchall()
        anomaly_rows = conn.execute("SELECT * FROM vw_deteksi_anomali_inverter").fetchall()

        lines = [
            "# Laporan Eksekutif Data Warehouse PLTS — PT Surya Nusantara Energi",
            "",
            "Laporan ini dihasilkan secara otomatis oleh pipeline ETL Python dari sumber data **NON-OLTP** (IoT Inverter Telemetry NDJSON, Open-Meteo Solar API, dan Referensi Grid CSV).",
            "",
            "## 1. Ringkasan Performa Site & Pengurangan Emisi Karbon (OLAP View)",
            "",
            "| Tahun | Bulan | Kode Site | Nama Site | Inverter Aktif | Energi Aktual (kWh) | Energi Teoritis (kWh) | Rata-rata PR (%) | Carbon Offset (Ton CO2e) | Total Fault (Menit) |",
            "|---:|---:|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for r in site_rows:
            lines.append(
                f"| {r[0]} | {r[2]} | {r[3]} | {r[4]} | {r[6]} | {r[7]:,.2f} | {r[8]:,.2f} | {r[9]:.2f}% | {r[10]:.3f} | {r[11]} |"
            )

        lines.extend(
            [
                "",
                "## 2. Deteksi Anomali & Derating Inverter (`PR < 75%` atau `Fault > 0`)",
                "",
                "| Tanggal | Site | Inverter ID | Blok | Kategori Iradiasi | PR (%) | Suhu Modul (°C) | Fault (Menit) | Status Kesehatan |",
                "|---|---|---|---|---|---:|---:|---:|---|",
            ]
        )
        if anomaly_rows:
            for a in anomaly_rows:
                lines.append(
                    f"| {a[0]} | {a[1]} | {a[2]} | {a[3]} | {a[4]} | {a[8]:.2f}% | {a[9]:.1f} | {a[10]} | {a[11]} |"
                )
        else:
            lines.append("| - | - | - | - | - | - | - | - | Tidak ada anomali |")

        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.info("Laporan OLAP berhasil dibuat: %s", report_path)
    finally:
        conn.close()
