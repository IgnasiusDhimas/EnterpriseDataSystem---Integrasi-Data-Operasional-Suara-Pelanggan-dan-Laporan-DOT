"""Pembuat data SINTETIS untuk pengujian otomatis.

Struktur file meniru lima file sumber asli (airlines.csv, airports.csv, flights.csv,
database.sqlite, laporan DOT PDF). Isinya BUKAN data asli; hanya untuk memastikan kode
berjalan tanpa error dan aturan data quality bekerja.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from eds.extract import FLIGHT_COLUMNS

AIRLINES = [
    ("UA", "United Air Lines Inc."), ("AA", "American Airlines Inc."), ("US", "US Airways Inc."),
    ("F9", "Frontier Airlines Inc."), ("B6", "JetBlue Airways"), ("OO", "Skywest Airlines Inc."),
    ("AS", "Alaska Airlines Inc."), ("NK", "Spirit Air Lines"), ("WN", "Southwest Airlines Co."),
    ("DL", "Delta Air Lines Inc."), ("EV", "Atlantic Southeast Airlines"), ("HA", "Hawaiian Airlines Inc."),
    ("MQ", "American Eagle Airlines Inc."), ("VX", "Virgin America"),
]
AIRPORTS = [
    ("ATL", "Hartsfield-Jackson Atlanta International Airport", "Atlanta", "GA", "USA", 33.64, -84.43),
    ("LAX", "Los Angeles International Airport", "Los Angeles", "CA", "USA", 33.94, -118.41),
    ("ORD", "Chicago O'Hare International Airport", "Chicago", "IL", "USA", 41.98, -87.90),
    ("DFW", "Dallas/Fort Worth International Airport", "Dallas-Fort Worth", "TX", "USA", 32.90, -97.04),
    ("DEN", "Denver International Airport", "Denver", "CO", "USA", 39.86, -104.67),
    ("JFK", "John F. Kennedy International Airport", "New York", "NY", "USA", 40.64, -73.78),
    ("SFO", "San Francisco International Airport", "San Francisco", "CA", "USA", 37.62, -122.38),
    ("SEA", "Seattle-Tacoma International Airport", "Seattle", "WA", "USA", 47.45, -122.31),
    ("LAS", "McCarran International Airport", "Las Vegas", "NV", "USA", 36.08, -115.15),
    ("MCO", "Orlando International Airport", "Orlando", "FL", "USA", 28.43, -81.31),
    ("BOS", "General Edward Lawrence Logan International Airport", "Boston", "MA", "USA", 42.36, -71.01),
    ("PHX", "Phoenix Sky Harbor International Airport", "Phoenix", "AZ", "USA", None, None),
]
TWEET_AIRLINES = ["American", "Delta", "Southwest", "United", "US Airways", "Virgin America"]
REASONS = ["Bad Flight", "Can't Tell", "Cancelled Flight", "Customer Service Issue", "Damaged Luggage",
           "Flight Attendant Complaints", "Flight Booking Problems", "Late Flight", "Lost Luggage", "longlines"]


def make_flights(rng: np.random.Generator, n_feb: int = 3600) -> pd.DataFrame:
    codes = [a[0] for a in AIRLINES]
    ports = [a[0] for a in AIRPORTS]
    rows = []

    def one(year: int, month: int, day: int, airline: str) -> dict:
        o, d = rng.choice(ports, 2, replace=False)
        sched = int(rng.integers(5, 23)) * 100 + int(rng.integers(0, 60))
        cancelled = int(rng.random() < 0.05)
        diverted = int((not cancelled) and rng.random() < 0.01)
        delay = float(np.round(rng.normal(8, 35)))
        r = dict.fromkeys(FLIGHT_COLUMNS, np.nan)
        r.update(YEAR=year, MONTH=month, DAY=day, DAY_OF_WEEK=date(year, month, day).isoweekday(),
                 AIRLINE=airline, FLIGHT_NUMBER=int(rng.integers(1, 6000)), TAIL_NUMBER=f"N{int(rng.integers(100, 999))}XX",
                 ORIGIN_AIRPORT=o, DESTINATION_AIRPORT=d, SCHEDULED_DEPARTURE=sched, DISTANCE=int(rng.integers(200, 2500)),
                 SCHEDULED_ARRIVAL=(sched + 300) % 2400, DIVERTED=diverted, CANCELLED=cancelled)
        if cancelled:
            r["CANCELLATION_REASON"] = rng.choice(list("ABCD"))
        else:
            r.update(DEPARTURE_TIME=float(sched), DEPARTURE_DELAY=delay, ARRIVAL_TIME=float((sched + 300) % 2400))
            if not diverted:
                r["ARRIVAL_DELAY"] = delay
                if delay >= 15:
                    r["AIRLINE_DELAY"] = delay
        return r

    for i in range(n_feb):
        # pastikan 6 maskapai tweet muncul setiap hari
        airline = codes[i % len(codes)]
        rows.append(one(2015, 2, int(i // len(codes)) % 28 + 1, airline))
    for i in range(300):  # baris di luar bulan target (harus tersaring)
        rows.append(one(2015, int(rng.choice([1, 3])), int(rng.integers(1, 28)), codes[i % len(codes)]))
    for i in range(40):   # tahun lain (harus tersaring)
        rows.append(one(2014, 2, int(rng.integers(1, 28)), codes[i % len(codes)]))
    df = pd.DataFrame(rows, columns=FLIGHT_COLUMNS)
    # kotor yang disengaja: kode bandara numerik & duplikat
    idx = df.index[(df["MONTH"] == 2) & (df["YEAR"] == 2015)][:30]
    df.loc[idx, "ORIGIN_AIRPORT"] = "10135"
    df = pd.concat([df, df.iloc[[5, 6, 7]]], ignore_index=True)
    return df


def make_tweets(rng: np.random.Generator, n: int = 800) -> pd.DataFrame:
    base_id = 570_300_000_000_000_000
    rows = []
    for i in range(n):
        sent = rng.choice(["negative", "neutral", "positive"], p=[0.6, 0.2, 0.2])
        reason = None
        if sent == "negative" and rng.random() > 0.03:
            reason = rng.choice(REASONS)
        day = 16 + int(rng.integers(0, 9))
        rows.append({
            "tweet_id": base_id + i, "airline_sentiment": sent,
            "airline_sentiment_confidence": float(rng.random()), "negativereason": reason,
            "negativereason_confidence": float(rng.random()) if reason else None,
            "airline": rng.choice(TWEET_AIRLINES), "airline_sentiment_gold": None, "name": f"user{i}",
            "negativereason_gold": None, "retweet_count": 0,
            "text": f"@airline tes, dengan koma\nbaris baru dan \"kutip\" #{i}",
            "tweet_coord": None,
            "tweet_created": f"2015-02-{day:02d} {int(rng.integers(0, 24)):02d}:{int(rng.integers(0, 60)):02d}:00 -0800",
            "tweet_location": None, "user_timezone": "Pacific Time (US & Canada)",
        })
    df = pd.DataFrame(rows)
    df = pd.concat([df, df.iloc[[0, 1, 2, 3, 4, 5]]], ignore_index=True)  # 6 duplikat tweet_id
    df.loc[len(df)] = {**df.iloc[10].to_dict(), "tweet_id": base_id + 9001, "tweet_created": "bukan-tanggal"}
    df.loc[len(df)] = {**df.iloc[11].to_dict(), "tweet_id": base_id + 9002, "airline": "Alaska"}
    return df


def _agg(flights: pd.DataFrame, airline: str) -> dict:
    f = flights[(flights["YEAR"] == 2015) & (flights["MONTH"] == 2) & (flights["AIRLINE"] == airline)]
    normal = (f["CANCELLED"] == 0) & (f["DIVERTED"] == 0)
    total = len(f)
    ontime = int((normal & (f["ARRIVAL_DELAY"] < 15)).sum())
    delayed = int((normal & (f["ARRIVAL_DELAY"] >= 15)).sum())
    cancelled = int((f["CANCELLED"] == 1).sum())
    diverted = int((f["DIVERTED"] == 1).sum())
    carrier = delayed - (delayed * 10 // 100) - (delayed * 20 // 100) - (delayed * 30 // 100)
    return {"total": total, "ontime": ontime, "cancelled": cancelled, "diverted": diverted,
            "carrier": carrier, "weather": delayed * 10 // 100, "nas": delayed * 20 // 100,
            "security": 0, "late": delayed * 30 // 100}


def _fmt_row(label: str, a: dict) -> str:
    def pct(x: int) -> str:
        return f"{100 * x / a['total']:.2f}%"
    parts = [str(a["total"]), str(a["ontime"]), pct(a["ontime"]), str(a["cancelled"]), pct(a["cancelled"]),
             str(a["diverted"]), pct(a["diverted"])]
    for k in ("carrier", "weather", "nas", "security", "late"):
        parts += [str(a[k]), pct(a[k])]
    return f"{label} " + " ".join(parts)


def make_pdf(path: Path, flights: pd.DataFrame, verbatim_path: Path, tamper: bool = False,
             break_complaints: bool = False) -> None:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas

    sections: dict[str, list[str]] = {}
    cur = None
    for raw in verbatim_path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("["):
            cur = raw.split("]")[0].strip("[")
            sections[cur] = []
        elif cur and raw.strip() and not raw.startswith("#"):
            sections[cur].append(raw)

    aggs = {a[0]: _agg(flights, a[0]) for a in AIRLINES}
    order = [("AMERICAN**", None), ("-AMERICAN", "AA"), ("-US AIRWAYS", "US"), ("ALASKA", "AS"), ("JETBLUE", "B6"),
             ("DELTA", "DL"), ("EXPRESSJET", "EV"), ("FRONTIER", "F9"), ("HAWAIIAN", "HA"), ("ENVOY", "MQ"),
             ("SPIRIT****", "NK"), ("SKYWEST", "OO"), ("UNITED", "UA"), ("VIRGIN AMERICA", "VX"),
             ("SOUTHWEST***", "WN"), ("TOTAL", "ALL")]
    keys = ["total", "ontime", "cancelled", "diverted", "carrier", "weather", "nas", "security", "late"]
    combined = {k: aggs["AA"][k] + aggs["US"][k] for k in keys}
    total = {k: sum(aggs[a[0]][k] for a in AIRLINES) for k in keys}
    if tamper:
        shift = max(1, aggs["DL"]["ontime"] // 3)  # selisih besar tetapi konsisten internal
        aggs["DL"]["ontime"] -= shift
        aggs["DL"]["carrier"] += shift
        total["ontime"] -= shift
        total["carrier"] += shift
    lines = []
    for label, code in order:
        a = combined if code is None else total if code == "ALL" else aggs[code]
        lines.append(_fmt_row(label, a))

    c = canvas.Canvas(str(path), pagesize=landscape(A4))
    c.setFont("Courier", 6.5)

    def page(title_lines: list[str], body: list[str]) -> None:
        y = 560
        for t in title_lines + body:
            c.drawString(20, y, t)
            y -= 10
        c.showPage()
        c.setFont("Courier", 6.5)

    page(["TABLE 9. CAUSES OF DELAY*, BY CARRIER", "CAUSES OF DELAY",
          "CARRIER TOTAL RECORDS ONTIME % ONTIME CANCELLED % CANCELLED DIVERTED % DIVERTED"], lines)
    def split_first(row: str) -> str:  # meniru pdfplumber: "59" -> "5 9" pada kolom pertama
        import re
        m = re.match(r"^(.*?)\s+(\d{2})(\s+.*)$", row)
        return f"{m.group(1)} {m.group(2)[0]} {m.group(2)[1]}{m.group(3)}" if m else row

    t3_rows = [split_first(r) if not r.startswith("TOTAL") else r for r in sections["TABLE3"]]
    if break_complaints:  # meniru kegagalan ekstraksi nyata: baris tabel 3 tidak terbaca utuh
        t3_rows = [r.rsplit(" ", 3)[0] for r in t3_rows]
    page(["Table 3 AIR TRAVEL CONSUMER REPORT", "COMPLAINTS AGAINST U.S. AIRLINES", "BY COMPLAINT CATEGORY*",
          "FEBRUARY 2015"], t3_rows)
    page(["TABLE 6", "CONSUMER COMPLAINTS: RANKINGS", "U.S. AIRLINES *"], sections["TABLE6"])
    c.save()


def build_dataset(target: Path, verbatim_path: Path, seed: int = 42, tamper_pdf: bool = False,
                  break_complaints: bool = False) -> dict:
    target.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    pd.DataFrame(AIRLINES, columns=["IATA_CODE", "AIRLINE"]).to_csv(target / "airlines.csv", index=False)
    pd.DataFrame(AIRPORTS, columns=["IATA_CODE", "AIRPORT", "CITY", "STATE", "COUNTRY", "LATITUDE", "LONGITUDE"]) \
        .to_csv(target / "airports.csv", index=False)
    flights = make_flights(rng)
    flights.to_csv(target / "flights.csv", index=False)
    tweets = make_tweets(rng)
    db = target / "database.sqlite"
    if db.exists():
        db.unlink()
    conn = sqlite3.connect(db)
    tweets.to_sql("Tweets", conn, index=False)
    conn.close()
    make_pdf(target / "2015AprilATCR_0.pdf", flights, verbatim_path, tamper=tamper_pdf,
             break_complaints=break_complaints)
    return {"flights": flights, "tweets": tweets}
