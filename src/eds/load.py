"""Pemuatan data ke staging dan pembangunan data warehouse (skema bintang)."""
from __future__ import annotations

import logging
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import TWEET_AIRLINE_TO_IATA, Settings
from .db import copy_df, read_sql
from .extract import FLIGHT_COLUMNS, iter_flights
from .pdf_dot import COMPLAINT_CATEGORIES, OPS_COLUMNS, DotData

log = logging.getLogger(__name__)

TRUNCATE_ORDER = [
    "dw.recon_dot", "dw.fact_dot_complaints", "dw.fact_dot_operations", "dw.fact_tweet_daily",
    "dw.fact_flight_origin_daily", "dw.fact_flight_daily", "dw.dim_negative_reason", "dw.dim_date",
    "dw.dim_airport", "dw.dim_airline",
    "stg.dot_complaints", "stg.dot_operations", "stg.tweets_clean", "stg.tweets",
    "stg.flights", "stg.airports", "stg.airlines",
]


def truncate_all(engine: Engine) -> None:
    """Full refresh: kosongkan staging dan DW agar setiap run menghasilkan keadaan yang sama."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(TRUNCATE_ORDER) + " CASCADE"))


# --------------------------------------------------------------------------- #
# Staging
# --------------------------------------------------------------------------- #
def load_airlines(engine: Engine, df: pd.DataFrame) -> int:
    return copy_df(engine, "stg.airlines", df, ["iata_code", "airline"])


def load_airports(engine: Engine, df: pd.DataFrame) -> int:
    return copy_df(engine, "stg.airports", df,
                   ["iata_code", "airport", "city", "state", "country", "latitude", "longitude"])


def load_flights(engine: Engine, settings: Settings) -> tuple[int, int]:
    """Muat penerbangan bulan target. Kembalikan (baris_sumber_total, baris_dimuat)."""
    cols = [c.lower() for c in FLIGHT_COLUMNS]
    total = loaded = 0
    for chunk, n_chunk in iter_flights(settings.raw_path(settings.flights_file),
                                       settings.target_year, settings.target_month):
        total += n_chunk
        loaded += copy_df(engine, "stg.flights", chunk, cols)
        log.info("  flights.csv: %s baris dibaca, %s dimuat", f"{total:,}", f"{loaded:,}")
    if loaded == 0:
        raise RuntimeError(
            f"Tidak ada baris untuk YEAR={settings.target_year}, MONTH={settings.target_month} di flights.csv"
        )
    return total, loaded


def load_tweets(engine: Engine, raw: pd.DataFrame, clean: pd.DataFrame) -> tuple[int, int]:
    n_raw = copy_df(engine, "stg.tweets", raw,
                    ["tweet_id", "airline_sentiment", "airline_sentiment_confidence", "negativereason",
                     "negativereason_confidence", "airline", "airline_sentiment_gold", "negativereason_gold",
                     "retweet_count", "text", "tweet_coord", "tweet_created", "tweet_location", "user_timezone"])
    n_clean = copy_df(engine, "stg.tweets_clean", clean,
                      ["tweet_id", "iata_code", "airline_sentiment", "reason_name",
                       "is_delay_cancel_theme", "tweet_ts_utc", "tweet_date"])
    return n_raw, n_clean


def load_dot(engine: Engine, data: DotData) -> tuple[int, int]:
    ops = data.operations.copy()
    int_cols = ["total_records"] + [c for c in OPS_COLUMNS if c.endswith("_n")]
    for c in int_cols:
        ops[c] = ops[c].astype("Int64")
    ops_cols = ["carrier_label", "iata_code", "is_combined"] + OPS_COLUMNS + ["period", "source_table",
                                                                              "extraction_method"]
    n_ops = copy_df(engine, "stg.dot_operations", ops, ops_cols)

    comp = data.complaints.copy()
    for c in COMPLAINT_CATEGORIES + ["enplanements"]:
        comp[c] = comp[c].astype("Int64")
    comp_cols = ["carrier_label", "iata_code"] + COMPLAINT_CATEGORIES + [
        "enplanements", "complaints_per_100k", "period", "extraction_method"]
    n_comp = copy_df(engine, "stg.dot_complaints", comp, comp_cols)
    return n_ops, n_comp


# --------------------------------------------------------------------------- #
# Data warehouse
# --------------------------------------------------------------------------- #
def build_dw(engine: Engine, settings: Settings) -> dict:
    """Bangun dimensi dan fakta dari staging. Kembalikan ringkasan (mis. jendela waktu tweet)."""
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO dw.dim_airline (iata_code, airline_name)
            SELECT DISTINCT ON (iata_code) iata_code, airline
            FROM stg.airlines WHERE iata_code IS NOT NULL ORDER BY iata_code
        """))
        for tweet_name, iata in TWEET_AIRLINE_TO_IATA.items():
            conn.execute(text("""UPDATE dw.dim_airline SET tweet_airline_name = :n, in_tweet_scope = TRUE
                                 WHERE iata_code = :c"""), {"n": tweet_name, "c": iata})

        conn.execute(text("""
            INSERT INTO dw.dim_airport (iata_code, airport_name, city, state, country, latitude, longitude)
            SELECT DISTINCT ON (iata_code) iata_code, airport, city, state, country, latitude, longitude
            FROM stg.airports WHERE iata_code IS NOT NULL ORDER BY iata_code
        """))

        win = conn.execute(text("SELECT MIN(tweet_date), MAX(tweet_date) FROM stg.tweets_clean")).one()
        w0, w1 = win[0], win[1]
        conn.execute(text("""
            INSERT INTO dw.dim_date (date_key, date, year, month, day, day_of_week, day_name,
                                     is_weekend, in_tweet_window)
            SELECT to_char(d, 'YYYYMMDD')::int, d,
                   EXTRACT(year FROM d)::int, EXTRACT(month FROM d)::int, EXTRACT(day FROM d)::int,
                   EXTRACT(isodow FROM d)::int, trim(to_char(d, 'Day')),
                   EXTRACT(isodow FROM d) IN (6, 7),
                   COALESCE(d BETWEEN CAST(:w0 AS date) AND CAST(:w1 AS date), FALSE)
            FROM (
                SELECT make_date(year, month, day) AS d FROM stg.flights
                 WHERE year IS NOT NULL AND month IS NOT NULL AND day IS NOT NULL GROUP BY 1
                UNION
                SELECT tweet_date FROM stg.tweets_clean
            ) x
        """), {"w0": w0, "w1": w1})

        conn.execute(text("""
            INSERT INTO dw.dim_negative_reason (reason_key, reason_name, is_delay_cancel_theme)
            SELECT ROW_NUMBER() OVER (ORDER BY reason_name)::int, reason_name, BOOL_OR(is_delay_cancel_theme)
            FROM stg.tweets_clean GROUP BY reason_name ORDER BY reason_name
        """))

        thr = int(settings.delay_threshold_min)
        conn.execute(text(f"""
            INSERT INTO dw.fact_flight_daily
                (date_key, iata_code, flights_total, flights_cancelled, flights_diverted,
                 flights_ontime, flights_delayed, avg_arrival_delay_min)
            SELECT to_char(make_date(f.year, f.month, f.day), 'YYYYMMDD')::int, f.airline,
                   COUNT(*),
                   COUNT(*) FILTER (WHERE f.cancelled = 1),
                   COUNT(*) FILTER (WHERE f.diverted = 1),
                   COUNT(*) FILTER (WHERE COALESCE(f.cancelled,0) = 0 AND COALESCE(f.diverted,0) = 0
                                      AND f.arrival_delay < {thr}),
                   COUNT(*) FILTER (WHERE COALESCE(f.cancelled,0) = 0 AND COALESCE(f.diverted,0) = 0
                                      AND f.arrival_delay >= {thr}),
                   AVG(f.arrival_delay) FILTER (WHERE COALESCE(f.cancelled,0) = 0
                                                  AND COALESCE(f.diverted,0) = 0)
            FROM stg.flights f
            JOIN dw.dim_airline a ON a.iata_code = f.airline
            WHERE f.year IS NOT NULL AND f.month IS NOT NULL AND f.day IS NOT NULL
            GROUP BY 1, 2
        """))

        conn.execute(text(f"""
            INSERT INTO dw.fact_flight_origin_daily
                (date_key, iata_code, origin_airport, origin_known, flights_total,
                 flights_cancelled, flights_delayed)
            SELECT to_char(make_date(f.year, f.month, f.day), 'YYYYMMDD')::int, f.airline,
                   COALESCE(f.origin_airport, '(null)'),
                   BOOL_OR(ap.iata_code IS NOT NULL),
                   COUNT(*),
                   COUNT(*) FILTER (WHERE f.cancelled = 1),
                   COUNT(*) FILTER (WHERE COALESCE(f.cancelled,0) = 0 AND COALESCE(f.diverted,0) = 0
                                      AND f.arrival_delay >= {thr})
            FROM stg.flights f
            JOIN dw.dim_airline a ON a.iata_code = f.airline
            LEFT JOIN dw.dim_airport ap ON ap.iata_code = f.origin_airport
            WHERE f.year IS NOT NULL AND f.month IS NOT NULL AND f.day IS NOT NULL
            GROUP BY 1, 2, 3
        """))

        conn.execute(text("""
            INSERT INTO dw.fact_tweet_daily (date_key, iata_code, sentiment, reason_key, tweet_count)
            SELECT to_char(t.tweet_date, 'YYYYMMDD')::int, t.iata_code, t.airline_sentiment,
                   r.reason_key, COUNT(*)
            FROM stg.tweets_clean t
            JOIN dw.dim_airline a ON a.iata_code = t.iata_code
            JOIN dw.dim_negative_reason r ON r.reason_name = t.reason_name
            GROUP BY 1, 2, 3, 4
        """))

        conn.execute(text("""
            INSERT INTO dw.fact_dot_operations
                (iata_code, period, total_records, ontime_n, cancelled_n, diverted_n, delayed_n,
                 carrier_delay_n, weather_delay_n, nas_delay_n, security_delay_n, late_aircraft_n,
                 ontime_pct, cancelled_pct, diverted_pct, extraction_method)
            SELECT o.iata_code, o.period, o.total_records, o.ontime_n, o.cancelled_n, o.diverted_n,
                   o.carrier_delay_n + o.weather_delay_n + o.nas_delay_n + o.security_delay_n + o.late_aircraft_n,
                   o.carrier_delay_n, o.weather_delay_n, o.nas_delay_n, o.security_delay_n, o.late_aircraft_n,
                   o.ontime_pct, o.cancelled_pct, o.diverted_pct, o.extraction_method
            FROM stg.dot_operations o
            JOIN dw.dim_airline a ON a.iata_code = o.iata_code
            WHERE NOT o.is_combined
        """))

        conn.execute(text("""
            INSERT INTO dw.fact_dot_complaints
                (iata_code, period, flight_problems, oversales, res_tktg_boarding, fares, refunds,
                 baggage, customer_service, disability, advertising, discrimination, animals, other,
                 total, enplanements, complaints_per_100k, extraction_method)
            SELECT c.iata_code, c.period, c.flight_problems, c.oversales, c.res_tktg_boarding, c.fares,
                   c.refunds, c.baggage, c.customer_service, c.disability, c.advertising,
                   c.discrimination, c.animals, c.other, c.total, c.enplanements,
                   c.complaints_per_100k, c.extraction_method
            FROM stg.dot_complaints c
            JOIN dw.dim_airline a ON a.iata_code = c.iata_code
        """))

    return {"tweet_window_start": w0, "tweet_window_end": w1}


# --------------------------------------------------------------------------- #
# Rekonsiliasi pipeline vs DOT
# --------------------------------------------------------------------------- #
def build_recon(engine: Engine, run_id: int, settings: Settings) -> pd.DataFrame:
    pipe = read_sql(engine, """
        SELECT iata_code,
               SUM(flights_total)::bigint     AS total_records,
               SUM(flights_ontime)::bigint    AS ontime_n,
               SUM(flights_cancelled)::bigint AS cancelled_n,
               SUM(flights_diverted)::bigint  AS diverted_n
        FROM dw.fact_flight_daily GROUP BY iata_code
    """)
    dot = read_sql(engine, """
        SELECT iata_code, total_records, ontime_pct, cancelled_pct, diverted_pct
        FROM dw.fact_dot_operations WHERE period = :p
    """, p=settings.dot_period)
    m = dot.merge(pipe, on="iata_code", how="left", suffixes=("_dot", "_pipe"))

    records: list[dict] = []
    for _, r in m.iterrows():
        pipe_total = r.get("total_records_pipe")
        dot_total = r["total_records_dot"]
        has = pd.notna(pipe_total) and pipe_total > 0
        # jumlah baris
        diff = abs(float(pipe_total) - float(dot_total)) if has else None
        tol = float(dot_total) * settings.tolerance_count_rel
        records.append({"run_id": run_id, "iata_code": r["iata_code"], "metric": "total_records",
                        "pipeline_value": float(pipe_total) if has else None, "dot_value": float(dot_total),
                        "abs_diff": diff, "tolerance": tol,
                        "within_tolerance": bool(has and diff <= tol)})
        for metric, num_col in (("ontime_pct", "ontime_n"), ("cancelled_pct", "cancelled_n"),
                                ("diverted_pct", "diverted_n")):
            dot_pct = float(r[metric])
            p_pct = 100.0 * float(r[num_col]) / float(pipe_total) if has else None
            d_ = abs(p_pct - dot_pct) if has else None
            records.append({"run_id": run_id, "iata_code": r["iata_code"], "metric": metric,
                            "pipeline_value": p_pct, "dot_value": dot_pct, "abs_diff": d_,
                            "tolerance": settings.tolerance_pp,
                            "within_tolerance": bool(has and d_ <= settings.tolerance_pp)})
    out = pd.DataFrame(records)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM dw.recon_dot"))
        if len(out):
            conn.execute(text("""
                INSERT INTO dw.recon_dot (run_id, iata_code, metric, pipeline_value, dot_value,
                                          abs_diff, tolerance, within_tolerance)
                VALUES (:run_id, :iata_code, :metric, :pipeline_value, :dot_value,
                        :abs_diff, :tolerance, :within_tolerance)
            """), out.astype(object).where(out.notna(), None).to_dict("records"))
    return out
