# Panduan Replikasi (untuk Penilai)

**Proyek:** Enterprise Data System untuk Integrasi Data Operasional, Suara Pelanggan, dan Laporan DOT
**Penulis:** Ignasius Dhimas Panji Utomo, NIM 24.K1.0030

Panduan ini membuat penilai dapat menjalankan ulang proyek dan memperoleh **hasil yang sama** dengan yang dilaporkan.
Perkiraan waktu: sekitar 10 sampai 20 menit (pemasangan paket beberapa menit; satu run pipeline sekitar 1,5 menit).

## 1. Prasyarat

| Kebutuhan | Keterangan |
|---|---|
| Python | 3.11 atau 3.12 (diuji penuh pada 3.11.9 di Windows) |
| PostgreSQL | Terpasang dan berjalan; pengguna `postgres` dengan password yang diketahui |
| Ruang disk | Sekitar 1 GB (flights.csv sekitar 565 MiB) |
| Internet | Untuk memasang paket Python dan mengunduh dataset |

## 2. Langkah

Semua perintah dijalankan di **Windows PowerShell** dari dalam folder proyek (folder yang berisi `src`, `sql`, `dashboard`).

**2.1 Siapkan dataset.** Ikuti `DATASET.md`: letakkan lima file di `data/raw/` (airlines.csv, airports.csv, flights.csv, database.sqlite, 2015AprilATCR_0.pdf). Opsional: periksa checksum.

**2.2 Buat database kosong bernama `eds`.** Lewat pgAdmin (Query Tool): `CREATE DATABASE eds;` atau lewat psql: `psql -U postgres -c "CREATE DATABASE eds;"`.

**2.3 Buat virtual environment dan pasang paket.**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # jika diblokir: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python --version                    # prompt harus berawalan (.venv)
```

Python 3.12:

```powershell
pip install -r requirements.lock.txt
```

Python 3.11:

```powershell
pip install pandas==3.1.1 "numpy<2.5" "scipy<1.18" SQLAlchemy==2.1.9 psycopg2-binary==2.9.13 pdfplumber==0.11.11 streamlit==1.67.0 plotly==7.2.0
```

**2.4 Atur konfigurasi.**

```powershell
copy .env.example .env
notepad .env
```

Ubah tiga hal: `POSTGRES_PASSWORD` (password PostgreSQL Anda), `EDS_ETL_PASSWORD` dan `EDS_READER_PASSWORD` (isi dua password baru yang berbeda satu sama lain, huruf dan angka saja, minimal 12 karakter). Jika dataset tidak diletakkan di `data/raw`, hapus tanda `#` pada baris `EDS_RAW_DIR` dan isi dengan folder dataset. Biarkan `EDS_DOT_SOURCE=auto`.

**2.5 Jalankan.**

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m eds.profile               # memeriksa lima file sumber
python -m eds.pipeline all          # membuat role dan skema, ETL, rekonsiliasi, data quality
python -m eds.analysis              # korelasi Spearman
python -m eds.verify                # verifikasi independen dari file mentah
python -m streamlit run dashboard/app.py
```

`$env:PYTHONPATH` hanya berlaku di jendela PowerShell yang sama. Dashboard terbuka di `http://localhost:8501`.

**2.6 (Opsional) Pengujian otomatis.**

```powershell
pip install pytest==9.2.0 reportlab==5.1.2 pgserver==0.1.4
python -m pytest tests -q
```

Hasil yang benar: `30 passed` (sekitar 2 sampai 5 menit). Uji memakai PostgreSQL sementara sehingga tidak menyentuh database `eds`.

## 3. Hasil yang Diharapkan

| Perintah | Hasil yang benar |
|---|---|
| `eds.profile` | 14 maskapai; 322 bandara; flights.csv 5.819.079 baris dengan Februari 2015 = **429.191**; 14.485 tweet (tidak ada duplikat); rentang tweet 2015-02-16 sampai 2015-02-24; Tabel 9 dan Tabel 3 dan 6 lolos validasi; `SIAP dijalankan` |
| `eds.pipeline all` | Selesai tanpa galat (sekitar 1 sampai 1,5 menit); `56/56 perbandingan dalam toleransi`; **25 aturan data quality: 22 PASS, 1 FAIL, 2 INFO**; metode DOT: pdf |
| `eds.analysis` | Gabungan, minimal 30 tweet per hari: **n 42, rho 0,418, p 0,006**, selang 95% 0,092 sampai 0,669; dalam-maskapai pembatalan rho 0,451 |
| `eds.verify` | Semua selisih 0; **HASIL VERIFIKASI: SEMUA IDENTIK**; Spearman rho 0,4179, p 0,0059, n 42 |
| Folder `output/` | Tujuh berkas CSV: airline_day, complaints_vs_tweets, correlation_results, dataset_manifest, dq_report, recon_dot, verification_report |

**Catatan penting:** satu aturan berstatus **FAIL (C-X-01, cakupan tweet harian 77,78%)** adalah temuan kualitas data yang **diharapkan** pada data sumber (tweet American baru ada mulai 22 Februari), bukan galat program. Berkas hasil dari run penulis tersedia di folder `hasil_acuan/` sebagai pembanding.

## 4. Memastikan Dataset Sama

Bandingkan SHA-256 dengan tabel di `DATASET.md`:

```powershell
Get-FileHash -Algorithm SHA256 data\raw\flights.csv
```

Checksum lima file juga dicetak pada awal `eds.pipeline all` dan tersimpan di `output/dataset_manifest.csv`.

## 5. Masalah Umum

| Gejala | Penyebab dan solusi |
|---|---|
| `No module named 'eds'` | Perintah dijalankan di luar folder proyek, atau `$env:PYTHONPATH` belum diatur (langkah 2.5) |
| `password authentication failed for user postgres` | `POSTGRES_PASSWORD` di `.env` tidak sama dengan password PostgreSQL |
| `database "eds" does not exist` | Database belum dibuat (langkah 2.2) |
| `connection refused` | Layanan PostgreSQL belum berjalan, atau port bukan 5432 (ubah `POSTGRES_PORT`) |
| `File sumber tidak ditemukan` | File belum di `data/raw` atau nama berbeda; jalankan `python -m eds.profile` |
| `No matching distribution found for numpy==2.5.5` | Python 3.11 memakai `requirements.lock.txt`; gunakan perintah pip untuk Python 3.11 (langkah 2.3) |
| `Activate.ps1` tidak dikenali | `.venv` belum dibuat, atau tulis `.\.venv\Scripts\Activate.ps1` |
| `No module named streamlit` atau `pandas` | Virtual environment belum aktif atau paket belum terpasang |
| Dashboard menampilkan pesan galat merah | Pipeline belum dijalankan, atau password `EDS_READER_PASSWORD` berubah (jalankan ulang `python -m eds.pipeline all`) |
| Ekstraksi PDF dilaporkan gagal | Pipeline otomatis memakai transkripsi cadangan hanya untuk tabel yang gagal; hasil tetap dapat dibandingkan |

## 6. Isi Paket

| Path | Isi |
|---|---|
| `README.md` | Ikhtisar dan panduan lengkap |
| `PANDUAN_REPLIKASI.md`, `DATASET.md` | Panduan ini dan rincian dataset |
| `src/eds/` | Kode ETL, data quality, analisis, verifikasi |
| `sql/` | DDL skema, view, hak akses |
| `dashboard/app.py` | Dashboard Streamlit |
| `tests/` | 30 uji otomatis |
| `docs/` | Arsitektur, kamus data, tata kelola |
| `hasil_acuan/` | Keluaran run penulis sebagai pembanding |
| `data/raw/` | Kosong; letakkan dataset di sini |

## 7. Catatan

- File `.env` (berisi password) **tidak disertakan**; gunakan `.env.example`.
- Jalur Docker (`docker-compose.yml`) disertakan tetapi **belum diuji**; gunakan jalur Python dan PostgreSQL lokal di atas.
- Dataset tidak disertakan karena ukuran dan lisensi; sumber dan checksum ada di `DATASET.md`.
