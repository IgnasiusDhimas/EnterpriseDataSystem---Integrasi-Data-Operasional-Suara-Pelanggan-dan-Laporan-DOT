-- =====================================================================
-- 01_schema.sql : skema, tabel staging, data warehouse (bintang), operasional
-- Idempotent (aman dijalankan berulang).
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS stg;   -- area staging (data mentah)
CREATE SCHEMA IF NOT EXISTS dw;    -- data warehouse (skema bintang)
CREATE SCHEMA IF NOT EXISTS ops;   -- operasional: run, manifest, hasil data quality

-- ---------------------------------------------------------------------
-- OPS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ops.pipeline_run (
    run_id      SERIAL PRIMARY KEY,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status      TEXT NOT NULL DEFAULT 'RUNNING',   -- RUNNING | SUCCESS | FAILED
    note        TEXT
);

CREATE TABLE IF NOT EXISTS ops.dataset_manifest (
    run_id      INT REFERENCES ops.pipeline_run(run_id),
    file_name   TEXT NOT NULL,
    sha256      TEXT,
    size_bytes  BIGINT,
    rows_total  BIGINT,
    rows_loaded BIGINT,
    note        TEXT
);

CREATE TABLE IF NOT EXISTS ops.dq_result (
    run_id     INT REFERENCES ops.pipeline_run(run_id),
    check_id   TEXT NOT NULL,
    source     TEXT NOT NULL,
    dimension  TEXT NOT NULL,       -- Completeness | Uniqueness | Validity | Consistency | Accuracy
    rule       TEXT NOT NULL,
    passed     BIGINT,
    total      BIGINT,
    score      NUMERIC(8,4),        -- persen
    threshold  NUMERIC(8,4),        -- persen minimum agar PASS
    status     TEXT NOT NULL,       -- PASS | FAIL | INFO
    detail     TEXT,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, check_id)
);

-- ---------------------------------------------------------------------
-- STAGING (data mentah; nama pengguna tweet TIDAK dimuat)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.airlines (
    iata_code TEXT,
    airline   TEXT
);

CREATE TABLE IF NOT EXISTS stg.airports (
    iata_code TEXT,
    airport   TEXT,
    city      TEXT,
    state     TEXT,
    country   TEXT,
    latitude  DOUBLE PRECISION,
    longitude DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS stg.flights (
    year INT, month INT, day INT, day_of_week INT,
    airline TEXT, flight_number INT, tail_number TEXT,
    origin_airport TEXT, destination_airport TEXT,
    scheduled_departure INT, departure_time DOUBLE PRECISION, departure_delay DOUBLE PRECISION,
    taxi_out DOUBLE PRECISION, wheels_off DOUBLE PRECISION,
    scheduled_time DOUBLE PRECISION, elapsed_time DOUBLE PRECISION, air_time DOUBLE PRECISION,
    distance INT, wheels_on DOUBLE PRECISION, taxi_in DOUBLE PRECISION,
    scheduled_arrival INT, arrival_time DOUBLE PRECISION, arrival_delay DOUBLE PRECISION,
    diverted INT, cancelled INT, cancellation_reason TEXT,
    air_system_delay DOUBLE PRECISION, security_delay DOUBLE PRECISION,
    airline_delay DOUBLE PRECISION, late_aircraft_delay DOUBLE PRECISION, weather_delay DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS stg.tweets (
    tweet_id BIGINT,
    airline_sentiment TEXT,
    airline_sentiment_confidence DOUBLE PRECISION,
    negativereason TEXT,
    negativereason_confidence DOUBLE PRECISION,
    airline TEXT,
    airline_sentiment_gold TEXT,
    negativereason_gold TEXT,
    retweet_count INT,
    text TEXT,
    tweet_coord TEXT,
    tweet_created TEXT,
    tweet_location TEXT,
    user_timezone TEXT
);

-- hasil transformasi tweet (sudah dinormalisasi, dideduplikasi, siap masuk DW)
CREATE TABLE IF NOT EXISTS stg.tweets_clean (
    tweet_id BIGINT PRIMARY KEY,
    iata_code TEXT NOT NULL,
    airline_sentiment TEXT NOT NULL,
    reason_name TEXT NOT NULL,
    is_delay_cancel_theme BOOLEAN NOT NULL,
    tweet_ts_utc TIMESTAMPTZ NOT NULL,
    tweet_date DATE NOT NULL
);

-- Tabel 9 laporan DOT (Causes of Delay by Carrier), Februari 2015
CREATE TABLE IF NOT EXISTS stg.dot_operations (
    carrier_label TEXT,
    iata_code TEXT,                 -- 'AA+US' = baris gabungan, 'ALL' = total
    is_combined BOOLEAN,
    total_records INT,
    ontime_n INT, ontime_pct NUMERIC(6,2),
    cancelled_n INT, cancelled_pct NUMERIC(6,2),
    diverted_n INT, diverted_pct NUMERIC(6,2),
    carrier_delay_n INT, carrier_delay_pct NUMERIC(6,2),
    weather_delay_n INT, weather_delay_pct NUMERIC(6,2),
    nas_delay_n INT, nas_delay_pct NUMERIC(6,2),
    security_delay_n INT, security_delay_pct NUMERIC(6,2),
    late_aircraft_n INT, late_aircraft_pct NUMERIC(6,2),
    period TEXT,
    source_table TEXT,
    extraction_method TEXT          -- pdf | manual
);

-- Tabel 3 (keluhan per kategori) + Tabel 6 (per 100.000 enplanements)
CREATE TABLE IF NOT EXISTS stg.dot_complaints (
    carrier_label TEXT,
    iata_code TEXT,
    flight_problems INT, oversales INT, res_tktg_boarding INT, fares INT, refunds INT,
    baggage INT, customer_service INT, disability INT, advertising INT,
    discrimination INT, animals INT, other INT, total INT,
    enplanements BIGINT,
    complaints_per_100k NUMERIC(8,2),
    period TEXT,
    extraction_method TEXT
);

-- ---------------------------------------------------------------------
-- DATA WAREHOUSE (skema bintang)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_airline (
    iata_code          TEXT PRIMARY KEY,
    airline_name       TEXT NOT NULL,
    tweet_airline_name TEXT,
    in_tweet_scope     BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS dw.dim_airport (
    iata_code    TEXT PRIMARY KEY,
    airport_name TEXT,
    city         TEXT,
    state        TEXT,
    country      TEXT,
    latitude     DOUBLE PRECISION,
    longitude    DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS dw.dim_date (
    date_key        INT PRIMARY KEY,         -- yyyymmdd
    date            DATE NOT NULL UNIQUE,
    year            INT NOT NULL,
    month           INT NOT NULL,
    day             INT NOT NULL,
    day_of_week     INT NOT NULL,            -- 1=Senin ... 7=Minggu (ISO)
    day_name        TEXT NOT NULL,
    is_weekend      BOOLEAN NOT NULL,
    in_tweet_window BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS dw.dim_negative_reason (
    reason_key            SERIAL PRIMARY KEY,
    reason_name           TEXT NOT NULL UNIQUE,
    is_delay_cancel_theme BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.fact_flight_daily (
    date_key              INT  NOT NULL REFERENCES dw.dim_date(date_key),
    iata_code             TEXT NOT NULL REFERENCES dw.dim_airline(iata_code),
    flights_total         INT  NOT NULL,
    flights_cancelled     INT  NOT NULL,
    flights_diverted      INT  NOT NULL,
    flights_ontime        INT  NOT NULL,     -- operasi normal & ARRIVAL_DELAY < 15
    flights_delayed       INT  NOT NULL,     -- operasi normal & ARRIVAL_DELAY >= 15
    avg_arrival_delay_min DOUBLE PRECISION,
    PRIMARY KEY (date_key, iata_code)
);

CREATE TABLE IF NOT EXISTS dw.fact_flight_origin_daily (
    date_key          INT  NOT NULL REFERENCES dw.dim_date(date_key),
    iata_code         TEXT NOT NULL REFERENCES dw.dim_airline(iata_code),
    origin_airport    TEXT NOT NULL,
    origin_known      BOOLEAN NOT NULL,      -- kode ada di airports.csv
    flights_total     INT NOT NULL,
    flights_cancelled INT NOT NULL,
    flights_delayed   INT NOT NULL,
    PRIMARY KEY (date_key, iata_code, origin_airport)
);

CREATE TABLE IF NOT EXISTS dw.fact_tweet_daily (
    date_key    INT  NOT NULL REFERENCES dw.dim_date(date_key),
    iata_code   TEXT NOT NULL REFERENCES dw.dim_airline(iata_code),
    sentiment   TEXT NOT NULL,
    reason_key  INT  NOT NULL REFERENCES dw.dim_negative_reason(reason_key),
    tweet_count INT  NOT NULL,
    PRIMARY KEY (date_key, iata_code, sentiment, reason_key)
);

CREATE TABLE IF NOT EXISTS dw.fact_dot_operations (
    iata_code         TEXT NOT NULL REFERENCES dw.dim_airline(iata_code),
    period            TEXT NOT NULL,
    total_records     INT, ontime_n INT, cancelled_n INT, diverted_n INT, delayed_n INT,
    carrier_delay_n INT, weather_delay_n INT, nas_delay_n INT, security_delay_n INT, late_aircraft_n INT,
    ontime_pct NUMERIC(6,2), cancelled_pct NUMERIC(6,2), diverted_pct NUMERIC(6,2),
    extraction_method TEXT,
    PRIMARY KEY (iata_code, period)
);

CREATE TABLE IF NOT EXISTS dw.fact_dot_complaints (
    iata_code TEXT NOT NULL REFERENCES dw.dim_airline(iata_code),
    period    TEXT NOT NULL,
    flight_problems INT, oversales INT, res_tktg_boarding INT, fares INT, refunds INT,
    baggage INT, customer_service INT, disability INT, advertising INT,
    discrimination INT, animals INT, other INT, total INT,
    enplanements BIGINT,
    complaints_per_100k NUMERIC(8,2),
    extraction_method TEXT,
    PRIMARY KEY (iata_code, period)
);

-- hasil rekonsiliasi pipeline vs angka resmi DOT
CREATE TABLE IF NOT EXISTS dw.recon_dot (
    run_id          INT,
    iata_code       TEXT NOT NULL,
    metric          TEXT NOT NULL,           -- total_records | ontime_pct | cancelled_pct | diverted_pct
    pipeline_value  NUMERIC(18,4),
    dot_value       NUMERIC(18,4),
    abs_diff        NUMERIC(18,4),
    tolerance       NUMERIC(18,6),
    within_tolerance BOOLEAN,
    PRIMARY KEY (iata_code, metric)
);
