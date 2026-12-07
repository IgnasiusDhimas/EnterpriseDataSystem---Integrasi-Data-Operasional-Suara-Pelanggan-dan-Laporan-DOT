"""Ekstraksi dari sumber: CSV penerbangan, SQLite tweet. (PDF ada di pdf_dot.py)"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from pathlib import Path
from typing import Iterator

import pandas as pd

log = logging.getLogger(__name__)

FLIGHT_INT = ["YEAR", "MONTH", "DAY", "DAY_OF_WEEK", "FLIGHT_NUMBER", "SCHEDULED_DEPARTURE",
              "DISTANCE", "SCHEDULED_ARRIVAL", "DIVERTED", "CANCELLED"]
FLIGHT_FLOAT = ["DEPARTURE_TIME", "DEPARTURE_DELAY", "TAXI_OUT", "WHEELS_OFF", "SCHEDULED_TIME",
                "ELAPSED_TIME", "AIR_TIME", "WHEELS_ON", "TAXI_IN", "ARRIVAL_TIME", "ARRIVAL_DELAY",
                "AIR_SYSTEM_DELAY", "SECURITY_DELAY", "AIRLINE_DELAY", "LATE_AIRCRAFT_DELAY", "WEATHER_DELAY"]
FLIGHT_TEXT = ["AIRLINE", "TAIL_NUMBER", "ORIGIN_AIRPORT", "DESTINATION_AIRPORT", "CANCELLATION_REASON"]
FLIGHT_COLUMNS = FLIGHT_INT + FLIGHT_FLOAT + FLIGHT_TEXT  # 31 kolom

AIRLINES_COLUMNS = ["IATA_CODE", "AIRLINE"]
AIRPORTS_COLUMNS = ["IATA_CODE", "AIRPORT", "CITY", "STATE", "COUNTRY", "LATITUDE", "LONGITUDE"]

TWEET_COLUMNS = ["tweet_id", "airline_sentiment", "airline_sentiment_confidence", "negativereason",
                 "negativereason_confidence", "airline", "airline_sentiment_gold", "negativereason_gold",
                 "retweet_count", "text", "tweet_coord", "tweet_created", "tweet_location", "user_timezone"]


class SourceError(RuntimeError):
    """Kesalahan pada file sumber (hilang / kolom tidak sesuai)."""


def require_file(path: Path) -> Path:
    if not Path(path).exists():
        raise SourceError(
            f"File sumber tidak ditemukan: {path}\n"
            "Letakkan kelima file data di folder data/raw/ (lihat README, bagian 'Menyiapkan data')."
        )
    return Path(path)


def sha256_file(path: Path, block: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_columns(found: list[str], expected: list[str], name: str) -> None:
    missing = [c for c in expected if c not in found]
    if missing:
        raise SourceError(f"{name}: kolom berikut tidak ditemukan: {missing}. Kolom yang ada: {found}")


def read_airlines(path: Path) -> pd.DataFrame:
    df = pd.read_csv(require_file(path), dtype=str)
    df.columns = [c.strip().upper() for c in df.columns]
    _check_columns(list(df.columns), AIRLINES_COLUMNS, "airlines.csv")
    df = df[AIRLINES_COLUMNS].rename(columns=str.lower)
    return df


def read_airports(path: Path) -> pd.DataFrame:
    df = pd.read_csv(require_file(path), dtype=str)
    df.columns = [c.strip().upper() for c in df.columns]
    _check_columns(list(df.columns), AIRPORTS_COLUMNS, "airports.csv")
    df = df[AIRPORTS_COLUMNS].rename(columns=str.lower)
    for c in ("latitude", "longitude"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _coerce_flights(chunk: pd.DataFrame) -> pd.DataFrame:
    out = chunk.copy()
    for c in FLIGHT_INT:
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("Int64")
    for c in FLIGHT_FLOAT:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    for c in FLIGHT_TEXT:
        out[c] = out[c].astype("string").str.strip()
    out.columns = [c.lower() for c in out.columns]
    return out


def iter_flights(path: Path, year: int, month: int, chunksize: int = 250_000) -> Iterator[tuple[pd.DataFrame, int]]:
    """Baca flights.csv per bagian; hanya baris (year, month) target yang dikembalikan.

    Yields (dataframe_terfilter, jumlah_baris_chunk_asli). Dengan begitu total baris
    sumber tetap tercatat di manifest walaupun hanya satu bulan yang dimuat.
    """
    require_file(path)
    header_checked = False
    for chunk in pd.read_csv(path, dtype=str, chunksize=chunksize):
        chunk.columns = [c.strip().upper() for c in chunk.columns]
        if not header_checked:
            _check_columns(list(chunk.columns), FLIGHT_COLUMNS, "flights.csv")
            header_checked = True
        y = pd.to_numeric(chunk["YEAR"], errors="coerce")
        m = pd.to_numeric(chunk["MONTH"], errors="coerce")
        selected = chunk.loc[(y == year) & (m == month), FLIGHT_COLUMNS]
        yield _coerce_flights(selected), len(chunk)


def read_tweets(path: Path) -> pd.DataFrame:
    """Baca tabel tweet dari database.sqlite. Kolom `name` (nama pengguna) langsung dibuang."""
    require_file(path)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        table = None
        for t in tables:
            cols = [r[1].lower() for r in conn.execute(f'PRAGMA table_info("{t}")')]
            if "tweet_id" in cols and "airline_sentiment" in cols:
                table = t
                break
        if table is None:
            raise SourceError(f"database.sqlite: tabel tweet tidak ditemukan. Tabel yang ada: {tables}")
        df = pd.read_sql_query(f'SELECT * FROM "{table}" ORDER BY rowid', conn)
    finally:
        conn.close()
    df.columns = [c.strip().lower() for c in df.columns]
    _check_columns(list(df.columns), TWEET_COLUMNS, f"database.sqlite ({table})")
    log.info("Tabel tweet: %s (%d baris); kolom 'name' dibuang untuk privasi", table, len(df))
    return df[TWEET_COLUMNS].copy()
