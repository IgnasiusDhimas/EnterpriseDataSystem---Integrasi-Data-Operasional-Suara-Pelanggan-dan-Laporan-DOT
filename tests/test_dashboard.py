"""Uji dashboard: setiap halaman harus dirender tanpa exception (Streamlit AppTest)."""
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from eds.config import Settings
from eds.db import bootstrap_database
from eds.pipeline import run_pipeline

APP = str(Path(__file__).resolve().parents[1] / "dashboard" / "app.py")
PAGES = ["1. Ringkasan KPI", "2. Tren harian", "3. Korelasi", "4. Komposisi keluhan",
         "5. Kualitas data & rekonsiliasi"]


@pytest.fixture(autouse=True)
def _clear_streamlit_caches():
    import streamlit as st
    st.cache_resource.clear()
    st.cache_data.clear()
    yield


@pytest.fixture()
def loaded(env):
    settings = Settings.from_env()
    bootstrap_database(settings)
    run_pipeline(settings)
    return settings


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(loaded, page):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value(page)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.subheader) >= 1


def test_as_of_slider_changes_data(loaded):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    first = at.metric[0].value
    at.sidebar.slider[0].set_value(date(2015, 2, 17))
    at.run()
    assert not at.exception
    assert at.metric[0].value != first   # lebih sedikit penerbangan pada tanggal awal


def test_graceful_message_before_etl(env, tmp_path):
    """Dashboard tidak boleh crash bila ETL belum dijalankan / role belum ada."""
    env.setenv("EDS_READER_USER", "role_tak_ada")
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert len(at.error) == 1
