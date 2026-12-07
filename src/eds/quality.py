"""Data quality terukur pada lima dimensi: Completeness, Uniqueness, Validity, Consistency, Accuracy.

Setiap aturan menghasilkan (passed, total, score%) dan dibandingkan dengan ambang batas.
Hasil disimpan di ops.dq_result sehingga dapat diaudit dan ditampilkan di dashboard.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import ALLOWED_SENTIMENTS, TWEET_AIRLINE_TO_IATA, Settings
from .transform import TweetStats

log = logging.getLogger(__name__)


@dataclass
class DQRow:
    check_id: str
    source: str
    dimension: str
    rule: str
    passed: int
    total: int
    threshold: float
    status: str
    score: float
    detail: str = ""


class DataQuality:
    def __init__(self, engine: Engine, run_id: int):
        self.engine = engine
        self.run_id = run_id
        self.rows: list[DQRow] = []

    def add(self, check_id: str, source: str, dimension: str, rule: str, passed: int, total: int,
            threshold: float, detail: str = "", informational: bool = False) -> None:
        passed, total = int(passed or 0), int(total or 0)
        score = round(100.0 * passed / total, 4) if total > 0 else 100.0
        if informational:
            status = "INFO"
        else:
            status = "PASS" if score >= threshold else "FAIL"
        if total == 0:
            detail = (detail + " " if detail else "") + "(tidak ada data untuk diperiksa)"
        self.rows.append(DQRow(check_id, source, dimension, rule, passed, total, threshold, status, score, detail))

    def _one(self, query: str, **params):
        with self.engine.connect() as conn:
            return conn.execute(text(query), params).one()

    def flush(self) -> pd.DataFrame:
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM ops.dq_result WHERE run_id = :r"), {"r": self.run_id})
            for r in self.rows:
                conn.execute(text("""
                    INSERT INTO ops.dq_result (run_id, check_id, source, dimension, rule, passed, total,
                                               score, threshold, status, detail)
                    VALUES (:run_id, :check_id, :source, :dimension, :rule, :passed, :total,
                            :score, :threshold, :status, :detail)
                """), {"run_id": self.run_id, **r.__dict__})
        return pd.DataFrame([r.__dict__ for r in self.rows])


def run_quality_checks(engine: Engine, run_id: int, settings: Settings, tweet_stats: TweetStats,
                       dot_method: str, dot_detail: str = "") -> pd.DataFrame:
    dq = DataQuality(engine, run_id)
    allowed_airlines = list(TWEET_AIRLINE_TO_IATA.keys())

    # ------------------------------ Completeness ------------------------------ #
    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE NULLIF(TRIM(tweet_created), '') IS NOT NULL
                                  AND NULLIF(TRIM(airline), '') IS NOT NULL
                                  AND NULLIF(TRIM(airline_sentiment), '') IS NOT NULL),
               COUNT(*) FROM stg.tweets""")
    dq.add("C-TW-01", "tweets", "Completeness", "tweet_created, airline, airline_sentiment terisi", r[0], r[1], 99)

    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE NULLIF(TRIM(negativereason), '') IS NOT NULL),
               COUNT(*) FROM stg.tweets WHERE airline_sentiment = 'negative'""")
    dq.add("C-TW-02", "tweets", "Completeness", "tweet negatif memiliki negativereason", r[0], r[1], 95)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE NULLIF(TRIM(tweet_coord), '') IS NOT NULL), COUNT(*)
                   FROM stg.tweets""")
    dq.add("I-TW-03", "tweets", "Completeness", "tweet_coord terisi (informasi; wajar jarang terisi)",
           r[0], r[1], 0, informational=True)

    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE NULLIF(TRIM(airline), '') IS NOT NULL AND month IS NOT NULL
                                  AND day IS NOT NULL AND flight_number IS NOT NULL
                                  AND NULLIF(TRIM(origin_airport), '') IS NOT NULL
                                  AND NULLIF(TRIM(destination_airport), '') IS NOT NULL),
               COUNT(*) FROM stg.flights""")
    dq.add("C-FL-01", "flights", "Completeness", "kolom kunci penerbangan terisi", r[0], r[1], 99)

    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE arrival_delay IS NOT NULL), COUNT(*)
        FROM stg.flights WHERE COALESCE(cancelled,0) = 0 AND COALESCE(diverted,0) = 0""")
    dq.add("C-FL-02", "flights", "Completeness",
           "arrival_delay terisi pada penerbangan yang beroperasi normal (dibatalkan/dialihkan dikecualikan)",
           r[0], r[1], 99)

    # ------------------------------- Uniqueness ------------------------------- #
    r = dq._one("""SELECT COUNT(DISTINCT tweet_id), COUNT(*) FROM stg.tweets""")
    dq.add("U-TW-01", "tweets (mentah)", "Uniqueness", "tweet_id unik pada data mentah", r[0], r[1], 100,
           detail=f"duplikat dibuang saat transformasi: {tweet_stats.duplicate_rows_removed}")

    r = dq._one("SELECT COUNT(DISTINCT tweet_id), COUNT(*) FROM stg.tweets_clean")
    dq.add("U-TW-02", "tweets (bersih)", "Uniqueness", "tweet_id unik setelah deduplikasi", r[0], r[1], 100)

    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE rn = 1), COUNT(*) FROM (
            SELECT ROW_NUMBER() OVER (PARTITION BY year, month, day, airline, flight_number,
                                      origin_airport, destination_airport, scheduled_departure) AS rn
            FROM stg.flights) x""")
    dq.add("U-FL-01", "flights", "Uniqueness",
           "kombinasi (tanggal, maskapai, no. penerbangan, asal, tujuan, jadwal berangkat) unik",
           r[0], r[1], 99.9)

    # -------------------------------- Validity -------------------------------- #
    r = dq._one("""SELECT COUNT(*) FILTER (WHERE airline = ANY(:a)), COUNT(*) FROM stg.tweets""",
                a=allowed_airlines)
    dq.add("V-TW-01", "tweets", "Validity", f"airline termasuk 6 nilai yang diizinkan {allowed_airlines}",
           r[0], r[1], 100)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE airline_sentiment = ANY(:s)), COUNT(*) FROM stg.tweets""",
                s=list(ALLOWED_SENTIMENTS))
    dq.add("V-TW-02", "tweets", "Validity", f"airline_sentiment termasuk {list(ALLOWED_SENTIMENTS)}",
           r[0], r[1], 100)

    dq.add("V-TW-03", "tweets", "Validity", "tweet_created dapat di-parse (format YYYY-MM-DD HH:MM:SS +ZZZZ)",
           tweet_stats.ts_parsed_rows, tweet_stats.raw_rows, 99)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE f.airline IN (SELECT iata_code FROM stg.airlines)), COUNT(*)
                   FROM stg.flights f""")
    dq.add("V-FL-01", "flights", "Validity", "kode maskapai ada di airlines.csv", r[0], r[1], 100)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE f.origin_airport IN (SELECT iata_code FROM stg.airports)), COUNT(*)
                   FROM stg.flights f""")
    dq.add("V-FL-02", "flights", "Validity", "origin_airport ada di airports.csv", r[0], r[1], 99)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE f.destination_airport IN (SELECT iata_code FROM stg.airports)), COUNT(*)
                   FROM stg.flights f""")
    dq.add("V-FL-03", "flights", "Validity", "destination_airport ada di airports.csv", r[0], r[1], 99)

    r = dq._one("""SELECT COUNT(*) FILTER (WHERE cancelled IN (0,1) AND diverted IN (0,1)), COUNT(*)
                   FROM stg.flights""")
    dq.add("V-FL-04", "flights", "Validity", "cancelled dan diverted hanya bernilai 0 atau 1", r[0], r[1], 100)

    # ------------------------------- Consistency ------------------------------ #
    dq.add("K-TW-01", "tweets", "Consistency",
           f"tweet berhasil dinormalisasi ke satu acuan tanggal ({settings.tweet_tz})",
           tweet_stats.ts_parsed_rows, tweet_stats.raw_rows, 99)
    dq.add("K-TW-02", "tweets", "Consistency", "semua timestamp memakai offset zona waktu yang sama",
           round(tweet_stats.offset_modal_share * tweet_stats.ts_parsed_rows), tweet_stats.ts_parsed_rows, 99,
           detail=f"offset berbeda: {tweet_stats.offset_distinct}")

    r = dq._one("""
        SELECT COUNT(*) FILTER (WHERE (cancelled = 1 AND cancellation_reason IS NOT NULL AND arrival_delay IS NULL)
                                   OR (cancelled = 0 AND cancellation_reason IS NULL)),
               COUNT(*) FROM stg.flights""")
    dq.add("K-FL-01", "flights", "Consistency",
           "status pembatalan konsisten (dibatalkan => ada alasan & tanpa arrival_delay; tidak dibatalkan => tanpa alasan)",
           r[0], r[1], 99)

    n_scope = dq._one("SELECT COUNT(*) FROM dw.dim_airline WHERE in_tweet_scope")[0]
    dq.add("K-X-01", "lintas sumber", "Consistency",
           "6 maskapai pada tweet dapat dipetakan ke kode maskapai yang ada di flights/airlines",
           n_scope, len(TWEET_AIRLINE_TO_IATA), 100)

    # --------------------- Completeness: cakupan tweet harian ---------------------- #
    with engine.connect() as conn:
        cov = pd.read_sql_query(text("SELECT date, iata_code, tweets_total FROM dw.v_airline_day"), conn)
    if len(cov):
        ok = cov["tweets_total"] >= settings.min_daily_tweets
        weak = cov[~ok].groupby("iata_code").size().sort_index()
        days = cov.groupby("iata_code").size()
        detail = (f"ambang {settings.min_daily_tweets} tweet per maskapai-hari; hari di bawah ambang: " +
                  (", ".join(f"{k} {v}/{days[k]}" for k, v in weak.items()) or "tidak ada"))
    else:
        ok, detail = pd.Series(dtype=bool), "jendela tweet kosong"
    dq.add("C-X-01", "tweets x jendela waktu", "Completeness",
           "maskapai-hari pada jendela tweet memiliki tweet yang cukup (volume harian andal untuk porsi keluhan)",
           int(ok.sum()), len(ok), 90, detail=detail)

    # -------------------------------- Accuracy -------------------------------- #
    with engine.connect() as conn:
        recon = pd.read_sql_query(text("SELECT * FROM dw.recon_dot"), conn)
    labels = {"total_records": ("A-DOT-01", "jumlah penerbangan per maskapai vs Tabel 9 DOT"),
              "ontime_pct": ("A-DOT-02", "persen tepat waktu per maskapai vs Tabel 9 DOT"),
              "cancelled_pct": ("A-DOT-03", "persen dibatalkan per maskapai vs Tabel 9 DOT"),
              "diverted_pct": ("A-DOT-04", "persen dialihkan per maskapai vs Tabel 9 DOT")}
    for metric, (cid, rule) in labels.items():
        sub = recon[recon["metric"] == metric]
        bad = sub[~sub["within_tolerance"].astype(bool)]
        tol = (f"toleransi {settings.tolerance_count_rel:.3%} dari jumlah DOT" if metric == "total_records"
               else f"toleransi {settings.tolerance_pp} poin persentase")
        detail = tol
        if len(bad):
            detail += "; di luar toleransi: " + ", ".join(
                f"{r.iata_code} (selisih {float(r.abs_diff):.3f})" if pd.notna(r.abs_diff) else f"{r.iata_code} (tidak ada data)"
                for r in bad.itertuples())
        dq.add(cid, "flights vs DOT", "Accuracy", rule, len(sub) - len(bad), len(sub), 100, detail=detail)

    dq.add("I-DOT-05", "dokumen DOT", "Accuracy",
           "metode pengambilan tabel DOT (pdf = ekstraksi otomatis; manual = transkripsi cadangan; mixed = campuran)",
           1 if dot_method == "pdf" else 0, 1, 0, detail=dot_detail or f"metode: {dot_method}", informational=True)

    result = dq.flush()
    fails = result[result["status"] == "FAIL"]
    log.info("Data quality: %d aturan, %d PASS, %d FAIL, %d INFO", len(result),
             (result["status"] == "PASS").sum(), len(fails), (result["status"] == "INFO").sum())
    return result
