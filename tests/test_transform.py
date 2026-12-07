import pandas as pd

from eds.transform import transform_tweets


def _raw(rows):
    cols = ["tweet_id", "airline_sentiment", "negativereason", "airline", "tweet_created"]
    return pd.DataFrame(rows, columns=cols)


def test_timezone_date_and_mapping():
    raw = _raw([
        (1, "negative", "Late Flight", "United", "2015-02-17 23:30:00 -0800"),   # 07:30 UTC hari berikutnya
        (2, "positive", None, "Delta", "2015-02-17 00:10:00 -0800"),
        (3, "negative", None, "US Airways", "2015-02-18 10:00:00 -0800"),
    ])
    clean, st = transform_tweets(raw, "America/Los_Angeles")
    assert list(clean["tweet_date"]) == ["2015-02-17", "2015-02-17", "2015-02-18"]  # tanggal lokal (PST), bukan UTC
    assert list(clean["iata_code"]) == ["UA", "DL", "US"]
    assert list(clean["reason_name"]) == ["Late Flight", "(none)", "(unspecified)"]
    assert list(clean["is_delay_cancel_theme"]) == [True, False, False]
    assert st.offset_distinct == 1 and st.offset_modal_share == 1.0


def test_duplicates_invalid_and_unmapped_removed():
    raw = _raw([
        (1, "negative", "Late Flight", "United", "2015-02-17 10:00:00 -0800"),
        (1, "negative", "Late Flight", "United", "2015-02-17 10:00:00 -0800"),   # duplikat
        (2, "negative", "Late Flight", "Alaska", "2015-02-17 10:00:00 -0800"),   # maskapai tak dipetakan
        (3, "negative", "Late Flight", "United", "bukan tanggal"),               # timestamp rusak
        (4, "angry", "Late Flight", "United", "2015-02-17 10:00:00 -0800"),     # sentimen tak valid
    ])
    clean, st = transform_tweets(raw, "America/Los_Angeles")
    assert list(clean["tweet_id"]) == [1]
    assert st.raw_rows == 5 and st.ts_parsed_rows == 4 and st.airline_mapped_rows == 4
    assert st.duplicate_rows_removed == 1
