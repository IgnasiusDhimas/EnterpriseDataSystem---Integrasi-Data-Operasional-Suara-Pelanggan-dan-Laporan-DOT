"""Utilitas database (PostgreSQL)."""
from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Sequence

import pandas as pd
from psycopg2 import sql as pgsql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from .config import Settings

log = logging.getLogger(__name__)


def make_engine(settings: Settings, role: str) -> Engine:
    return create_engine(settings.url(role), pool_pre_ping=True, future=True)


def run_sql_file(engine: Engine, path: Path, replacements: dict[str, str] | None = None) -> None:
    """Jalankan satu file SQL (boleh berisi banyak pernyataan)."""
    sql_text = Path(path).read_text(encoding="utf-8")
    for key, value in (replacements or {}).items():
        sql_text = sql_text.replace(key, value)
    conn = engine.raw_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql_text)
        conn.commit()
    finally:
        conn.close()


def copy_df(engine: Engine, table: str, df: pd.DataFrame, columns: Sequence[str]) -> int:
    """Muat DataFrame ke tabel dengan COPY (jauh lebih cepat daripada INSERT)."""
    if df.empty:
        return 0
    buf = io.StringIO()
    df[list(columns)].to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    conn = engine.raw_connection()
    try:
        with conn.cursor() as cur:
            cur.copy_expert(
                f"COPY {table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT csv, NULL '')", buf
            )
        conn.commit()
    finally:
        conn.close()
    return len(df)


def scalar(engine: Engine, query: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(query), params).scalar()


def read_sql(engine: Engine, query: str, **params) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql_query(text(query), conn, params=params or None)


def bootstrap_database(settings: Settings) -> None:
    """Buat role, skema, tabel, view, dan hak akses (dijalankan oleh administrator).

    Idempotent: aman dijalankan berulang kali.
    """
    admin = make_engine(settings, "admin")
    conn = admin.raw_connection()
    try:
        with conn.cursor() as cur:
            for user, password, purpose in (
                (settings.etl_user, settings.etl_password, "etl_writer"),
                (settings.reader_user, settings.reader_password, "analyst_reader"),
            ):
                cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
                if cur.fetchone():
                    stmt = pgsql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD %s").format(pgsql.Identifier(user))
                else:
                    stmt = pgsql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD %s").format(pgsql.Identifier(user))
                cur.execute(stmt, (password,))
                log.info("Role %s (%s) siap", user, purpose)
        conn.commit()
    finally:
        conn.close()

    repl = {"__ETL_ROLE__": settings.etl_user, "__READER_ROLE__": settings.reader_user}
    for name in ("01_schema.sql", "02_views.sql", "03_grants.sql"):
        run_sql_file(admin, settings.sql_dir / name, repl)
        log.info("Menjalankan %s", name)
    admin.dispose()
