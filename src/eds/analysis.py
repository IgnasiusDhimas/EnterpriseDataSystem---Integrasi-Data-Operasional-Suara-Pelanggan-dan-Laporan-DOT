"""Analisis korelasi yang dapat direplikasi (dipakai laporan; angkanya sama dengan dashboard).

    python -m eds.analysis            # cetak tabel dan tulis output/correlation_results.csv

Menghitung korelasi Spearman antara indikator gangguan operasional (X) dan porsi tweet negatif
bertema delay/cancel (Y) pada maskapai-hari di jendela tweet. Selang kepercayaan 95% dari bootstrap
(2.000 resampel, seed tetap 7) sehingga hasil identik pada setiap run.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .config import Settings
from .db import make_engine, read_sql

log = logging.getLogger(__name__)
Y = "share_neg_delay_cancel"
X_METRICS = ["disruption_rate", "delay_rate", "cancel_rate"]


def _spearman(df: pd.DataFrame, x: str, y: str, seed: int = 7, n_boot: int = 2000) -> dict:
    s = df[[x, y]].dropna()
    out = {"n": len(s), "rho": np.nan, "p_value": np.nan, "ci95_low": np.nan, "ci95_high": np.nan}
    if len(s) < 4 or s[x].nunique() < 2 or s[y].nunique() < 2:
        return out
    rho, p = spearmanr(s[x], s[y])
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        b = s.iloc[rng.integers(0, len(s), len(s))]
        if b[x].nunique() > 1 and b[y].nunique() > 1:
            boots.append(spearmanr(b[x], b[y])[0])
    out.update(rho=float(rho), p_value=float(p),
               ci95_low=float(np.percentile(boots, 2.5)), ci95_high=float(np.percentile(boots, 97.5)))
    return out


def compute(day: pd.DataFrame, min_tweets: int) -> pd.DataFrame:
    """Kembalikan tabel hasil: skenario, X, n, rho, p, selang kepercayaan."""
    rows: list[dict] = []
    day = day.copy()
    day["date"] = pd.to_datetime(day["date"])
    for c in X_METRICS + [Y]:
        day[c] = pd.to_numeric(day[c], errors="coerce")

    def add(scenario: str, df: pd.DataFrame, x: str, y: str = Y) -> None:
        rows.append({"skenario": scenario, "x": x, "y": y, **_spearman(df, x, y)})

    for thr in sorted({1, min_tweets}):
        sub = day[day["tweets_total"] >= thr]
        for x in X_METRICS:
            add(f"gabungan, minimal {thr} tweet/hari", sub, x)

    base = day[day["tweets_total"] >= min_tweets].copy()
    base_c = base.copy()
    for c in X_METRICS + [Y]:
        base_c[c] = base_c[c] - base_c.groupby("iata_code")[c].transform("mean")
    for x in X_METRICS:
        add(f"dalam-maskapai (dipusatkan), minimal {min_tweets} tweet/hari", base_c, x)
    for code, g in base.groupby("iata_code"):
        add(f"per maskapai {code}, minimal {min_tweets} tweet/hari", g, "disruption_rate")
    for code in sorted(base["iata_code"].unique()):
        add(f"tanpa {code}, minimal {min_tweets} tweet/hari", base[base["iata_code"] != code], "disruption_rate")
    partial = base[~base["date"].isin([day["date"].min(), day["date"].max()])]
    add(f"tanpa hari pertama dan terakhir, minimal {min_tweets} tweet/hari", partial, "disruption_rate")
    add(f"alternatif Y (porsi dari tweet negatif), minimal {min_tweets} tweet/hari", base, "disruption_rate",
        "share_of_negative")
    return pd.DataFrame(rows)


def main() -> int:
    s = Settings.from_env()
    engine = make_engine(s, "etl")
    day = read_sql(engine, "SELECT * FROM dw.v_airline_day ORDER BY date, iata_code")
    res = compute(day, s.min_daily_tweets)
    s.output_dir.mkdir(parents=True, exist_ok=True)
    res.to_csv(s.output_dir / "correlation_results.csv", index=False)
    pd.set_option("display.width", 200)
    print(res.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
