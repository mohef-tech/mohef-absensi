from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Jakarta"


def get_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise ValueError(f"Zona waktu tidak valid: {tz_name}") from exc


def is_valid_timezone(tz_name: str) -> bool:
    try:
        ZoneInfo(tz_name)
        return True
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return False


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(dt: datetime, tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_zoneinfo(tz_name))
    return dt.astimezone(timezone.utc)


def to_local(dt: datetime, tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(get_zoneinfo(tz_name))


def get_local_work_date(
    dt: datetime | None = None, tz_name: str = DEFAULT_TIMEZONE
) -> date:
    target = dt if dt is not None else utc_now()
    return to_local(target, tz_name).date()


def local_date_time_to_utc(
    work_date: date, local_time: time, tz_name: str = DEFAULT_TIMEZONE
) -> datetime:
    local_dt = datetime.combine(work_date, local_time, tzinfo=get_zoneinfo(tz_name))
    return local_dt.astimezone(timezone.utc)
