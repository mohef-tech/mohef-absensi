import calendar
from datetime import datetime, time, timedelta
import logging
from typing import Any
import uuid

from sqlalchemy import or_, select

from app.core.database import async_session_factory
from app.core.storage import storage_client
from app.core.timezone import DEFAULT_TIMEZONE, local_date_time_to_utc, utc_now
from app.modules.attendance.models import AttendanceRecord
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    Location,
    TeamSupervisor,
    User,
)
from app.modules.requests.models import LeaveRecord, ShiftSwap
from app.modules.schedules.models import Schedule
from app.shared.audit import record_audit_log
from app.shared.notifications import send_notification

logger = logging.getLogger(__name__)


def _merge_company_settings(raw_settings: dict[str, Any] | None) -> dict[str, Any]:
    return {
        **DEFAULT_COMPANY_SETTINGS,
        **(raw_settings or {}),
    }


def _subtract_months(dt: datetime, months: int) -> datetime:
    total_months = dt.year * 12 + (dt.month - 1) - months
    year = total_months // 12
    month = total_months % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return dt.replace(year=year, month=month, day=min(dt.day, max_day))


async def job_cutoff_unclosed_attendance() -> None:
    now = utc_now()
    pending_notifications: list[dict[str, Any]] = []

    async with async_session_factory() as db:
        companies = list(
            (
                await db.execute(select(Company).where(Company.is_active.is_(True)))
            )
            .scalars()
            .all()
        )
        for company in companies:
            try:
                settings = _merge_company_settings(company.settings)
                clock_out_after_mins = int(settings.get("clock_out_after_mins", 240))

                records = list(
                    (
                        await db.execute(
                            select(AttendanceRecord).where(
                                AttendanceRecord.company_id == company.id,
                                AttendanceRecord.clock_in_at.is_not(None),
                                AttendanceRecord.clock_out_at.is_(None),
                                AttendanceRecord.status != "invalid_rejected",
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                if not records:
                    continue

                schedule_ids = {
                    r.schedule_id for r in records if r.schedule_id is not None
                }
                location_ids = {
                    r.location_id for r in records if r.location_id is not None
                }
                user_ids = {r.user_id for r in records}
                team_ids = {r.team_id for r in records if r.team_id is not None}
                work_dates = {r.work_date for r in records}

                schedules_map: dict[uuid.UUID, Schedule] = {}
                if schedule_ids:
                    schedules_map = {
                        s.id: s
                        for s in (
                            await db.execute(
                                select(Schedule).where(Schedule.id.in_(schedule_ids))
                            )
                        )
                        .scalars()
                        .all()
                    }

                locations_map: dict[uuid.UUID, Location] = {}
                if location_ids:
                    locations_map = {
                        loc.id: loc
                        for loc in (
                            await db.execute(
                                select(Location).where(Location.id.in_(location_ids))
                            )
                        )
                        .scalars()
                        .all()
                    }

                users_map = {
                    u.id: u
                    for u in (
                        await db.execute(select(User).where(User.id.in_(user_ids)))
                    )
                    .scalars()
                    .all()
                }

                leave_keys = set(
                    (
                        await db.execute(
                            select(LeaveRecord.user_id, LeaveRecord.work_date).where(
                                LeaveRecord.company_id == company.id,
                                LeaveRecord.user_id.in_(user_ids),
                                LeaveRecord.work_date.in_(work_dates),
                            )
                        )
                    ).all()
                )

                spv_by_team: dict[uuid.UUID, list[uuid.UUID]] = {}
                if team_ids:
                    spv_rows = (
                        await db.execute(
                            select(TeamSupervisor.team_id, TeamSupervisor.user_id)
                            .join(User, User.id == TeamSupervisor.user_id)
                            .where(
                                TeamSupervisor.team_id.in_(team_ids),
                                User.company_id == company.id,
                                User.is_active.is_(True),
                            )
                        )
                    ).all()
                    for t_id, u_id in spv_rows:
                        spv_by_team.setdefault(t_id, []).append(u_id)

                updated = False
                for record in records:
                    if (record.user_id, record.work_date) in leave_keys:
                        continue

                    flags = list(record.review_flags or [])
                    if (
                        record.status == "incomplete"
                        and record.verification_status == "needs_spv_review"
                        and "missing_clock_out" in flags
                    ):
                        continue

                    schedule = (
                        schedules_map.get(record.schedule_id)
                        if record.schedule_id is not None
                        else None
                    )
                    if schedule is not None:
                        cutoff_at = schedule.end_at + timedelta(
                            minutes=clock_out_after_mins
                        )
                    else:
                        loc = (
                            locations_map.get(record.location_id)
                            if record.location_id is not None
                            else None
                        )
                        tz_name = loc.timezone if loc is not None else DEFAULT_TIMEZONE
                        cutoff_at = local_date_time_to_utc(
                            record.work_date + timedelta(days=1),
                            time(0, 0),
                            tz_name,
                        )

                    if now < cutoff_at:
                        continue

                    record.status = "incomplete"
                    record.verification_status = "needs_spv_review"
                    if "missing_clock_out" not in flags:
                        flags.append("missing_clock_out")
                    record.review_flags = flags
                    updated = True

                    emp = users_map.get(record.user_id)
                    emp_name = emp.full_name if emp is not None else "Karyawan"
                    date_str = record.work_date.isoformat()

                    pending_notifications.append(
                        {
                            "company_id": company.id,
                            "user_id": record.user_id,
                            "notification_type": "attendance_missing_clock_out",
                            "title": "Absensi Belum Lengkap",
                            "body": (
                                f"Anda belum melakukan clock-out untuk tanggal {date_str} "
                                "hingga batas waktu berakhir. Catatan ditandai Perlu Tinjauan SPV."
                            ),
                            "payload": {
                                "attendance_record_id": str(record.id),
                                "work_date": date_str,
                            },
                            "send_email_fallback": False,
                        }
                    )

                    if record.team_id is not None:
                        for spv_id in spv_by_team.get(record.team_id, []):
                            if spv_id == record.user_id:
                                continue
                            pending_notifications.append(
                                {
                                    "company_id": company.id,
                                    "user_id": spv_id,
                                    "notification_type": "attendance_missing_clock_out_spv",
                                    "title": "Tinjauan Absensi Belum Lengkap",
                                    "body": (
                                        f"{emp_name} belum melakukan clock-out pada tanggal "
                                        f"{date_str} dan memerlukan tinjauan Anda."
                                    ),
                                    "payload": {
                                        "attendance_record_id": str(record.id),
                                        "user_id": str(record.user_id),
                                        "work_date": date_str,
                                    },
                                    "send_email_fallback": False,
                                }
                            )

                if updated:
                    await db.commit()
            except Exception:
                await db.rollback()
                logger.exception(
                    "Gagal menjalankan job_cutoff_unclosed_attendance untuk company %s",
                    company.id,
                )

        for item in pending_notifications:
            try:
                await send_notification(db, **item)
            except Exception:
                logger.warning(
                    "Gagal mengirim notifikasi cutoff untuk user %s",
                    item.get("user_id"),
                )


async def job_auto_expire_shift_swaps() -> None:
    now = utc_now()
    pending_notifications: list[dict[str, Any]] = []

    async with async_session_factory() as db:
        try:
            swaps = list(
                (
                    await db.execute(
                        select(ShiftSwap).where(
                            ShiftSwap.status.in_(["pending_peer", "pending_spv"])
                        )
                    )
                )
                .scalars()
                .all()
            )
            if not swaps:
                return

            schedule_ids = {s.requester_schedule_id for s in swaps} | {
                s.target_schedule_id for s in swaps
            }
            schedules_map = {
                sched.id: sched
                for sched in (
                    await db.execute(
                        select(Schedule).where(Schedule.id.in_(schedule_ids))
                    )
                )
                .scalars()
                .all()
            }

            user_ids = {s.requester_id for s in swaps} | {
                s.target_user_id for s in swaps
            }
            work_dates = {s.work_date for s in swaps}
            clocked_in_keys = set(
                (
                    await db.execute(
                        select(
                            AttendanceRecord.company_id,
                            AttendanceRecord.user_id,
                            AttendanceRecord.work_date,
                        ).where(
                            AttendanceRecord.user_id.in_(user_ids),
                            AttendanceRecord.work_date.in_(work_dates),
                            AttendanceRecord.status != "invalid_rejected",
                            AttendanceRecord.clock_in_at.is_not(None),
                        )
                    )
                ).all()
            )

            updated = False
            for swap in swaps:
                req_sched = schedules_map.get(swap.requester_schedule_id)
                target_sched = schedules_map.get(swap.target_schedule_id)
                has_clock_in = (
                    (swap.company_id, swap.requester_id, swap.work_date)
                    in clocked_in_keys
                    or (swap.company_id, swap.target_user_id, swap.work_date)
                    in clocked_in_keys
                )

                should_expire = (
                    req_sched is None
                    or target_sched is None
                    or req_sched.status != "scheduled"
                    or target_sched.status != "scheduled"
                    or has_clock_in
                    or now >= min(req_sched.start_at, target_sched.start_at)
                )
                if not should_expire:
                    continue

                swap.status = "expired"
                updated = True
                date_str = swap.work_date.isoformat()
                for recipient_id in (swap.requester_id, swap.target_user_id):
                    pending_notifications.append(
                        {
                            "company_id": swap.company_id,
                            "user_id": recipient_id,
                            "notification_type": "shift_swap_expired",
                            "title": "Pengajuan Tukar Shift Kedaluwarsa",
                            "body": (
                                f"Pengajuan tukar shift tanggal {date_str} otomatis "
                                "kedaluwarsa karena melewati batas waktu mulai shift."
                            ),
                            "payload": {
                                "swap_id": str(swap.id),
                                "work_date": date_str,
                            },
                            "send_email_fallback": False,
                        }
                    )

            if updated:
                await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("Gagal menjalankan job_auto_expire_shift_swaps")
            return

        for item in pending_notifications:
            try:
                await send_notification(db, **item)
            except Exception:
                logger.warning(
                    "Gagal mengirim notifikasi kedaluwarsa tukar shift ke user %s",
                    item.get("user_id"),
                )


async def job_cleanup_expired_selfies() -> None:
    now = utc_now()

    async with async_session_factory() as db:
        companies = list((await db.execute(select(Company))).scalars().all())
        for company in companies:
            try:
                settings = _merge_company_settings(company.settings)
                retention_months = max(1, int(settings.get("selfie_retention_months", 6)))
                cutoff_dt = _subtract_months(now, retention_months)

                records = list(
                    (
                        await db.execute(
                            select(AttendanceRecord).where(
                                AttendanceRecord.company_id == company.id,
                                AttendanceRecord.created_at < cutoff_dt,
                                or_(
                                    AttendanceRecord.clock_in_meta.is_not(None),
                                    AttendanceRecord.clock_out_meta.is_not(None),
                                ),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )

                keys_to_delete: list[str] = []
                target_records: list[AttendanceRecord] = []
                for record in records:
                    in_key = (
                        record.clock_in_meta.get("selfie_key")
                        if record.clock_in_meta
                        else None
                    )
                    out_key = (
                        record.clock_out_meta.get("selfie_key")
                        if record.clock_out_meta
                        else None
                    )
                    if in_key or out_key:
                        if in_key:
                            keys_to_delete.append(str(in_key))
                        if out_key:
                            keys_to_delete.append(str(out_key))
                        target_records.append(record)

                if not keys_to_delete:
                    continue

                unique_keys = list(dict.fromkeys(keys_to_delete))
                await storage_client.delete_objects(unique_keys)

                purged_at = now.isoformat()
                for record in target_records:
                    if record.clock_in_meta and record.clock_in_meta.get("selfie_key"):
                        updated_in = dict(record.clock_in_meta)
                        updated_in.pop("selfie_key", None)
                        updated_in["selfie_purged_at"] = purged_at
                        record.clock_in_meta = updated_in
                    if record.clock_out_meta and record.clock_out_meta.get("selfie_key"):
                        updated_out = dict(record.clock_out_meta)
                        updated_out.pop("selfie_key", None)
                        updated_out["selfie_purged_at"] = purged_at
                        record.clock_out_meta = updated_out

                await record_audit_log(
                    db,
                    company_id=company.id,
                    actor_id=None,
                    action="attendance.selfies_cleaned",
                    entity_type="company",
                    entity_id=company.id,
                    new_values={
                        "deleted_keys_count": len(unique_keys),
                        "records_updated": len(target_records),
                        "retention_months": retention_months,
                        "cutoff_at": cutoff_dt.isoformat(),
                    },
                    reason="Pembersihan otomatis foto selfie melewati masa retensi",
                )
                await db.commit()
            except Exception:
                await db.rollback()
                logger.exception(
                    "Gagal menjalankan job_cleanup_expired_selfies untuk company %s",
                    company.id,
                )
