import re
from datetime import UTC, datetime

from app.util import create_id, day_range_seoul, iso_utc, today_seoul


def test_today_seoul_rolls_over_at_utc_15():
    assert today_seoul(datetime(2026, 12, 20, 15, 0, tzinfo=UTC)) == "2026-12-21"


def test_today_seoul_before_kst_midnight():
    assert today_seoul(datetime(2026, 12, 20, 14, 59, tzinfo=UTC)) == "2026-12-20"


def test_day_range_seoul_returns_naive_utc_bounds():
    assert day_range_seoul("2026-12-21") == (
        datetime(2026, 12, 20, 15, 0),
        datetime(2026, 12, 21, 15, 0),
    )


def test_iso_utc_matches_js_to_iso_string():
    assert iso_utc(datetime(2026, 12, 21, 5, 4, 3, 120000)) == "2026-12-21T05:04:03.120Z"


def test_iso_utc_truncates_microseconds_to_millis():
    assert iso_utc(datetime(2026, 12, 21, 5, 4, 3, 999999)) == "2026-12-21T05:04:03.999Z"


def test_create_id_has_prefix_and_32_hex():
    assert re.fullmatch(r"memo_[0-9a-f]{32}", create_id("memo"))
