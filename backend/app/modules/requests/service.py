from datetime import date, datetime
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezone import DEFAULT_TIMEZONE, get_local_work_date, to_utc, utc_now
from app.modules.attendance.models import AttendanceRecord, PeriodLock
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    Location,
    Team,
    TeamSupervisor,
    User,
)
from app.modules.requests.models import AttendanceCorrection, LeaveRecord, ShiftSwap
from app.modules.requests.schemas import (
    CorrectionCreateRequest,
    CorrectionResponse,
    CorrectionReviewRequest,
    LeaveCreateRequest,
    LeaveResponse,
    MessageResponse,
    ShiftSwapCreateRequest,
    ShiftSwapPeerRespondRequest,
    ShiftSwapResponse,
    ShiftSwapReviewRequest,
    ShiftSwapScheduleSummary,
)
from app.modules.schedules.models import Schedule, ScheduleHistory
from app.shared.audit import record_audit_log
from app.shared.notifications import send_notification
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


async def _get_company_settings(
    db: AsyncSession, company_id: uuid.UUID
) -> dict[str, Any]:
    company = (
        await db.execute(select(Company).where(Company.id == company_id))
    ).scalar_one_or_none()
    return {
        **DEFAULT_COMPANY_SETTINGS,
        **(company.settings if company and company.settings else {}),
    }


async def _assert_not_locked(
    db: AsyncSession, company_id: uuid.UUID, target_date: date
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


async def _get_team_reviewer_ids(
    db: AsyncSession,
    company_id: uuid.UUID,
    team_id: uuid.UUID | None,
    *,
    exclude_user_ids: set[uuid.UUID] | None = None,
) -> list[uuid.UUID]:
    excluded = exclude_user_ids or set()
    recipients: list[uuid.UUID] = []
    if team_id is not None:
        spv_rows = (
            await db.execute(
                select(TeamSupervisor.user_id)
                .join(User, User.id == TeamSupervisor.user_id)
                .where(
                    TeamSupervisor.team_id == team_id,
                    User.company_id == company_id,
                    User.is_active.is_(True),
                )
            )
        ).scalars().all()
        recipients = [uid for uid in spv_rows if uid not in excluded]

    if not recipients:
        company_users = (
            await db.execute(
                select(User).where(
                    User.company_id == company_id,
                    User.is_active.is_(True),
                    User.is_super_admin.is_(False),
                )
            )
        ).scalars().all()
        recipients = [
            u.id
            for u in company_users
            if "admin" in (u.roles or []) and u.id not in excluded
        ]
    return list(dict.fromkeys(recipients))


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


async def _get_location_timezone(
    db: AsyncSession, location_id: uuid.UUID | None
) -> str:
    if location_id is None:
        return DEFAULT_TIMEZONE
    tz = (
        await db.execute(select(Location.timezone).where(Location.id == location_id))
    ).scalar_one_or_none()
    return tz or DEFAULT_TIMEZONE


async def _build_correction_responses(
    db: AsyncSession, items: list[AttendanceCorrection]
) -> list[CorrectionResponse]:
    if not items:
        return []
    user_ids = {item.user_id for item in items} | {
        item.reviewed_by for item in items if item.reviewed_by is not None
    }
    users_map = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
    team_ids = {u.team_id for u in users_map.values() if u.team_id is not None}
    teams_map: dict[uuid.UUID, Team] = {}
    if team_ids:
        teams_map = {
            t.id: t
            for t in (
                await db.execute(select(Team).where(Team.id.in_(team_ids)))
            ).scalars().all()
        }

    results: list[CorrectionResponse] = []
    for item in items:
        user = users_map.get(item.user_id)
        reviewer = users_map.get(item.reviewed_by) if item.reviewed_by else None
        team = teams_map.get(user.team_id) if user and user.team_id else None
        results.append(
            CorrectionResponse(
                id=item.id,
                company_id=item.company_id,
                user_id=item.user_id,
                user_full_name=user.full_name if user else None,
                user_employee_code=user.employee_code if user else None,
                team_id=user.team_id if user else None,
                team_name=team.name if team else None,
                attendance_record_id=item.attendance_record_id,
                work_date=item.work_date,
                proposed_clock_in_at=item.proposed_clock_in_at,
                proposed_clock_out_at=item.proposed_clock_out_at,
                reason=item.reason,
                technical_evidence=item.technical_evidence,
                status=item.status,
                reviewed_by=item.reviewed_by,
                reviewed_by_name=reviewer.full_name if reviewer else None,
                reviewed_at=item.reviewed_at,
                review_note=item.review_note,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return results


async def _build_leave_responses(
    db: AsyncSession, items: list[LeaveRecord]
) -> list[LeaveResponse]:
    if not items:
        return []
    user_ids = {item.user_id for item in items} | {item.recorded_by for item in items}
    users_map = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
    team_ids = {u.team_id for u in users_map.values() if u.team_id is not None}
    teams_map: dict[uuid.UUID, Team] = {}
    if team_ids:
        teams_map = {
            t.id: t
            for t in (
                await db.execute(select(Team).where(Team.id.in_(team_ids)))
            ).scalars().all()
        }

    results: list[LeaveResponse] = []
    for item in items:
        user = users_map.get(item.user_id)
        recorder = users_map.get(item.recorded_by)
        team = teams_map.get(user.team_id) if user and user.team_id else None
        results.append(
            LeaveResponse(
                id=item.id,
                company_id=item.company_id,
                user_id=item.user_id,
                user_full_name=user.full_name if user else None,
                user_employee_code=user.employee_code if user else None,
                team_id=user.team_id if user else None,
                team_name=team.name if team else None,
                work_date=item.work_date,
                leave_type=item.leave_type,
                note=item.note,
                recorded_by=item.recorded_by,
                recorded_by_name=recorder.full_name if recorder else None,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return results


async def _build_shift_swap_responses(
    db: AsyncSession, items: list[ShiftSwap]
) -> list[ShiftSwapResponse]:
    if not items:
        return []
    user_ids = (
        {item.requester_id for item in items}
        | {item.target_user_id for item in items}
        | {item.reviewed_by for item in items if item.reviewed_by is not None}
    )
    schedule_ids = {item.requester_schedule_id for item in items} | {
        item.target_schedule_id for item in items
    }

    users_map = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
    schedules_map = {
        s.id: s
        for s in (
            await db.execute(select(Schedule).where(Schedule.id.in_(schedule_ids)))
        ).scalars().all()
    }
    team_ids = {s.team_id for s in schedules_map.values()} | {
        u.team_id for u in users_map.values() if u.team_id is not None
    }
    location_ids = {s.location_id for s in schedules_map.values()}
    teams_map: dict[uuid.UUID, Team] = {}
    if team_ids:
        teams_map = {
            t.id: t
            for t in (
                await db.execute(select(Team).where(Team.id.in_(team_ids)))
            ).scalars().all()
        }
    locations_map: dict[uuid.UUID, Location] = {}
    if location_ids:
        locations_map = {
            loc.id: loc
            for loc in (
                await db.execute(select(Location).where(Location.id.in_(location_ids)))
            ).scalars().all()
        }

    results: list[ShiftSwapResponse] = []
    for item in items:
        requester = users_map.get(item.requester_id)
        target_user = users_map.get(item.target_user_id)
        reviewer = users_map.get(item.reviewed_by) if item.reviewed_by else None
        req_sched = schedules_map.get(item.requester_schedule_id)
        target_sched = schedules_map.get(item.target_schedule_id)
        team_id = (
            req_sched.team_id
            if req_sched is not None
            else (requester.team_id if requester else None)
        )
        team = teams_map.get(team_id) if team_id else None

        req_summary = None
        if req_sched is not None:
            loc = locations_map.get(req_sched.location_id)
            req_summary = ShiftSwapScheduleSummary(
                schedule_id=req_sched.id,
                location_id=req_sched.location_id,
                location_name=loc.name if loc else None,
                start_at=req_sched.start_at,
                end_at=req_sched.end_at,
                status=req_sched.status,
            )

        target_summary = None
        if target_sched is not None:
            loc = locations_map.get(target_sched.location_id)
            target_summary = ShiftSwapScheduleSummary(
                schedule_id=target_sched.id,
                location_id=target_sched.location_id,
                location_name=loc.name if loc else None,
                start_at=target_sched.start_at,
                end_at=target_sched.end_at,
                status=target_sched.status,
            )

        results.append(
            ShiftSwapResponse(
                id=item.id,
                company_id=item.company_id,
                requester_id=item.requester_id,
                requester_full_name=requester.full_name if requester else None,
                requester_employee_code=requester.employee_code if requester else None,
                target_user_id=item.target_user_id,
                target_user_full_name=target_user.full_name if target_user else None,
                target_user_employee_code=(
                    target_user.employee_code if target_user else None
                ),
                team_id=team_id,
                team_name=team.name if team else None,
                work_date=item.work_date,
                requester_schedule_id=item.requester_schedule_id,
                target_schedule_id=item.target_schedule_id,
                requester_schedule=req_summary,
                target_schedule=target_summary,
                reason=item.reason,
                status=item.status,
                peer_responded_at=item.peer_responded_at,
                reviewed_by=item.reviewed_by,
                reviewed_by_name=reviewer.full_name if reviewer else None,
                reviewed_at=item.reviewed_at,
                review_note=item.review_note,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return results


async def create_correction(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: CorrectionCreateRequest,
) -> CorrectionResponse:
    clean_reason = payload.reason.strip()
    if not clean_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alasan koreksi wajib diisi",
        )

    active_schedule = (
        await db.execute(
            select(Schedule).where(
                Schedule.company_id == company_id,
                Schedule.user_id == actor.id,
                Schedule.work_date == payload.work_date,
                Schedule.status == "scheduled",
            )
        )
    ).scalar_one_or_none()

    tz_name = await _get_location_timezone(
        db,
        active_schedule.location_id
        if active_schedule is not None
        else actor.default_location_id,
    )

    proposed_in = (
        to_utc(payload.proposed_clock_in_at, tz_name)
        if payload.proposed_clock_in_at is not None
        else None
    )
    proposed_out = (
        to_utc(payload.proposed_clock_out_at, tz_name)
        if payload.proposed_clock_out_at is not None
        else None
    )
    if proposed_in is not None and proposed_out is not None and proposed_out <= proposed_in:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="proposed_clock_out_at harus lebih besar dari proposed_clock_in_at",
        )

    now = utc_now()
    local_today = get_local_work_date(now, tz_name)
    if payload.work_date > local_today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tidak dapat mengajukan koreksi untuk tanggal di masa depan",
        )

    company_settings = await _get_company_settings(db, company_id)
    deadline_days = int(company_settings.get("correction_deadline_days", 7))
    if (local_today - payload.work_date).days > deadline_days:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batas pengajuan koreksi maksimal {deadline_days} hari ke belakang",
        )

    await _assert_not_locked(db, company_id, payload.work_date)

    existing_pending = (
        await db.execute(
            select(AttendanceCorrection.id).where(
                AttendanceCorrection.company_id == company_id,
                AttendanceCorrection.user_id == actor.id,
                AttendanceCorrection.work_date == payload.work_date,
                AttendanceCorrection.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if existing_pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Masih terdapat pengajuan koreksi berstatus pending pada tanggal tersebut",
        )

    attendance_record_id = payload.attendance_record_id
    if attendance_record_id is not None:
        att = (
            await db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.id == attendance_record_id,
                    AttendanceRecord.company_id == company_id,
                    AttendanceRecord.user_id == actor.id,
                )
            )
        ).scalar_one_or_none()
        if att is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Catatan absensi tidak ditemukan",
            )
        if att.work_date != payload.work_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="work_date tidak sesuai dengan catatan absensi yang dipilih",
            )
        if att.status == "invalid_rejected":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tidak dapat menautkan koreksi ke catatan absensi yang sudah ditolak",
            )

    correction = AttendanceCorrection(
        company_id=company_id,
        user_id=actor.id,
        attendance_record_id=attendance_record_id,
        work_date=payload.work_date,
        proposed_clock_in_at=proposed_in,
        proposed_clock_out_at=proposed_out,
        reason=clean_reason,
        technical_evidence=payload.technical_evidence,
        status="pending",
    )
    db.add(correction)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pengajuan koreksi pending untuk tanggal tersebut sudah ada",
        ) from exc

    await db.refresh(correction)

    reviewer_ids = await _get_team_reviewer_ids(
        db,
        company_id,
        actor.team_id,
        exclude_user_ids={actor.id},
    )
    for reviewer_id in reviewer_ids:
        await send_notification(
            db,
            company_id=company_id,
            user_id=reviewer_id,
            notification_type="correction_submitted",
            title="Pengajuan Koreksi Absensi Baru",
            body=f"{actor.full_name} mengajukan koreksi absensi untuk tanggal {payload.work_date.isoformat()}.",
            payload={
                "correction_id": str(correction.id),
                "user_id": str(actor.id),
                "work_date": payload.work_date.isoformat(),
            },
        )

    return (await _build_correction_responses(db, [correction]))[0]


async def list_corrections(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    status_filter: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    team_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> PaginatedResponse[CorrectionResponse]:
    stmt = (
        select(AttendanceCorrection)
        .join(User, User.id == AttendanceCorrection.user_id)
        .where(AttendanceCorrection.company_id == company_id)
        .order_by(
            AttendanceCorrection.work_date.desc(),
            AttendanceCorrection.created_at.desc(),
        )
    )

    if _is_admin(actor):
        if team_id is not None:
            stmt = stmt.where(User.team_id == team_id)
        if user_id is not None:
            stmt = stmt.where(AttendanceCorrection.user_id == user_id)
    elif _is_supervisor(actor):
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None:
            if team_id not in supervised_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda hanya dapat melihat koreksi tim yang Anda awasi",
                )
            stmt = stmt.where(User.team_id == team_id)
        elif supervised_ids:
            stmt = stmt.where(
                or_(
                    User.team_id.in_(supervised_ids),
                    AttendanceCorrection.user_id == actor.id,
                )
            )
        else:
            stmt = stmt.where(AttendanceCorrection.user_id == actor.id)
        if user_id is not None:
            stmt = stmt.where(AttendanceCorrection.user_id == user_id)
    else:
        stmt = stmt.where(AttendanceCorrection.user_id == actor.id)

    if status_filter is not None:
        stmt = stmt.where(AttendanceCorrection.status == status_filter)
    if start_date is not None:
        stmt = stmt.where(AttendanceCorrection.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(AttendanceCorrection.work_date <= end_date)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_correction_responses(db, items)
    return PaginatedResponse[CorrectionResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def review_correction(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    correction_id: uuid.UUID,
    payload: CorrectionReviewRequest,
) -> CorrectionResponse:
    correction = (
        await db.execute(
            select(AttendanceCorrection).where(
                AttendanceCorrection.id == correction_id,
                AttendanceCorrection.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if correction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengajuan koreksi tidak ditemukan",
        )

    if correction.user_id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tidak diperbolehkan menyetujui atau menolak pengajuan koreksi milik sendiri",
        )

    target_user = await _get_company_user_or_404(db, company_id, correction.user_id)
    supervised_ids = await _get_supervised_team_ids(db, actor.id)
    is_team_spv = (
        target_user.team_id is not None and target_user.team_id in supervised_ids
    )
    if not _is_admin(actor):
        if not is_team_spv:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat meninjau pengajuan koreksi anggota tim yang Anda awasi",
            )
        is_override = False
    else:
        is_override = not is_team_spv

    if correction.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengajuan koreksi ini sudah diputuskan sebelumnya",
        )

    await _assert_not_locked(db, company_id, correction.work_date)

    now = utc_now()
    clean_note = payload.review_note.strip() if payload.review_note else None
    old_values: dict[str, Any] = {
        "status": correction.status,
        "reviewed_by": None,
        "review_note": correction.review_note,
        "attendance_record_id": (
            str(correction.attendance_record_id)
            if correction.attendance_record_id
            else None
        ),
    }

    if payload.decision == "approved":
        record: AttendanceRecord | None = None
        if correction.attendance_record_id is not None:
            record = (
                await db.execute(
                    select(AttendanceRecord).where(
                        AttendanceRecord.id == correction.attendance_record_id,
                        AttendanceRecord.company_id == company_id,
                        AttendanceRecord.status != "invalid_rejected",
                    )
                )
            ).scalar_one_or_none()

        if record is None:
            record = (
                await db.execute(
                    select(AttendanceRecord).where(
                        AttendanceRecord.company_id == company_id,
                        AttendanceRecord.user_id == correction.user_id,
                        AttendanceRecord.work_date == correction.work_date,
                        AttendanceRecord.status != "invalid_rejected",
                    )
                )
            ).scalar_one_or_none()

        active_schedule = (
            await db.execute(
                select(Schedule).where(
                    Schedule.company_id == company_id,
                    Schedule.user_id == correction.user_id,
                    Schedule.work_date == correction.work_date,
                    Schedule.status == "scheduled",
                )
            )
        ).scalar_one_or_none()

        new_in = (
            correction.proposed_clock_in_at
            if correction.proposed_clock_in_at is not None
            else (record.clock_in_at if record is not None else None)
        )
        new_out = (
            correction.proposed_clock_out_at
            if correction.proposed_clock_out_at is not None
            else (record.clock_out_at if record is not None else None)
        )
        if new_in is not None and new_out is not None and new_out < new_in:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Waktu pulang tidak boleh lebih kecil dari waktu masuk pada catatan absensi",
            )

        company_settings = await _get_company_settings(db, company_id)
        grace_late_mins = int(company_settings.get("grace_late_mins", 0))
        grace_early_mins = int(company_settings.get("grace_early_mins", 0))

        late_minutes = 0
        early_leave_minutes = 0
        if active_schedule is not None:
            if new_in is not None:
                raw_late = int((new_in - active_schedule.start_at).total_seconds() // 60)
                late_minutes = max(0, raw_late - grace_late_mins)
            if new_out is not None:
                raw_early = int(
                    (active_schedule.end_at - new_out).total_seconds() // 60
                )
                early_leave_minutes = max(0, raw_early - grace_early_mins)

        if new_in is not None and new_out is not None:
            if late_minutes > 0 and early_leave_minutes > 0:
                att_status = "late_and_early_leave"
            elif late_minutes > 0:
                att_status = "late"
            elif early_leave_minutes > 0:
                att_status = "early_leave"
            else:
                att_status = "present"
        else:
            att_status = "incomplete"

        if record is None:
            record = AttendanceRecord(
                company_id=company_id,
                user_id=correction.user_id,
                schedule_id=active_schedule.id if active_schedule else None,
                team_id=(
                    active_schedule.team_id
                    if active_schedule is not None
                    else target_user.team_id
                ),
                location_id=(
                    active_schedule.location_id
                    if active_schedule is not None
                    else target_user.default_location_id
                ),
                work_date=correction.work_date,
                clock_in_at=new_in,
                clock_out_at=new_out,
                status=att_status,
                verification_status="manually_approved",
                review_flags=[],
                late_minutes=late_minutes,
                early_leave_minutes=early_leave_minutes,
                reviewed_by=actor.id,
                review_note=clean_note,
                idempotency_key=f"correction-{correction.id}",
            )
            db.add(record)
        else:
            if record.schedule_id is None and active_schedule is not None:
                record.schedule_id = active_schedule.id
            if record.team_id is None:
                record.team_id = (
                    active_schedule.team_id
                    if active_schedule is not None
                    else target_user.team_id
                )
            if record.location_id is None:
                record.location_id = (
                    active_schedule.location_id
                    if active_schedule is not None
                    else target_user.default_location_id
                )
            record.clock_in_at = new_in
            record.clock_out_at = new_out
            record.status = att_status
            record.verification_status = "manually_approved"
            record.late_minutes = late_minutes
            record.early_leave_minutes = early_leave_minutes
            record.reviewed_by = actor.id
            record.review_note = clean_note

        await db.flush()
        correction.attendance_record_id = record.id

    correction.status = payload.decision
    correction.reviewed_by = actor.id
    correction.reviewed_at = now
    correction.review_note = clean_note

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action=(
            "correction.review_overridden" if is_override else "correction.reviewed"
        ),
        entity_type="attendance_correction",
        entity_id=correction.id,
        old_values=old_values,
        new_values={
            "status": correction.status,
            "reviewed_by": str(actor.id),
            "is_override": is_override,
            "attendance_record_id": (
                str(correction.attendance_record_id)
                if correction.attendance_record_id
                else None
            ),
        },
        reason=clean_note,
    )

    await db.commit()
    await db.refresh(correction)

    decision_label = "disetujui" if payload.decision == "approved" else "ditolak"
    note_suffix = f" Catatan: {clean_note}" if clean_note else ""
    await send_notification(
        db,
        company_id=company_id,
        user_id=correction.user_id,
        notification_type="correction_reviewed",
        title=f"Koreksi Absensi {decision_label.capitalize()}",
        body=(
            f"Pengajuan koreksi absensi Anda untuk tanggal {correction.work_date.isoformat()} "
            f"telah {decision_label}.{note_suffix}"
        ),
        payload={
            "correction_id": str(correction.id),
            "status": correction.status,
            "work_date": correction.work_date.isoformat(),
        },
        send_email_fallback=True,
    )

    return (await _build_correction_responses(db, [correction]))[0]


async def create_leave(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: LeaveCreateRequest,
) -> LeaveResponse:
    target_user = await _get_company_user_or_404(db, company_id, payload.user_id)
    await _assert_not_locked(db, company_id, payload.work_date)

    existing_leave = (
        await db.execute(
            select(LeaveRecord.id).where(
                LeaveRecord.company_id == company_id,
                LeaveRecord.user_id == target_user.id,
                LeaveRecord.work_date == payload.work_date,
            )
        )
    ).scalar_one_or_none()
    if existing_leave is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Catatan izin/sakit/cuti untuk karyawan pada tanggal tersebut sudah ada",
        )

    active_attendance = (
        await db.execute(
            select(AttendanceRecord.id).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.user_id == target_user.id,
                AttendanceRecord.work_date == payload.work_date,
                AttendanceRecord.status.notin_(["absent", "invalid_rejected"]),
            )
        )
    ).scalar_one_or_none()
    if active_attendance is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Karyawan sudah memiliki catatan absensi hadir aktif pada tanggal tersebut",
        )

    clean_note = payload.note.strip() if payload.note else None
    active_schedule = (
        await db.execute(
            select(Schedule).where(
                Schedule.company_id == company_id,
                Schedule.user_id == target_user.id,
                Schedule.work_date == payload.work_date,
                Schedule.status == "scheduled",
            )
        )
    ).scalar_one_or_none()

    cancelled_schedule_id: uuid.UUID | None = None
    if active_schedule is not None:
        old_sched_data = _schedule_snapshot(active_schedule)
        active_schedule.status = "cancelled"
        new_sched_data = _schedule_snapshot(active_schedule)
        db.add(
            ScheduleHistory(
                schedule_id=active_schedule.id,
                change_source="leave_cancelled",
                old_data=old_sched_data,
                new_data=new_sched_data,
                changed_by=actor.id,
                reason=clean_note or f"Pencatatan {payload.leave_type}",
            )
        )
        cancelled_schedule_id = active_schedule.id

    leave = LeaveRecord(
        company_id=company_id,
        user_id=target_user.id,
        work_date=payload.work_date,
        leave_type=payload.leave_type,
        note=clean_note,
        recorded_by=actor.id,
    )
    db.add(leave)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Catatan izin/sakit/cuti untuk tanggal tersebut sudah ada",
        ) from exc

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="leave.created",
        entity_type="leave_record",
        entity_id=leave.id,
        new_values={
            "user_id": str(leave.user_id),
            "work_date": leave.work_date.isoformat(),
            "leave_type": leave.leave_type,
            "note": leave.note,
            "cancelled_schedule_id": (
                str(cancelled_schedule_id) if cancelled_schedule_id else None
            ),
        },
        reason=clean_note,
    )

    await db.commit()
    await db.refresh(leave)

    leave_labels = {
        "permission": "Izin",
        "sick": "Sakit",
        "annual_leave": "Cuti",
    }
    leave_label = leave_labels.get(leave.leave_type, leave.leave_type)
    await send_notification(
        db,
        company_id=company_id,
        user_id=target_user.id,
        notification_type="leave_recorded",
        title=f"Catatan {leave_label} Diterbitkan",
        body=(
            f"Admin telah mencatat status {leave_label} untuk Anda pada tanggal "
            f"{leave.work_date.isoformat()}."
        ),
        payload={
            "leave_id": str(leave.id),
            "leave_type": leave.leave_type,
            "work_date": leave.work_date.isoformat(),
        },
        send_email_fallback=True,
    )

    return (await _build_leave_responses(db, [leave]))[0]


async def list_leaves(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    user_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    leave_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> PaginatedResponse[LeaveResponse]:
    stmt = (
        select(LeaveRecord)
        .join(User, User.id == LeaveRecord.user_id)
        .where(LeaveRecord.company_id == company_id)
        .order_by(LeaveRecord.work_date.desc(), LeaveRecord.created_at.desc())
    )
    if user_id is not None:
        stmt = stmt.where(LeaveRecord.user_id == user_id)
    if team_id is not None:
        stmt = stmt.where(User.team_id == team_id)
    if leave_type is not None:
        stmt = stmt.where(LeaveRecord.leave_type == leave_type)
    if start_date is not None:
        stmt = stmt.where(LeaveRecord.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(LeaveRecord.work_date <= end_date)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_leave_responses(db, items)
    return PaginatedResponse[LeaveResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def delete_leave(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    leave_id: uuid.UUID,
) -> MessageResponse:
    leave = (
        await db.execute(
            select(LeaveRecord).where(
                LeaveRecord.id == leave_id,
                LeaveRecord.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if leave is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Catatan izin/sakit/cuti tidak ditemukan",
        )

    await _assert_not_locked(db, company_id, leave.work_date)

    target_user_id = leave.user_id
    target_work_date = leave.work_date
    target_leave_type = leave.leave_type

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="leave.deleted",
        entity_type="leave_record",
        entity_id=leave.id,
        old_values={
            "user_id": str(leave.user_id),
            "work_date": leave.work_date.isoformat(),
            "leave_type": leave.leave_type,
            "note": leave.note,
        },
    )
    await db.delete(leave)
    await db.commit()

    await send_notification(
        db,
        company_id=company_id,
        user_id=target_user_id,
        notification_type="leave_deleted",
        title="Catatan Izin/Sakit/Cuti Dihapus",
        body=(
            f"Admin telah menghapus catatan {target_leave_type} untuk tanggal "
            f"{target_work_date.isoformat()}."
        ),
        payload={
            "leave_id": str(leave_id),
            "work_date": target_work_date.isoformat(),
        },
        send_email_fallback=True,
    )

    return MessageResponse(message="Catatan izin/sakit/cuti berhasil dihapus")


async def _assert_no_clock_in_for_swap(
    db: AsyncSession,
    company_id: uuid.UUID,
    work_date: date,
    user_ids: list[uuid.UUID],
) -> None:
    clocked_in = (
        await db.execute(
            select(AttendanceRecord.user_id).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.work_date == work_date,
                AttendanceRecord.user_id.in_(user_ids),
                AttendanceRecord.status != "invalid_rejected",
                AttendanceRecord.clock_in_at.is_not(None),
            )
        )
    ).scalar_one_or_none()
    if clocked_in is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Salah satu karyawan sudah melakukan clock-in pada tanggal tersebut",
        )


async def create_shift_swap(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: ShiftSwapCreateRequest,
) -> ShiftSwapResponse:
    clean_reason = payload.reason.strip()
    if not clean_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alasan tukar shift wajib diisi",
        )
    if payload.target_user_id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tidak dapat mengajukan tukar shift dengan diri sendiri",
        )

    target_user = await _get_company_user_or_404(db, company_id, payload.target_user_id)
    if not target_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rekan tujuan tidak aktif",
        )

    if (
        actor.team_id is None
        or target_user.team_id is None
        or actor.team_id != target_user.team_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tukar shift hanya diperbolehkan antara karyawan dalam tim yang sama",
        )

    await _assert_not_locked(db, company_id, payload.work_date)

    req_sched = (
        await db.execute(
            select(Schedule).where(
                Schedule.company_id == company_id,
                Schedule.user_id == actor.id,
                Schedule.work_date == payload.work_date,
                Schedule.status == "scheduled",
            )
        )
    ).scalar_one_or_none()
    if req_sched is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Anda tidak memiliki jadwal aktif pada tanggal tersebut",
        )

    target_sched = (
        await db.execute(
            select(Schedule).where(
                Schedule.company_id == company_id,
                Schedule.user_id == target_user.id,
                Schedule.work_date == payload.work_date,
                Schedule.status == "scheduled",
            )
        )
    ).scalar_one_or_none()
    if target_sched is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rekan tujuan tidak memiliki jadwal aktif pada tanggal tersebut",
        )

    if req_sched.team_id != target_sched.team_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kedua jadwal pada tanggal tersebut harus berada pada tim yang sama",
        )

    now = utc_now()
    if req_sched.start_at <= now or target_sched.start_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Waktu mulai salah satu jadwal sudah terlewati",
        )

    await _assert_no_clock_in_for_swap(
        db, company_id, payload.work_date, [actor.id, target_user.id]
    )

    existing_active = (
        await db.execute(
            select(ShiftSwap.id).where(
                ShiftSwap.company_id == company_id,
                ShiftSwap.status.in_(["pending_peer", "pending_spv"]),
                or_(
                    ShiftSwap.requester_schedule_id.in_(
                        [req_sched.id, target_sched.id]
                    ),
                    ShiftSwap.target_schedule_id.in_(
                        [req_sched.id, target_sched.id]
                    ),
                ),
            )
        )
    ).scalar_one_or_none()
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sudah ada pengajuan tukar shift yang sedang berjalan untuk jadwal tersebut",
        )

    swap = ShiftSwap(
        company_id=company_id,
        requester_id=actor.id,
        target_user_id=target_user.id,
        work_date=payload.work_date,
        requester_schedule_id=req_sched.id,
        target_schedule_id=target_sched.id,
        reason=clean_reason,
        status="pending_peer",
    )
    db.add(swap)
    await db.commit()
    await db.refresh(swap)

    await send_notification(
        db,
        company_id=company_id,
        user_id=target_user.id,
        notification_type="shift_swap_requested",
        title="Ajakan Tukar Shift Baru",
        body=(
            f"{actor.full_name} mengajukan tukar shift dengan Anda untuk tanggal "
            f"{payload.work_date.isoformat()}."
        ),
        payload={
            "swap_id": str(swap.id),
            "requester_id": str(actor.id),
            "work_date": payload.work_date.isoformat(),
        },
        send_email_fallback=True,
    )

    return (await _build_shift_swap_responses(db, [swap]))[0]


async def list_shift_swaps(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    status_filter: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    team_id: uuid.UUID | None = None,
) -> PaginatedResponse[ShiftSwapResponse]:
    stmt = (
        select(ShiftSwap)
        .join(Schedule, Schedule.id == ShiftSwap.requester_schedule_id)
        .where(ShiftSwap.company_id == company_id)
        .order_by(ShiftSwap.work_date.desc(), ShiftSwap.created_at.desc())
    )

    if _is_admin(actor):
        if team_id is not None:
            stmt = stmt.where(Schedule.team_id == team_id)
    elif _is_supervisor(actor):
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None:
            if team_id not in supervised_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda hanya dapat melihat tukar shift tim yang Anda awasi",
                )
            stmt = stmt.where(Schedule.team_id == team_id)
        elif supervised_ids:
            stmt = stmt.where(
                or_(
                    Schedule.team_id.in_(supervised_ids),
                    ShiftSwap.requester_id == actor.id,
                    ShiftSwap.target_user_id == actor.id,
                )
            )
        else:
            stmt = stmt.where(
                or_(
                    ShiftSwap.requester_id == actor.id,
                    ShiftSwap.target_user_id == actor.id,
                )
            )
    else:
        stmt = stmt.where(
            or_(
                ShiftSwap.requester_id == actor.id,
                ShiftSwap.target_user_id == actor.id,
            )
        )

    if status_filter is not None:
        stmt = stmt.where(ShiftSwap.status == status_filter)
    if start_date is not None:
        stmt = stmt.where(ShiftSwap.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(ShiftSwap.work_date <= end_date)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_shift_swap_responses(db, items)
    return PaginatedResponse[ShiftSwapResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def peer_respond_shift_swap(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    swap_id: uuid.UUID,
    payload: ShiftSwapPeerRespondRequest,
) -> ShiftSwapResponse:
    swap = (
        await db.execute(
            select(ShiftSwap).where(
                ShiftSwap.id == swap_id,
                ShiftSwap.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if swap is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengajuan tukar shift tidak ditemukan",
        )

    if swap.target_user_id != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hanya rekan tujuan yang dapat merespon pengajuan tukar shift ini",
        )

    if swap.status != "pending_peer":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengajuan tukar shift ini tidak sedang menunggu persetujuan rekan",
        )

    await _assert_not_locked(db, company_id, swap.work_date)

    req_sched = (
        await db.execute(
            select(Schedule).where(Schedule.id == swap.requester_schedule_id)
        )
    ).scalar_one_or_none()
    target_sched = (
        await db.execute(
            select(Schedule).where(Schedule.id == swap.target_schedule_id)
        )
    ).scalar_one_or_none()

    now = utc_now()
    if (
        req_sched is None
        or target_sched is None
        or req_sched.status != "scheduled"
        or target_sched.status != "scheduled"
        or req_sched.start_at <= now
        or target_sched.start_at <= now
    ):
        swap.status = "expired"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pengajuan tukar shift kedaluwarsa karena jadwal berubah atau waktu mulai shift sudah lewat",
        )

    await _assert_no_clock_in_for_swap(
        db, company_id, swap.work_date, [swap.requester_id, swap.target_user_id]
    )

    swap.peer_responded_at = now
    if payload.decision == "rejected":
        swap.status = "rejected_by_peer"
        await db.commit()
        await db.refresh(swap)

        await send_notification(
            db,
            company_id=company_id,
            user_id=swap.requester_id,
            notification_type="shift_swap_peer_rejected",
            title="Tukar Shift Ditolak Rekan",
            body=(
                f"{actor.full_name} menolak ajakan tukar shift Anda untuk tanggal "
                f"{swap.work_date.isoformat()}."
            ),
            payload={
                "swap_id": str(swap.id),
                "status": swap.status,
                "work_date": swap.work_date.isoformat(),
            },
            send_email_fallback=True,
        )
    else:
        swap.status = "pending_spv"
        await db.commit()
        await db.refresh(swap)

        requester = await _get_company_user_or_404(db, company_id, swap.requester_id)
        reviewer_ids = await _get_team_reviewer_ids(
            db,
            company_id,
            req_sched.team_id,
            exclude_user_ids={swap.requester_id, swap.target_user_id},
        )
        for reviewer_id in reviewer_ids:
            await send_notification(
                db,
                company_id=company_id,
                user_id=reviewer_id,
                notification_type="shift_swap_pending_spv",
                title="Persetujuan Tukar Shift Diperlukan",
                body=(
                    f"{requester.full_name} dan {actor.full_name} menyetujui tukar shift "
                    f"pada tanggal {swap.work_date.isoformat()} dan menunggu ACC Anda."
                ),
                payload={
                    "swap_id": str(swap.id),
                    "work_date": swap.work_date.isoformat(),
                },
            )

        await send_notification(
            db,
            company_id=company_id,
            user_id=swap.requester_id,
            notification_type="shift_swap_peer_accepted",
            title="Rekan Menyetujui Tukar Shift",
            body=(
                f"{actor.full_name} menyetujui ajakan tukar shift tanggal "
                f"{swap.work_date.isoformat()}. Menunggu persetujuan Supervisor."
            ),
            payload={
                "swap_id": str(swap.id),
                "status": swap.status,
                "work_date": swap.work_date.isoformat(),
            },
        )

    return (await _build_shift_swap_responses(db, [swap]))[0]


async def _assert_no_cross_day_overlap(
    db: AsyncSession,
    *,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    start_at: datetime,
    end_at: datetime,
    exclude_schedule_ids: list[uuid.UUID],
) -> None:
    conflict = (
        await db.execute(
            select(Schedule.id).where(
                Schedule.company_id == company_id,
                Schedule.user_id == user_id,
                Schedule.status == "scheduled",
                Schedule.id.notin_(exclude_schedule_ids),
                Schedule.start_at < end_at,
                Schedule.end_at > start_at,
            )
        )
    ).scalar_one_or_none()
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pertukaran shift menimbulkan bentrok jam kerja dengan shift lintas hari",
        )


async def review_shift_swap(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    swap_id: uuid.UUID,
    payload: ShiftSwapReviewRequest,
) -> ShiftSwapResponse:
    swap = (
        await db.execute(
            select(ShiftSwap).where(
                ShiftSwap.id == swap_id,
                ShiftSwap.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if swap is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengajuan tukar shift tidak ditemukan",
        )

    if actor.id in (swap.requester_id, swap.target_user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Pemohon maupun rekan tujuan tidak diperbolehkan menyetujui tukar shift sendiri",
        )

    requester = await _get_company_user_or_404(db, company_id, swap.requester_id)
    target_user = await _get_company_user_or_404(db, company_id, swap.target_user_id)

    req_sched_meta = (
        await db.execute(
            select(Schedule).where(Schedule.id == swap.requester_schedule_id)
        )
    ).scalar_one_or_none()
    team_id_for_auth = (
        req_sched_meta.team_id
        if req_sched_meta is not None
        else requester.team_id or target_user.team_id
    )
    supervised_ids = await _get_supervised_team_ids(db, actor.id)
    is_team_spv = team_id_for_auth is not None and team_id_for_auth in supervised_ids
    if not _is_admin(actor):
        if not is_team_spv:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat meninjau tukar shift anggota tim yang Anda awasi",
            )
        is_override = False
    else:
        is_override = not is_team_spv

    if swap.status != "pending_spv":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengajuan tukar shift ini tidak sedang menunggu persetujuan Supervisor",
        )

    await _assert_not_locked(db, company_id, swap.work_date)

    now = utc_now()
    clean_note = payload.review_note.strip() if payload.review_note else None
    old_values = {
        "status": swap.status,
        "reviewed_by": None,
        "review_note": swap.review_note,
    }

    if payload.decision == "rejected":
        swap.status = "rejected_by_spv"
        swap.reviewed_by = actor.id
        swap.reviewed_at = now
        swap.review_note = clean_note
    else:
        locked_schedules = list(
            (
                await db.execute(
                    select(Schedule)
                    .where(
                        Schedule.company_id == company_id,
                        Schedule.id.in_(
                            [swap.requester_schedule_id, swap.target_schedule_id]
                        ),
                    )
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        sched_by_id = {s.id: s for s in locked_schedules}
        req_sched = sched_by_id.get(swap.requester_schedule_id)
        target_sched = sched_by_id.get(swap.target_schedule_id)

        if (
            req_sched is None
            or target_sched is None
            or req_sched.status != "scheduled"
            or target_sched.status != "scheduled"
            or req_sched.user_id != swap.requester_id
            or target_sched.user_id != swap.target_user_id
            or req_sched.work_date != swap.work_date
            or target_sched.work_date != swap.work_date
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Salah satu jadwal yang akan ditukar sudah berubah atau dibatalkan",
            )

        if req_sched.start_at <= now or target_sched.start_at <= now:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Waktu mulai salah satu jadwal sudah terlewati",
            )

        await _assert_no_clock_in_for_swap(
            db, company_id, swap.work_date, [swap.requester_id, swap.target_user_id]
        )

        excluded_ids = [req_sched.id, target_sched.id]
        await _assert_no_cross_day_overlap(
            db,
            company_id=company_id,
            user_id=swap.requester_id,
            start_at=target_sched.start_at,
            end_at=target_sched.end_at,
            exclude_schedule_ids=excluded_ids,
        )
        await _assert_no_cross_day_overlap(
            db,
            company_id=company_id,
            user_id=swap.target_user_id,
            start_at=req_sched.start_at,
            end_at=req_sched.end_at,
            exclude_schedule_ids=excluded_ids,
        )

        req_old = _schedule_snapshot(req_sched)
        target_old = _schedule_snapshot(target_sched)

        req_team_id, req_location_id, req_start_at, req_end_at = (
            req_sched.team_id,
            req_sched.location_id,
            req_sched.start_at,
            req_sched.end_at,
        )
        req_sched.team_id = target_sched.team_id
        req_sched.location_id = target_sched.location_id
        req_sched.start_at = target_sched.start_at
        req_sched.end_at = target_sched.end_at

        target_sched.team_id = req_team_id
        target_sched.location_id = req_location_id
        target_sched.start_at = req_start_at
        target_sched.end_at = req_end_at

        history_reason = clean_note or swap.reason
        db.add(
            ScheduleHistory(
                schedule_id=req_sched.id,
                change_source="shift_swap",
                old_data=req_old,
                new_data=_schedule_snapshot(req_sched),
                changed_by=actor.id,
                reason=history_reason,
            )
        )
        db.add(
            ScheduleHistory(
                schedule_id=target_sched.id,
                change_source="shift_swap",
                old_data=target_old,
                new_data=_schedule_snapshot(target_sched),
                changed_by=actor.id,
                reason=history_reason,
            )
        )

        swap.status = "approved"
        swap.reviewed_by = actor.id
        swap.reviewed_at = now
        swap.review_note = clean_note

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action=(
            "shift_swap.review_overridden" if is_override else "shift_swap.reviewed"
        ),
        entity_type="shift_swap",
        entity_id=swap.id,
        old_values=old_values,
        new_values={
            "status": swap.status,
            "reviewed_by": str(actor.id),
            "is_override": is_override,
            "requester_schedule_id": str(swap.requester_schedule_id),
            "target_schedule_id": str(swap.target_schedule_id),
        },
        reason=clean_note,
    )

    await db.commit()
    await db.refresh(swap)

    decision_label = "disetujui" if payload.decision == "approved" else "ditolak"
    note_suffix = f" Catatan: {clean_note}" if clean_note else ""
    for recipient_id in (swap.requester_id, swap.target_user_id):
        await send_notification(
            db,
            company_id=company_id,
            user_id=recipient_id,
            notification_type="shift_swap_reviewed",
            title=f"Tukar Shift {decision_label.capitalize()}",
            body=(
                f"Pengajuan tukar shift antara {requester.full_name} dan {target_user.full_name} "
                f"untuk tanggal {swap.work_date.isoformat()} telah {decision_label}.{note_suffix}"
            ),
            payload={
                "swap_id": str(swap.id),
                "status": swap.status,
                "work_date": swap.work_date.isoformat(),
            },
            send_email_fallback=True,
        )

    return (await _build_shift_swap_responses(db, [swap]))[0]
