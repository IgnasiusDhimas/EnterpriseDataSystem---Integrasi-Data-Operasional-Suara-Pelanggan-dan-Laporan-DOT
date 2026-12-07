# EDS Maskapai: Integrasi Data Operasional, Suara Pelanggan, dan Laporan DOT

Prototipe **Enterprise Data System** (tugas akhir mata kuliah EDS) oleh Ignasius Dhimas Panji Utomo (24.K1.0030).

**Pertanyaan bisnis:** pada pekan ketiga Februari 2015, apakah kombinasi maskapai dan hari dengan gangguan operasional
tinggi (terlambat/dibatalkan) juga punya porsi tweet negatif bertema *Late Flight* / *Cancelled Flight* yang tinggi?

```
flights.csv (CSV)      --> extract --> stg.flights  --+
database.sqlite (tweet) --> extract --> stg.tweets   --+--> transform + data quality --> dw (skema bintang) --> dashboard
2015AprilATCR_0.pdf     --> extract --> stg.dot_*    --+                                   + rekonsiliasi DOT
```

## 1. Isi repositori

| Path | Fungsi |
|---|---|
| `src/eds/` | Kode ETL: `extract.py`, `pdf_dot.py`, `transform.py`, `load.py`, `quality.py`, `pipeline.py`, `profile.py` |
| `sql/` | DDL skema, view analitik, hak akses (`01_schema.sql`, `02_views.sql`, `03_grants.sql`) |
| `dashboard/app.py` | Dashboard Streamlit (5 halaman) |
| `tests/` | 30 uji otomatis (data sintetis + PostgreSQL sungguhan + regresi dari run data asli) |
| `docs/` | Kamus data, arsitektur, tata kelola & data quality |
| `docker-compose.yml`, `Dockerfile` | Menjalankan seluruh sistem dengan Docker |
| `requirements.lock.txt` | Versi dependensi dikunci agar hasil identik |

## 2. Sumber data (5 file)

Letakkan di `data/raw/` dengan nama persis seperti berikut (file tidak disertakan karena ukuran dan lisensi).

| File | Asal | Lisensi |
|---|---|---|
| `flights.csv`, `airlines.csv`, `airports.csv` | Kaggle: 2015 Flight Delays and Cancellations (DOT/BTS) <https://www.kaggle.com/datasets/usdot/flight-delays> | CC0 |
| `database.sqlite` | Kaggle: Twitter US Airline Sentiment (CrowdFlower) <https://www.kaggle.com/datasets/crowdflower/twitter-airline-sentiment> | CC BY-NC-SA 4.0 (atribusi, non-komersial) |
| `2015AprilATCR_0.pdf` | DOT, Air Travel Consumer Report April 2015 <https://www.transportation.gov/sites/dot.gov/files/docs/2015AprilATCR_0.pdf> | dokumen publikasi DOT |

Checksum SHA-256 file yang kamu pakai dicatat otomatis di `ops.dataset_manifest` dan `output/dataset_manifest.csv`
setiap pipeline dijalankan. Cantumkan checksum itu saat mengumpulkan agar dosen dapat memastikan data yang sama.

## 3. Menjalankan dengan Docker (disarankan)

Prasyarat: Docker Desktop.

```powershell
copy .env.example .env                    # ubah kata sandi bila perlu
# letakkan 5 file di data\raw\
docker compose up -d db                   # PostgreSQL 16
docker compose run --rm profile           # (opsional) cek struktur file sumber
docker compose run --rm etl               # bootstrap + ETL + data quality (beberapa menit)
docker compose up dashboard               # buka http://localhost:8501
```

Hasil CSV ada di `output/`, log di `logs/`.

## 4. Menjalankan tanpa Docker (Windows PowerShell)

**Prasyarat**
- **Python 3.12** (versi yang diuji penuh; memakai `requirements.lock.txt`) **atau Python 3.11** (memakai
  `requirements.py311.txt`, numpy 2.4 dan scipy 1.17; seluruh uji otomatis juga lulus dengan versi ini). Numpy 2.5 dan scipy 1.18
  pada `requirements.lock.txt` mensyaratkan Python 3.12.
- **PostgreSQL 16** yang sedang berjalan dan database kosong bernama `eds` (buat lewat pgAdmin > Query Tool: `CREATE DATABASE eds;`).

**Langkah** (semua perintah dijalankan DARI DALAM folder proyek, yaitu folder yang berisi `src`, `sql`, `dashboard`):

```powershell
cd C:\Users\LENOVO\Documents\PakMarlon\enterprisedatasystem\UAS\eds-airline   # sesuaikan dengan lokasi ekstrak zip
python -m venv .venv                  # Python 3.12: py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1          # jika diblokir: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python --version                      # 3.12.x atau 3.11.x; prompt harus berawalan (.venv)
pip install -r requirements.lock.txt  # bila Python 3.11: pip install -r requirements.py311.txt
copy .env.example .env
notepad .env                          # isi POSTGRES_PASSWORD dan EDS_RAW_DIR (lihat di bawah)
$env:PYTHONPATH = "$PWD\src"
python -m eds.profile                 # cek struktur 5 file
python -m eds.pipeline all            # bootstrap + ETL + data quality
python -m streamlit run dashboard/app.py
```

Isi `.env` yang penting (tiga baris ini saja yang perlu diubah; tanpa tanda `#` di depan):

```dotenv
POSTGRES_PASSWORD=password_postgres_yang_kamu_buat_saat_instalasi
EDS_RAW_DIR=C:\Users\LENOVO\Documents\PakMarlon\enterprisedatasystem\UAS\Dataset
EDS_DOT_SOURCE=auto
```

`EDS_RAW_DIR` boleh langsung menunjuk ke folder dataset-mu (tidak perlu menyalin file). `EDS_DOT_SOURCE` hanya boleh
`auto`, `pdf`, atau `manual`; jangan diisi path.
`$env:PYTHONPATH` hanya berlaku di jendela PowerShell yang sama, jadi atur ulang bila membuka jendela baru.

Perintah: `bootstrap` (buat role/skema/view/hak akses), `run` (hanya ETL), `all` (keduanya, default).
Setiap run melakukan *full refresh* (staging dan DW dikosongkan lalu dimuat ulang), sehingga hasilnya deterministik.

## 5. Yang dilakukan pipeline

1. Manifest dataset (SHA-256, ukuran, jumlah baris).
2. `flights.csv` dibaca per bagian (250 ribu baris); hanya Februari 2015 yang dimuat ke staging (jumlah baris total sumber tetap dicatat).
3. Tweet dibaca dari SQLite; kolom `name` (nama pengguna) dibuang sebelum masuk staging. Waktu dinormalisasi ke tanggal
   zona `America/Los_Angeles`, maskapai dipetakan ke kode IATA, duplikat `tweet_id` dibuang, alasan keluhan ditandai
   bertema delay/cancel.
4. Tabel 9 (Causes of Delay), Tabel 3 dan Tabel 6 (keluhan) diekstrak dari PDF dan divalidasi silang
   (jumlah antar maskapai = total, komponen = total, total keluhan Tabel 3 = Tabel 6). Bila validasi gagal, mode `auto`
   memakai transkripsi verbatim cadangan (`src/eds/reference/dot_feb2015_verbatim.txt`) dan mencatatnya di log serta di
   hasil data quality (`I-DOT-05`).
5. Dimensi dan fakta dibangun (skema bintang), lalu direkonsiliasi dengan angka DOT.
6. 25 aturan data quality (lima dimensi) dijalankan dan disimpan di `ops.dq_result`. Aturan `C-X-01` memeriksa cakupan tweet:
   maskapai-hari dengan kurang dari 30 tweet (`EDS_MIN_DAILY_TWEETS`) membuat porsi keluhan tidak andal.
7. Korelasi Spearman dihitung ulang dan ditulis ke `output/correlation_results.csv` (juga: `python -m eds.analysis`).
   Selang kepercayaan memakai bootstrap dengan seed tetap, sehingga angkanya identik di setiap run.

**Status FAIL pada data quality adalah temuan, bukan kegagalan pipeline.** Pipeline hanya berhenti (error jelas) bila file
sumber hilang atau strukturnya tidak sesuai.

## 6a. Verifikasi independen hasil (setelah pipeline dijalankan)

```powershell
python -m eds.verify
```

Skrip ini menghitung ulang jumlah penerbangan, terlambat, dibatalkan, dan jumlah tweet (total, negatif, bertema delay/cancel)
untuk setiap maskapai-hari langsung dari file mentah memakai jalur kode berbeda (pandas, bukan SQL pipeline), lalu
membandingkannya dengan `dw.v_airline_day` serta korelasi utama dengan `eds.analysis`. Hasil yang benar:
`HASIL VERIFIKASI: SEMUA IDENTIK`; laporan di `output/verification_report.csv`.
Pemeriksaan eksternal: `output/recon_dot.csv` membandingkan pipeline dengan Tabel 9 laporan resmi DOT.

## 6. Pengujian otomatis

Uji berjalan di PostgreSQL 16 **sementara** (paket `pgserver`), terpisah dari database `eds` milikmu, jadi tidak
menyentuh data aslimu. `PYTHONPATH` tidak perlu diatur.

Windows PowerShell (virtual environment aktif):

```powershell
pip install pytest==9.2.0 reportlab==5.1.2 pgserver==0.1.4
python -m pytest tests -q
```

Linux/macOS: `pip install -r requirements-dev.txt` lalu `python -m pytest tests -q`.
Hasil yang benar: `30 passed` (butuh sekitar 2 sampai 5 menit).
Catatan: `requirements-dev.txt` memuat `requirements.txt` yang mengunci scipy untuk Python 3.12; pada Python 3.11 pasang
tiga paket di atas saja.

Uji meliputi: parser PDF (termasuk validasi bahwa transkripsi cadangan konsisten dengan total DOT 429.191 penerbangan),
transformasi tweet (zona waktu, dedup, pemetaan), ETL end-to-end, deteksi temuan data quality, rekonsiliasi (termasuk PDF
yang sengaja diubah), hak akses (role `eds_reader` tidak boleh membaca `stg` atau menulis), idempotensi run ulang,
dan render semua halaman dashboard.

## 7. Catatan penting dan batasan (baca sebelum mengumpulkan)

- **Status pengujian jujur.** Kode diuji dengan **data sintetis** yang meniru struktur lima file, pada PostgreSQL 16 sungguhan.
  Aku **belum menjalankannya pada file aslimu** (file itu ada di komputermu, bukan di lingkungan kerjaku). Jalankan
  `python -m eds.profile` dulu; skrip itu melaporkan kolom yang hilang, rentang tanggal tweet, dan apakah PDF berhasil
  diekstrak. Penyesuaian kecil pada run pertama mungkin diperlukan.
- **Docker belum diuji** di lingkungan pembuatan (tidak ada Docker di sana). Jalur tanpa Docker sudah diuji.
- **Ekstraksi PDF.** Parser divalidasi pada PDF sintetis dan pada transkripsi verbatim, bukan pada PDF asli. Jika `eds.profile`
  menyatakan ekstraksi gagal validasi, pipeline tetap berjalan memakai transkripsi cadangan; sebutkan itu di laporan.
- **Perbedaan terhadap proposal:** fakta DOT dipecah menjadi dua tabel (`fact_dot_operations` dan `fact_dot_complaints`),
  ditambah `dim_airport` dan `fact_flight_origin_daily` agar `airports.csv` dipakai; indikator akurasi memakai jumlah dan
  persentase persis seperti definisi DOT (bukan toleransi 1 poin), karena sumbernya sama-sama BTS.
- **Definisi DOT.** Tepat waktu = tiba kurang dari 15 menit setelah jadwal; penerbangan dibatalkan/dialihkan bukan tepat waktu;
  penyebut = seluruh penerbangan terjadwal. Pipeline memakai definisi yang sama.
- **Hasil analisis.** Laporkan angka dari `output/correlation_results.csv`, bukan dari ingatan. Jumlah pengamatan kecil
  (maksimal 54 maskapai-hari; 42 setelah ambang 30 tweet), cakupan tweet per hari tidak merata (American hampir tidak punya
  tweet 16-21 Februari; 16 dan 24 Februari hari parsial), tweet bukan sampel representatif, dan korelasi bukan sebab-akibat.
- Hawaiian Airlines hanya ada di Tabel 6 (keluhan sudah termasuk dalam baris "Other U.S. Airlines" Tabel 3), sehingga
  tidak dijumlahkan dengan baris lain.

## 8. Pemecahan masalah

| Gejala | Penyebab / solusi |
|---|---|
| `File sumber tidak ditemukan` | Nama atau lokasi file salah; periksa `EDS_RAW_DIR` dan nama file persis |
| `kolom ... tidak ditemukan` | Struktur file berbeda; jalankan `python -m eds.profile` dan lihat kolom yang dilaporkan |
| `No module named 'eds'` | Perintah dijalankan di luar folder proyek, atau `$env:PYTHONPATH` belum diatur (lihat langkah di atas) |
| `streamlit` / `pandas` tidak dikenal | Virtual environment belum aktif atau `pip install -r requirements.lock.txt` belum dijalankan |
| `No matching distribution found for numpy==2.5.5` | Python 3.11: pakai `requirements.py311.txt` (atau pasang Python 3.12) |
| `Activate.ps1` tidak ditemukan | `.venv` belum dibuat (`python -m venv .venv`), atau tulis `.\.venv\Scripts\Activate.ps1` |
| `EDS_DOT_SOURCE harus salah satu dari` | Nilai `EDS_DOT_SOURCE` di `.env` salah; isi `auto` |
| `password authentication failed` | `POSTGRES_PASSWORD` di `.env` tidak sama dengan password PostgreSQL |
| Dashboard menampilkan pesan error merah | ETL belum dijalankan, atau kata sandi `EDS_READER_PASSWORD` berubah (jalankan ulang `bootstrap`) |
| Ekstraksi PDF gagal | Pipeline otomatis memakai cadangan; atau paksa `EDS_DOT_SOURCE=manual` |
