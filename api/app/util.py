import re
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

# 날짜 형식 검증. 서버는 형식만 보고 범위 제한은 두지 않는다(현행과 동일).
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SEOUL = ZoneInfo("Asia/Seoul")


def create_id(prefix: str) -> str:
    """API 명세(memo_123, sum_123, usr_123 등)에 맞춘 접두사 붙은 랜덤 ID."""
    return f"{prefix}_{uuid.uuid4().hex}"


def today_seoul(now: datetime | None = None) -> str:
    """클라이언트가 날짜를 주지 않았을 때 서버가 정하는 '오늘'(KST)."""
    return (now or datetime.now(UTC)).astimezone(SEOUL).strftime("%Y-%m-%d")


def day_range_seoul(date_str: str) -> tuple[datetime, datetime]:
    """KST 하루의 [start, end)를 naive UTC로. DB 시각 컬럼이 naive UTC라 그대로 비교한다."""
    start = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=SEOUL)
    start_utc = start.astimezone(UTC).replace(tzinfo=None)
    return start_utc, start_utc + timedelta(days=1)


def utc_now() -> datetime:
    """DB에 넣는 naive UTC 현재 시각."""
    return datetime.now(UTC).replace(tzinfo=None)


def iso_utc(dt: datetime) -> str:
    """JS Date.toISOString()과 같은 형식(밀리초, Z). naive 값은 UTC로 본다."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"
