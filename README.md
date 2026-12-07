# EDS Maskapai: Integrasi Data Operasional, Suara Pelanggan, dan Laporan DOT

Prototipe **Enterprise Data System** (Tugas Akhir Mata Kuliah Enterprise Data System)  
**Penulis:** Ignasius Dhimas Panji Utomo (NIM 24.K1.0030)

**Pertanyaan Bisnis:** Pada pekan ketiga Februari 2015, apakah kombinasi maskapai dan hari dengan tingkat gangguan operasional tinggi (keterlambatan/pembatalan) juga memiliki proporsi keluhan negatif di media sosial bertema *Late Flight* / *Cancelled Flight* yang tinggi?

```
flights.csv (CSV)       --> extract --> stg.flights  --+
database.sqlite (tweet) --> extract --> stg.tweets   --+--> transform + data quality --> dw (skema bintang) --> dashboard
2015AprilATCR_0.pdf     --> extract --> stg.dot_*    --+                                   + rekonsiliasi DOT
```

---

## 1. Isi Paket Repositori

| Path | Fungsi |
|---|---|
| `README.md` | Ikhtisar sistem dan panduan penggunaan lengkap |
| `PANDUAN_REPLIKASI.md` | Langkah teknis langkah-demi-langkah bagi penilai untuk mereplikasi hasil |
| `DATASET.md` | Rincian sumber data, ukuran, lisensi, dan nilai *checksum* SHA-256 |
| `src/eds/` | Kode inti ETL, *profiling*, *data quality*, analisis Spearman, dan verifikasi (`extract.py`, `pdf_dot.py`, `transform.py`, `load.py`, `quality.py`, `pipeline.py`, `profile.py`, `analysis.py`, `verify.py`) |
| `sql/` | DDL skema staging/DW/ops, *view* analitik, dan kontrol hak akses (`01_schema.sql`, `02_views.sql`, `03_grants.sql`) |
| `dashboard/app.py` | Aplikasi dashboard interaktif berbasis Streamlit (5 halaman) |
| `tests/` | 30 pengujian otomatis (data sintetis, PostgreSQL sementara, serta uji regresi) |
| `docs/` | Dokumentasi arsitektur, kamus data, dan tata kelola *data quality* |
| `data/raw/` | Direktori kosong tempat meletakkan lima berkas dataset sumber |
| `docker-compose.yml`, `Dockerfile` | Konfigurasi kontainerisasi sistem (disertakan sebagai opsi tambahan, namun belum diuji penuh; disarankan menggunakan jalur Python lokal) |
| `requirements.lock.txt` | Daftar versi dependensi Python yang dikunci untuk menjaga determinisme hasil |

---

## 2. Sumber Data dan Verifikasi Integritas (5 Berkas)
# Dataset
**Link Dataset ZIP** : https://drive.google.com/drive/folders/1AgB6VJjBl5Lu7li9SN6OAalOkkpyjhX5?usp=sharing

Dataset **tidak disertakan** dalam paket karena ukuran (flights.csv sekitar 565 MiB) dan lisensi masing-masing sumber selain daripada itu memang ketika seluruh dataset di zip ukurannya masih sekitar 190 mb, sehingga supaya bisa dikirim ke cyber saya buat link google drive nya. 

Berkas dataset **tidak disertakan** di dalam paket pengiriman karena ukuran totalnya yang besar (`flights.csv` ±565 MiB) serta ketentuan lisensi masing-masing penyedia data. Silakan unduh kelima berkas berikut dan letakkan di dalam folder `data/raw/` dengan nama persis seperti pada tabel di bawah ini (rincian lengkap tersedia di `DATASET.md`):

| Peran | Nama Berkas | Sumber & Tautan | Lisensi | SHA-256 (Acuan Penulis) |
|---|---|---|---|---|
| Fakta operasional | `flights.csv` (592.406.591 B) | Kaggle: *2015 Flight Delays and Cancellations* (DOT/BTS)<br><https://www.kaggle.com/datasets/usdot/flight-delays> | CC0 | `afa4e42188b113dd69427a3fbd00a4b6979c6235c866f963c2899d18a3403a83` |
| Referensi maskapai | `airlines.csv` (359 B) | *Sama dengan di atas* | CC0 | `ec54f453260c2a46fc76d497ab0eb0a4c13724b566fba8a7ce3bb8ad712acca3` |
| Referensi bandara | `airports.csv` (23.867 B) | *Sama dengan di atas* | CC0 | `23c4cea98c318225bd923b2068ead8af089845071f79fd9ea0037ba6a61cd4e2` |
| Suara pelanggan | `database.sqlite` (5.038.080 B) | Kaggle: *Twitter US Airline Sentiment* (CrowdFlower)<br><https://www.kaggle.com/datasets/crowdflower/twitter-airline-sentiment> | CC BY-NC-SA 4.0 | `b457f653d5f109b72dd12734e4a2ce67b16211532a8de810a312f02bf13d82a6` |
| Pembanding resmi | `2015AprilATCR_0.pdf` (938.892 B) | U.S. DOT, *Air Travel Consumer Report* (April 2015)<br><https://www.transportation.gov/sites/dot.gov/files/docs/2015AprilATCR_0.pdf> | Publikasi DOT | `6bf074e864d4ac83c6a4feecc15ec72620e3f0e3a7cf5579976aa2dfef02a775` |

> **Catatan Penting Dataset:** Dari repositori Kaggle *Twitter US Airline Sentiment*, harap gunakan **hanya** `database.sqlite` (14.485 tweet unik) dan **jangan** menggunakan `Tweets.csv` (14.640 baris yang mengandung duplikasi). Nilai *checksum* SHA-256 kelima berkas juga dicatat otomatis pada tabel `ops.dataset_manifest` dan `output/dataset_manifest.csv` setiap kali pipeline dijalankan untuk memastikan keidentikan data.

---

## 3. Panduan Replikasi Sistem (Python & PostgreSQL Lokal)

Proyek ini telah diuji penuh pada lingkungan Windows dengan waktu eksekusi total sekitar 10–20 menit (termasuk instalasi dependensi; satu kali eksekusi penuh *pipeline* memakan waktu sekitar 1–1,5 menit).

### Prasyarat Sistem
* **Python:** Versi 3.11 atau 3.12 (diuji penuh pada Python 3.11.9 di Windows).
* **PostgreSQL:** Terpasang dan berjalan aktif (Port default `5432`) dengan kredensial pengguna `postgres`.
* **Ruang Disk & Koneksi:** Minimal 1 GB ruang kosong dan akses internet untuk mengunduh paket Python.

### Langkah-Langkah Eksekusi

Seluruh perintah di bawah ini dijalankan melalui **Windows PowerShell** dari direktori utama proyek (direktori yang memuat `src`, `sql`, dan `dashboard`):

**1. Persiapan Database**  
Buat database kosong bernama `eds` melalui pgAdmin (*Query Tool*) atau terminal `psql`:
```sql
CREATE DATABASE eds;
```

**2. Pembuatan Virtual Environment dan Instalasi Paket**  
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Jika diblokir kebijakan eksekusi: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python --version                    # Pastikan prompt diawali (.venv)
```
* Jika menggunakan **Python 3.12**:
  ```powershell
  pip install -r requirements.lock.txt
  ```
* Jika menggunakan **Python 3.11**:
  ```powershell
  pip install pandas==3.1.1 "numpy<2.5" "scipy<1.18" SQLAlchemy==2.1.9 psycopg2-binary==2.9.13 pdfplumber==0.11.11 streamlit==1.67.0 plotly==7.2.0
  ```

**3. Konfigurasi Lingkungan (`.env`)**  
```powershell
copy .env.example .env
notepad .env
```
Sesuaikan parameter berikut di dalam berkas `.env` (berkas `.env` asli tidak disertakan demi keamanan kredensial):
* `POSTGRES_PASSWORD`: Isi dengan kata sandi pengguna `postgres` pada instalasi lokal Anda.
* `EDS_ETL_PASSWORD` & `EDS_READER_PASSWORD`: Buat dua kata sandi baru yang berbeda satu sama lain (kombinasi huruf dan angka saja, minimal 12 karakter) untuk memisahkan hak akses tulis ETL dan baca dashboard.
* `EDS_RAW_DIR`: Jika kelima berkas dataset tidak diletakkan di `data/raw/`, hapus tanda pagar (`#`) pada baris ini dan arahkan ke folder tempat dataset disimpan.
* `EDS_DOT_SOURCE`: Biarkan bernilai `auto`.

**4. Eksekusi Pipeline, Analisis, Verifikasi, dan Dashboard**  
```powershell
$env:PYTHONPATH = "$PWD\src"
python -m eds.profile               # Memvalidasi struktur dan kelengkapan 5 berkas sumber
python -m eds.pipeline all          # Membuat role & skema, menjalankan ETL, rekonsiliasi DOT, dan data quality
python -m eds.analysis              # Menghitung korelasi Spearman beserta selang kepercayaan bootstrap
python -m eds.verify                # Memverifikasi hasil DW secara independen dari berkas mentah
python -m streamlit run dashboard/app.py
```
*(Catatan: Variabel `$env:PYTHONPATH` hanya berlaku pada sesi jendela PowerShell yang aktif; jalankan ulang perintah tersebut apabila membuka jendela terminal baru. Dashboard dapat diakses pada `http://localhost:8501`.)*

*(Catatan opsi Docker: Konfigurasi `docker-compose.yml` disertakan di dalam repositori sebagai referensi infrastruktur, namun belum diuji secara menyeluruh sehingga sangat disarankan menggunakan jalur Python dan PostgreSQL lokal di atas.)*

---

## 4. Arsitektur dan Alur Kerja Pipeline

Setiap eksekusi `python -m eds.pipeline all` melakukan pemuatan ulang secara menyeluruh (*full refresh* pada skema `stg` dan `dw`) sehingga menghasilkan keluaran yang deterministik:

1. **Pencatatan Manifest:** Menghitung nilai *hash* SHA-256, ukuran berkas, dan jumlah baris sumber.
2. **Ekstraksi Data Penerbangan:** Membaca `flights.csv` (5.819.079 baris) secara bertahap per 250.000 baris dan memuat hanya data bulan **Februari 2015** (429.191 baris) ke dalam `stg.flights`.
3. **Ekstraksi & Pembersihan Tweet:** Membaca tabel `Tweets` dari `database.sqlite`, menghapus kolom identitas pengguna (`name`) sebelum masuk ke *staging* demi privasi, menormalisasi zona waktu ke `America/Los_Angeles`, memetakan nama maskapai ke kode IATA, menghapus duplikat `tweet_id`, serta mengklasifikasikan keluhan bertema keterlambatan/pembatalan.
4. **Ekstraksi & Validasi Laporan DOT:** Mengekstrak Tabel 9 (*Causes of Delay*), Tabel 3, dan Tabel 6 (keluhan konsumen) dari `2015AprilATCR_0.pdf` disertai validasi silang antar-jumlah. Apabila terjadi kegagalan parsing PDF, mode `auto` akan menggunakan transkripsi verbatim cadangan (`src/eds/reference/dot_feb2015_verbatim.txt`) dan mencatatnya sebagai temuan informasi (`I-DOT-05`).
5. **Pembangunan Data Warehouse & Rekonsiliasi:** Membangun model dimensional (*star schema*) pada skema `dw` serta merekonsiliasi agregat penerbangan terhadap angka resmi DOT.
6. **Evaluasi Kualitas Data (25 Aturan):** Mengevaluasi 5 dimensi kualitas data dan menyimpan hasilnya di `ops.dq_result`. Aturan `C-X-01` memvalidasi kecukupan sampel harian minimal 30 tweet (`EDS_MIN_DAILY_TWEETS`) agar perhitungan proporsi keluhan tetap andal.
7. **Analisis Statistik:** Menghitung korelasi peringkat Spearman dan menyimpannya ke `output/correlation_results.csv` menggunakan *seed* acak tetap untuk selang kepercayaan *bootstrap*.

---

## 5. Hasil yang Diharapkan (Acuan Evaluasi)

Seluruh keluaran hasil eksekusi penulis telah disertakan di dalam folder `hasil_acuan/` sebagai pembanding langsung terhadap berkas yang dihasilkan di folder `output/`:

| Perintah / Keluaran | Hasil yang Diharapkan |
|---|---|
| `eds.profile` | 14 maskapai; 322 bandara; `flights.csv` 5.819.079 baris (Februari 2015 = **429.191** baris); 14.485 tweet unik (rentang 2015-02-16 s.d. 2015-02-24); Tabel 9, 3, dan 6 lolos validasi; status akhir `SIAP dijalankan`. |
| `eds.pipeline all` | Selesai tanpa galat (±1–1,5 menit); `56/56 perbandingan dalam toleransi` pada rekonsiliasi DOT; **25 aturan data quality: 22 PASS, 1 FAIL, 2 INFO**; metode ekstraksi DOT: `pdf`. |
| `eds.analysis` | Sampel gabungan ($\ge 30$ tweet/hari): **$n = 42$, $\rho = 0,418$, $p = 0,006$** (selang kepercayaan 95%: $0,092$ hingga $0,669$); korelasi pembatalan dalam-maskapai $\rho = 0,451$. |
| `eds.verify` | Seluruh selisih bernilai `0`; status **`HASIL VERIFIKASI: SEMUA IDENTIK`**; Spearman $\rho = 0,4179$, $p = 0,0059$, $n = 42$. |
| Folder `output/` | Menghasilkan 7 berkas CSV: `airline_day.csv`, `complaints_vs_tweets.csv`, `correlation_results.csv`, `dataset_manifest.csv`, `dq_report.csv`, `recon_dot.csv`, dan `verification_report.csv`. |

> **Penjelasan Status FAIL pada Data Quality:** Satu aturan yang berstatus **FAIL (`C-X-01`, cakupan tweet harian 77,78%)** merupakan temuan empiris dari karakteristik data sumber—bukan kegagalan eksekusi program—karena rekaman tweet untuk maskapai *American Airlines* pada dataset Kaggle baru tersedia mulai tanggal 22 Februari 2015.

---

## 6. Pengujian Otomatis (`pytest`)

Untuk memverifikasi keandalan kode (parser PDF, logika zona waktu dan deduplikasi tweet, ETL *end-to-end*, deteksi anomali kualitas data, keamanan hak akses peran `eds_reader`, serta perenderan seluruh halaman dashboard), suite pengujian otomatis dapat dijalankan menggunakan instance PostgreSQL sementara (`pgserver`) tanpa menyentuh database `eds` utama:

```powershell
pip install pytest==9.2.0 reportlab==5.1.2 pgserver==0.1.4
python -m pytest tests -q
```
Hasil yang diharapkan: **`30 passed`** (waktu eksekusi sekitar 2–5 menit).

---

## 7. Penanganan Kendala Teknis

| Gejala | Penyebab dan Solusi |
|---|---|
| `No module named 'eds'` | Perintah dijalankan di luar direktori utama proyek, atau variabel `$env:PYTHONPATH = "$PWD\src"` belum diatur pada sesi PowerShell saat ini. |
| `password authentication failed for user postgres` | Nilai `POSTGRES_PASSWORD` pada berkas `.env` tidak sesuai dengan kata sandi PostgreSQL lokal Anda. |
| `database "eds" does not exist` | Database `eds` belum dibuat pada PostgreSQL (lihat Langkah 1). |
| `connection refused` | Layanan PostgreSQL belum aktif, atau berjalan pada port selain `5432` (sesuaikan `POSTGRES_PORT` di `.env`). |
| `File sumber tidak ditemukan` | Berkas belum berada di `data/raw/` (atau lokasi `EDS_RAW_DIR`) atau penamaan berkas berbeda; periksa detailnya dengan `python -m eds.profile`. |
| `No matching distribution found for numpy==2.5.5` | Instalasi menggunakan `requirements.lock.txt` pada Python 3.11; gunakan perintah `pip install` khusus Python 3.11 pada Langkah 2. |
| `Activate.ps1` tidak ditemukan / diblokir | Virtual environment `.venv` belum dibuat (`python -m venv .venv`), atau jalankan `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` terlebih dahulu. |
| Dashboard menampilkan pesan galat merah | Pipeline belum dijalankan, atau kredensial `EDS_READER_PASSWORD` diubah tanpa menjalankan ulang `python -m eds.pipeline all`. |
