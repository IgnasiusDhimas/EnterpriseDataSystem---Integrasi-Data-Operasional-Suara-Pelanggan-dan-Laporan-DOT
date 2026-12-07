# Arsitektur

## Arsitektur berlapis

```
SUMBER DATA              EKSTRAKSI      STAGING          TRANSFORMASI + DQ          REPOSITORI           PENYAJIAN
flights.csv (CSV)    --> read_csv   --> stg.flights  --+
database.sqlite      --> sqlite3    --> stg.tweets   --+--> normalisasi, mapping,  --> dw.dim_* / dw.fact_* --> Dashboard
laporan DOT (PDF)    --> pdfplumber --> stg.dot_*    --+    flag tema, agregasi,      (skema bintang, PG)      Streamlit
airlines/airports    --> read_csv   --> stg.airlines/ --+   aturan data quality
                                        stg.airports
```

## Data flow (level 1)

```mermaid
flowchart LR
  A[flights.csv] -->|chunk 250rb baris, filter Feb 2015| S1[(stg.flights)]
  B[database.sqlite] -->|drop kolom name| S2[(stg.tweets)]
  C[Laporan DOT PDF] -->|pdfplumber + validasi| S3[(stg.dot_*)]
  S2 -->|parse waktu, UTC ke PST, dedup, map IATA| S4[(stg.tweets_clean)]
  S1 & S4 & S3 --> DW[(dw: dimensi + fakta)]
  DW --> R[recon_dot]
  DW --> Q[ops.dq_result]
  DW --> V[view analitik]
  V --> D[Dashboard]
  Q --> D
  R --> D
```

## Model data (ringkas)

```mermaid
erDiagram
  dim_airline ||--o{ fact_flight_daily : iata_code
  dim_date ||--o{ fact_flight_daily : date_key
  dim_airline ||--o{ fact_tweet_daily : iata_code
  dim_date ||--o{ fact_tweet_daily : date_key
  dim_negative_reason ||--o{ fact_tweet_daily : reason_key
  dim_airline ||--o{ fact_flight_origin_daily : iata_code
  dim_date ||--o{ fact_flight_origin_daily : date_key
  dim_airline ||--o| fact_dot_operations : iata_code
  dim_airline ||--o| fact_dot_complaints : iata_code
```

## Pipeline ETL

| Langkah | Proses | Keluaran |
|---|---|---|
| 1 | Manifest SHA-256 semua file | `ops.dataset_manifest` |
| 2 | TRUNCATE staging dan DW (full refresh) | keadaan bersih |
| 3 | Muat `airlines`, `airports` | `stg.airlines`, `stg.airports` |
| 4 | Baca `flights.csv` per bagian, filter YEAR/MONTH target, `COPY` | `stg.flights` |
| 5 | Baca tweet, buang `name`, transformasi, `COPY` | `stg.tweets`, `stg.tweets_clean` |
| 6 | Ekstrak dan validasi tabel PDF (atau cadangan) | `stg.dot_operations`, `stg.dot_complaints` |
| 7 | Bangun dimensi dan fakta (SQL set-based) | `dw.*` |
| 8 | Rekonsiliasi dengan DOT | `dw.recon_dot` |
| 9 | Aturan data quality | `ops.dq_result` |
| 10 | Ekspor CSV laporan | `output/*.csv` |

Prinsip: data mentah tidak diubah di staging; transformasi deterministik; run ulang menghasilkan keadaan yang sama (idempoten).
