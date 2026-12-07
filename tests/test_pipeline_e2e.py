"""Uji end-to-end: bootstrap -> ETL -> DQ -> rekonsiliasi -> view, pada PostgreSQL sungguhan."""
import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from eds.config import Settings
from eds.db import bootstrap_database, make_engine, read_sql
from eds.pipeline import run_pipeline


@pytest.fixture()
def done(env):
    settings = Settings.from_env()
    bootstrap_database(settings)
    summary = run_pipeline(settings)
    return settings, summary


def test_full_run_counts(done, synth_dir):
    settings, summary = done
    eng = make_engine(settings, "etl")
    flights = pd.read_csv(synth_dir / "flights.csv")
    feb = flights[(flights.YEAR == 2015) & (flights.MONTH == 2)]
    assert read_sql(eng, "SELECT COUNT(*) c FROM stg.flights")["c"][0] == len(feb)
    assert read_sql(eng, "SELECT SUM(flights_total) s FROM dw.fact_flight_daily")["s"][0] == len(feb)
    assert read_sql(eng, "SELECT COUNT(*) c FROM dw.dim_airline")["c"][0] == 14
    assert read_sql(eng, "SELECT COUNT(*) c FROM dw.dim_airline WHERE in_tweet_scope")["c"][0] == 6
    # 806 baris mentah: 800 asli + 6 duplikat + 2 sengaja kotor; nama pengguna tidak boleh ada di staging
    assert read_sql(eng, "SELECT COUNT(*) c FROM stg.tweets")["c"][0] == 808
    cols = read_sql(eng, "SELECT column_name FROM information_schema.columns WHERE table_schema='stg' AND table_name='tweets'")
    assert "name" not in set(cols["column_name"])
    assert read_sql(eng, "SELECT COUNT(*) c FROM stg.tweets_clean")["c"][0] == 800
    win = read_sql(eng, "SELECT MIN(date) a, MAX(date) b FROM dw.dim_date WHERE in_tweet_window")
    assert str(win["a"][0]) == "2015-02-16" and str(win["b"][0]) == "2015-02-24"


def test_data_quality_findings_are_detected(done):
    _, summary = done
    dq = summary["dq"].set_index("check_id")
    assert dq.loc["U-TW-01", "status"] == "FAIL"     # 6 duplikat tweet_id pada data mentah
    assert dq.loc["U-TW-02", "status"] == "PASS"     # bersih setelah deduplikasi
    assert dq.loc["U-FL-01", "score"] < 100          # 3 baris penerbangan duplikat (masih di atas ambang 99,9%)
    assert dq.loc["V-FL-02", "score"] < 100          # kode bandara numerik '10135' (di atas ambang 99%)
    assert dq.loc["V-TW-01", "status"] == "FAIL"     # maskapai 'Alaska' di luar 6 yang diizinkan
    assert dq.loc["V-TW-03", "status"] == "PASS"     # 1 timestamp rusak dari 808 = 99.88%
    assert dq.loc["K-TW-02", "status"] == "PASS"
    assert dq.loc["K-X-01", "status"] == "PASS"
    assert dq.loc["I-TW-03", "status"] == "INFO"
    assert dq.loc["C-X-01", "status"] == "FAIL"      # tweet sintetis terlalu sedikit per maskapai-hari
    assert "ambang 30" in dq.loc["C-X-01", "detail"]
    assert set(dq["dimension"]) == {"Completeness", "Uniqueness", "Validity", "Consistency", "Accuracy"}


def test_reconciliation_with_pdf_matches_exactly(done):
    _, summary = done
    recon = summary["recon"]
    assert summary["dot_method"] == "pdf"
    assert len(recon) == 14 * 4
    assert recon["within_tolerance"].all()
    dq = summary["dq"].set_index("check_id")
    assert all(dq.loc[c, "status"] == "PASS" for c in ("A-DOT-01", "A-DOT-02", "A-DOT-03", "A-DOT-04"))


def test_correlation_report_is_exported(done):
    settings, _ = done
    res = pd.read_csv(settings.output_dir / "correlation_results.csv")
    assert {"skenario", "x", "n", "rho", "p_value", "ci95_low", "ci95_high"} <= set(res.columns)
    assert len(res) > 10


def test_analytic_views_and_roles(done):
    settings, _ = done
    reader = make_engine(settings, "reader")
    day = read_sql(reader, "SELECT * FROM dw.v_airline_day")
    assert len(day) == 6 * 9                                    # 6 maskapai x 9 hari jendela tweet
    assert set(day["iata_code"]) == {"AA", "DL", "UA", "US", "VX", "WN"}
    assert day["disruption_rate"].between(0, 1).all()
    assert (day["tweets_neg_delay_cancel"] <= day["tweets_negative"]).all()
    cv = read_sql(reader, "SELECT * FROM dw.v_complaints_vs_tweets")
    assert len(cv) == 6 and cv["dot_total_complaints"].notna().all()
    # role read-only tidak boleh menyentuh staging maupun menulis
    with pytest.raises(ProgrammingError):
        with reader.connect() as conn:
            conn.execute(text("SELECT * FROM stg.tweets"))
    with pytest.raises(ProgrammingError):
        with reader.begin() as conn:
            conn.execute(text("DELETE FROM dw.dim_airline"))


def test_rerun_is_idempotent(done):
    settings, first = done
    second = run_pipeline(settings)
    eng = make_engine(settings, "etl")
    assert first["run_id"] + 1 == second["run_id"]
    pd.testing.assert_frame_equal(
        first["dq"].drop(columns=["detail"]).reset_index(drop=True),
        second["dq"].drop(columns=["detail"]).reset_index(drop=True))
    assert read_sql(eng, "SELECT COUNT(*) c FROM dw.fact_flight_daily")["c"][0] == \
        read_sql(eng, "SELECT COUNT(*) c FROM dw.v_flight_daily")["c"][0]


def test_manual_fallback_when_pdf_missing(env, tmp_path, synth_dir):
    import shutil
    raw = tmp_path / "raw_nopdf"
    shutil.copytree(synth_dir, raw)
    (raw / "2015AprilATCR_0.pdf").unlink()
    env.setenv("EDS_RAW_DIR", str(raw))
    settings = Settings.from_env()
    bootstrap_database(settings)
    summary = run_pipeline(settings)
    assert summary["dot_method"] == "manual"
    dq = summary["dq"].set_index("check_id")
    assert dq.loc["I-DOT-05", "status"] == "INFO"
    # angka DOT asli vs data sintetis harus TIDAK cocok -> akurasi FAIL (bukan crash)
    assert dq.loc["A-DOT-01", "status"] == "FAIL"


def test_tampered_pdf_is_flagged_by_accuracy_check(env, synth_dir_tampered):
    env.setenv("EDS_RAW_DIR", str(synth_dir_tampered))
    settings = Settings.from_env()
    bootstrap_database(settings)
    summary = run_pipeline(settings)
    dq = summary["dq"].set_index("check_id")
    assert summary["dot_method"] == "pdf"
    assert dq.loc["A-DOT-02", "status"] == "FAIL"
    assert "DL" in dq.loc["A-DOT-02", "detail"]


def test_missing_source_file_gives_clear_error(env, tmp_path):
    env.setenv("EDS_RAW_DIR", str(tmp_path / "kosong"))
    settings = Settings.from_env()
    bootstrap_database(settings)
    from eds.extract import SourceError
    with pytest.raises(SourceError, match="File sumber tidak ditemukan"):
        run_pipeline(settings)


def test_per_table_fallback_when_only_complaints_fail(env, synth_dir_broken_t3):
    """Tabel 9 tetap dari PDF; hanya tabel keluhan yang memakai transkripsi cadangan."""
    env.setenv("EDS_RAW_DIR", str(synth_dir_broken_t3))
    settings = Settings.from_env()
    bootstrap_database(settings)
    summary = run_pipeline(settings)
    assert summary["dot_method"] == "mixed"
    dq = summary["dq"].set_index("check_id")
    assert dq.loc["A-DOT-02", "status"] == "PASS"          # akurasi memakai Tabel 9 dari PDF
    assert "Tabel 9: pdf" in dq.loc["I-DOT-05", "detail"]
    assert "manual" in dq.loc["I-DOT-05", "detail"]
    eng = make_engine(settings, "etl")
    methods = read_sql(eng, "SELECT DISTINCT extraction_method m FROM dw.fact_dot_complaints")["m"].tolist()
    assert methods == ["manual"]
    methods = read_sql(eng, "SELECT DISTINCT extraction_method m FROM dw.fact_dot_operations")["m"].tolist()
    assert methods == ["pdf"]


def test_independent_verification_matches_warehouse(done, capsys):
    """Jalur hitung independen dari file mentah harus identik dengan data warehouse."""
    from eds import verify
    assert verify.main() == 0
    out = capsys.readouterr().out
    assert "SEMUA IDENTIK" in out
