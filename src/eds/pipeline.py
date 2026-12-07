"""Orkestrator pipeline EDS.

Perintah:
    python -m eds.pipeline bootstrap   # buat role, skema, tabel, view, hak akses (admin)
    python -m eds.pipeline run         # jalankan ETL + data quality (role etl)
    python -m eds.pipeline all         # bootstrap lalu run (default)
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from . import analysis, extract, load, pdf_dot, quality, transform
from .config import Settings
from .db import bootstrap_database, make_engine, read_sql

log = logging.getLogger("eds.pipeline")


def setup_logging(log_dir: Path) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    logfile = log_dir / f"pipeline_{datetime.now():%Y%m%d_%H%M%S}.log"
    fmt = "%(asctime)s | %(levelname)-7s | %(message)s"
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=[
        logging.StreamHandler(sys.stdout), logging.FileHandler(logfile, encoding="utf-8")], force=True)
    return logfile


class _Step:
    """Context manager kecil untuk mencatat durasi tiap langkah."""

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        self.t0 = time.time()
        log.info("== %s", self.name)
        return self

    def __exit__(self, exc_type, exc, tb):
        log.info("   selesai dalam %.1f dtk", time.time() - self.t0)
        return False


def run_pipeline(settings: Settings) -> dict:
    files = settings.source_files
    for key, path in files.items():
        if key == "dot_pdf" and settings.dot_source == "manual":
            continue
        if key == "dot_pdf" and not path.exists() and settings.dot_source == "auto":
            log.warning("PDF DOT tidak ditemukan (%s); akan memakai transkripsi cadangan", path)
            continue
        extract.require_file(path)

    engine = make_engine(settings, "etl")
    with engine.begin() as conn:
        run_id = conn.execute(text("INSERT INTO ops.pipeline_run DEFAULT VALUES RETURNING run_id")).scalar()
    log.info("Run #%d dimulai", run_id)

    try:
        # ---------------- manifest dataset (checksum untuk replikasi) ---------------- #
        manifest: list[dict] = []
        with _Step("Manifest dataset (SHA-256)"):
            for key, path in files.items():
                if path.exists():
                    manifest.append({"file_name": path.name, "sha256": extract.sha256_file(path),
                                     "size_bytes": path.stat().st_size, "rows_total": None,
                                     "rows_loaded": None, "note": key})
                    log.info("   %-28s %s", path.name, manifest[-1]["sha256"][:16] + "...")

        with _Step("Kosongkan staging & DW (full refresh)"):
            load.truncate_all(engine)

        with _Step("Extract + Load staging: airlines, airports"):
            airlines = extract.read_airlines(files["airlines"])
            airports = extract.read_airports(files["airports"])
            n_al, n_ap = load.load_airlines(engine, airlines), load.load_airports(engine, airports)
            log.info("   airlines=%d airports=%d", n_al, n_ap)

        with _Step("Extract + Load staging: flights.csv (bulan target saja)"):
            rows_total, rows_loaded = load.load_flights(engine, settings)
            for m in manifest:
                if m["note"] == "flights":
                    m["rows_total"], m["rows_loaded"] = rows_total, rows_loaded

        with _Step("Extract + Transform + Load: tweet (SQLite)"):
            raw_tweets = extract.read_tweets(files["tweets"])
            clean, tweet_stats = transform.transform_tweets(raw_tweets, settings.tweet_tz)
            n_raw, n_clean = load.load_tweets(engine, raw_tweets, clean)
            log.info("   mentah=%d bersih=%d (duplikat dibuang=%d)", n_raw, n_clean,
                     tweet_stats.duplicate_rows_removed)
            for m in manifest:
                if m["note"] == "tweets":
                    m["rows_total"], m["rows_loaded"] = n_raw, n_clean

        with _Step("Extract: tabel dari laporan DOT (PDF)"):
            dot = pdf_dot.load_dot(settings)
            n_ops, n_comp = load.load_dot(engine, dot)
            log.info("   %s | baris_operasi=%d baris_keluhan=%d", dot.detail, n_ops, n_comp)
            for m in manifest:
                if m["note"] == "dot_pdf":
                    m["rows_total"], m["rows_loaded"] = n_ops + n_comp, n_ops + n_comp
                    m["note"] = f"metode ekstraksi: {dot.detail}"
            for note in dot.notes:
                log.warning("   %s", note)

        with _Step("Build data warehouse (dimensi + fakta)"):
            info = load.build_dw(engine, settings)
            log.info("   jendela tweet: %s s/d %s", info["tweet_window_start"], info["tweet_window_end"])

        with _Step("Rekonsiliasi pipeline vs DOT"):
            recon = load.build_recon(engine, run_id, settings)
            ok = int(recon["within_tolerance"].sum())
            log.info("   %d/%d perbandingan dalam toleransi", ok, len(recon))

        with _Step("Data quality"):
            dq = quality.run_quality_checks(engine, run_id, settings, tweet_stats, dot.method, dot.detail)

        with engine.begin() as conn:
            for m in manifest:
                conn.execute(text("""INSERT INTO ops.dataset_manifest
                    (run_id, file_name, sha256, size_bytes, rows_total, rows_loaded, note)
                    VALUES (:run_id, :file_name, :sha256, :size_bytes, :rows_total, :rows_loaded, :note)"""),
                             {"run_id": run_id, **m})
            conn.execute(text("""UPDATE ops.pipeline_run SET finished_at = now(), status = 'SUCCESS',
                                 note = :n WHERE run_id = :r"""),
                         {"r": run_id, "n": f"dq_fail={int((dq['status'] == 'FAIL').sum())}; dot={dot.method}"})

        export_reports(engine, settings, run_id)
        summary = {"run_id": run_id, "dq": dq, "recon": recon, "window": info, "tweet_stats": tweet_stats,
                   "dot_method": dot.method}
        print_summary(summary)
        return summary
    except Exception as exc:
        log.exception("Pipeline gagal: %s", exc)
        with engine.begin() as conn:
            conn.execute(text("UPDATE ops.pipeline_run SET finished_at = now(), status = 'FAILED', note = :n "
                              "WHERE run_id = :r"), {"r": run_id, "n": str(exc)[:500]})
        raise


def export_reports(engine, settings: Settings, run_id: int) -> None:
    """Ekspor hasil ke CSV (bahan laporan pengujian & evaluasi kualitas data)."""
    out = settings.output_dir
    out.mkdir(parents=True, exist_ok=True)
    read_sql(engine, "SELECT * FROM ops.dq_result WHERE run_id = :r ORDER BY check_id", r=run_id) \
        .to_csv(out / "dq_report.csv", index=False)
    read_sql(engine, "SELECT * FROM dw.recon_dot ORDER BY iata_code, metric").to_csv(out / "recon_dot.csv", index=False)
    read_sql(engine, "SELECT * FROM dw.v_airline_day ORDER BY date, iata_code").to_csv(out / "airline_day.csv", index=False)
    read_sql(engine, "SELECT * FROM dw.v_complaints_vs_tweets ORDER BY iata_code") \
        .to_csv(out / "complaints_vs_tweets.csv", index=False)
    read_sql(engine, "SELECT * FROM ops.dataset_manifest WHERE run_id = :r ORDER BY file_name", r=run_id) \
        .to_csv(out / "dataset_manifest.csv", index=False)
    day = read_sql(engine, "SELECT * FROM dw.v_airline_day ORDER BY date, iata_code")
    analysis.compute(day, settings.min_daily_tweets).to_csv(out / "correlation_results.csv", index=False)
    log.info("Laporan CSV ditulis ke %s", out)


def print_summary(summary: dict) -> None:
    dq: pd.DataFrame = summary["dq"]
    print("\n" + "=" * 78)
    print(f"RINGKASAN RUN #{summary['run_id']}  | metode DOT: {summary['dot_method']}")
    w = summary["window"]
    print(f"Jendela tweet: {w['tweet_window_start']} s/d {w['tweet_window_end']}")
    print("-" * 78)
    for r in dq.itertuples():
        print(f"{r.status:<5} {r.check_id:<9} {r.score:>8.2f}%  (ambang {r.threshold:>5.1f}%)  {r.rule[:70]}")
    print("=" * 78)
    n_fail = int((dq["status"] == "FAIL").sum())
    print(f"Aturan data quality: {len(dq)} | FAIL: {n_fail}  (FAIL = temuan kualitas data, bukan kegagalan pipeline)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eds.pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="all", choices=["bootstrap", "run", "all"])
    parser.add_argument("--raw-dir", help="folder file sumber (default data/raw)")
    parser.add_argument("--dot-source", choices=["auto", "pdf", "manual"], help="sumber tabel DOT")
    args = parser.parse_args(argv)

    import os
    if args.raw_dir:
        os.environ["EDS_RAW_DIR"] = args.raw_dir
    if args.dot_source:
        os.environ["EDS_DOT_SOURCE"] = args.dot_source
    settings = Settings.from_env()
    logfile = setup_logging(settings.log_dir)
    log.info("Log: %s", logfile)

    if args.command in ("bootstrap", "all"):
        bootstrap_database(settings)
    if args.command in ("run", "all"):
        run_pipeline(settings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
