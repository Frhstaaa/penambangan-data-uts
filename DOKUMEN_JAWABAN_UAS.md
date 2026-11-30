# JAWABAN UAS DATA WAREHOUSE
**Studi Kasus:** Pemantauan Telemetri Energi & Efisiensi Radiasi Pembangkit Listrik Tenaga Surya (PLTS) Skala Utilitas  
**Entitas Simulasi:** PT Surya Nusantara Energi (Pengelola PLTS Cirata, Likupang, dan Karangasem)

---

## 1. Penentuan Industri & Spesifikasi Proses Bisnis

### 1.1 Pemilihan Industri (Non-Konvensional / Berbeda dari Perkuliahan)
Berbeda dari studi kasus umum perkuliahan (seperti transaksi kasir ritel/POS, pesanan e-commerce, mutasi perbankan, rekam medis rumah sakit, maupun nilai akademik mahasiswa), rancangan ini berfokus pada **Industri Energi Baru Terbarukan (EBT) — Operasi & Pemeliharaan Pembangkit Listrik Tenaga Surya (PLTS) Skala Utilitas**.

Industri ini tidak bertumpu pada transaksi jual-beli pelanggan, melainkan pada **telemetri perangkat keras lapangan (IoT)** dan **parameter atmosferik/meteorologi** untuk menjaga keandalan produksi listrik bersih.

### 1.2 Spesifikasi Proses Bisnis
Terdapat tiga proses bisnis utama yang didukung oleh Data Warehouse ini:
1. **Evaluasi Efisiensi Konversi Energi (*Performance Ratio* / PR):**  
   Membandingkan energi listrik AC aktual yang diproduksi setiap unit inverter terhadap energi teoritis yang seharusnya dihasilkan berdasarkan intensitas radiasi matahari (*Global Horizontal Irradiance*), luas permukaan array panel surya, dan efisiensi nominal modul.
2. **Deteksi Dini Penurunan Daya (*Thermal Derating & Fault Monitoring*):**  
   Mengidentifikasi unit inverter yang mengalami penurunan kinerja (PR < 78% atau terjadi durasi gangguan/*fault*) akibat pemanasan berlebih pada suhu modul PV maupun gangguan tegangan jaringan (*grid overvoltage*).
3. **Pelaporan Pengurangan Emisi Karbon (*ESG Carbon Offset Reporting*):**  
   Menghitung kontribusi pengurangan emisi gas rumah kaca ($\text{kg CO}_2\text{e}$ dan $\text{Ton CO}_2\text{e}$) harian per lokasi pembangkit berdasarkan faktor emisi jaringan listrik regional setempat.

---

## 2. Arsitektur Sumber Data (100% NON-OLTP)

Seluruh data masukan pada pipeline ini **tidak berasal dari basis data transaksional OLTP** (tidak ada tabel `orders`, `customers`, `invoices`, ataupun RDBMS operasional):

| No | Sumber Data | Jenis & Format | Karakteristik Non-OLTP |
|---|---|---|---|
| 1 | **Log Telemetri Sensor IoT Inverter** | *Machine Log Stream* (`NDJSON` / JSON Lines) | Data deret waktu (*time-series*) semi-terstruktur dari sensor inverter (`ac_power_kw`, `dc_voltage_v`, `module_temp_c`, `status_code`, `fault_minutes`). Mengandung potensi duplikasi paket dan nilai sensor `null`. |
| 2 | **Open-Meteo Solar Radiation & Weather API** | *Public REST API* (`JSON`) | Data meteorologi eksternal per jam (`shortwave_radiation` dalam $\text{W/m}^2$, `temperature_2m`, dan `cloud_cover`) berdasarkan koordinat lintang/bujur tiap lokasi PLTS. |
| 3 | **Dataset Referensi Teknis & Faktor Emisi** | *Static Open Reference* (`CSV`) | Metadata kapasitas terpasang, luas array ($\text{m}^2$), efisiensi panel, serta faktor emisi karbon jaringan listrik ($\text{kg CO}_2\text{e/kWh}$). |

---

## 3. Desain Data Warehouse (Kimball Star Schema)

### 3.1 Deklarasi *Grain*
*Grain* pada tabel fakta `fact_energi_harian` adalah **satu baris merepresentasikan ringkasan performa harian satu unit inverter pada satu tanggal operasional tertentu**.

### 3.2 Diagram Skema Bintang (*Star Schema*)

```mermaid
erDiagram
    dim_waktu ||--o{ fact_energi_harian : "date_key"
    dim_lokasi_plts ||--o{ fact_energi_harian : "lokasi_key"
    dim_inverter ||--o{ fact_energi_harian : "inverter_key"
    dim_kondisi_cuaca ||--o{ fact_energi_harian : "cuaca_key"

    dim_waktu {
        int date_key PK
        text tanggal
        int tahun
        int kuartal
        int bulan
        text nama_bulan
        int is_akhir_pekan
        text musim_indonesia
    }

    dim_lokasi_plts {
        int lokasi_key PK
        text kode_site
        text nama_site
        text provinsi
        real kapasitas_total_mwp
        real faktor_emisi_grid
    }

    dim_inverter {
        int inverter_key PK
        text inverter_id
        text blok_array
        text merek_inverter
        real kapasitas_kw
        real luas_array_m2
        real efisiensi_panel
    }

    dim_kondisi_cuaca {
        int cuaca_key PK
        text kode_kondisi
        text kategori_iradiasi
        text kategori_awan
        text kategori_suhu_udara
    }

    fact_energi_harian {
        int energi_key PK
        int date_key FK
        int lokasi_key FK
        int inverter_key FK
        int cuaca_key FK
        real energi_aktual_kwh
        real energi_teoritis_kwh
        real performance_ratio_pct
        real iradiasi_avg_wm2
        real suhu_modul_avg_c
        int durasi_fault_menit
        real estimasi_carbon_offset_kg
        text status_kesehatan
    }
```

### 3.3 Lapisan Analitik (*OLAP Views*)
1. `vw_performa_site_bulanan`: Agregasi total produksi listrik aktual vs teoritis, rata-rata *Performance Ratio* (%), total durasi gangguan, dan total pengurangan emisi karbon ($\text{Ton CO}_2\text{e}$) per lokasi PLTS per bulan.
2. `vw_deteksi_anomali_inverter`: Penyaringan otomatis inverter dengan `performance_ratio_pct < 75%` atau `durasi_fault_menit > 0` untuk memprioritaskan tim pemeliharaan lapangan.

---

## 4. Pipeline ETL Python & Otomatisasi GitHub Actions

### 4.1 Alur Pipeline Python (`src/`)
- **Extract (`src/extract.py`):** Membaca file referensi CSV, mem-parsing log telemetri IoT NDJSON per baris, serta memanggil **Open-Meteo Public API** secara *live* untuk koordinat PLTS Cirata, Likupang, dan Karangasem (dilengkapi mekanisme *fallback* JSON jika lingkungan eksekusi sedang *offline*).
- **Transform (`src/transform.py`):**
  1. Melakukan deduplikasi paket telemetri berdasarkan kunci komposit `(timestamp, inverter_id)`.
  2. Melakukan imputasi nilai suhu modul yang `null` menggunakan suhu udara API ditambah offset termal $15^\circ\text{C}$.
  3. Menghitung energi aktual, energi teoritis berdasarkan iradiasi matahari, *Performance Ratio* (%), *Carbon Offset*, serta klasifikasi status kesehatan (`OPTIMAL`, `PERINGATAN - DERATING`, `KRITIS - FAULT`).
- **Load (`src/load.py`):** Menjalankan DDL Star Schema SQLite (`warehouse/dwh_plts.db`) secara *idempotent* (*upsert* `ON CONFLICT DO UPDATE`), mengekspor seluruh tabel ke format CSV (`warehouse/exports/`), dan menyusun laporan eksekutif otomatis (`reports/laporan_eksekutif_dwh.md`).

### 4.2 Otomatisasi melalui GitHub Actions (`.github/workflows/dwh_etl_automation.yml`)
Workflow CI/CD dikonfigurasi untuk berjalan secara otomatis melalui dua pemicu utama:
- **Terjadwal (*Cron Schedule*):** `0 1 * * *` (setiap hari pukul 08:00 WIB) untuk menarik data cuaca & telemetri terbaru.
- **Manual & Push:** `workflow_dispatch` dan `push` ke branch `main`.

Tahapan yang dieksekusi otomatis oleh runner Ubuntu di GitHub Actions:
1. Menjalankan *unit & integration tests* (`python -m unittest discover -s tests -v`).
2. Menjalankan pipeline ETL lengkap (`python -m src.main`).
3. Memvalidasi integritas Data Warehouse (memastikan baris fakta terisi dan tidak ada nilai `NULL` pada KPI).
4. Mengunggah *database* SQLite, ekspor CSV, dan laporan OLAP sebagai *workflow artifact*, serta melakukan *auto-commit* pembaruan laporan ke repositori.

---

## 5. Bukti Hasil Eksekusi & Analisis OLAP

Dari hasil eksekusi pipeline pada data operasional tanggal 28–29 November 2026:
- **Pembersihan Data:** 49 baris log IoT berhasil diekstrak; 1 paket duplikat pada `INV-CRT-A1` dibersihkan dan 1 sensor suhu modul `null` pada `INV-CRT-A2` berhasil diimputasi.
- **Pengayaan API Cuaca:** Open-Meteo API mengembalikan 96 jam data radiasi matahari & cuaca untuk masing-masing dari 3 lokasi PLTS.
- **Temuan Bisnis (OLAP View):**
  - `PLTS Karangasem Bali Timur (BALI-03)` mencatat produksi tertinggi sebesar **6.163,50 kWh** dengan *carbon offset* **5,054 Ton $\text{CO}_2\text{e}$**.
  - `vw_deteksi_anomali_inverter` berhasil mendeteksi anomali pada **INV-LKP-B2 (PLTS Likupang)** tanggal `2026-11-28` dengan `PR = 71,05%` dan total gangguan **45 menit** (`DERATING_THERMAL` & `GRID_OVERVOLTAGE`), berstatus `KRITIS - FAULT`.
