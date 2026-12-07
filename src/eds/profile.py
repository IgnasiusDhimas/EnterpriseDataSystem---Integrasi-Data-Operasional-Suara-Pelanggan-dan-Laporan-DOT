"""Profiling cepat lima file sumber (tanpa database).

    python -m eds.profile            # memakai data/raw
    python -m eds.profile --raw-dir "C:\\path\\ke\\Dataset"

Berguna untuk memastikan struktur file sesuai harapan SEBELUM menjalankan pipeline.
"""
from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

from . import extract, pdf_dot
from .config import Settings
from .transform import transform_tweets


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eds.profile")
    ap.add_argument("--raw-dir")
    args = ap.parse_args(argv)
    if args.raw_dir:
        os.environ["EDS_RAW_DIR"] = args.raw_dir
    s = Settings.from_env()
    ok = True

    def line(title: str) -> None:
        print(f"\n--- {title} ---")

    line("Keberadaan file")
    for key, p in s.source_files.items():
        print(f"{'OK ' if p.exists() else 'HILANG'}  {key:<9} {p}")
        ok &= p.exists() or key == "dot_pdf"

    try:
        line("airlines.csv")
        al = extract.read_airlines(s.source_files["airlines"])
        print(f"{len(al)} maskapai: {', '.join(al['iata_code'])}")

        line("airports.csv")
        ap_df = extract.read_airports(s.source_files["airports"])
        print(f"{len(ap_df)} bandara; lat/long kosong: {int(ap_df['latitude'].isna().sum())}")

        line("flights.csv (membaca per bagian; bisa memakan 1-2 menit)")
        per_month: dict[tuple[int, int], int] = {}
        total = 0
        for chunk in pd.read_csv(s.source_files["flights"], dtype=str, usecols=["YEAR", "MONTH"], chunksize=500_000):
            total += len(chunk)
            for k, v in chunk.groupby(["YEAR", "MONTH"]).size().items():
                per_month[(int(k[0]), int(k[1]))] = per_month.get((int(k[0]), int(k[1])), 0) + int(v)
        print(f"total baris: {total:,}")
        print("baris per (tahun, bulan):", dict(sorted(per_month.items())))
        target = per_month.get((s.target_year, s.target_month), 0)
        print(f"bulan target {s.target_year}-{s.target_month:02d}: {target:,} baris"
              f" (laporan DOT mencatat 429.191 untuk Februari 2015)")
        header = pd.read_csv(s.source_files["flights"], nrows=0).columns.str.upper().tolist()
        missing = [c for c in extract.FLIGHT_COLUMNS if c not in header]
        print("kolom lengkap (31)" if not missing else f"KOLOM HILANG: {missing}")
        ok &= not missing and target > 0

        line("database.sqlite (tweet)")
        tw = extract.read_tweets(s.source_files["tweets"])
        clean, st = transform_tweets(tw, s.tweet_tz)
        print(f"baris mentah: {len(tw):,} | tweet_id unik: {tw['tweet_id'].nunique():,}")
        print(f"maskapai: {tw['airline'].value_counts().to_dict()}")
        print(f"sentimen: {tw['airline_sentiment'].value_counts().to_dict()}")
        print(f"alasan negatif: {tw['negativereason'].value_counts().to_dict()}")
        print(f"timestamp ter-parse: {st.ts_parsed_rows:,}/{st.raw_rows:,}; offset berbeda: {st.offset_distinct}")
        if len(clean):
            print(f"rentang tanggal ({s.tweet_tz}): {clean['tweet_date'].min()} s/d {clean['tweet_date'].max()}")
        print(f"baris bersih setelah dedup & validasi: {st.clean_rows:,} (duplikat dibuang: {st.duplicate_rows_removed})")

        line("2015AprilATCR_0.pdf (laporan DOT)")
        pdf_path = s.source_files["dot_pdf"]
        if pdf_path.exists():
            res = pdf_dot.extract_from_pdf(pdf_path)
            any_fail = False
            for key, label in (("ops", "Tabel 9 (Causes of Delay)"), ("complaints", "Tabel 3 + Tabel 6 (keluhan)")):
                df, err = res[key]
                if df is not None:
                    print(f"{label}: OK, lolos validasi ({len(df)} baris)")
                else:
                    any_fail = True
                    print(f"{label}: GAGAL validasi -> {err}")
            if any_fail:
                print("-> pipeline (mode auto) memakai transkripsi cadangan HANYA untuk tabel yang gagal.")
                print("   Untuk diagnosis: python -m eds.pdf_dot \"" + str(pdf_path) + "\"")
        else:
            print("PDF tidak ditemukan; pipeline (mode auto) memakai transkripsi verbatim cadangan.")
    except extract.SourceError as exc:
        print(f"\nKESALAHAN SUMBER: {exc}")
        ok = False
    print("\nHASIL PROFILING:", "SIAP dijalankan" if ok else "ADA MASALAH (lihat di atas)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
