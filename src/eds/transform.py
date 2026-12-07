"""Transformasi data tweet (deterministik; tanpa efek samping)."""
from __future__ import annotations

from dataclasses import dataclass, asdict

import pandas as pd

from .config import (ALLOWED_SENTIMENTS, DELAY_CANCEL_REASONS, REASON_NONE, REASON_UNSPECIFIED,
                     TWEET_AIRLINE_TO_IATA)

TWEET_TS_FORMAT = "%Y-%m-%d %H:%M:%S %z"


@dataclass
class TweetStats:
    raw_rows: int = 0
    ts_parsed_rows: int = 0          # tweet_created berhasil di-parse
    offset_distinct: int = 0         # jumlah offset zona waktu berbeda pada data asli
    offset_modal_share: float = 0.0  # proporsi tweet dengan offset paling umum
    airline_mapped_rows: int = 0
    sentiment_valid_rows: int = 0
    duplicate_rows_removed: int = 0
    clean_rows: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def transform_tweets(raw: pd.DataFrame, tz: str) -> tuple[pd.DataFrame, TweetStats]:
    """Kembalikan (tweets_clean, statistik).

    Langkah: parse waktu -> UTC -> tanggal pada zona acuan `tz`; petakan nama maskapai ke
    kode IATA; normalisasi alasan keluhan; tandai tema keterlambatan/pembatalan;
    buang baris tidak valid; deduplikasi tweet_id (simpan kemunculan pertama).
    """
    df = raw.copy()
    stats = TweetStats(raw_rows=len(df))

    df["tweet_id"] = pd.to_numeric(df["tweet_id"], errors="coerce").astype("Int64")
    created = df["tweet_created"].astype("string")
    ts = pd.to_datetime(created, format=TWEET_TS_FORMAT, utc=True, errors="coerce")
    stats.ts_parsed_rows = int(ts.notna().sum())

    offsets = created.str.strip().str[-5:]
    valid_offsets = offsets[ts.notna()]
    if len(valid_offsets):
        counts = valid_offsets.value_counts()
        stats.offset_distinct = int(len(counts))
        stats.offset_modal_share = float(counts.iloc[0] / len(valid_offsets))

    df["tweet_ts_utc"] = ts
    df["iata_code"] = df["airline"].astype("string").str.strip().map(TWEET_AIRLINE_TO_IATA)
    stats.airline_mapped_rows = int(df["iata_code"].notna().sum())

    sentiment = df["airline_sentiment"].astype("string").str.strip().str.lower()
    df["airline_sentiment"] = sentiment
    sentiment_ok = sentiment.isin(ALLOWED_SENTIMENTS)
    stats.sentiment_valid_rows = int(sentiment_ok.sum())

    reason = df["negativereason"].astype("string").str.strip()
    reason = reason.where(reason.notna() & (reason != ""), other=pd.NA)
    reason_name = reason.copy()
    reason_name = reason_name.fillna(REASON_NONE)
    reason_name = reason_name.where(~((sentiment == "negative") & reason.isna()), other=REASON_UNSPECIFIED)
    df["reason_name"] = reason_name
    df["is_delay_cancel_theme"] = (sentiment == "negative") & reason_name.isin(DELAY_CANCEL_REASONS)

    local = ts.dt.tz_convert(tz)
    df["tweet_date"] = local.dt.strftime("%Y-%m-%d")

    keep = df["tweet_id"].notna() & ts.notna() & df["iata_code"].notna() & sentiment_ok
    df = df.loc[keep].copy()
    before = len(df)
    df = df.drop_duplicates(subset="tweet_id", keep="first")
    stats.duplicate_rows_removed = before - len(df)
    stats.clean_rows = len(df)

    clean = df[["tweet_id", "iata_code", "airline_sentiment", "reason_name",
                "is_delay_cancel_theme", "tweet_ts_utc", "tweet_date"]].reset_index(drop=True)
    return clean, stats
