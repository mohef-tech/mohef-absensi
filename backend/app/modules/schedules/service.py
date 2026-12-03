from datetime import date, datetime, time, timedelta
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezone import local_date_time_to_utc, to_local
from app.modules.attendance.models import AttendanceRecord, PeriodLock
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    Location,
    Team,
    TeamSupervisor,
    User,
)
from app.modules.schedules.models import Schedule, ScheduleHistory
from app.modules.schedules.schemas import (
    MessageResponse,
    ScheduleCreateRequest,
    ScheduleHistoryResponse,
    ScheduleResponse,
    ScheduleUpdateRequest,
)
from app.shared.audit import record_audit_log
from app.shared.pagination import PaginatedResponse, PaginationParams, paginate


def _is_admin(user: User) -> bool:
    return "admin" in (user.roles or [])


def _is_supervisor(user: User) -> bool:
    return "supervisor" in (user.roles or [])


async def _get_supervised_team_ids(
    db: AsyncSession, user_id: uuid.UUID
) -> set[uuid.UUID]:
    rows = (
        await db.execute(
            select(TeamSupervisor.team_id).where(TeamSupervisor.user_id == user_id)
        )
    ).scalars().all()
    return set(rows)


async def _assert_can_manage_team(
    db: AsyncSession,
    actor: User,
    team_id: uuid.UUID,
) -> None:
    if _is_admin(actor):
        return
    if _is_supervisor(actor):
        supervised = await _get_supervised_team_ids(db, actor.id)
        if team_id in supervised:
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Anda hanya dapat mengelola jadwal untuk tim yang Anda awasi",
    )


async def _assert_not_locked(
    db: AsyncSession,
    company_id: uuid.UUID,
    target_date: date,
) -> None:
    locked = (
        await db.execute(
            select(PeriodLock.id).where(
                PeriodLock.company_id == company_id,
                PeriodLock.is_locked.is_(True),
                PeriodLock.start_date <= target_date,
                PeriodLock.end_date >= target_date,
            )
        )
    ).scalar_one_or_none()
    if locked is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tanggal {target_date.isoformat()} berada dalam periode yang sudah dikunci",
        )


def _compute_shift_window_utc(
    work_date: date,
    start_time: time,
    end_time: time,
    tz_name: str,
) -> tuple[datetime, datetime]:
    if end_time == start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jam pulang tidak boleh sama dengan jam masuk",
        )
    start_at = local_date_time_to_utc(work_date, start_time, tz_name)
    end_date = work_date + timedelta(days=1) if end_time < start_time else work_date
    end_at = local_date_time_to_utc(end_date, end_time, tz_name)
    if end_at <= start_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Waktu selesai shift harus lebih besar dari waktu mulai shift",
        )
    return start_at, end_at


def _schedule_snapshot(schedule: Schedule) -> dict[str, Any]:
    return {
        "user_id": str(schedule.user_id),
        "team_id": str(schedule.team_id),
        "location_id": str(schedule.location_id),
        "work_date": schedule.work_date.isoformat(),
        "start_at": schedule.start_at.isoformat(),
        "end_at": schedule.end_at.isoformat(),
        "status": schedule.status,
    }


async def _validate_no_conflict(
    db: AsyncSession,
    *,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    work_date: date,
    start_at: datetime,
    end_at: datetime,
    exclude_schedule_id: uuid.UUID | None = None,
) -> None:
    same_day_stmt = select(Schedule.id).where(
        Schedule.company_id == company_id,
        Schedule.user_id == user_id,
        Schedule.work_date == work_date,
        Schedule.status == "scheduled",
    )
    if exclude_schedule_id is not None:
        same_day_stmt = same_day_stmt.where(Schedule.id != exclude_schedule_id)
    if (await db.execute(same_day_stmt)).scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Karyawan sudah memiliki jadwal aktif pada tanggal kerja tersebut",
        )

    overlap_stmt = select(Schedule.id).where(
        Schedule.company_id == company_id,
        Schedule.user_id == user_id,
        Schedule.status == "scheduled",
        Schedule.start_at < end_at,
        Schedule.end_at > start_at,
    )
    if exclude_schedule_id is not None:
        overlap_stmt = overlap_stmt.where(Schedule.id != exclude_schedule_id)
    if (await db.execute(overlap_stmt)).scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Jadwal bentrok dengan shift lain pada rentang waktu lintas hari",
        )


async def _get_schedule_or_404(
    db: AsyncSession,
    company_id: uuid.UUID,
    schedule_id: uuid.UUID,
) -> Schedule:
    schedule = (
        await db.execute(
            select(Schedule).where(
                Schedule.id == schedule_id,
                Schedule.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if schedule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Jadwal tidak ditemukan",
        )
    return schedule


async def _get_company_user_or_404(
    db: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID
) -> User:
    user = (
        await db.execute(
            select(User).where(
                User.id == user_id,
                User.company_id == company_id,
                User.is_super_admin.is_(False),
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Karyawan tidak ditemukan di perusahaan ini",
        )
    return user


async def _get_company_team_or_404(
    db: AsyncSession, company_id: uuid.UUID, team_id: uuid.UUID
) -> Team:
    team = (
        await db.execute(
            select(Team).where(
                Team.id == team_id,
                Team.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tim tidak ditemukan di perusahaan ini",
        )
    return team


async def _get_company_location_or_404(
    db: AsyncSession, company_id: uuid.UUID, location_id: uuid.UUID
) -> Location:
    location = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lokasi kerja tidak ditemukan di perusahaan ini",
        )
    return location


async def _build_schedule_responses(
    db: AsyncSession, schedules: list[Schedule]
) -> list[ScheduleResponse]:
    if not schedules:
        return []
    user_ids = {item.user_id for item in schedules}
    team_ids = {item.team_id for item in schedules}
    location_ids = {item.location_id for item in schedules}

    users_map = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
    teams_map = {
        t.id: t
        for t in (
            await db.execute(select(Team).where(Team.id.in_(team_ids)))
        ).scalars().all()
    }
    locations_map = {
        loc.id: loc
        for loc in (
            await db.execute(select(Location).where(Location.id.in_(location_ids)))
        ).scalars().all()
    }

    results: list[ScheduleResponse] = []
    for item in schedules:
        user = users_map.get(item.user_id)
        team = teams_map.get(item.team_id)
        location = locations_map.get(item.location_id)
        tz_name = location.timezone if location is not None else "Asia/Jakarta"
        local_start = to_local(item.start_at, tz_name)
        local_end = to_local(item.end_at, tz_name)
        results.append(
            ScheduleResponse(
                id=item.id,
                company_id=item.company_id,
                user_id=item.user_id,
                user_full_name=user.full_name if user else None,
                user_employee_code=user.employee_code if user else None,
                team_id=item.team_id,
                team_name=team.name if team else None,
                location_id=item.location_id,
                location_name=location.name if location else None,
                location_timezone=tz_name,
                work_date=item.work_date,
                start_at=item.start_at,
                end_at=item.end_at,
                local_start_time=local_start.strftime("%H:%M"),
                local_end_time=local_end.strftime("%H:%M"),
                is_overnight=local_end.date() > local_start.date(),
                status=item.status,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return results


async def _recalculate_attendance_for_schedule(
    db: AsyncSession,
    company_id: uuid.UUID,
    schedule: Schedule,
) -> None:
    record = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.user_id == schedule.user_id,
                AttendanceRecord.work_date == schedule.work_date,
                AttendanceRecord.status != "invalid_rejected",
            )
        )
    ).scalar_one_or_none()
    if record is None or record.status == "absent":
        return

    company = (
        await db.execute(select(Company).where(Company.id == company_id))
    ).scalar_one_or_none()
    settings = {
        **DEFAULT_COMPANY_SETTINGS,
        **(company.settings if company and company.settings else {}),
    }
    grace_late_mins = int(settings.get("grace_late_mins", 0))
    grace_early_mins = int(settings.get("grace_early_mins", 0))

    late_minutes = 0
    if record.clock_in_at is not None:
        raw_late = int((record.clock_in_at - schedule.start_at).total_seconds() // 60)
        late_minutes = max(0, raw_late - grace_late_mins)

    early_leave_minutes = 0
    if record.clock_out_at is not None:
        raw_early = int((schedule.end_at - record.clock_out_at).total_seconds() // 60)
        early_leave_minutes = max(0, raw_early - grace_early_mins)

    record.schedule_id = schedule.id
    record.late_minutes = late_minutes
    record.early_leave_minutes = early_leave_minutes

    if record.clock_in_at is not None and record.clock_out_at is not None:
        if late_minutes > 0 and early_leave_minutes > 0:
            record.status = "late_and_early_leave"
        elif late_minutes > 0:
            record.status = "late"
        elif early_leave_minutes > 0:
            record.status = "early_leave"
        else:
            record.status = "present"
    elif record.clock_in_at is not None and record.status != "incomplete":
        record.status = "late" if late_minutes > 0 else "present"


async def create_schedule(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: ScheduleCreateRequest,
) -> ScheduleResponse:
    target_user = await _get_company_user_or_404(db, company_id, payload.user_id)
    if not target_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tidak dapat membuat jadwal untuk karyawan nonaktif",
        )

    team_id = payload.team_id if payload.team_id is not None else target_user.team_id
    if team_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Karyawan belum memiliki tim; tentukan team_id secara eksplisit",
        )
    await _get_company_team_or_404(db, company_id, team_id)

    if not _is_admin(actor):
        if target_user.team_id is not None:
            await _assert_can_manage_team(db, actor, target_user.team_id)
        await _assert_can_manage_team(db, actor, team_id)

    location_id = (
        payload.location_id
        if payload.location_id is not None
        else target_user.default_location_id
    )
    if location_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lokasi kerja wajib ditentukan karena karyawan belum memiliki lokasi default",
        )
    location = await _get_company_location_or_404(db, company_id, location_id)

    await _assert_not_locked(db, company_id, payload.work_date)

    start_at, end_at = _compute_shift_window_utc(
        payload.work_date, payload.start_time, payload.end_time, location.timezone
    )
    await _validate_no_conflict(
        db,
        company_id=company_id,
        user_id=target_user.id,
        work_date=payload.work_date,
        start_at=start_at,
        end_at=end_at,
    )

    reason = payload.reason.strip() if payload.reason else None
    schedule = Schedule(
        company_id=company_id,
        user_id=target_user.id,
        team_id=team_id,
        location_id=location.id,
        work_date=payload.work_date,
        start_at=start_at,
        end_at=end_at,
        status="scheduled",
    )
    db.add(schedule)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Karyawan sudah memiliki jadwal aktif pada tanggal kerja tersebut",
        ) from exc

    new_snapshot = _schedule_snapshot(schedule)
    db.add(
        ScheduleHistory(
            schedule_id=schedule.id,
            change_source="manual_create",
            old_data=None,
            new_data=new_snapshot,
            changed_by=actor.id,
            reason=reason,
        )
    )
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="schedule.created",
        entity_type="schedule",
        entity_id=schedule.id,
        new_values=new_snapshot,
        reason=reason,
    )
    await _recalculate_attendance_for_schedule(db, company_id, schedule)
    await db.commit()
    await db.refresh(schedule)
    return (await _build_schedule_responses(db, [schedule]))[0]


async def update_schedule(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    schedule_id: uuid.UUID,
    payload: ScheduleUpdateRequest,
) -> ScheduleResponse:
    schedule = await _get_schedule_or_404(db, company_id, schedule_id)
    if schedule.status != "scheduled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jadwal yang sudah dibatalkan tidak dapat diperbarui",
        )

    await _assert_can_manage_team(db, actor, schedule.team_id)

    updates = payload.model_dump(exclude_unset=True)
    reason_raw = updates.pop("reason", None)
    reason = reason_raw.strip() if isinstance(reason_raw, str) and reason_raw.strip() else None

    old_work_date = schedule.work_date
    new_work_date = updates.get("work_date") or old_work_date
    await _assert_not_locked(db, company_id, old_work_date)
    if new_work_date != old_work_date:
        await _assert_not_locked(db, company_id, new_work_date)
        existing_att = (
            await db.execute(
                select(AttendanceRecord.id).where(
                    AttendanceRecord.company_id == company_id,
                    AttendanceRecord.user_id == schedule.user_id,
                    AttendanceRecord.work_date == old_work_date,
                    AttendanceRecord.status != "invalid_rejected",
                )
            )
        ).scalar_one_or_none()
        if existing_att is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tanggal jadwal tidak dapat dipindah karena sudah terdapat catatan absensi",
            )

    new_team_id = updates.get("team_id") or schedule.team_id
    if new_team_id != schedule.team_id:
        await _get_company_team_or_404(db, company_id, new_team_id)
        await _assert_can_manage_team(db, actor, new_team_id)

    current_location = await _get_company_location_or_404(
        db, company_id, schedule.location_id
    )
    new_location_id = updates.get("location_id") or schedule.location_id
    new_location = (
        current_location
        if new_location_id == schedule.location_id
        else await _get_company_location_or_404(db, company_id, new_location_id)
    )

    current_start_time = to_local(schedule.start_at, current_location.timezone).time()
    current_end_time = to_local(schedule.end_at, current_location.timezone).time()
    new_start_time = updates.get("start_time") or current_start_time
    new_end_time = updates.get("end_time") or current_end_time

    new_start_at, new_end_at = _compute_shift_window_utc(
        new_work_date, new_start_time, new_end_time, new_location.timezone
    )
    await _validate_no_conflict(
        db,
        company_id=company_id,
        user_id=schedule.user_id,
        work_date=new_work_date,
        start_at=new_start_at,
        end_at=new_end_at,
        exclude_schedule_id=schedule.id,
    )

    old_snapshot = _schedule_snapshot(schedule)
    schedule.work_date = new_work_date
    schedule.team_id = new_team_id
    schedule.location_id = new_location.id
    schedule.start_at = new_start_at
    schedule.end_at = new_end_at

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Karyawan sudah memiliki jadwal aktif pada tanggal kerja tersebut",
        ) from exc

    new_snapshot = _schedule_snapshot(schedule)
    db.add(
        ScheduleHistory(
            schedule_id=schedule.id,
            change_source="manual_update",
            old_data=old_snapshot,
            new_data=new_snapshot,
            changed_by=actor.id,
            reason=reason,
        )
    )
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="schedule.updated",
        entity_type="schedule",
        entity_id=schedule.id,
        old_values=old_snapshot,
        new_values=new_snapshot,
        reason=reason,
    )
    await _recalculate_attendance_for_schedule(db, company_id, schedule)
    await db.commit()
    await db.refresh(schedule)
    return (await _build_schedule_responses(db, [schedule]))[0]


async def delete_schedule(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    schedule_id: uuid.UUID,
    reason: str | None = None,
) -> MessageResponse:
    schedule = await _get_schedule_or_404(db, company_id, schedule_id)
    if schedule.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jadwal sudah berstatus dibatalkan",
        )

    await _assert_can_manage_team(db, actor, schedule.team_id)
    await _assert_not_locked(db, company_id, schedule.work_date)

    clean_reason = reason.strip() if reason and reason.strip() else None
    old_snapshot = _schedule_snapshot(schedule)
    schedule.status = "cancelled"
    new_snapshot = _schedule_snapshot(schedule)

    db.add(
        ScheduleHistory(
            schedule_id=schedule.id,
            change_source="manual_cancel",
            old_data=old_snapshot,
            new_data=new_snapshot,
            changed_by=actor.id,
            reason=clean_reason,
        )
    )
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="schedule.cancelled",
        entity_type="schedule",
        entity_id=schedule.id,
        old_values=old_snapshot,
        new_values=new_snapshot,
        reason=clean_reason,
    )
    await db.commit()
    return MessageResponse(message="Jadwal berhasil dibatalkan")


async def list_schedules(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    team_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    status_filter: str | None = None,
) -> PaginatedResponse[ScheduleResponse]:
    stmt = (
        select(Schedule)
        .where(Schedule.company_id == company_id)
        .order_by(Schedule.work_date.asc(), Schedule.start_at.asc())
    )

    if _is_admin(actor):
        if team_id is not None:
            stmt = stmt.where(Schedule.team_id == team_id)
        if user_id is not None:
            stmt = stmt.where(Schedule.user_id == user_id)
    elif _is_supervisor(actor):
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None:
            if team_id not in supervised_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda hanya dapat memfilter jadwal untuk tim yang Anda awasi",
                )
            stmt = stmt.where(Schedule.team_id == team_id)
        else:
            if supervised_ids:
                stmt = stmt.where(
                    or_(
                        Schedule.team_id.in_(supervised_ids),
                        Schedule.user_id == actor.id,
                    )
                )
            else:
                stmt = stmt.where(Schedule.user_id == actor.id)
        if user_id is not None:
            stmt = stmt.where(Schedule.user_id == user_id)
    else:
        if user_id is not None and user_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat melihat jadwal milik Anda sendiri",
            )
        if team_id is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin memfilter jadwal tim lain",
            )
        stmt = stmt.where(Schedule.user_id == actor.id)

    if start_date is not None:
        stmt = stmt.where(Schedule.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(Schedule.work_date <= end_date)
    if status_filter is not None:
        stmt = stmt.where(Schedule.status == status_filter)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_schedule_responses(db, items)
    return PaginatedResponse[ScheduleResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def list_schedule_histories(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    schedule_id: uuid.UUID,
) -> list[ScheduleHistoryResponse]:
    schedule = await _get_schedule_or_404(db, company_id, schedule_id)

    if not _is_admin(actor):
        if _is_supervisor(actor):
            supervised_ids = await _get_supervised_team_ids(db, actor.id)
            if schedule.team_id not in supervised_ids and schedule.user_id != actor.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda tidak memiliki izin melihat riwayat jadwal ini",
                )
        elif schedule.user_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat melihat riwayat jadwal milik Anda sendiri",
            )

    histories = list(
        (
            await db.execute(
                select(ScheduleHistory)
                .where(ScheduleHistory.schedule_id == schedule.id)
                .order_by(ScheduleHistory.created_at.desc())
            )
        )
        .scalars()
        .all()
    )

    actor_ids = {item.changed_by for item in histories if item.changed_by is not None}
    actors_map: dict[uuid.UUID, str] = {}
    if actor_ids:
        actors_map = {
            u.id: u.full_name
            for u in (
                await db.execute(select(User).where(User.id.in_(actor_ids)))
            ).scalars().all()
        }

    return [
        ScheduleHistoryResponse(
            id=item.id,
            schedule_id=item.schedule_id,
            change_source=item.change_source,
            old_data=item.old_data,
            new_data=item.new_data,
            changed_by=item.changed_by,
            changed_by_name=actors_map.get(item.changed_by)
            if item.changed_by is not None
            else None,
            reason=item.reason,
            created_at=item.created_at,
        )
        for item in histories
    ]
