"""All timestamps are stored in UTC and rendered in the tenant timezone."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.core.config import get_settings

UTC = timezone.utc


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().tenant_timezone)


def now() -> datetime:
    return datetime.now(UTC)


def to_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=tz())
    return ts.astimezone(UTC)


def local(ts: datetime) -> datetime:
    return to_utc(ts).astimezone(tz())


def local_date(ts: datetime) -> date:
    return local(ts).date()


def day_bounds_utc(d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time(0, 0), tzinfo=tz()).astimezone(UTC)
    return start, start + timedelta(days=1)


def at_local(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=tz()).astimezone(UTC)


def fmt_local(ts: datetime | None, with_date: bool = False) -> str:
    if ts is None:
        return "—"
    lt = local(ts)
    return lt.strftime("%d %b %H:%M") if with_date else lt.strftime("%H:%M")
