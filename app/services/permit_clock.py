from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.models.work_permit import PERMIT_DURATION_HOURS, WARNING_THRESHOLD_PERCENT, PermitStatus, PermitType, WorkPermit

SITE_ZONE = ZoneInfo("Asia/Shanghai")


def permit_now() -> datetime:
    # The permit columns store site-local wall time without a timezone offset.
    return datetime.now(SITE_ZONE).replace(tzinfo=None)


def calculate_end_time(permit_type: PermitType, start_time: datetime) -> datetime:
    return start_time + timedelta(hours=PERMIT_DURATION_HOURS.get(permit_type, 168))


def get_permit_start_time(permit_type: PermitType, now: datetime | None = None) -> datetime:
    current = now or permit_now()
    workday_start = current.replace(hour=8, minute=0, second=0, microsecond=0)
    if current >= calculate_end_time(permit_type, workday_start):
        return current.replace(microsecond=0)
    return workday_start


def refresh_permit_status(permit: WorkPermit, now: datetime | None = None) -> bool:
    if not permit.start_time or not permit.end_time:
        return False
    current = now or permit_now()
    duration = (permit.end_time - permit.start_time).total_seconds()
    remaining = (permit.end_time - current).total_seconds()
    if remaining <= 0:
        status = PermitStatus.EXPIRED
    elif duration <= 0 or 100 * remaining <= WARNING_THRESHOLD_PERCENT * duration:
        status = PermitStatus.WARNING
    else:
        status = PermitStatus.ACTIVE
    if status == permit.status:
        return False
    permit.status = status
    return True
