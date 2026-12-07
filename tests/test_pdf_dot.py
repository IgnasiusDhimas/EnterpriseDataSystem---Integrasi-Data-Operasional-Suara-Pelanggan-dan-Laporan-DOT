from pathlib import Path

import pytest

from eds.pdf_dot import DotParseError, load_manual, parse_pdf, parse_ops_lines, validate_ops

REF = Path(__file__).resolve().parents[1] / "src" / "eds" / "reference"


def test_manual_transcription_is_internally_consistent():
    d = load_manual(REF)
    ops = d.operations
    indiv = ops[(~ops.is_combined) & (ops.iata_code != "ALL")]
    assert len(indiv) == 14
    assert int(indiv.total_records.sum()) == 429191 == int(ops[ops.iata_code == "ALL"].total_records.iloc[0])
    aa = ops[ops.iata_code == "AA"].iloc[0]
    us = ops[ops.iata_code == "US"].iloc[0]
    comb = ops[ops.iata_code == "AA+US"].iloc[0]
    assert aa.total_records + us.total_records == comb.total_records
    assert aa.ontime_n + us.ontime_n == comb.ontime_n
    comp = d.complaints
    # Hawaiian hanya ada di Tabel 6 dan sudah termasuk dalam "OTHER U.S. AIRLINES" Tabel 3
    assert int(comp[comp.iata_code != "HA"]["total"].sum()) == 1040  # total keluhan Feb 2015 (Tabel 3)
    assert set(comp.dropna(subset=["enplanements"]).iata_code) >= {"AA", "US", "UA", "DL", "WN", "VX"}


def test_synthetic_pdf_is_parsed(synth_dir):
    d = parse_pdf(synth_dir / "2015AprilATCR_0.pdf")
    assert d.method == "pdf"
    assert len(d.operations) == 16
    assert not validate_ops(d.operations)


def test_validation_rejects_inconsistent_rows():
    bad = ["DELTA 100 50 50.00% 10 10.00% 0 0.00% 10 10.00% 10 10.00% 10 10.00% 5 5.00% 5 5.00%"]
    df = parse_ops_lines(bad)
    assert len(df) == 1
    assert validate_ops(df)  # baris tak lengkap -> daftar masalah tidak kosong


def test_missing_table_raises(tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / "kosong.pdf"
    c = canvas.Canvas(str(p)); c.drawString(50, 750, "halaman biasa"); c.save()
    with pytest.raises(DotParseError):
        parse_pdf(p)


def test_extract_from_pdf_reports_each_table_separately(synth_dir_broken_t3):
    from eds.pdf_dot import extract_from_pdf
    res = extract_from_pdf(synth_dir_broken_t3 / "2015AprilATCR_0.pdf")
    assert res["ops"][0] is not None and res["ops"][1] is None
    assert res["complaints"][0] is None and res["complaints"][1]


def test_diagnose_prints_pages(synth_dir, capsys):
    from eds.pdf_dot import diagnose
    diagnose(synth_dir / "2015AprilATCR_0.pdf")
    out = capsys.readouterr().out
    assert "TABEL 9" in out and "TABEL 3" in out and "TABEL 6" in out


def _fixture_lines():
    sections, cur = {}, None
    path = Path(__file__).resolve().parent / "fixtures" / "real_pdfplumber_table3_table6.txt"
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("["):
            cur = raw.strip("[]")
            sections[cur] = []
        elif cur:
            sections[cur].append(raw)
    return sections


def test_real_pdfplumber_output_with_split_digits_is_repaired():
    """Regresi dari PDF asli: pdfplumber memecah '59' menjadi '5 9' pada kolom pertama Tabel 3."""
    from eds.pdf_dot import parse_complaints_lines
    sec = _fixture_lines()
    assert "AMERICAN AIRLINES 5 9 8" in "\n".join(sec["T3"])           # memang terpecah pada fixture
    comp = parse_complaints_lines(sec["T3"], sec["T6"])
    by = comp.set_index("iata_code")
    assert by.loc["AA", "flight_problems"] == 59 and by.loc["AA", "total"] == 202
    assert by.loc["DL", "flight_problems"] == 33 and by.loc["UA", "flight_problems"] == 39
    assert by.loc["US", "flight_problems"] == 36 and by.loc["WN", "flight_problems"] == 22
    assert by.loc["F9", "flight_problems"] == 49 and by.loc["NK", "flight_problems"] == 35
    assert int(comp[comp.iata_code != "HA"]["total"].sum()) == 1040
    assert by.loc["UA", "enplanements"] == 6328859


def test_unrepairable_row_is_rejected():
    from eds.pdf_dot import parse_complaints_lines
    sec = _fixture_lines()
    t3 = [ln.replace("DELTA AIR LINES 3 3 9 15 7 0 14 9 8 1 2 0 1 99", "DELTA AIR LINES 3 3 9 15 7 0 14 9 8 1 2 0 1 98")
          for ln in sec["T3"]]
    with pytest.raises(DotParseError):
        parse_complaints_lines(t3, sec["T6"])
