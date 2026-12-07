"""Fixture pengujian: data sintetis + PostgreSQL 16 sungguhan (pgserver)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import synth  # noqa: E402

VERBATIM = ROOT / "src" / "eds" / "reference" / "dot_feb2015_verbatim.txt"


@pytest.fixture(scope="session")
def synth_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("raw")
    synth.build_dataset(d, VERBATIM)
    return d


@pytest.fixture(scope="session")
def synth_dir_tampered(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("raw_tampered")
    synth.build_dataset(d, VERBATIM, tamper_pdf=True)
    return d


@pytest.fixture(scope="session")
def synth_dir_broken_t3(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("raw_broken_t3")
    synth.build_dataset(d, VERBATIM, break_complaints=True)
    return d


@pytest.fixture(scope="session")
def pg_server(tmp_path_factory):
    import pgserver
    data = tmp_path_factory.mktemp("pgdata")
    srv = pgserver.get_server(data)
    yield srv
    srv.cleanup()


@pytest.fixture()
def env(pg_server, synth_dir, tmp_path, monkeypatch):
    """Atur variabel lingkungan agar Settings.from_env() menunjuk ke PostgreSQL uji."""
    from sqlalchemy.engine import make_url
    u = make_url(pg_server.get_uri().replace("postgresql://", "postgresql+psycopg2://", 1))
    # Linux/macOS: socket unix (query "host"); Windows: TCP (host + port)
    monkeypatch.setenv("POSTGRES_HOST", str(u.query.get("host") or u.host))
    if u.port:
        monkeypatch.setenv("POSTGRES_PORT", str(u.port))
    monkeypatch.setenv("POSTGRES_DB", u.database or "postgres")
    monkeypatch.setenv("POSTGRES_USER", u.username or "postgres")
    monkeypatch.setenv("POSTGRES_PASSWORD", u.password or "")
    monkeypatch.setenv("EDS_ETL_PASSWORD", "etl_pw")
    monkeypatch.setenv("EDS_READER_PASSWORD", "reader_pw")
    monkeypatch.setenv("EDS_RAW_DIR", str(synth_dir))
    monkeypatch.setenv("EDS_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("EDS_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("EDS_DOT_SOURCE", "auto")
    return monkeypatch
