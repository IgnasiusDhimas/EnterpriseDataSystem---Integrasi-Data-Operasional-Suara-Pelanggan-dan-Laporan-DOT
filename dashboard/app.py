"""Dashboard EDS: keselarasan gangguan operasional dan keluhan pelanggan maskapai (Feb 2015).

Jalankan:  streamlit run dashboard/app.py
Dashboard memakai role database read-only (eds_reader) dan hanya membaca skema dw/ops.
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
import plotly.express as px
import streamlit as st
from plotly.subplots import make_subplots
import plotly.graph_objects as go
from scipy.stats import spearmanr

from eds.config import Settings
from eds.db import make_engine

st.set_page_config(page_title="EDS Maskapai: Operasional vs Suara Pelanggan", layout="wide")


# --------------------------------------------------------------------------- #
# Akses data
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_engine():
    return make_engine(Settings.from_env(), "reader")


def _num(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if df[c].dtype == object and df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


@st.cache_data(ttl=30, show_spinner=False)
def query(sql: str) -> pd.DataFrame:
    with get_engine().connect() as conn:
        df = pd.read_sql_query(sql, conn)
    return _num(df)


def spearman(df: pd.DataFrame, x: str, y: str) -> tuple[float, float, int]:
    d = df[[x, y]].dropna()
    if len(d) < 3 or d[x].nunique() < 2 or d[y].nunique() < 2:
        return float("nan"), float("nan"), len(d)
    rho, p = spearmanr(d[x], d[y])
    return float(rho), float(p), len(d)


def pct(x) -> str:
    return "-" if pd.isna(x) else f"{100 * x:.1f}%"


# --------------------------------------------------------------------------- #
st.title("Operasional vs Suara Pelanggan: Enam Maskapai AS (Februari 2015)")
st.caption("Prototipe Enterprise Data System | sumber: data penerbangan DOT/BTS (CSV), tweet pelanggan (SQLite), "
           "Air Travel Consumer Report April 2015 (PDF)")

try:
    day = query("SELECT * FROM dw.v_airline_day ORDER BY date, iata_code")
except Exception as exc:  # noqa: BLE001
    st.error("Belum bisa membaca data warehouse. Pastikan ETL sudah dijalankan "
             "(`docker compose run --rm etl` atau `python -m eds.pipeline all`).")
    st.code(str(exc)[:600])
    st.stop()

if day.empty:
    st.warning("Data warehouse kosong. Jalankan pipeline ETL terlebih dahulu.")
    st.stop()

day["date"] = pd.to_datetime(day["date"])
d_min, d_max = day["date"].min().date(), day["date"].max().date()

st.sidebar.header("Kontrol")
page = st.sidebar.radio("Halaman", ["1. Ringkasan KPI", "2. Tren harian", "3. Korelasi",
                                    "4. Komposisi keluhan", "5. Kualitas data & rekonsiliasi"])
as_of = st.sidebar.slider("Simulasi aliran data: tampilkan sampai tanggal", min_value=d_min, max_value=d_max,
                          value=d_max, format="YYYY-MM-DD")
st.sidebar.caption("Menggeser tanggal mensimulasikan data harian yang masuk bertahap; "
                   "semua grafik dihitung ulang langsung dari repositori.")
min_tweets = st.sidebar.slider("Minimal tweet per maskapai-hari (untuk porsi keluhan)", 0, 200,
                               Settings.from_env().min_daily_tweets, step=5)
st.sidebar.caption("Hari dengan tweet sedikit membuat porsi keluhan tidak stabil (mis. 2 tweet = porsi 0% atau 100%). "
                   "Halaman Tren dan Korelasi hanya memakai hari yang memenuhi ambang ini.")
view = day[day["date"] <= pd.Timestamp(as_of)].copy()
st.sidebar.write(f"Jendela tweet: **{d_min}** s/d **{d_max}**")

# --------------------------------------------------------------------------- #
if page.startswith("1"):
    st.subheader("Ringkasan KPI per maskapai")
    g = view.groupby(["iata_code", "airline_name"], as_index=False).agg(
        flights_total=("flights_total", "sum"), flights_delayed=("flights_delayed", "sum"),
        flights_cancelled=("flights_cancelled", "sum"), tweets_total=("tweets_total", "sum"),
        tweets_negative=("tweets_negative", "sum"), tweets_neg_delay_cancel=("tweets_neg_delay_cancel", "sum"))
    g["delay_rate"] = g["flights_delayed"] / g["flights_total"]
    g["cancel_rate"] = g["flights_cancelled"] / g["flights_total"]
    g["disruption_rate"] = g["delay_rate"] + g["cancel_rate"]
    g["share_neg_delay_cancel"] = g["tweets_neg_delay_cancel"] / g["tweets_total"].where(g["tweets_total"] > 0)

    tot_f, tot_t = g["flights_total"].sum(), g["tweets_total"].sum()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Penerbangan", f"{int(tot_f):,}")
    c2.metric("Terlambat (>=15 mnt)", pct(g["flights_delayed"].sum() / tot_f))
    c3.metric("Dibatalkan", pct(g["flights_cancelled"].sum() / tot_f))
    c4.metric("Tweet bertema delay/cancel (dari semua tweet)",
              pct(g["tweets_neg_delay_cancel"].sum() / tot_t) if tot_t else "-")

    show = g.assign(delay_pct=100 * g["delay_rate"], cancel_pct=100 * g["cancel_rate"],
                    share_pct=100 * g["share_neg_delay_cancel"])[
        ["airline_name", "flights_total", "delay_pct", "cancel_pct", "tweets_total",
         "tweets_neg_delay_cancel", "share_pct"]]
    st.dataframe(show, width="stretch", hide_index=True, column_config={
        "airline_name": "Maskapai", "flights_total": "Penerbangan",
        "delay_pct": st.column_config.NumberColumn("Terlambat (%)", format="%.1f"),
        "cancel_pct": st.column_config.NumberColumn("Dibatalkan (%)", format="%.1f"),
        "tweets_total": "Tweet", "tweets_neg_delay_cancel": "Tweet negatif delay/cancel",
        "share_pct": st.column_config.NumberColumn("Porsi tweet delay/cancel (%)", format="%.1f")})
    long = g.melt(id_vars="airline_name", value_vars=["delay_rate", "cancel_rate"], var_name="indikator",
                  value_name="rate")
    long["rate"] *= 100
    long["indikator"] = long["indikator"].map({"delay_rate": "Terlambat", "cancel_rate": "Dibatalkan"})
    st.plotly_chart(px.bar(long, x="airline_name", y="rate", color="indikator", barmode="group",
                           labels={"airline_name": "Maskapai", "rate": "% penerbangan", "indikator": ""}),
                    width="stretch")

elif page.startswith("2"):
    st.subheader("Tren harian: gangguan operasional vs keluhan bertema delay/cancel")
    airline = st.selectbox("Maskapai", sorted(view["airline_name"].unique()))
    a = view[view["airline_name"] == airline].sort_values("date").copy()
    a.loc[a["tweets_total"] < min_tweets, "share_neg_delay_cancel"] = float("nan")  # volume terlalu kecil
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=a["date"], y=100 * a["disruption_rate"], name="Gangguan operasional (% penerbangan)",
                             mode="lines+markers"), secondary_y=False)
    fig.add_trace(go.Scatter(x=a["date"], y=100 * a["share_neg_delay_cancel"],
                             name="Porsi tweet negatif delay/cancel (% dari tweet)", mode="lines+markers"),
                  secondary_y=True)
    fig.update_yaxes(title_text="% penerbangan terlambat atau dibatalkan", secondary_y=False)
    fig.update_yaxes(title_text="% dari tweet maskapai", secondary_y=True)
    st.plotly_chart(fig, width="stretch")
    st.caption("Hari tanpa tweet menghasilkan porsi kosong (tidak digambar). Jumlah tweet per hari bisa sangat kecil, "
               "terutama untuk Virgin America.")
    with st.expander("Data harian"):
        st.dataframe(a[["date", "flights_total", "delay_rate", "cancel_rate", "tweets_total",
                        "tweets_neg_delay_cancel", "share_neg_delay_cancel"]], width="stretch", hide_index=True)

elif page.startswith("3"):
    st.subheader("Korelasi (Spearman) antara gangguan operasional dan porsi keluhan")
    x_label = {"disruption_rate": "Terlambat + dibatalkan", "delay_rate": "Terlambat", "cancel_rate": "Dibatalkan"}
    y_label = {"share_neg_delay_cancel": "Tweet delay/cancel dari semua tweet",
               "share_of_negative": "Tweet delay/cancel dari tweet negatif"}
    c1, c2 = st.columns(2)
    x = c1.selectbox("Indikator operasional (X)", list(x_label), format_func=x_label.get)
    y = c2.selectbox("Indikator keluhan (Y)", list(y_label), format_func=y_label.get)
    d = view[view["tweets_total"] >= min_tweets].dropna(subset=[y])
    rho, p, n = spearman(d, x, y)
    m1, m2, m3 = st.columns(3)
    m1.metric("Spearman rho (gabungan)", "-" if pd.isna(rho) else f"{rho:.2f}")
    m2.metric("p-value", "-" if pd.isna(p) else f"{p:.3f}")
    m3.metric("Jumlah pengamatan (maskapai-hari)", n)
    st.plotly_chart(px.scatter(d, x=x, y=y, color="airline_name", hover_data=["date", "tweets_total"],
                               labels={x: x_label[x], y: y_label[y], "airline_name": "Maskapai"}),
                    width="stretch")
    rows = []
    for name, sub in d.groupby("airline_name"):
        r, pv, k = spearman(sub, x, y)
        rows.append({"Maskapai": name, "n": k, "rho": r, "p-value": pv})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.info(f"Hanya maskapai-hari dengan minimal {min_tweets} tweet yang dihitung ({n} pengamatan). Pengamatan sedikit, "
            "tweet bukan sampel yang representatif, dan korelasi bukan sebab-akibat. Hasil lemah atau tidak signifikan "
            "tetap temuan sah.")

elif page.startswith("4"):
    st.subheader("Komposisi alasan keluhan (tweet negatif)")
    reasons = query("SELECT * FROM dw.v_tweet_reason_window")
    reasons["date"] = pd.to_datetime(reasons["date"])
    reasons = reasons[reasons["date"] <= pd.Timestamp(as_of)]
    rg = reasons.groupby(["airline_name", "reason_name"], as_index=False)["tweets"].sum()
    st.plotly_chart(px.bar(rg, x="airline_name", y="tweets", color="reason_name", barmode="stack",
                           labels={"airline_name": "Maskapai", "tweets": "Tweet negatif", "reason_name": "Alasan"}),
                    width="stretch")

    st.subheader("Triangulasi dengan keluhan resmi DOT (Februari 2015)")
    cv = query("SELECT * FROM dw.v_complaints_vs_tweets ORDER BY iata_code")
    if not cv.empty:
        st.dataframe(cv.assign(share_pct=100 * cv["share_neg_delay_cancel"])[
            ["airline_name", "tweets_total", "share_pct", "dot_flight_problem_complaints",
             "dot_total_complaints", "dot_enplanements", "dot_complaints_per_100k"]],
            width="stretch", hide_index=True, column_config={
                "airline_name": "Maskapai", "tweets_total": "Tweet (jendela)",
                "share_pct": st.column_config.NumberColumn("Porsi tweet delay/cancel (%)", format="%.1f"),
                "dot_flight_problem_complaints": "Keluhan DOT: masalah penerbangan",
                "dot_total_complaints": "Keluhan DOT: total", "dot_enplanements": "Enplanements",
                "dot_complaints_per_100k": st.column_config.NumberColumn("Keluhan DOT per 100 ribu", format="%.2f")})
        rho, p, n = spearman(cv, "share_neg_delay_cancel", "dot_complaints_per_100k")
        st.caption(f"Spearman antara porsi tweet delay/cancel dan keluhan DOT per 100 ribu enplanements: "
                   f"rho = {'-' if pd.isna(rho) else f'{rho:.2f}'} (n = {n} maskapai). "
                   "Dengan n sekecil ini, ini hanya gambaran awal, bukan bukti.")

else:
    st.subheader("Kualitas data (run terbaru)")
    runs = query("SELECT run_id, started_at, finished_at, status, note FROM ops.pipeline_run ORDER BY run_id DESC LIMIT 5")
    st.dataframe(runs, width="stretch", hide_index=True)
    dq = query("SELECT check_id, source, dimension, rule, passed, total, score, threshold, status, detail "
               "FROM ops.v_dq_latest ORDER BY check_id")
    by_dim = query("SELECT * FROM ops.v_dq_by_dimension ORDER BY dimension")
    c1, c2 = st.columns([1, 2])
    c1.dataframe(by_dim, width="stretch", hide_index=True)
    c2.plotly_chart(px.bar(dq[dq["status"] != "INFO"], x="check_id", y="score", color="status",
                           color_discrete_map={"PASS": "#2e7d32", "FAIL": "#c62828"},
                           labels={"score": "Skor (%)", "check_id": "Aturan"}), width="stretch")

    def color(v):
        return {"PASS": "background-color:#c8e6c9", "FAIL": "background-color:#ffcdd2",
                "INFO": "background-color:#e3f2fd"}.get(v, "")

    st.dataframe(dq.style.map(color, subset=["status"]), width="stretch", hide_index=True)

    st.subheader("Rekonsiliasi pipeline vs laporan DOT (Tabel 9, Februari 2015)")
    rec = query("SELECT iata_code, metric, pipeline_value, dot_value, abs_diff, tolerance, within_tolerance "
                "FROM dw.recon_dot ORDER BY metric, iata_code")
    st.dataframe(rec, width="stretch", hide_index=True)
    st.subheader("Manifest dataset (checksum untuk replikasi)")
    st.dataframe(query("SELECT file_name, sha256, size_bytes, rows_total, rows_loaded, note FROM ops.dataset_manifest "
                       "WHERE run_id = (SELECT MAX(run_id) FROM ops.dataset_manifest) ORDER BY file_name"),
                 width="stretch", hide_index=True)
