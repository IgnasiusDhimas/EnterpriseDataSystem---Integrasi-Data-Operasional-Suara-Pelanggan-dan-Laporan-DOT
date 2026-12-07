"""Regresi: angka korelasi dari run pertama pada data asli harus tereproduksi persis."""
from pathlib import Path

import pandas as pd

from eds.analysis import compute

FIX = Path(__file__).resolve().parent / "fixtures" / "airline_day_real_run1.csv"


def _get(res, scenario_prefix, x):
    row = res[(res["skenario"].str.startswith(scenario_prefix)) & (res["x"] == x)]
    assert len(row) == 1, (scenario_prefix, x, len(row))
    return row.iloc[0]


def test_real_run_correlations_are_reproduced():
    day = pd.read_csv(FIX)
    res = compute(day, 30)
    pooled = _get(res, "gabungan, minimal 30", "disruption_rate")
    assert pooled["n"] == 42
    assert round(pooled["rho"], 2) == 0.42 and round(pooled["p_value"], 3) == 0.006
    within_cancel = _get(res, "dalam-maskapai", "cancel_rate")
    assert round(within_cancel["rho"], 2) == 0.45 and round(within_cancel["p_value"], 3) == 0.003
    ua = _get(res, "per maskapai UA", "disruption_rate")
    assert ua["n"] == 8 and round(ua["rho"], 2) == 0.79
    assert _get(res, "per maskapai AA", "disruption_rate")["n"] == 3   # hanya 3 hari AA memenuhi ambang
    assert round(_get(res, "tanpa hari pertama", "disruption_rate")["rho"], 2) == 0.49


def test_results_are_deterministic():
    day = pd.read_csv(FIX)
    pd.testing.assert_frame_equal(compute(day, 30), compute(day, 30))
