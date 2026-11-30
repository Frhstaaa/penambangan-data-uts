# Laporan Eksekutif Data Warehouse PLTS — PT Surya Nusantara Energi

Laporan ini dihasilkan secara otomatis oleh pipeline ETL Python dari sumber data **NON-OLTP** (IoT Inverter Telemetry NDJSON, Open-Meteo Solar API, dan Referensi Grid CSV).

## 1. Ringkasan Performa Site & Pengurangan Emisi Karbon (OLAP View)

| Tahun | Bulan | Kode Site | Nama Site | Inverter Aktif | Energi Aktual (kWh) | Energi Teoritis (kWh) | Rata-rata PR (%) | Carbon Offset (Ton CO2e) | Total Fault (Menit) |
|---:|---:|---|---|---:|---:|---:|---:|---:|---:|
| 2026 | November | BALI-03 | PLTS Karangasem Bali Timur | 2 | 6,163.50 | 5,968.14 | 98.48% | 5.054 | 0 |
| 2026 | November | CIRATA-01 | PLTS Terapung Cirata | 2 | 4,807.25 | 4,120.48 | 100.00% | 4.086 | 0 |
| 2026 | November | LIKUPANG-02 | PLTS Likupang Minahasa | 2 | 5,361.00 | 5,800.12 | 92.13% | 4.182 | 45 |

## 2. Deteksi Anomali & Derating Inverter (`PR < 75%` atau `Fault > 0`)

| Tanggal | Site | Inverter ID | Blok | Kategori Iradiasi | PR (%) | Suhu Modul (°C) | Fault (Menit) | Status Kesehatan |
|---|---|---|---|---|---:|---:|---:|---|
| 2026-11-28 | PLTS Likupang Minahasa | INV-LKP-B2 | Blok-B2 | Tinggi | 71.05% | 47.3 | 45 | KRITIS - FAULT |
