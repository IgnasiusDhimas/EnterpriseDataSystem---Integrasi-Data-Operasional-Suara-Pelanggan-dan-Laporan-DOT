-- =====================================================================
-- 02_views.sql : view analitik (dikonsumsi dashboard oleh role read-only)
-- =====================================================================

-- Indikator operasional harian per maskapai
CREATE OR REPLACE VIEW dw.v_flight_daily AS
SELECT
    d.date,
    f.date_key,
    f.iata_code,
    a.airline_name,
    f.flights_total,
    f.flights_ontime,
    f.flights_delayed,
    f.flights_cancelled,
    f.flights_diverted,
    f.avg_arrival_delay_min,
    f.flights_delayed::numeric   / NULLIF(f.flights_total, 0)                          AS delay_rate,
    f.flights_cancelled::numeric / NULLIF(f.flights_total, 0)                          AS cancel_rate,
    (f.flights_delayed + f.flights_cancelled)::numeric / NULLIF(f.flights_total, 0)    AS disruption_rate,
    f.flights_ontime::numeric    / NULLIF(f.flights_total, 0)                          AS ontime_rate,
    d.in_tweet_window
FROM dw.fact_flight_daily f
JOIN dw.dim_date    d ON d.date_key  = f.date_key
JOIN dw.dim_airline a ON a.iata_code = f.iata_code;

-- Ringkasan tweet harian per maskapai
CREATE OR REPLACE VIEW dw.v_tweet_daily AS
SELECT
    d.date,
    t.iata_code,
    SUM(t.tweet_count)::int                                                              AS tweets_total,
    COALESCE(SUM(t.tweet_count) FILTER (WHERE t.sentiment = 'negative'), 0)::int         AS tweets_negative,
    COALESCE(SUM(t.tweet_count) FILTER (WHERE t.sentiment = 'negative'
                                         AND r.is_delay_cancel_theme), 0)::int           AS tweets_neg_delay_cancel
FROM dw.fact_tweet_daily t
JOIN dw.dim_date            d ON d.date_key   = t.date_key
JOIN dw.dim_negative_reason r ON r.reason_key = t.reason_key
GROUP BY d.date, t.iata_code;

-- Tampilan analisis utama: maskapai x hari pada jendela waktu tweet
CREATE OR REPLACE VIEW dw.v_airline_day AS
SELECT
    f.date,
    f.iata_code,
    f.airline_name,
    f.flights_total,
    f.flights_delayed,
    f.flights_cancelled,
    f.delay_rate,
    f.cancel_rate,
    f.disruption_rate,
    COALESCE(t.tweets_total, 0)            AS tweets_total,
    COALESCE(t.tweets_negative, 0)         AS tweets_negative,
    COALESCE(t.tweets_neg_delay_cancel, 0) AS tweets_neg_delay_cancel,
    CASE WHEN COALESCE(t.tweets_total, 0) > 0
         THEN t.tweets_neg_delay_cancel::numeric / t.tweets_total END     AS share_neg_delay_cancel,
    CASE WHEN COALESCE(t.tweets_negative, 0) > 0
         THEN t.tweets_neg_delay_cancel::numeric / t.tweets_negative END  AS share_of_negative
FROM dw.v_flight_daily f
JOIN dw.dim_airline a ON a.iata_code = f.iata_code AND a.in_tweet_scope
LEFT JOIN dw.v_tweet_daily t ON t.date = f.date AND t.iata_code = f.iata_code
WHERE f.in_tweet_window;

-- Komposisi alasan keluhan (tweet negatif) per maskapai pada jendela waktu tweet
CREATE OR REPLACE VIEW dw.v_tweet_reason_window AS
SELECT
    d.date,
    t.iata_code,
    a.airline_name,
    r.reason_name,
    r.is_delay_cancel_theme,
    SUM(t.tweet_count)::int AS tweets
FROM dw.fact_tweet_daily t
JOIN dw.dim_date            d ON d.date_key   = t.date_key
JOIN dw.dim_airline         a ON a.iata_code  = t.iata_code
JOIN dw.dim_negative_reason r ON r.reason_key = t.reason_key
WHERE d.in_tweet_window AND t.sentiment = 'negative'
GROUP BY d.date, t.iata_code, a.airline_name, r.reason_name, r.is_delay_cancel_theme;

-- Ringkasan per maskapai selama jendela waktu tweet
CREATE OR REPLACE VIEW dw.v_airline_window AS
SELECT
    iata_code,
    airline_name,
    SUM(flights_total)::int              AS flights_total,
    SUM(flights_delayed)::int            AS flights_delayed,
    SUM(flights_cancelled)::int          AS flights_cancelled,
    SUM(tweets_total)::int               AS tweets_total,
    SUM(tweets_negative)::int            AS tweets_negative,
    SUM(tweets_neg_delay_cancel)::int    AS tweets_neg_delay_cancel,
    SUM(flights_delayed)::numeric   / NULLIF(SUM(flights_total), 0)                          AS delay_rate,
    SUM(flights_cancelled)::numeric / NULLIF(SUM(flights_total), 0)                          AS cancel_rate,
    (SUM(flights_delayed) + SUM(flights_cancelled))::numeric / NULLIF(SUM(flights_total), 0) AS disruption_rate,
    SUM(tweets_neg_delay_cancel)::numeric / NULLIF(SUM(tweets_total), 0)                     AS share_neg_delay_cancel
FROM dw.v_airline_day
GROUP BY iata_code, airline_name;

-- Triangulasi: tweet (pekan Februari) vs keluhan resmi DOT (Februari penuh)
CREATE OR REPLACE VIEW dw.v_complaints_vs_tweets AS
SELECT
    w.iata_code,
    w.airline_name,
    w.tweets_total,
    w.tweets_neg_delay_cancel,
    w.share_neg_delay_cancel,
    w.disruption_rate,
    c.flight_problems  AS dot_flight_problem_complaints,
    c.total            AS dot_total_complaints,
    c.enplanements     AS dot_enplanements,
    c.complaints_per_100k AS dot_complaints_per_100k
FROM dw.v_airline_window w
LEFT JOIN dw.fact_dot_complaints c ON c.iata_code = w.iata_code;

-- Hasil data quality dari run terbaru
CREATE OR REPLACE VIEW ops.v_dq_latest AS
SELECT *
FROM ops.dq_result
WHERE run_id = (SELECT MAX(run_id) FROM ops.dq_result);

CREATE OR REPLACE VIEW ops.v_dq_by_dimension AS
SELECT
    dimension,
    COUNT(*)                                          AS checks,
    COUNT(*) FILTER (WHERE status = 'PASS')           AS passed_checks,
    COUNT(*) FILTER (WHERE status = 'FAIL')           AS failed_checks,
    ROUND(AVG(score) FILTER (WHERE status <> 'INFO'), 2) AS avg_score
FROM ops.v_dq_latest
GROUP BY dimension;
