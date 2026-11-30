-- ============================================================================
-- DATA WAREHOUSE SCHEMA: OPERASI & TELEMETRI PLTS SKALA UTILITAS
-- Arsitektur: Kimball Star Schema (4 Dimension Tables, 1 Fact Table, 2 OLAP Views)
-- ============================================================================

PRAGMA foreign_keys = ON;

-- 1. Dimensi Waktu
CREATE TABLE IF NOT EXISTS dim_waktu (
    date_key        INTEGER PRIMARY KEY, -- Format YYYYMMDD, misal 20261130
    tanggal         TEXT NOT NULL UNIQUE,
    tahun           INTEGER NOT NULL,
    kuartal         INTEGER NOT NULL,
    bulan           INTEGER NOT NULL,
    nama_bulan      TEXT NOT NULL,
    hari            INTEGER NOT NULL,
    nama_hari       TEXT NOT NULL,
    is_akhir_pekan  INTEGER NOT NULL CHECK (is_akhir_pekan IN (0, 1)),
    musim_indonesia TEXT NOT NULL CHECK (musim_indonesia IN ('Kemarau', 'Peralihan', 'Penghujan'))
);

-- 2. Dimensi Lokasi Site PLTS
CREATE TABLE IF NOT EXISTS dim_lokasi_plts (
    lokasi_key          INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_site           TEXT NOT NULL UNIQUE,
    nama_site           TEXT NOT NULL,
    provinsi            TEXT NOT NULL,
    latitude            REAL NOT NULL,
    longitude           REAL NOT NULL,
    kapasitas_total_mwp REAL NOT NULL,
    faktor_emisi_grid   REAL NOT NULL -- kg CO2e per kWh
);

-- 3. Dimensi Inverter & Array Panel
CREATE TABLE IF NOT EXISTS dim_inverter (
    inverter_key    INTEGER PRIMARY KEY AUTOINCREMENT,
    inverter_id     TEXT NOT NULL UNIQUE,
    kode_site       TEXT NOT NULL,
    blok_array      TEXT NOT NULL,
    merek_inverter  TEXT NOT NULL,
    kapasitas_kw    REAL NOT NULL,
    tipe_panel      TEXT NOT NULL,
    luas_array_m2   REAL NOT NULL,
    efisiensi_panel REAL NOT NULL -- rasio 0.0 - 1.0 (misal 0.215 = 21.5%)
);

-- 4. Dimensi Kondisi Cuaca & Iradiasi
CREATE TABLE IF NOT EXISTS dim_kondisi_cuaca (
    cuaca_key           INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_kondisi        TEXT NOT NULL UNIQUE,
    kategori_iradiasi   TEXT NOT NULL, -- Rendah / Sedang / Tinggi / Optimal
    kategori_awan       TEXT NOT NULL, -- Cerah / Berawan Sebagian / Mendung
    kategori_suhu_udara TEXT NOT NULL  -- Sejuk / Normal / Panas Ekstrem
);

-- 5. Tabel Fakta: Fakta Performa Energi Harian PLTS
-- Grain: 1 baris = 1 inverter pada 1 tanggal tertentu
CREATE TABLE IF NOT EXISTS fact_energi_harian (
    energi_key              INTEGER PRIMARY KEY AUTOINCREMENT,
    date_key                INTEGER NOT NULL,
    lokasi_key              INTEGER NOT NULL,
    inverter_key            INTEGER NOT NULL,
    cuaca_key               INTEGER NOT NULL,
    energi_aktual_kwh       REAL NOT NULL,
    energi_teoritis_kwh     REAL NOT NULL,
    performance_ratio_pct   REAL NOT NULL,
    iradiasi_avg_wm2        REAL NOT NULL,
    suhu_udara_avg_c        REAL NOT NULL,
    suhu_modul_avg_c        REAL NOT NULL,
    tutupan_awan_avg_pct    REAL NOT NULL,
    durasi_fault_menit      INTEGER NOT NULL DEFAULT 0,
    estimasi_carbon_offset_kg REAL NOT NULL,
    status_kesehatan        TEXT NOT NULL,
    loaded_at_utc           TEXT NOT NULL,
    FOREIGN KEY (date_key) REFERENCES dim_waktu(date_key),
    FOREIGN KEY (lokasi_key) REFERENCES dim_lokasi_plts(lokasi_key),
    FOREIGN KEY (inverter_key) REFERENCES dim_inverter(inverter_key),
    FOREIGN KEY (cuaca_key) REFERENCES dim_kondisi_cuaca(cuaca_key),
    UNIQUE (date_key, inverter_key)
);

-- Indeks untuk mempercepat query analitik OLAP
CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_energi_harian(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_lokasi ON fact_energi_harian(lokasi_key);
CREATE INDEX IF NOT EXISTS idx_fact_inverter ON fact_energi_harian(inverter_key);

-- ============================================================================
-- ANALYTICAL VIEWS (OLAP LAYER)
-- ============================================================================

-- View 1: Ringkasan Performa & Carbon Offset per Site PLTS per Bulan
CREATE VIEW IF NOT EXISTS vw_performa_site_bulanan AS
SELECT
    w.tahun,
    w.bulan,
    w.nama_bulan,
    l.kode_site,
    l.nama_site,
    l.provinsi,
    COUNT(DISTINCT f.inverter_key) AS jumlah_inverter_aktif,
    ROUND(SUM(f.energi_aktual_kwh), 2) AS total_energi_aktual_kwh,
    ROUND(SUM(f.energi_teoritis_kwh), 2) AS total_energi_teoritis_kwh,
    ROUND(AVG(f.performance_ratio_pct), 2) AS rata_rata_pr_pct,
    ROUND(SUM(f.estimasi_carbon_offset_kg) / 1000.0, 3) AS total_carbon_offset_ton,
    SUM(f.durasi_fault_menit) AS total_fault_menit
FROM fact_energi_harian f
JOIN dim_waktu w ON f.date_key = w.date_key
JOIN dim_lokasi_plts l ON f.lokasi_key = l.lokasi_key
GROUP BY w.tahun, w.bulan, w.nama_bulan, l.kode_site, l.nama_site, l.provinsi;

-- View 2: Deteksi Anomali Inverter (PR < 75% atau mengalami fault)
CREATE VIEW IF NOT EXISTS vw_deteksi_anomali_inverter AS
SELECT
    w.tanggal,
    l.nama_site,
    i.inverter_id,
    i.blok_array,
    c.kategori_iradiasi,
    c.kategori_awan,
    f.energi_aktual_kwh,
    f.energi_teoritis_kwh,
    f.performance_ratio_pct,
    f.suhu_modul_avg_c,
    f.durasi_fault_menit,
    f.status_kesehatan
FROM fact_energi_harian f
JOIN dim_waktu w ON f.date_key = w.date_key
JOIN dim_lokasi_plts l ON f.lokasi_key = l.lokasi_key
JOIN dim_inverter i ON f.inverter_key = i.inverter_key
JOIN dim_kondisi_cuaca c ON f.cuaca_key = c.cuaca_key
WHERE f.performance_ratio_pct < 75.0 OR f.durasi_fault_menit > 0
ORDER BY w.tanggal DESC, f.performance_ratio_pct ASC;
