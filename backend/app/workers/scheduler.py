from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.workers.jobs import (
    job_auto_expire_shift_swaps,
    job_cleanup_expired_selfies,
    job_cutoff_unclosed_attendance,
)

scheduler = AsyncIOScheduler(timezone="UTC")


def start_scheduler() -> None:
    if scheduler.running:
        return

    scheduler.add_job(
        job_cutoff_unclosed_attendance,
        trigger=IntervalTrigger(minutes=15),
        id="cutoff_unclosed_attendance",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        job_auto_expire_shift_swaps,
        trigger=IntervalTrigger(minutes=5),
        id="auto_expire_shift_swaps",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        job_cleanup_expired_selfies,
        trigger=IntervalTrigger(hours=24),
        id="cleanup_expired_selfies",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
