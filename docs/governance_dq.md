# Tata Kelola Data dan Aturan Data Quality

## Data governance (organisasi hipotetis: divisi Customer Experience dan Operations Control sebuah maskapai)

| Aspek | Rancangan |
|---|---|
| Data owner | Kepala Customer Experience (repositori analitik); Operations Control (data penerbangan) |
| Data steward | Analis Customer Insight; data engineer bertanggung jawab atas pipeline |
| Hak akses | `postgres` (administrator, pemilik objek); `eds_etl` (baca/tulis `stg`, `dw`, `ops`); `eds_reader` (hanya baca `dw` dan ringkasan `ops`; **tidak** dapat membaca `stg`) |
| Kredensial | Variabel lingkungan / `.env` (tidak di-commit) |
| Retensi | Data mentah dan staging disimpan selama proyek dan evaluasi, lalu boleh dihapus; agregat DW dipertahankan; log dan CSV laporan disimpan per run |
| Privasi | Nama pengguna Twitter (`name`) dibuang saat ekstraksi dan tidak pernah dimuat; teks tweet hanya di `stg` (tidak dapat diakses role dashboard); tidak ada upaya identifikasi individu |
| Metadata | Kamus data (`docs/data_dictionary.md`), lineage (sumber, staging, DW), `ops.dataset_manifest` (checksum, jumlah baris, versi), `ops.dq_result`, `ops.pipeline_run` |
| Lisensi | CC0 (penerbangan); CC BY-NC-SA 4.0 (tweet; atribusi, non-komersial); laporan DOT (cantumkan sumber) |

## Aturan data quality (25 aturan; 5 dimensi)

PASS jika skor (persen baris lolos) mencapai ambang. `INFO` = informasi, tidak dinilai.

| ID | Dimensi | Aturan | Ambang |
|---|---|---|---|
| C-TW-01 | Completeness | `tweet_created`, `airline`, `airline_sentiment` terisi | 99% |
| C-TW-02 | Completeness | Tweet negatif memiliki `negativereason` | 95% |
| I-TW-03 | Completeness | `tweet_coord` terisi (informasi) | INFO |
| C-FL-01 | Completeness | Kolom kunci penerbangan terisi | 99% |
| C-FL-02 | Completeness | `arrival_delay` terisi pada penerbangan normal | 99% |
| C-X-01 | Completeness | Maskapai-hari di jendela tweet memiliki minimal 30 tweet (cakupan harian andal) | 90% |
| U-TW-01 | Uniqueness | `tweet_id` unik pada data mentah | 100% |
| U-TW-02 | Uniqueness | `tweet_id` unik setelah deduplikasi | 100% |
| U-FL-01 | Uniqueness | Kunci komposit penerbangan unik | 99,9% |
| V-TW-01 | Validity | `airline` ∈ 6 maskapai yang diizinkan | 100% |
| V-TW-02 | Validity | `airline_sentiment` ∈ {positive, neutral, negative} | 100% |
| V-TW-03 | Validity | `tweet_created` dapat di-parse | 99% |
| V-FL-01 | Validity | Kode maskapai ada di `airlines.csv` | 100% |
| V-FL-02 | Validity | `origin_airport` ada di `airports.csv` | 99% |
| V-FL-03 | Validity | `destination_airport` ada di `airports.csv` | 99% |
| V-FL-04 | Validity | `cancelled`, `diverted` ∈ {0, 1} | 100% |
| K-TW-01 | Consistency | Tweet berhasil dinormalisasi ke satu acuan tanggal | 99% |
| K-TW-02 | Consistency | Semua timestamp memakai offset zona waktu yang sama | 99% |
| K-FL-01 | Consistency | Status pembatalan konsisten (alasan dan arrival_delay) | 99% |
| K-X-01 | Consistency | 6 maskapai tweet terpetakan ke kode maskapai di flights | 100% |
| A-DOT-01 | Accuracy | Jumlah penerbangan per maskapai = Tabel 9 DOT (toleransi 0,1%) | 100% maskapai |
| A-DOT-02 | Accuracy | Persen tepat waktu = DOT (toleransi 0,05 poin) | 100% maskapai |
| A-DOT-03 | Accuracy | Persen dibatalkan = DOT | 100% maskapai |
| A-DOT-04 | Accuracy | Persen dialihkan = DOT | 100% maskapai |
| I-DOT-05 | Accuracy | Metode pengambilan tabel DOT (pdf / manual) | INFO |

Ambang dan toleransi dapat diubah di `src/eds/quality.py` dan lewat `EDS_TOLERANCE_PP` / `EDS_TOLERANCE_COUNT_REL`.
Ambang yang dipakai adalah usulan awal; tinjau ulang setelah melihat hasil pada data asli.
