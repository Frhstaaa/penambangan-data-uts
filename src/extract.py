"""Modul Extract: Mengambil data dari 3 sumber NON-OLTP (CSV Referensi, IoT NDJSON, Open-Meteo REST API)."""

import csv
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from src.config import (
    API_TIMEOUT_SECONDS,
    FALLBACK_WEATHER_PATH,
    OPEN_METEO_ENDPOINT,
    RAW_TELEMETRY_PATH,
    REFERENCE_CSV_PATH,
)

logger = logging.getLogger(__name__)


def extract_reference_metadata(csv_path: Path = REFERENCE_CSV_PATH) -> list[dict[str, Any]]:
    """Membaca data referensi statis lokasi PLTS, spesifikasi inverter, dan faktor emisi grid."""
    records: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            records.append(
                {
                    "kode_site": row["kode_site"].strip(),
                    "nama_site": row["nama_site"].strip(),
                    "provinsi": row["provinsi"].strip(),
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                    "kapasitas_total_mwp": float(row["kapasitas_total_mwp"]),
                    "faktor_emisi_grid": float(row["faktor_emisi_grid"]),
                    "inverter_id": row["inverter_id"].strip(),
                    "blok_array": row["blok_array"].strip(),
                    "merek_inverter": row["merek_inverter"].strip(),
                    "kapasitas_kw": float(row["kapasitas_kw"]),
                    "tipe_panel": row["tipe_panel"].strip(),
                    "luas_array_m2": float(row["luas_array_m2"]),
                    "efisiensi_panel": float(row["efisiensi_panel"]),
                }
            )
    logger.info("Ekstraksi referensi CSV selesai: %d baris inverter.", len(records))
    return records


def extract_iot_telemetry(ndjson_path: Path = RAW_TELEMETRY_PATH) -> list[dict[str, Any]]:
    """Membaca stream log telemetri IoT inverter berformat NDJSON (semi-terstruktur)."""
    records: list[dict[str, Any]] = []
    with ndjson_path.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                records.append(payload)
            except json.JSONDecodeError as exc:
                logger.warning("Baris NDJSON %d tidak valid dan dilewati: %s", line_no, exc)
    logger.info("Ekstraksi IoT telemetry NDJSON selesai: %d log event.", len(records))
    return records


def _fetch_open_meteo_site(lat: float, lon: float) -> dict[str, Any]:
    """Mengambil data radiasi matahari & cuaca per jam dari Open-Meteo Public API."""
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": "shortwave_radiation,temperature_2m,cloud_cover",
            "past_days": 3,
            "forecast_days": 1,
            "timezone": "Asia/Jakarta",
        }
    )
    url = f"{OPEN_METEO_ENDPOINT}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "SuryaNusantara-DWH-ETL/1.0"})
    with urllib.request.urlopen(req, timeout=API_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _index_hourly_weather(hourly_block: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Mengubah array Open-Meteo hourly menjadi lookup dictionary berbasis 'YYYY-MM-DDTHH:00'."""
    times = hourly_block.get("time", [])
    radiations = hourly_block.get("shortwave_radiation", [])
    temps = hourly_block.get("temperature_2m", [])
    clouds = hourly_block.get("cloud_cover", [])

    indexed: dict[str, dict[str, float]] = {}
    for idx, ts in enumerate(times):
        rad = radiations[idx] if idx < len(radiations) and radiations[idx] is not None else 0.0
        temp = temps[idx] if idx < len(temps) and temps[idx] is not None else 28.0
        cloud = clouds[idx] if idx < len(clouds) and clouds[idx] is not None else 30.0
        indexed[ts[:16]] = {
            "shortwave_radiation": float(rad),
            "temperature_2m": float(temp),
            "cloud_cover": float(cloud),
        }
    return indexed


def extract_weather_irradiance(
    reference_records: list[dict[str, Any]],
    fallback_path: Path = FALLBACK_WEATHER_PATH,
    use_live_api: bool = True,
) -> dict[str, dict[str, dict[str, float]]]:
    """
    Mengambil data meteorologi & radiasi matahari dari Open-Meteo REST API per lokasi site.
    Jika API tidak terjangkau atau tanggal historis berada di luar jendela API, fallback JSON digabungkan.
    """
    fallback_data: dict[str, Any] = {}
    if fallback_path.exists():
        with fallback_path.open("r", encoding="utf-8") as fh:
            fallback_data = json.load(fh)

    unique_sites: dict[str, tuple[float, float]] = {}
    for rec in reference_records:
        unique_sites[rec["kode_site"]] = (rec["latitude"], rec["longitude"])

    weather_by_site: dict[str, dict[str, dict[str, float]]] = {}
    for kode_site, (lat, lon) in unique_sites.items():
        combined_hourly: dict[str, dict[str, float]] = {}
        if kode_site in fallback_data:
            combined_hourly.update(_index_hourly_weather(fallback_data[kode_site].get("hourly", {})))

        if use_live_api:
            try:
                api_json = _fetch_open_meteo_site(lat, lon)
                live_hourly = _index_hourly_weather(api_json.get("hourly", {}))
                combined_hourly.update(live_hourly)
                logger.info(
                    "Open-Meteo API sukses untuk %s: %d jam terindeks.",
                    kode_site,
                    len(live_hourly),
                )
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                logger.warning(
                    "Open-Meteo API tidak terjangkau untuk %s (%s); menggunakan data fallback.",
                    kode_site,
                    exc,
                )

        weather_by_site[kode_site] = combined_hourly

    return weather_by_site
