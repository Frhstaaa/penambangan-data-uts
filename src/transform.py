"""Modul Transform: Pembersihan log IoT, pengayaan cuaca, kalkulasi KPI PLTS, dan pemetaan Star Schema."""

import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from src.config import SUN_HOURS_PER_SAMPLE

logger = logging.getLogger(__name__)

NAMA_BULAN_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}

NAMA_HARI_ID = {
    0: "Senin", 1: "Selasa", 2: "Rabu", 3: "Kamis",
    4: "Jumat", 5: "Sabtu", 6: "Minggu",
}


def _tentukan_musim(bulan: int) -> str:
    if bulan in (6, 7, 8, 9):
        return "Kemarau"
    if bulan in (11, 12, 1, 2, 3):
        return "Penghujan"
    return "Peralihan"


def _klasifikasi_cuaca(iradiasi: float, awan: float, suhu: float) -> dict[str, str]:
    if iradiasi >= 700.0:
        kat_iradiasi = "Optimal"
    elif iradiasi >= 450.0:
        kat_iradiasi = "Tinggi"
    elif iradiasi >= 250.0:
        kat_iradiasi = "Sedang"
    else:
        kat_iradiasi = "Rendah"

    if awan <= 20.0:
        kat_awan = "Cerah"
    elif awan <= 50.0:
        kat_awan = "Berawan Sebagian"
    else:
        kat_awan = "Mendung"

    if suhu >= 31.0:
        kat_suhu = "Panas Ekstrem"
    elif suhu >= 26.0:
        kat_suhu = "Normal"
    else:
        kat_suhu = "Sejuk"

    kode_kondisi = f"{kat_iradiasi[:3].upper()}-{kat_awan[:3].upper()}-{kat_suhu[:3].upper()}"
    return {
        "kode_kondisi": kode_kondisi,
        "kategori_iradiasi": kat_iradiasi,
        "kategori_awan": kat_awan,
        "kategori_suhu_udara": kat_suhu,
    }


def _klasifikasi_kesehatan(pr_pct: float, fault_menit: int, suhu_modul: float) -> str:
    if fault_menit >= 30 or pr_pct < 65.0:
        return "KRITIS - FAULT"
    if fault_menit > 0 or pr_pct < 78.0 or suhu_modul > 52.0:
        return "PERINGATAN - DERATING"
    return "OPTIMAL"


def transform_to_star_schema(
    reference_records: list[dict[str, Any]],
    telemetry_records: list[dict[str, Any]],
    weather_by_site: dict[str, dict[str, dict[str, float]]],
) -> dict[str, list[dict[str, Any]]]:
    """Mengubah data mentah non-OLTP menjadi tabel dimensi dan tabel fakta Star Schema."""
    inverter_lookup = {rec["inverter_id"]: rec for rec in reference_records}

    # 1. Deduplikasi stream log IoT berdasarkan (timestamp, inverter_id)
    dedup_map: dict[tuple[str, str], dict[str, Any]] = {}
    for event in telemetry_records:
        ts = event.get("timestamp")
        inv_id = event.get("inverter_id")
        if not ts or not inv_id or inv_id not in inverter_lookup:
            continue
        dedup_map[(ts, inv_id)] = event

    duplicates_removed = len(telemetry_records) - len(dedup_map)
    logger.info(
        "Transformasi IoT: %d event unik (%d duplikat dibersihkan).",
        len(dedup_map),
        duplicates_removed,
    )

    # 2. Pengayaan dengan data API cuaca & agregasi per (tanggal, inverter_id)
    daily_buckets: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    imputed_count = 0

    for (ts, inv_id), event in dedup_map.items():
        meta = inverter_lookup[inv_id]
        kode_site = meta["kode_site"]
        tanggal = ts[:10]
        hour_key = ts[:16]  # YYYY-MM-DDTHH:MM

        weather = weather_by_site.get(kode_site, {}).get(
            hour_key,
            {"shortwave_radiation": 550.0, "temperature_2m": 29.0, "cloud_cover": 25.0},
        )

        ac_power_kw = float(event.get("ac_power_kw") or 0.0)
        fault_minutes = int(event.get("fault_minutes") or 0)
        raw_mod_temp = event.get("module_temp_c")
        if raw_mod_temp is None:
            # Imputasi suhu modul PV: suhu udara + offset termal 15 C
            module_temp_c = weather["temperature_2m"] + 15.0
            imputed_count += 1
        else:
            module_temp_c = float(raw_mod_temp)

        daily_buckets[(tanggal, inv_id)].append(
            {
                "ac_power_kw": ac_power_kw,
                "module_temp_c": module_temp_c,
                "fault_minutes": float(fault_minutes),
                "iradiasi_wm2": weather["shortwave_radiation"],
                "suhu_udara_c": weather["temperature_2m"],
                "tutupan_awan_pct": weather["cloud_cover"],
            }
        )

    logger.info("Imputasi suhu modul null selesai: %d titik sensor.", imputed_count)

    # 3. Bangun Dimensi & Fakta
    dim_waktu_map: dict[int, dict[str, Any]] = {}
    dim_lokasi_map: dict[str, dict[str, Any]] = {}
    dim_inverter_map: dict[str, dict[str, Any]] = {}
    dim_cuaca_map: dict[str, dict[str, str]] = {}
    fact_rows: list[dict[str, Any]] = []

    for rec in reference_records:
        dim_lokasi_map[rec["kode_site"]] = {
            "kode_site": rec["kode_site"],
            "nama_site": rec["nama_site"],
            "provinsi": rec["provinsi"],
            "latitude": rec["latitude"],
            "longitude": rec["longitude"],
            "kapasitas_total_mwp": rec["kapasitas_total_mwp"],
            "faktor_emisi_grid": rec["faktor_emisi_grid"],
        }
        dim_inverter_map[rec["inverter_id"]] = {
            "inverter_id": rec["inverter_id"],
            "kode_site": rec["kode_site"],
            "blok_array": rec["blok_array"],
            "merek_inverter": rec["merek_inverter"],
            "kapasitas_kw": rec["kapasitas_kw"],
            "tipe_panel": rec["tipe_panel"],
            "luas_array_m2": rec["luas_array_m2"],
            "efisiensi_panel": rec["efisiensi_panel"],
        }

    loaded_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for (tanggal, inv_id), samples in sorted(daily_buckets.items()):
        dt = datetime.strptime(tanggal, "%Y-%m-%d")
        date_key = int(dt.strftime("%Y%m%d"))
        if date_key not in dim_waktu_map:
            dim_waktu_map[date_key] = {
                "date_key": date_key,
                "tanggal": tanggal,
                "tahun": dt.year,
                "kuartal": (dt.month - 1) // 3 + 1,
                "bulan": dt.month,
                "nama_bulan": NAMA_BULAN_ID[dt.month],
                "hari": dt.day,
                "nama_hari": NAMA_HARI_ID[dt.weekday()],
                "is_akhir_pekan": 1 if dt.weekday() >= 5 else 0,
                "musim_indonesia": _tentukan_musim(dt.month),
            }

        meta = inverter_lookup[inv_id]
        n = len(samples)
        energi_aktual_kwh = sum(s["ac_power_kw"] * SUN_HOURS_PER_SAMPLE for s in samples)
        energi_teoritis_kwh = sum(
            (s["iradiasi_wm2"] * meta["luas_array_m2"] * meta["efisiensi_panel"] / 1000.0)
            * SUN_HOURS_PER_SAMPLE
            for s in samples
        )
        iradiasi_avg = sum(s["iradiasi_wm2"] for s in samples) / n
        suhu_udara_avg = sum(s["suhu_udara_c"] for s in samples) / n
        suhu_modul_avg = sum(s["module_temp_c"] for s in samples) / n
        awan_avg = sum(s["tutupan_awan_pct"] for s in samples) / n
        fault_total = int(sum(s["fault_minutes"] for s in samples))

        pr_pct = (
            min(100.0, (energi_aktual_kwh / energi_teoritis_kwh) * 100.0)
            if energi_teoritis_kwh > 0
            else 0.0
        )
        carbon_offset_kg = energi_aktual_kwh * meta["faktor_emisi_grid"]
        cuaca_dim = _klasifikasi_cuaca(iradiasi_avg, awan_avg, suhu_udara_avg)
        dim_cuaca_map[cuaca_dim["kode_kondisi"]] = cuaca_dim

        fact_rows.append(
            {
                "date_key": date_key,
                "kode_site": meta["kode_site"],
                "inverter_id": inv_id,
                "kode_kondisi_cuaca": cuaca_dim["kode_kondisi"],
                "energi_aktual_kwh": round(energi_aktual_kwh, 2),
                "energi_teoritis_kwh": round(energi_teoritis_kwh, 2),
                "performance_ratio_pct": round(pr_pct, 2),
                "iradiasi_avg_wm2": round(iradiasi_avg, 2),
                "suhu_udara_avg_c": round(suhu_udara_avg, 2),
                "suhu_modul_avg_c": round(suhu_modul_avg, 2),
                "tutupan_awan_avg_pct": round(awan_avg, 2),
                "durasi_fault_menit": fault_total,
                "estimasi_carbon_offset_kg": round(carbon_offset_kg, 2),
                "status_kesehatan": _klasifikasi_kesehatan(pr_pct, fault_total, suhu_modul_avg),
                "loaded_at_utc": loaded_at_utc,
            }
        )

    return {
        "dim_waktu": list(dim_waktu_map.values()),
        "dim_lokasi_plts": list(dim_lokasi_map.values()),
        "dim_inverter": list(dim_inverter_map.values()),
        "dim_kondisi_cuaca": list(dim_cuaca_map.values()),
        "fact_energi_harian": fact_rows,
    }
