# Data Warehouse Operasi PLTS Skala Utilitas (Non-OLTP) & Otomatisasi GitHub Actions

Proyek ini mengimplementasikan arsitektur **Data Warehouse (Kimball Star Schema)** untuk industri **Energi Baru Terbarukan — Operasi & Pemeliharaan Pembangkit Listrik Tenaga Surya (PLTS)** dengan **100% sumber data NON-OLTP** dan otomatisasi penuh menggunakan **Python + GitHub Actions**.

## Sumber Data Non-OLTP
1. **IoT Inverter Telemetry Stream (`data/raw/inverter_telemetry.ndjson`)** — log telemetri sensor inverter semi-terstruktur (daya AC, tegangan DC, suhu modul, kode fault).
2. **Open-Meteo Solar Radiation & Weather REST API** — data meteorologi & radiasi matahari aktual per jam (`shortwave_radiation`, `temperature_2m`, `cloud_cover`) untuk 3 lokasi PLTS di Indonesia (Cirata, Likupang, Karangasem).
3. **Referensi Teknis & Faktor Emisi Grid (`data/reference/plts_sites_and_inverters.csv`)** — data statis spesifikasi blok array & faktor emisi $\text{CO}_2\text{e}$ jaringan listrik.

## Struktur Proyek
```text
dwh-plts-surya-nusantara/
├── .github/workflows/dwh_etl_automation.yml   # Otomatisasi CI/CD & Cron ETL
├── data/
│   ├── raw/
│   │   ├── inverter_telemetry.ndjson          # Stream log IoT inverter
│   │   └── open_meteo_fallback.json           # Cache fallback API cuaca
│   └── reference/
│       └── plts_sites_and_inverters.csv       # Metadata site & inverter
├── sql/
│   └── 01_create_dwh_schema.sql               # DDL Star Schema & OLAP Views
├── src/
│   ├── config.py
│   ├── extract.py
│   ├── transform.py
│   ├── load.py
│   └── main.py
├── tests/
│   └── test_etl_pipeline.py
├── warehouse/
│   ├── dwh_plts.db                            # SQLite Data Warehouse
│   └── exports/*.csv                          # Ekspor tabel Star Schema
├── reports/
│   └── laporan_eksekutif_dwh.md               # Laporan otomatis OLAP
└── DOKUMEN_JAWABAN_UAS.md                     # Dokumen jawaban lengkap UAS
```

## Cara Menjalankan Secara Lokal
```bash
# 1. Jalankan unit & integration tests
python3 -m unittest discover -s tests -v

# 2. Jalankan pipeline ETL (mengambil data live dari Open-Meteo API)
python3 -m src.main

# 3. Mode offline (menggunakan fallback cuaca lokal)
python3 -m src.main --offline
```
