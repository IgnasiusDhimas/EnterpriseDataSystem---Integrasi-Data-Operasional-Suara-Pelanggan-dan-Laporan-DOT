# Dataset
**Link Dataset ZIP** : https://drive.google.com/drive/folders/1AgB6VJjBl5Lu7li9SN6OAalOkkpyjhX5?usp=sharing

Dataset **tidak disertakan** dalam paket karena ukuran (flights.csv sekitar 565 MiB) dan lisensi masing-masing sumber selain daripada itu memang ketika seluruh dataset di zip ukurannya masih besar 190 mb, sehingga supaya bisa dikirim ke cyber saya buat link google drive nya. 

## Tiga sumber data

| Peran | File | Format | Sumber |
|---|---|---|---|
| Fakta operasional | `flights.csv`, `airlines.csv`, `airports.csv` | CSV | Kaggle: 2015 Flight Delays and Cancellations (DOT/BTS) <https://www.kaggle.com/datasets/usdot/flight-delays> |
| Suara pelanggan | `database.sqlite` | SQLite | Kaggle: Twitter US Airline Sentiment (CrowdFlower) <https://www.kaggle.com/datasets/crowdflower/twitter-airline-sentiment> |
| Pembanding resmi | `2015AprilATCR_0.pdf` | PDF | U.S. DOT, Air Travel Consumer Report, April 2015 <https://www.transportation.gov/sites/dot.gov/files/docs/2015AprilATCR_0.pdf> |

## Cara mengunduh

1. **Kaggle** memerlukan akun gratis. Buka kedua tautan Kaggle, klik **Download**, lalu ekstrak arsipnya.
2. Dari dataset **flight-delays** ambil tiga file: `flights.csv`, `airlines.csv`, `airports.csv`.
3. Dari dataset **twitter-airline-sentiment** ambil **hanya** `database.sqlite`. Dataset ini juga memuat `Tweets.csv`
   (14.640 baris dengan duplikat); **jangan dipakai**, karena proyek ini memakai tabel Tweets pada `database.sqlite`
   (14.485 tweet unik).
4. Unduh PDF dari tautan DOT dan simpan dengan nama `2015AprilATCR_0.pdf`.
5. Letakkan kelima file di `data/raw/` (atau di folder lain dan arahkan `EDS_RAW_DIR` di `.env` ke folder itu).

## Checksum yang digunakan penulis (SHA-256)

| File | Ukuran (byte) | SHA-256 |
|---|---|---|
| `flights.csv` | 592.406.591 | `afa4e42188b113dd69427a3fbd00a4b6979c6235c866f963c2899d18a3403a83` |
| `airlines.csv` | 359 | `ec54f453260c2a46fc76d497ab0eb0a4c13724b566fba8a7ce3bb8ad712acca3` |
| `airports.csv` | 23.867 | `23c4cea98c318225bd923b2068ead8af089845071f79fd9ea0037ba6a61cd4e2` |
| `database.sqlite` | 5.038.080 | `b457f653d5f109b72dd12734e4a2ce67b16211532a8de810a312f02bf13d82a6` |
| `2015AprilATCR_0.pdf` | 938.892 | `6bf074e864d4ac83c6a4feecc15ec72620e3f0e3a7cf5579976aa2dfef02a775` |

Periksa dengan PowerShell:

```powershell
Get-FileHash -Algorithm SHA256 data\raw\flights.csv, data\raw\airlines.csv, data\raw\airports.csv, data\raw\database.sqlite, data\raw\2015AprilATCR_0.pdf
```

Jika checksum berbeda (misalnya Kaggle memperbarui berkas), hasil analisis dapat berbeda dari yang dilaporkan. Checksum juga
dicetak pada awal `python -m eds.pipeline all` dan tersimpan di `output/dataset_manifest.csv`.

## Isi dan skala (hasil profiling)

| File | Isi | Skala |
|---|---|---|
| `flights.csv` | Penerbangan domestik AS 2015 (31 kolom) | 5.819.079 baris; Februari 2015 = 429.191 baris |
| `airlines.csv` | Kode dan nama maskapai | 14 maskapai |
| `airports.csv` | Kode, nama, kota, koordinat bandara | 322 bandara |
| `database.sqlite` | Tweet pelanggan tentang enam maskapai (tabel Tweets) | 14.485 tweet unik; 16 sampai 24 Februari 2015 |
| `2015AprilATCR_0.pdf` | Laporan konsumen DOT; Tabel 9, 3, dan 6 dipakai | 50 halaman |

## Lisensi dan atribusi

- Data penerbangan: U.S. Department of Transportation, Bureau of Transportation Statistics; lisensi **CC0**.
- Data tweet: CrowdFlower, Twitter US Airline Sentiment; lisensi **CC BY-NC-SA 4.0** (atribusi, non-komersial).
- Laporan PDF: U.S. Department of Transportation, Air Travel Consumer Report, April 2015.

Proyek ini dipakai untuk tujuan akademik dan non-komersial.
