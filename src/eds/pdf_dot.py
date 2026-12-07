"""Ekstraksi tabel dari laporan DOT *Air Travel Consumer Report* (April 2015, data Februari 2015).

Tabel yang dipakai:
  * Tabel 9  : Causes of Delay by Carrier  -> total, tepat waktu, dibatalkan, dialihkan, penyebab delay
  * Tabel 3  : Complaints Against U.S. Airlines by Complaint Category
  * Tabel 6  : Consumer Complaints: Rankings (enplanements dan keluhan per 100.000)

Ekstraksi otomatis diverifikasi dengan pemeriksaan konsistensi internal. Bila gagal dan
`dot_source=auto`, dipakai transkripsi verbatim di `reference/dot_feb2015_verbatim.txt`.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .config import Settings

log = logging.getLogger(__name__)


class DotParseError(RuntimeError):
    pass


# Label pada tabel -> kode IATA. 'AA+US' = baris gabungan (hanya untuk ranking DOT).
OPS_LABEL_TO_IATA = {
    "ALASKA": "AS", "AMERICAN": "AA+US", "-AMERICAN": "AA", "-US AIRWAYS": "US",
    "JETBLUE": "B6", "DELTA": "DL", "EXPRESSJET": "EV", "FRONTIER": "F9", "HAWAIIAN": "HA",
    "ENVOY": "MQ", "SPIRIT": "NK", "SKYWEST": "OO", "UNITED": "UA", "VIRGIN AMERICA": "VX",
    "SOUTHWEST": "WN", "TOTAL": "ALL",
}
COMPLAINT_LABEL_TO_IATA = {
    "ALASKA AIRLINES": "AS", "AMERICAN AIRLINES": "AA", "DELTA AIR LINES": "DL", "ENVOY AIR": "MQ",
    "EXPRESSJET AIRLINES": "EV", "FRONTIER AIRLINES": "F9", "JETBLUE AIRWAYS": "B6",
    "SKYWEST AIRLINES": "OO", "SOUTHWEST AIRLINES": "WN", "SPIRIT AIRLINES": "NK",
    "UNITED AIRLINES": "UA", "US AIRWAYS": "US", "VIRGIN AMERICA": "VX",
}
RATE_LABEL_TO_IATA = {
    "ALASKA AIRLINES": "AS", "HAWAIIAN AIRLINES": "HA", "SOUTHWEST AIRLINES": "WN",
    "SKYWEST AIRLINES": "OO", "EXPRESSJET AIRLINES": "EV", "DELTA AIR LINES": "DL",
    "ENVOY AIR": "MQ", "JETBLUE AIRWAYS": "B6", "VIRGIN AMERICA": "VX", "UNITED AIRLINES": "UA",
    "-US AIRWAYS": "US", "-AMERICAN": "AA", "SPIRIT AIRLINES": "NK", "FRONTIER AIRLINES": "F9",
}

OPS_COLUMNS = ["total_records", "ontime_n", "ontime_pct", "cancelled_n", "cancelled_pct",
               "diverted_n", "diverted_pct", "carrier_delay_n", "carrier_delay_pct",
               "weather_delay_n", "weather_delay_pct", "nas_delay_n", "nas_delay_pct",
               "security_delay_n", "security_delay_pct", "late_aircraft_n", "late_aircraft_pct"]
COMPLAINT_CATEGORIES = ["flight_problems", "oversales", "res_tktg_boarding", "fares", "refunds",
                        "baggage", "customer_service", "disability", "advertising",
                        "discrimination", "animals", "other", "total"]

_N = r"(\d[\d,]*)"
_P = r"(\d+(?:\.\d+)?)%"
_OPS_RE = re.compile(
    r"^\s*(-?[A-Z][A-Z .]*?)\*{0,4}\s+" + r"\s+".join([_N] + [_N, _P] * 8) + r"\s*$"
)
# Baris Tabel 3: label diikuti sejumlah token angka. pdfplumber kadang memecah angka dua digit
# menjadi dua token ("59" -> "5 9"), jadi jumlah token boleh lebih dari 13 dan diperbaiki di _fix_tokens.
_T3_RE = re.compile(r"^\s*([A-Z][A-Z .&']*?)\s+(\d[\d,]*(?:\s+\d[\d,]*)+)\s*$")
_T3_TOTAL_RE = re.compile(r"^\s*TOTAL FEBRUARY 2015\s+(\d[\d,]*(?:\s+\d[\d,]*)+)\s*$")
_T6_RE = re.compile(r"^\s*(?:\d+\s+)?(-?[A-Z][A-Z .]*?)\*{0,4}\s+(\d[\d,]*)\s+(\d{1,3}(?:,\d{3})+)\s+(\d+\.\d+)\b")


def _int(tok: str) -> int:
    return int(tok.replace(",", ""))


# --------------------------------------------------------------------------- #
# Parser per tabel (bekerja pada daftar baris teks)
# --------------------------------------------------------------------------- #
def parse_ops_lines(lines: list[str]) -> pd.DataFrame:
    rows = []
    for line in lines:
        m = _OPS_RE.match(line)
        if not m:
            continue
        label = m.group(1).strip().upper()
        if label not in OPS_LABEL_TO_IATA:
            continue
        vals = m.groups()[1:]
        row = {"carrier_label": label, "iata_code": OPS_LABEL_TO_IATA[label],
               "is_combined": OPS_LABEL_TO_IATA[label] == "AA+US"}
        row["total_records"] = _int(vals[0])
        for k, name in enumerate(OPS_COLUMNS[1:]):
            tok = vals[1 + k]
            row[name] = float(tok) if name.endswith("_pct") else _int(tok)
        rows.append(row)
    return pd.DataFrame(rows)


def validate_ops(df: pd.DataFrame) -> list[str]:
    """Kembalikan daftar masalah konsistensi (kosong = valid)."""
    problems: list[str] = []
    expected = set(OPS_LABEL_TO_IATA.values())
    found = set(df["iata_code"]) if len(df) else set()
    if expected - found:
        problems.append(f"baris tidak ditemukan untuk: {sorted(expected - found)}")
        return problems
    indiv = df[~df["is_combined"] & (df["iata_code"] != "ALL")]
    total_row = df[df["iata_code"] == "ALL"].iloc[0]
    if abs(int(indiv["total_records"].sum()) - int(total_row["total_records"])) > 1:
        problems.append("jumlah total_records maskapai tidak sama dengan baris TOTAL")
    for _, r in df.iterrows():
        comp = (r["ontime_n"] + r["cancelled_n"] + r["diverted_n"] + r["carrier_delay_n"] +
                r["weather_delay_n"] + r["nas_delay_n"] + r["security_delay_n"] + r["late_aircraft_n"])
        if abs(comp - r["total_records"]) > 1:
            problems.append(f"{r['carrier_label']}: komponen tidak berjumlah total ({comp} vs {r['total_records']})")
        if abs(100 * r["ontime_n"] / r["total_records"] - r["ontime_pct"]) > 0.02:
            problems.append(f"{r['carrier_label']}: ontime_pct tidak sesuai ontime_n/total")
    return problems


def _fix_tokens(tokens: list[str]) -> list[int] | None:
    """Susun 13 angka (12 kategori + total) dari token baris Tabel 3.

    Bila token lebih dari 13 (angka terpecah oleh ekstraksi PDF), coba sambungkan token bersebelahan.
    Hasil hanya diterima bila jumlah 12 kategori sama dengan kolom total (konsistensi internal).
    """
    def rec(toks: list[str], merges_left: int) -> list[int] | None:
        if len(toks) == 13:
            try:
                nums = [_int(t) for t in toks]
            except ValueError:
                return None
            return nums if sum(nums[:12]) == nums[12] else None
        if len(toks) < 13 or merges_left <= 0:
            return None
        for i in range(len(toks) - 1):
            if "," in toks[i] or "," in toks[i + 1]:
                continue
            res = rec(toks[:i] + [toks[i] + toks[i + 1]] + toks[i + 2:], merges_left - 1)
            if res is not None:
                return res
        return None

    return rec(tokens, len(tokens) - 13)


def parse_complaints_lines(t3_lines: list[str], t6_lines: list[str]) -> pd.DataFrame:
    rows = []
    bad_rows: list[str] = []
    declared_total = None
    for line in t3_lines:
        mt = _T3_TOTAL_RE.match(line)
        if mt:
            declared_total = _int(mt.group(1).split()[-1])
            continue
        m = _T3_RE.match(line)
        if not m:
            continue
        label = m.group(1).strip().upper()
        if label.startswith("TOTAL") or label.startswith("%"):
            continue
        nums = _fix_tokens(m.group(2).split())
        if nums is None:
            bad_rows.append(label)
            continue
        rows.append({"carrier_label": label, "iata_code": COMPLAINT_LABEL_TO_IATA.get(label),
                     **dict(zip(COMPLAINT_CATEGORIES, nums))})
    if bad_rows:
        raise DotParseError(f"Tabel 3: baris tidak dapat dibaca konsisten: {bad_rows}")
    t3 = pd.DataFrame(rows)
    if t3.empty:
        raise DotParseError("Tabel 3 (keluhan per kategori) tidak berhasil dibaca")
    if declared_total is not None and int(t3["total"].sum()) != declared_total:
        raise DotParseError(f"Tabel 3: jumlah baris ({int(t3['total'].sum())}) != total tertulis ({declared_total})")

    rate_rows = []
    for line in t6_lines:
        m = _T6_RE.match(line)
        if not m:
            continue
        label = m.group(1).strip().upper()
        iata = RATE_LABEL_TO_IATA.get(label)
        if iata is None:
            continue
        rate_rows.append({"iata_code": iata, "t6_complaints": _int(m.group(2)),
                          "enplanements": _int(m.group(3)), "complaints_per_100k": float(m.group(4))})
    t6 = pd.DataFrame(rate_rows)
    if t6.empty:
        raise DotParseError("Tabel 6 (ranking keluhan) tidak berhasil dibaca")

    merged = t3.merge(t6, on="iata_code", how="outer")
    # Maskapai yang hanya ada di Tabel 6 (mis. Hawaiian). Keluhannya sudah termasuk dalam baris
    # 'OTHER U.S. AIRLINES' di Tabel 3, jadi jangan dijumlahkan bersama baris itu.
    only6 = merged["carrier_label"].isna()
    label_by_iata = {v: k.lstrip("-") for k, v in RATE_LABEL_TO_IATA.items()}
    merged.loc[only6, "carrier_label"] = merged.loc[only6, "iata_code"].map(label_by_iata)
    merged.loc[only6, "total"] = merged.loc[only6, "t6_complaints"]
    # konsistensi silang T3 vs T6
    both = merged.dropna(subset=["t6_complaints"]).loc[~only6]
    bad = both[both["total"] != both["t6_complaints"]]
    if len(bad):
        raise DotParseError(f"Total keluhan Tabel 3 != Tabel 6 untuk: {bad['iata_code'].tolist()}")
    return merged.drop(columns=["t6_complaints"])


# --------------------------------------------------------------------------- #
@dataclass
class DotData:
    operations: pd.DataFrame
    complaints: pd.DataFrame
    operations_method: str          # pdf | manual  (Tabel 9)
    complaints_method: str          # pdf | manual  (Tabel 3 + 6)
    notes: list[str] = field(default_factory=list)

    @property
    def method(self) -> str:
        """pdf | manual | mixed (satu tabel dari PDF, tabel lain dari transkripsi cadangan)."""
        if self.operations_method == self.complaints_method:
            return self.operations_method
        return "mixed"

    @property
    def detail(self) -> str:
        return f"Tabel 9: {self.operations_method}; keluhan (Tabel 3 dan 6): {self.complaints_method}"

    def stamped(self, period: str) -> "DotData":
        ops = self.operations.copy()
        ops["period"] = period
        ops["source_table"] = "Table 9"
        ops["extraction_method"] = self.operations_method
        comp = self.complaints.copy()
        comp["period"] = period
        comp["extraction_method"] = self.complaints_method
        return DotData(ops, comp, self.operations_method, self.complaints_method, list(self.notes))


def _collect_lines(path: Path) -> dict[str, list[str]]:
    import pdfplumber

    out: dict[str, list[str]] = {"ops": [], "t3": [], "t6": []}
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            up = text.upper()
            lines = text.splitlines()
            if "TOTAL" in up and "CAUSES OF DELAY" in up and "RECORDS" in up:
                out["ops"] += lines
            if "COMPLAINTS AGAINST U.S. AIRLINES" in up and "BY COMPLAINT CATEGORY" in up:
                out["t3"] += lines
            if "CONSUMER COMPLAINTS: RANKINGS" in up:
                out["t6"] += lines
    return out


def extract_from_pdf(path: Path) -> dict[str, tuple[pd.DataFrame | None, str | None]]:
    """Ekstrak tiap kelompok tabel secara independen.

    Kembalikan {"ops": (df | None, pesan_error | None), "complaints": (df | None, pesan_error | None)}.
    """
    lines = _collect_lines(path)
    result: dict[str, tuple[pd.DataFrame | None, str | None]] = {}
    try:
        if not lines["ops"]:
            raise DotParseError("Halaman Tabel 9 (Causes of Delay) tidak ditemukan di PDF")
        ops = parse_ops_lines(lines["ops"])
        problems = validate_ops(ops)
        if problems:
            raise DotParseError("Validasi Tabel 9 gagal: " + "; ".join(problems))
        result["ops"] = (ops, None)
    except Exception as exc:  # noqa: BLE001
        result["ops"] = (None, str(exc))
    try:
        if not lines["t3"] or not lines["t6"]:
            raise DotParseError("Halaman Tabel 3 / Tabel 6 (keluhan) tidak ditemukan di PDF")
        result["complaints"] = (parse_complaints_lines(lines["t3"], lines["t6"]), None)
    except Exception as exc:  # noqa: BLE001
        result["complaints"] = (None, str(exc))
    return result


def parse_pdf(path: Path) -> DotData:
    """Mode ketat: gagal bila salah satu tabel tidak lolos validasi."""
    res = extract_from_pdf(path)
    errors = [err for _, err in res.values() if err]
    if errors:
        raise DotParseError("; ".join(errors))
    return DotData(res["ops"][0], res["complaints"][0], "pdf", "pdf")


def _manual_sections(reference_dir: Path) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = None
    text = (Path(reference_dir) / "dot_feb2015_verbatim.txt").read_text(encoding="utf-8")
    for raw in text.splitlines():
        line = raw.split("  #")[0] if raw.startswith("[") else raw
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if line.startswith("["):
            current = line.strip("[] ")
            sections[current] = []
        elif current:
            sections[current].append(line)
    return sections


def _manual_ops(reference_dir: Path) -> pd.DataFrame:
    ops = parse_ops_lines(_manual_sections(reference_dir)["TABLE9"])
    problems = validate_ops(ops)
    if problems:
        raise DotParseError("Transkripsi cadangan Tabel 9 tidak valid: " + "; ".join(problems))
    return ops


def _manual_complaints(reference_dir: Path) -> pd.DataFrame:
    sec = _manual_sections(reference_dir)
    return parse_complaints_lines(sec["TABLE3"], sec["TABLE6"])


def load_manual(reference_dir: Path) -> DotData:
    data = DotData(_manual_ops(reference_dir), _manual_complaints(reference_dir), "manual", "manual")
    data.notes.append("Memakai transkripsi verbatim (cadangan) dari laporan DOT")
    return data


def load_dot(settings: Settings, pdf_path: Path | None = None) -> DotData:
    """Pilih sumber data DOT sesuai `dot_source` (auto | pdf | manual).

    Mode auto: tiap tabel diambil dari PDF bila lolos validasi; tabel yang gagal diganti
    transkripsi verbatim cadangan (per tabel, bukan seluruhnya).
    """
    mode = settings.dot_source
    path = Path(pdf_path or settings.raw_path(settings.dot_pdf_file))
    if mode == "manual":
        return load_manual(settings.reference_dir).stamped(settings.dot_period)
    if not path.exists():
        if mode == "pdf":
            raise DotParseError(f"File PDF tidak ditemukan: {path}")
        data = load_manual(settings.reference_dir)
        data.notes.append(f"File PDF tidak ditemukan ({path}); seluruh tabel DOT memakai cadangan")
        return data.stamped(settings.dot_period)

    res = extract_from_pdf(path)
    (ops, ops_err), (comp, comp_err) = res["ops"], res["complaints"]
    if mode == "pdf" and (ops_err or comp_err):
        raise DotParseError("; ".join(e for e in (ops_err, comp_err) if e))
    notes: list[str] = []
    ops_method = comp_method = "pdf"
    if ops is None:
        ops, ops_method = _manual_ops(settings.reference_dir), "manual"
        notes.append(f"Tabel 9 dari PDF gagal ({ops_err}); memakai transkripsi cadangan")
        log.warning(notes[-1])
    if comp is None:
        comp, comp_method = _manual_complaints(settings.reference_dir), "manual"
        notes.append(f"Tabel 3/6 dari PDF gagal ({comp_err}); memakai transkripsi cadangan")
        log.warning(notes[-1])
    return DotData(ops, comp, ops_method, comp_method, notes).stamped(settings.dot_period)


def diagnose(path: Path, max_lines: int = 45) -> None:
    """Cetak baris teks yang dilihat parser pada halaman Tabel 9/3/6 (untuk debugging PDF)."""
    import pdfplumber

    with pdfplumber.open(str(path)) as pdf:
        print(f"PDF: {path} | {len(pdf.pages)} halaman")
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            up = text.upper()
            tags = []
            if "TOTAL" in up and "CAUSES OF DELAY" in up and "RECORDS" in up:
                tags.append("TABEL 9")
            if "COMPLAINTS AGAINST U.S. AIRLINES" in up and "BY COMPLAINT CATEGORY" in up:
                tags.append("TABEL 3")
            if "CONSUMER COMPLAINTS: RANKINGS" in up:
                tags.append("TABEL 6")
            if not tags:
                continue
            lines = text.splitlines()
            n_t3 = sum(1 for ln in lines if _T3_RE.match(ln))
            n_t6 = sum(1 for ln in lines if _T6_RE.match(ln))
            n_ops = sum(1 for ln in lines if _OPS_RE.match(ln))
            print(f"\n===== halaman PDF {i} | {tags} | {len(lines)} baris | cocok: ops={n_ops} t3={n_t3} t6={n_t6} =====")
            for ln in lines[:max_lines]:
                print(repr(ln))
            if len(lines) > max_lines:
                print(f"... ({len(lines) - max_lines} baris lagi)")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Pemakaian: python -m eds.pdf_dot <path ke PDF>")
        raise SystemExit(2)
    diagnose(Path(sys.argv[1]))
