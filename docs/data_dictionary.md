# Kamus Data

## Definisi metrik

| Metrik | Definisi |
|---|---|
| `flights_total` | Jumlah baris penerbangan (terjadwal) pada tanggal dan maskapai tersebut |
| `flights_cancelled` | `CANCELLED = 1` |
| `flights_diverted` | `DIVERTED = 1` |
| `flights_ontime` | Tidak dibatalkan, tidak dialihkan, dan `ARRIVAL_DELAY < 15` menit |
| `flights_delayed` | Tidak dibatalkan, tidak dialihkan, dan `ARRIVAL_DELAY >= 15` menit |
| `delay_rate` | `flights_delayed / flights_total` |
| `cancel_rate` | `flights_cancelled / flights_total` |
| `disruption_rate` | `(flights_delayed + flights_cancelled) / flights_total` |
| `tweets_neg_delay_cancel` | Tweet bersentimen negatif dengan `negativereason` = *Late Flight* atau *Cancelled Flight* |
| `share_neg_delay_cancel` | `tweets_neg_delay_cancel / tweets_total` (metrik utama) |
| `share_of_negative` | `tweets_neg_delay_cancel / tweets_negative` (alternatif) |
| Tanggal acuan tweet | Tanggal pada zona `America/Los_Angeles` dari `tweet_created` (dapat diubah lewat `EDS_TWEET_TZ`) |
| Jendela tweet | Rentang tanggal minimum-maksimum pada `stg.tweets_clean`; menandai `dw.dim_date.in_tweet_window` |

Definisi tepat waktu/dibatalkan/dialihkan sama dengan Tabel 9 laporan DOT agar dapat direkonsiliasi.

## Skema `stg` (staging; hanya dapat diakses role ETL)

| Tabel | Isi |
|---|---|
| `stg.airlines`, `stg.airports` | Salinan `airlines.csv`, `airports.csv` |
| `stg.flights` | 31 kolom `flights.csv` untuk bulan target (huruf kecil) |
| `stg.tweets` | 14 kolom tweet mentah. Kolom `name` (nama pengguna) **tidak dimuat** |
| `stg.tweets_clean` | `tweet_id` (PK), `iata_code`, `airline_sentiment`, `reason_name`, `is_delay_cancel_theme`, `tweet_ts_utc`, `tweet_date` |
| `stg.dot_operations` | Tabel 9 DOT: total, tepat waktu, dibatalkan, dialihkan, 5 penyebab delay (jumlah dan %). `iata_code`: `AA+US` = baris gabungan, `ALL` = total |
| `stg.dot_complaints` | Tabel 3 (13 kolom kategori) digabung Tabel 6 (`enplanements`, `complaints_per_100k`) |

## Skema `dw` (data warehouse, skema bintang)

| Tabel | Jenis | Grain / kunci | Kolom utama |
|---|---|---|---|
| `dim_airline` | Dimensi | `iata_code` | `airline_name`, `tweet_airline_name`, `in_tweet_scope` (6 maskapai di tweet) |
| `dim_airport` | Dimensi | `iata_code` | nama, kota, negara bagian, koordinat |
| `dim_date` | Dimensi | `date_key` (yyyymmdd) | tanggal, hari, `is_weekend`, `in_tweet_window` |
| `dim_negative_reason` | Dimensi | `reason_key` | `reason_name`, `is_delay_cancel_theme`; nilai khusus `(none)` dan `(unspecified)` |
| `fact_flight_daily` | Fakta | (`date_key`, `iata_code`) | jumlah total, dibatalkan, dialihkan, tepat waktu, terlambat, rata-rata keterlambatan |
| `fact_flight_origin_daily` | Fakta | (`date_key`, `iata_code`, `origin_airport`) | total, dibatalkan, terlambat, `origin_known` |
| `fact_tweet_daily` | Fakta | (`date_key`, `iata_code`, `sentiment`, `reason_key`) | `tweet_count` |
| `fact_dot_operations` | Fakta | (`iata_code`, `period`) | angka resmi Tabel 9 per maskapai |
| `fact_dot_complaints` | Fakta | (`iata_code`, `period`) | keluhan per kategori, `enplanements`, `complaints_per_100k` |
| `recon_dot` | Hasil | (`iata_code`, `metric`) | nilai pipeline vs DOT, selisih, toleransi, `within_tolerance` |

View analitik (dibaca dashboard): `v_flight_daily`, `v_tweet_daily`, `v_airline_day`, `v_tweet_reason_window`,
`v_airline_window`, `v_complaints_vs_tweets`.

## Skema `ops`

| Tabel / view | Isi |
|---|---|
| `pipeline_run` | Setiap eksekusi: waktu mulai/selesai, status, catatan |
| `dataset_manifest` | Per file: SHA-256, ukuran, jumlah baris sumber/dimuat, catatan |
| `dq_result` | Hasil tiap aturan data quality per run |
| `v_dq_latest`, `v_dq_by_dimension` | Hasil run terbaru dan ringkasan per dimensi |

## Catatan Tabel DOT

- Baris `-AMERICAN` dan `-US AIRWAYS` adalah komponen baris gabungan `AMERICAN`. Hanya komponen yang dimuat ke `fact_dot_operations`.
- Pada data DOT, jumlah komponen penyebab delay untuk `-US AIRWAYS` berbeda 1 dari total barisnya; validasi mentoleransi selisih 1.
- Hawaiian hanya ada di Tabel 6 (4 keluhan) dan sudah termasuk dalam baris "Other U.S. Airlines" di Tabel 3.
