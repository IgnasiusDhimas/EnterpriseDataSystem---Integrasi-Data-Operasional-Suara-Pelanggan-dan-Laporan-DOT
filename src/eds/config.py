"""Konfigurasi terpusat.

Semua nilai dapat di-override lewat variabel lingkungan atau file `.env`
(lihat `.env.example`). Konstanta bisnis (pemetaan maskapai, tema keluhan)
berada di sini agar mudah diaudit.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# --------------------------------------------------------------------------- #
# Konstanta bisnis
# --------------------------------------------------------------------------- #
# Nama maskapai pada kolom `airline` di dataset tweet -> kode IATA pada flights.csv
TWEET_AIRLINE_TO_IATA: dict[str, str] = {
    "American": "AA",
    "Delta": "DL",
    "Southwest": "WN",
    "United": "UA",
    "US Airways": "US",
    "Virgin America": "VX",
}

# Nilai `negativereason` yang dianggap bertema keterlambatan / pembatalan
DELAY_CANCEL_REASONS: tuple[str, ...] = ("Late Flight", "Cancelled Flight")

ALLOWED_SENTIMENTS: tuple[str, ...] = ("positive", "neutral", "negative")

REASON_NONE = "(none)"            # tweet non-negatif tidak punya alasan
REASON_UNSPECIFIED = "(unspecified)"  # tweet negatif tanpa alasan

_ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


def load_dotenv(path: Path | None = None) -> None:
    """Muat file .env sederhana (KEY=VALUE). Variabel lingkungan yang sudah ada tidak ditimpa."""
    path = path or (PROJECT_ROOT / ".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    # --- koneksi database ---
    db_host: str
    db_port: int
    db_name: str
    admin_user: str
    admin_password: str
    etl_user: str
    etl_password: str
    reader_user: str
    reader_password: str
    # --- lokasi file ---
    raw_dir: Path
    sql_dir: Path
    reference_dir: Path
    log_dir: Path
    output_dir: Path
    # --- nama file sumber ---
    flights_file: str
    airlines_file: str
    airports_file: str
    tweets_db_file: str
    dot_pdf_file: str
    # --- parameter analisis ---
    tweet_tz: str
    delay_threshold_min: int
    target_year: int
    target_month: int
    dot_period: str
    dot_source: str          # auto | pdf | manual
    tolerance_pp: float      # toleransi selisih persentase (poin persentase)
    tolerance_count_rel: float  # toleransi relatif untuk jumlah baris
    min_daily_tweets: int       # ambang minimum tweet per maskapai-hari agar porsi keluhan dianggap andal

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        s = cls(
            db_host=_env("POSTGRES_HOST", "localhost"),
            db_port=int(_env("POSTGRES_PORT", "5432")),
            db_name=_env("POSTGRES_DB", "eds"),
            admin_user=_env("POSTGRES_USER", "postgres"),
            admin_password=_env("POSTGRES_PASSWORD", "postgres"),
            etl_user=_env("EDS_ETL_USER", "eds_etl"),
            etl_password=_env("EDS_ETL_PASSWORD", "etl_change_me"),
            reader_user=_env("EDS_READER_USER", "eds_reader"),
            reader_password=_env("EDS_READER_PASSWORD", "reader_change_me"),
            raw_dir=Path(_env("EDS_RAW_DIR", str(PROJECT_ROOT / "data" / "raw"))),
            sql_dir=PROJECT_ROOT / "sql",
            reference_dir=Path(__file__).resolve().parent / "reference",
            log_dir=Path(_env("EDS_LOG_DIR", str(PROJECT_ROOT / "logs"))),
            output_dir=Path(_env("EDS_OUTPUT_DIR", str(PROJECT_ROOT / "output"))),
            flights_file=_env("EDS_FLIGHTS_FILE", "flights.csv"),
            airlines_file=_env("EDS_AIRLINES_FILE", "airlines.csv"),
            airports_file=_env("EDS_AIRPORTS_FILE", "airports.csv"),
            tweets_db_file=_env("EDS_TWEETS_DB_FILE", "database.sqlite"),
            dot_pdf_file=_env("EDS_DOT_PDF_FILE", "2015AprilATCR_0.pdf"),
            tweet_tz=_env("EDS_TWEET_TZ", "America/Los_Angeles"),
            delay_threshold_min=int(_env("EDS_DELAY_THRESHOLD_MIN", "15")),
            target_year=int(_env("EDS_TARGET_YEAR", "2015")),
            target_month=int(_env("EDS_TARGET_MONTH", "2")),
            dot_period=_env("EDS_DOT_PERIOD", "2015-02"),
            dot_source=_env("EDS_DOT_SOURCE", "auto").lower(),
            tolerance_pp=float(_env("EDS_TOLERANCE_PP", "0.05")),
            tolerance_count_rel=float(_env("EDS_TOLERANCE_COUNT_REL", "0.001")),
            min_daily_tweets=int(_env("EDS_MIN_DAILY_TWEETS", "30")),
        )
        for role in (s.etl_user, s.reader_user):
            if not _ROLE_NAME.match(role):
                raise ValueError(f"Nama role tidak valid: {role!r} (gunakan huruf kecil, angka, underscore)")
        if s.dot_source not in {"auto", "pdf", "manual"}:
            raise ValueError("EDS_DOT_SOURCE harus salah satu dari: auto, pdf, manual")
        return s

    # ------------------------------------------------------------------ #
    def url(self, role: str) -> URL:
        """URL SQLAlchemy untuk role: 'admin' | 'etl' | 'reader'."""
        creds = {
            "admin": (self.admin_user, self.admin_password),
            "etl": (self.etl_user, self.etl_password),
            "reader": (self.reader_user, self.reader_password),
        }
        if role not in creds:
            raise ValueError(f"Role tidak dikenal: {role}")
        user, password = creds[role]
        return URL.create(
            "postgresql+psycopg2",
            username=user,
            password=password or None,
            host=self.db_host,
            port=None if self.db_host.startswith("/") else self.db_port,
            database=self.db_name,
        )

    def raw_path(self, name: str) -> Path:
        return self.raw_dir / name

    @property
    def source_files(self) -> dict[str, Path]:
        return {
            "flights": self.raw_path(self.flights_file),
            "airlines": self.raw_path(self.airlines_file),
            "airports": self.raw_path(self.airports_file),
            "tweets": self.raw_path(self.tweets_db_file),
            "dot_pdf": self.raw_path(self.dot_pdf_file),
        }
