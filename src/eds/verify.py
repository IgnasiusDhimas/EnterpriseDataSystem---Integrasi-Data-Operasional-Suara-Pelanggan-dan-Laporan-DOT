"""Verifikasi independen hasil pipeline.

    python -m eds.verify

Menghitung ulang metrik tiap maskapai-hari LANGSUNG dari file mentah dengan jalur kode berbeda
(pandas, bukan SQL pipeline; tanggal tweet diambil dari teks `tweet_created` tanpa konversi zona waktu),
lalu membandingkannya dengan `dw.v_airline_day` dan korelasi di `eds.analysis`.
Semua angka harus identik. Hasil ditulis ke output/verification_report.csv.
"""
from __future__ import annotations

import sqlite3
import sys

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .analysis import compute
from .config import TWEET_AIRLINE_TO_IATA, Settings
from .db import make_engine, read_sql

COUNT_COLS = ["flights_total", "flights_delayed", "flights_cancelled",
              "tweets_total", "tweets_negative", "tweets_neg_delay_cancel"]


def recompute_flights(s: Settings) -> pd.DataFrame:
    parts = []
    cols = ["YEAR", "MONTH", "DAY", "AIRLINE", "ARRIVAL_DELAY", "CANCELLED", "DIVERTED"]
    for ch in pd.read_csv(s.source_files["flights"], usecols=cols, chunksize=500_000):
        ch = ch[(ch["YEAR"] == s.target_year) & (ch["MONTH"] == s.target_month)]
        if ch.empty:
            continue
        normal = (ch["CANCELLED"] == 0) & (ch["DIVERTED"] == 0)
        ch = ch.assign(delayed=(normal & (ch["ARRIVAL_DELAY"] >= s.delay_threshold_min)).astype(int),
                       cancelled=(ch["CANCELLED"] == 1).astype(int), one=1)
        parts.append(ch.groupby(["DAY", "AIRLINE"], as_index=False)[["one", "delayed", "cancelled"]].sum())
    f = pd.concat(parts).groupby(["DAY", "AIRLINE"], as_index=False).sum()
    f["date"] = pd.to_datetime(dict(year=s.target_year, month=s.target_month, day=f["DAY"]))
    return f.rename(columns={"AIRLINE": "iata_code", "one": "flights_total", "delayed": "flights_delayed",
                             "cancelled": "flights_cancelled"})[["date", "iata_code", "flights_total",
                                                                 "flights_delayed", "flights_cancelled"]]


def recompute_tweets(s: Settings) -> pd.DataFrame:
    conn = sqlite3.connect(f"file:{s.source_files['tweets']}?mode=ro", uri=True)
    try:
        table = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")][0]
        for t in [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
            cols = [r[1].lower() for r in conn.execute(f'PRAGMA table_info("{t}")')]
            if "tweet_id" in cols and "airline_sentiment" in cols:
                table = t
        df = pd.read_sql_query(f'SELECT tweet_id, airline, airline_sentiment, negativereason, tweet_created '
                               f'FROM "{table}" ORDER BY rowid', conn)
    finally:
        conn.close()
    df = df.drop_duplicates("tweet_id", keep="first")
    df = df[df["tweet_created"].astype("string").str.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [+-]\d{4}$").fillna(False)]
    df = df[df["airline_sentiment"].isin(["positive", "neutral", "negative"])]
    offsets = df["tweet_created"].str[-5:].unique()
    if len(offsets) != 1 or offsets[0] != "-0800":
        raise SystemExit(f"Offset zona waktu tweet tidak seragam -0800: {offsets}; verifikasi ini mengasumsikan PST")
    df["date"] = pd.to_datetime(df["tweet_created"].str[:10])        # tanggal lokal apa adanya
    df["iata_code"] = df["airline"].map(TWEET_AIRLINE_TO_IATA)
    df = df.dropna(subset=["iata_code"])
    neg = df["airline_sentiment"] == "negative"
    theme = neg & df["negativereason"].isin(["Late Flight", "Cancelled Flight"])
    df = df.assign(tweets_total=1, tweets_negative=neg.astype(int), tweets_neg_delay_cancel=theme.astype(int))
    return df.groupby(["date", "iata_code"], as_index=False)[["tweets_total", "tweets_negative",
                                                              "tweets_neg_delay_cancel"]].sum()


def main() -> int:
    s = Settings.from_env()
    print("Menghitung ulang dari file mentah (jalur independen) ...")
    flights, tweets = recompute_flights(s), recompute_tweets(s)
    w0, w1 = tweets["date"].min(), tweets["date"].max()
    mine = flights[(flights["date"] >= w0) & (flights["date"] <= w1) &
                   flights["iata_code"].isin(TWEET_AIRLINE_TO_IATA.values())]
    mine = mine.merge(tweets, on=["date", "iata_code"], how="left").fillna(0)
    for c in COUNT_COLS:
        mine[c] = mine[c].astype(int)

    dw = read_sql(make_engine(s, "reader"), "SELECT * FROM dw.v_airline_day")
    dw["date"] = pd.to_datetime(dw["date"])
    m = mine.merge(dw[["date", "iata_code"] + COUNT_COLS + ["disruption_rate", "share_neg_delay_cancel"]],
                   on=["date", "iata_code"], how="outer", suffixes=("_mentah", "_dw"), indicator=True)
    report = []
    ok_all = True
    only = m[m["_merge"] != "both"]
    if len(only):
        ok_all = False
        print(f"BARIS TIDAK SEJAJAR: {len(only)} maskapai-hari hanya ada di salah satu sisi")
    both = m[m["_merge"] == "both"]
    for c in COUNT_COLS:
        diff = (both[c + "_mentah"] != both[c + "_dw"])
        report.append({"cek": f"{c}: mentah == data warehouse", "baris": len(both), "selisih": int(diff.sum())})
        ok_all &= not diff.any()

    # korelasi utama dihitung ulang dari tabel mentah
    raw = mine.assign(disruption_rate=(mine["flights_delayed"] + mine["flights_cancelled"]) / mine["flights_total"],
                      share=mine["tweets_neg_delay_cancel"] / mine["tweets_total"].where(mine["tweets_total"] > 0))
    sub = raw[raw["tweets_total"] >= s.min_daily_tweets].dropna(subset=["share"])
    rho_raw, p_raw = spearmanr(sub["disruption_rate"], sub["share"])
    main = compute(dw, s.min_daily_tweets)
    row = main[(main["skenario"].str.startswith(f"gabungan, minimal {s.min_daily_tweets}")) &
               (main["x"] == "disruption_rate")].iloc[0]
    both_nan = bool(np.isnan(rho_raw) and np.isnan(row["rho"]))   # tidak cukup data: keduanya tidak terdefinisi
    same = (both_nan or bool(np.isclose(rho_raw, row["rho"], atol=1e-9))) and len(sub) == int(row["n"])
    report.append({"cek": "Spearman gabungan (jalur mentah) == eds.analysis", "baris": len(sub),
                   "selisih": 0 if same else 1})
    ok_all &= bool(same)

    out = pd.DataFrame(report)
    s.output_dir.mkdir(parents=True, exist_ok=True)
    out.to_csv(s.output_dir / "verification_report.csv", index=False)
    pd.set_option("display.width", 160, "display.max_colwidth", 70)
    print(out.to_string(index=False))
    print(f"\nSpearman jalur mentah: rho={rho_raw:.4f} p={p_raw:.4f} n={len(sub)}")
    print("\nHASIL VERIFIKASI:", "SEMUA IDENTIK" if ok_all else "ADA SELISIH (lihat tabel)")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
