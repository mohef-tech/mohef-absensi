from datetime import date, datetime, timedelta
import math
from typing import Any
import uuid

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import storage_client
from app.core.timezone import DEFAULT_TIMEZONE, get_local_work_date, utc_now
from app.modules.attendance.export import generate_recap_csv, generate_recap_xlsx
from app.modules.attendance.models import AttendanceRecord, PeriodLock
from app.modules.attendance.schemas import (
    AttendanceRecordResponse,
    AttendanceReviewRequest,
    PeriodLockCreateRequest,
    PeriodLockResponse,
    PeriodLockUnlockRequest,
    RecapDailyItem,
    RecapEmployeeSummary,
    RecapResponse,
)
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    CompanyHoliday,
    Location,
    Team,
    TeamSupervisor,
    User,
)
from app.modules.requests.models import AttendanceCorrection, LeaveRecord, ShiftSwap
from app.modules.schedules.models import Schedule
from app.shared.audit import record_audit_log
from app.shared.pagination import PaginatedResponse, PaginationParams, paginate

EARTH_RADIUS_METERS = 6_371_000.0
ALLOWED_SELFIE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
MAX_SELFIE_BYTES = 5 * 1024 * 1024
MAX_RECAP_DAYS = 366


def calculate_haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_METERS * c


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
            detail=f"Periode absensi untuk tanggal {target_date.isoformat()} sudah dikunci",
        )


async def _resolve_selfie_key(
    *,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    selfie: UploadFile | None,
    selfie_key: str | None,
    required: bool,
) -> str | None:
    if selfie is not None and selfie.filename:
        content_type = (selfie.content_type or "image/jpeg").lower()
        if content_type not in ALLOWED_SELFIE_CONTENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Format file selfie harus JPEG, PNG, atau WebP",
            )
        data = await selfie.read()
        if not data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File selfie tidak boleh kosong",
            )
        if len(data) > MAX_SELFIE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ukuran file selfie maksimal 5 MB",
            )
        key = storage_client.build_selfie_key(company_id, user_id, selfie.filename)
        await storage_client.ensure_bucket_exists()
        await storage_client.upload_bytes(key, data, content_type=content_type)
        return key

    if selfie_key is not None and selfie_key.strip():
        cleaned = selfie_key.strip()
        if not cleaned.startswith(f"{company_id}/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Object key selfie tidak valid untuk perusahaan ini",
            )
        return cleaned

    if required:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Foto selfie wajib diunggah sesuai pengaturan perusahaan",
        )
    return None


def _evaluate_geofence(
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_meters: float | None,
    location: Location | None,
    prefix: str = "",
) -> tuple[list[str], dict[str, Any]]:
    flags: list[str] = []
    meta: dict[str, Any] = {
        "latitude": latitude,
        "longitude": longitude,
        "accuracy_meters": accuracy_meters,
    }
    if latitude is None or longitude is None:
        flags.append(f"{prefix}gps_unavailable")
        return flags, meta

    if location is None:
        flags.append(f"{prefix}no_location")
        return flags, meta

    distance = round(
        calculate_haversine_distance_meters(
            latitude, longitude, location.latitude, location.longitude
        ),
        2,
    )
    meta["distance_meters"] = distance
    meta["radius_meters"] = location.radius_meters
    meta["max_gps_accuracy_meters"] = location.max_gps_accuracy_meters

    if distance > location.radius_meters:
        flags.append(f"{prefix}outside_radius")
    if accuracy_meters is None or accuracy_meters > location.max_gps_accuracy_meters:
        flags.append(f"{prefix}poor_gps_accuracy")
    return flags, meta


async def _presign_selfie(meta: dict[str, Any] | None) -> str | None:
    if not meta:
        return None
    key = meta.get("selfie_key")
    if not key:
        return None
    try:
        return await storage_client.generate_presigned_url(str(key))
    except Exception:
        return None


async def _build_attendance_responses(
    db: AsyncSession, records: list[AttendanceRecord]
) -> list[AttendanceRecordResponse]:
    if not records:
        return []

    user_ids = {r.user_id for r in records} | {
        r.reviewed_by for r in records if r.reviewed_by is not None
    }
    team_ids = {r.team_id for r in records if r.team_id is not None}
    location_ids = {r.location_id for r in records if r.location_id is not None}

    users_map = {
        u.id: u
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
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

    results: list[AttendanceRecordResponse] = []
    for item in records:
        user = users_map.get(item.user_id)
        reviewer = users_map.get(item.reviewed_by) if item.reviewed_by else None
        team = teams_map.get(item.team_id) if item.team_id else None
        location = locations_map.get(item.location_id) if item.location_id else None
        gross_minutes: int | None = None
        if item.clock_in_at is not None and item.clock_out_at is not None:
            gross_minutes = max(
                0, int((item.clock_out_at - item.clock_in_at).total_seconds() // 60)
            )
        in_selfie_url = await _presign_selfie(item.clock_in_meta)
        out_selfie_url = await _presign_selfie(item.clock_out_meta)
        results.append(
            AttendanceRecordResponse(
                id=item.id,
                company_id=item.company_id,
                user_id=item.user_id,
                user_full_name=user.full_name if user else None,
                user_employee_code=user.employee_code if user else None,
                schedule_id=item.schedule_id,
                team_id=item.team_id,
                team_name=team.name if team else None,
                location_id=item.location_id,
                location_name=location.name if location else None,
                work_date=item.work_date,
                clock_in_at=item.clock_in_at,
                clock_out_at=item.clock_out_at,
                clock_in_meta=item.clock_in_meta,
                clock_out_meta=item.clock_out_meta,
                clock_in_selfie_url=in_selfie_url,
                clock_out_selfie_url=out_selfie_url,
                status=item.status,
                verification_status=item.verification_status,
                review_flags=list(item.review_flags or []),
                late_minutes=item.late_minutes,
                early_leave_minutes=item.early_leave_minutes,
                gross_work_minutes=gross_minutes,
                reviewed_by=item.reviewed_by,
                reviewed_by_name=reviewer.full_name if reviewer else None,
                review_note=item.review_note,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return results


async def clock_in(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_meters: float | None,
    idempotency_key: str,
    selfie: UploadFile | None = None,
    selfie_key: str | None = None,
) -> AttendanceRecordResponse:
    cleaned_key = idempotency_key.strip()
    if not cleaned_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="idempotency_key wajib diisi",
        )

    existing_idempotent = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.idempotency_key == cleaned_key,
            )
        )
    ).scalar_one_or_none()
    if existing_idempotent is not None:
        return (await _build_attendance_responses(db, [existing_idempotent]))[0]

    now = utc_now()
    company_settings = await _get_company_settings(db, company_id)
    clock_in_before_mins = int(company_settings.get("clock_in_before_mins", 60))
    grace_late_mins = int(company_settings.get("grace_late_mins", 0))
    require_selfie = bool(company_settings.get("require_selfie", False))

    candidate_schedules = list(
        (
            await db.execute(
                select(Schedule)
                .where(
                    Schedule.company_id == company_id,
                    Schedule.user_id == actor.id,
                    Schedule.status == "scheduled",
                    Schedule.start_at <= now + timedelta(minutes=clock_in_before_mins),
                    Schedule.end_at >= now,
                )
                .order_by(Schedule.start_at.asc())
            )
        )
        .scalars()
        .all()
    )

    schedule: Schedule | None = candidate_schedules[0] if candidate_schedules else None
    location: Location | None = None

    if schedule is not None:
        work_date = schedule.work_date
        location = (
            await db.execute(
                select(Location).where(
                    Location.id == schedule.location_id,
                    Location.company_id == company_id,
                )
            )
        ).scalar_one_or_none()
    else:
        default_loc: Location | None = None
        if actor.default_location_id is not None:
            default_loc = (
                await db.execute(
                    select(Location).where(
                        Location.id == actor.default_location_id,
                        Location.company_id == company_id,
                    )
                )
            ).scalar_one_or_none()
        ref_tz = default_loc.timezone if default_loc else DEFAULT_TIMEZONE
        today_local = get_local_work_date(now, ref_tz)

        today_schedule = (
            await db.execute(
                select(Schedule).where(
                    Schedule.company_id == company_id,
                    Schedule.user_id == actor.id,
                    Schedule.work_date == today_local,
                    Schedule.status == "scheduled",
                )
            )
        ).scalar_one_or_none()

        if today_schedule is not None:
            if now < today_schedule.start_at - timedelta(minutes=clock_in_before_mins):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Belum memasuki jendela waktu absen masuk untuk jadwal hari ini",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Jendela waktu absen masuk untuk jadwal hari ini telah berakhir",
            )

        work_date = today_local
        location = default_loc

    await _assert_not_locked(db, company_id, work_date)

    leave_record = (
        await db.execute(
            select(LeaveRecord.id).where(
                LeaveRecord.company_id == company_id,
                LeaveRecord.user_id == actor.id,
                LeaveRecord.work_date == work_date,
            )
        )
    ).scalar_one_or_none()
    if leave_record is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tidak dapat absen masuk karena terdapat catatan izin/sakit/cuti pada tanggal ini",
        )

    existing_active = (
        await db.execute(
            select(AttendanceRecord.id).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.user_id == actor.id,
                AttendanceRecord.work_date == work_date,
                AttendanceRecord.status != "invalid_rejected",
            )
        )
    ).scalar_one_or_none()
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Anda sudah memiliki catatan absensi aktif pada tanggal kerja ini",
        )

    resolved_selfie_key = await _resolve_selfie_key(
        company_id=company_id,
        user_id=actor.id,
        selfie=selfie,
        selfie_key=selfie_key,
        required=require_selfie,
    )

    flags, meta = _evaluate_geofence(
        latitude=latitude,
        longitude=longitude,
        accuracy_meters=accuracy_meters,
        location=location,
    )
    if schedule is None:
        flags.insert(0, "no_schedule")
    if resolved_selfie_key is not None:
        meta["selfie_key"] = resolved_selfie_key
    meta["idempotency_key"] = cleaned_key
    meta["anomaly_reasons"] = list(flags)

    late_minutes = 0
    if schedule is not None:
        raw_late = int((now - schedule.start_at).total_seconds() // 60)
        late_minutes = max(0, raw_late - grace_late_mins)
    record_status = "late" if late_minutes > 0 else "present"
    verification_status = "needs_spv_review" if flags else "location_verified"

    record = AttendanceRecord(
        company_id=company_id,
        user_id=actor.id,
        schedule_id=schedule.id if schedule else None,
        team_id=schedule.team_id if schedule else actor.team_id,
        location_id=schedule.location_id if schedule else actor.default_location_id,
        work_date=work_date,
        clock_in_at=now,
        clock_in_meta=meta,
        status=record_status,
        verification_status=verification_status,
        review_flags=flags,
        late_minutes=late_minutes,
        early_leave_minutes=0,
        idempotency_key=cleaned_key,
    )
    db.add(record)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        retry_existing = (
            await db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.company_id == company_id,
                    AttendanceRecord.idempotency_key == cleaned_key,
                )
            )
        ).scalar_one_or_none()
        if retry_existing is not None:
            return (await _build_attendance_responses(db, [retry_existing]))[0]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Catatan absensi aktif untuk tanggal kerja ini sudah ada",
        ) from exc

    await db.refresh(record)
    return (await _build_attendance_responses(db, [record]))[0]


async def clock_out(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_meters: float | None,
    idempotency_key: str,
    selfie: UploadFile | None = None,
    selfie_key: str | None = None,
) -> AttendanceRecordResponse:
    cleaned_key = idempotency_key.strip()
    if not cleaned_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="idempotency_key wajib diisi",
        )

    existing_clock_out = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.user_id == actor.id,
                AttendanceRecord.clock_out_meta["idempotency_key"].astext == cleaned_key,
            )
        )
    ).scalar_one_or_none()
    if existing_clock_out is not None:
        return (await _build_attendance_responses(db, [existing_clock_out]))[0]

    record = (
        await db.execute(
            select(AttendanceRecord)
            .where(
                AttendanceRecord.company_id == company_id,
                AttendanceRecord.user_id == actor.id,
                AttendanceRecord.clock_in_at.is_not(None),
                AttendanceRecord.clock_out_at.is_(None),
                AttendanceRecord.status.notin_(["invalid_rejected", "absent"]),
            )
            .order_by(AttendanceRecord.work_date.desc(), AttendanceRecord.clock_in_at.desc())
        )
    ).scalars().first()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tidak ditemukan catatan absen masuk aktif yang belum absen pulang",
        )

    await _assert_not_locked(db, company_id, record.work_date)

    now = utc_now()
    company_settings = await _get_company_settings(db, company_id)
    clock_out_after_mins = int(company_settings.get("clock_out_after_mins", 240))
    grace_early_mins = int(company_settings.get("grace_early_mins", 0))

    schedule: Schedule | None = None
    if record.schedule_id is not None:
        schedule = (
            await db.execute(
                select(Schedule).where(
                    Schedule.id == record.schedule_id,
                    Schedule.company_id == company_id,
                )
            )
        ).scalar_one_or_none()

    location: Location | None = None
    target_location_id = schedule.location_id if schedule else record.location_id
    if target_location_id is not None:
        location = (
            await db.execute(
                select(Location).where(
                    Location.id == target_location_id,
                    Location.company_id == company_id,
                )
            )
        ).scalar_one_or_none()

    early_leave_minutes = 0
    if schedule is not None:
        max_clock_out_at = schedule.end_at + timedelta(minutes=clock_out_after_mins)
        if now > max_clock_out_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Jendela waktu absen pulang untuk shift ini telah berakhir",
            )
        raw_early = int((schedule.end_at - now).total_seconds() // 60)
        early_leave_minutes = max(0, raw_early - grace_early_mins)

    resolved_selfie_key = await _resolve_selfie_key(
        company_id=company_id,
        user_id=actor.id,
        selfie=selfie,
        selfie_key=selfie_key,
        required=False,
    )

    out_flags, out_meta = _evaluate_geofence(
        latitude=latitude,
        longitude=longitude,
        accuracy_meters=accuracy_meters,
        location=location,
        prefix="clock_out_",
    )
    if resolved_selfie_key is not None:
        out_meta["selfie_key"] = resolved_selfie_key
    out_meta["idempotency_key"] = cleaned_key
    out_meta["anomaly_reasons"] = list(out_flags)

    merged_flags = list(record.review_flags or [])
    for flag in out_flags:
        if flag not in merged_flags:
            merged_flags.append(flag)

    record.clock_out_at = now
    record.clock_out_meta = out_meta
    record.review_flags = merged_flags
    record.early_leave_minutes = early_leave_minutes
    if out_flags:
        record.verification_status = "needs_spv_review"

    if record.late_minutes > 0 and early_leave_minutes > 0:
        record.status = "late_and_early_leave"
    elif record.late_minutes > 0:
        record.status = "late"
    elif early_leave_minutes > 0:
        record.status = "early_leave"
    else:
        record.status = "present"

    await db.commit()
    await db.refresh(record)
    return (await _build_attendance_responses(db, [record]))[0]


async def list_my_attendance(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    status_filter: str | None = None,
    verification_status: str | None = None,
) -> PaginatedResponse[AttendanceRecordResponse]:
    stmt = (
        select(AttendanceRecord)
        .where(
            AttendanceRecord.company_id == company_id,
            AttendanceRecord.user_id == actor.id,
        )
        .order_by(AttendanceRecord.work_date.desc(), AttendanceRecord.created_at.desc())
    )
    if start_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date <= end_date)
    if status_filter is not None:
        stmt = stmt.where(AttendanceRecord.status == status_filter)
    if verification_status is not None:
        stmt = stmt.where(AttendanceRecord.verification_status == verification_status)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_attendance_responses(db, items)
    return PaginatedResponse[AttendanceRecordResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def list_attendance(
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
    verification_status: str | None = None,
) -> PaginatedResponse[AttendanceRecordResponse]:
    stmt = (
        select(AttendanceRecord)
        .where(AttendanceRecord.company_id == company_id)
        .order_by(AttendanceRecord.work_date.desc(), AttendanceRecord.created_at.desc())
    )

    if _is_admin(actor):
        if team_id is not None:
            stmt = stmt.where(AttendanceRecord.team_id == team_id)
        if user_id is not None:
            stmt = stmt.where(AttendanceRecord.user_id == user_id)
    elif _is_supervisor(actor):
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None:
            if team_id not in supervised_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda hanya dapat memfilter absensi untuk tim yang Anda awasi",
                )
            stmt = stmt.where(AttendanceRecord.team_id == team_id)
        else:
            if supervised_ids:
                stmt = stmt.where(
                    or_(
                        AttendanceRecord.team_id.in_(supervised_ids),
                        AttendanceRecord.user_id == actor.id,
                    )
                )
            else:
                stmt = stmt.where(AttendanceRecord.user_id == actor.id)
        if user_id is not None:
            stmt = stmt.where(AttendanceRecord.user_id == user_id)
    else:
        if user_id is not None and user_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat melihat riwayat absensi milik Anda sendiri",
            )
        if team_id is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin memfilter absensi tim lain",
            )
        stmt = stmt.where(AttendanceRecord.user_id == actor.id)

    if start_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date <= end_date)
    if status_filter is not None:
        stmt = stmt.where(AttendanceRecord.status == status_filter)
    if verification_status is not None:
        stmt = stmt.where(AttendanceRecord.verification_status == verification_status)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_attendance_responses(db, items)
    return PaginatedResponse[AttendanceRecordResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def list_pending_reviews(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    team_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> PaginatedResponse[AttendanceRecordResponse]:
    stmt = (
        select(AttendanceRecord)
        .where(
            AttendanceRecord.company_id == company_id,
            AttendanceRecord.verification_status == "needs_spv_review",
            AttendanceRecord.status != "invalid_rejected",
        )
        .order_by(AttendanceRecord.work_date.desc(), AttendanceRecord.created_at.asc())
    )

    if _is_admin(actor):
        if team_id is not None:
            stmt = stmt.where(AttendanceRecord.team_id == team_id)
        if user_id is not None:
            stmt = stmt.where(AttendanceRecord.user_id == user_id)
    else:
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None:
            if team_id not in supervised_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda hanya dapat melihat tinjauan untuk tim yang Anda awasi",
                )
            stmt = stmt.where(AttendanceRecord.team_id == team_id)
        elif supervised_ids:
            stmt = stmt.where(AttendanceRecord.team_id.in_(supervised_ids))
        else:
            return PaginatedResponse[AttendanceRecordResponse](
                items=[],
                total=0,
                page=pagination.page,
                per_page=pagination.per_page,
            )
        stmt = stmt.where(AttendanceRecord.user_id != actor.id)
        if user_id is not None:
            stmt = stmt.where(AttendanceRecord.user_id == user_id)

    if start_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(AttendanceRecord.work_date <= end_date)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_attendance_responses(db, items)
    return PaginatedResponse[AttendanceRecordResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def review_attendance_record(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: AttendanceReviewRequest,
) -> AttendanceRecordResponse:
    record = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.id == record_id,
                AttendanceRecord.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Catatan absensi tidak ditemukan",
        )

    if record.user_id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tidak diperbolehkan meninjau catatan absensi milik sendiri",
        )

    supervised_ids = await _get_supervised_team_ids(db, actor.id)
    is_team_spv = record.team_id is not None and record.team_id in supervised_ids
    if not _is_admin(actor):
        if not is_team_spv:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat meninjau absensi anggota tim yang Anda awasi",
            )
        is_override = False
    else:
        is_override = not is_team_spv

    if record.verification_status != "needs_spv_review":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Catatan absensi ini tidak berstatus Perlu Tinjauan SPV",
        )

    await _assert_not_locked(db, company_id, record.work_date)

    old_values = {
        "status": record.status,
        "verification_status": record.verification_status,
        "reviewed_by": str(record.reviewed_by) if record.reviewed_by else None,
        "review_note": record.review_note,
    }
    clean_note = payload.review_note.strip() if payload.review_note else None

    if payload.decision == "verified":
        record.verification_status = "manually_approved"
    else:
        record.verification_status = "rejected"
        record.status = "invalid_rejected"

    record.reviewed_by = actor.id
    record.review_note = clean_note

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="attendance.review_overridden" if is_override else "attendance.reviewed",
        entity_type="attendance_record",
        entity_id=record.id,
        old_values=old_values,
        new_values={
            "status": record.status,
            "verification_status": record.verification_status,
            "decision": payload.decision,
            "is_override": is_override,
            "reviewed_by": str(actor.id),
        },
        reason=clean_note,
    )
    await db.commit()
    await db.refresh(record)
    return (await _build_attendance_responses(db, [record]))[0]


async def get_recap(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    *,
    start_date: date,
    end_date: date,
    team_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> RecapResponse:
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date harus lebih besar atau sama dengan start_date",
        )
    if (end_date - start_date).days > MAX_RECAP_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Rentang tanggal rekap maksimal {MAX_RECAP_DAYS} hari",
        )

    supervised_ids: set[uuid.UUID] = set()
    if _is_admin(actor):
        pass
    elif _is_supervisor(actor):
        supervised_ids = await _get_supervised_team_ids(db, actor.id)
        if team_id is not None and team_id not in supervised_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat melihat rekap untuk tim yang Anda awasi",
            )
    else:
        if team_id is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin melihat rekap tim lain",
            )
        if user_id is not None and user_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda hanya dapat melihat rekap milik Anda sendiri",
            )
        user_id = actor.id

    if user_id is not None:
        target_users = list(
            (
                await db.execute(
                    select(User).where(
                        User.id == user_id,
                        User.company_id == company_id,
                        User.is_super_admin.is_(False),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not target_users:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Karyawan tidak ditemukan di perusahaan ini",
            )
        if not _is_admin(actor) and _is_supervisor(actor):
            target = target_users[0]
            if target.id != actor.id and target.team_id not in supervised_ids:
                has_supervised_history = (
                    await db.execute(
                        select(Schedule.id).where(
                            Schedule.company_id == company_id,
                            Schedule.user_id == target.id,
                            Schedule.work_date.between(start_date, end_date),
                            Schedule.team_id.in_(supervised_ids),
                        )
                    )
                ).scalar_one_or_none()
                if has_supervised_history is None:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Anda tidak memiliki akses ke rekap karyawan ini",
                    )
    else:
        sched_user_ids_subq = select(Schedule.user_id).where(
            Schedule.company_id == company_id,
            Schedule.work_date.between(start_date, end_date),
            Schedule.status == "scheduled",
        )
        att_user_ids_subq = select(AttendanceRecord.user_id).where(
            AttendanceRecord.company_id == company_id,
            AttendanceRecord.work_date.between(start_date, end_date),
        )
        leave_user_ids_subq = select(LeaveRecord.user_id).where(
            LeaveRecord.company_id == company_id,
            LeaveRecord.work_date.between(start_date, end_date),
        )
        if team_id is not None:
            sched_user_ids_subq = sched_user_ids_subq.where(Schedule.team_id == team_id)
            att_user_ids_subq = att_user_ids_subq.where(AttendanceRecord.team_id == team_id)
            user_stmt = (
                select(User)
                .where(
                    User.company_id == company_id,
                    User.is_super_admin.is_(False),
                    or_(
                        User.team_id == team_id,
                        User.id.in_(sched_user_ids_subq),
                        User.id.in_(att_user_ids_subq),
                    ),
                )
                .order_by(User.full_name.asc())
            )
        elif not _is_admin(actor) and _is_supervisor(actor):
            if supervised_ids:
                sched_user_ids_subq = sched_user_ids_subq.where(
                    Schedule.team_id.in_(supervised_ids)
                )
                att_user_ids_subq = att_user_ids_subq.where(
                    AttendanceRecord.team_id.in_(supervised_ids)
                )
                user_stmt = (
                    select(User)
                    .where(
                        User.company_id == company_id,
                        User.is_super_admin.is_(False),
                        or_(
                            User.team_id.in_(supervised_ids),
                            User.id == actor.id,
                            User.id.in_(sched_user_ids_subq),
                            User.id.in_(att_user_ids_subq),
                        ),
                    )
                    .order_by(User.full_name.asc())
                )
            else:
                user_stmt = select(User).where(User.id == actor.id)
        else:
            user_stmt = (
                select(User)
                .where(
                    User.company_id == company_id,
                    User.is_super_admin.is_(False),
                    or_(
                        User.is_active.is_(True),
                        User.id.in_(sched_user_ids_subq),
                        User.id.in_(att_user_ids_subq),
                        User.id.in_(leave_user_ids_subq),
                    ),
                )
                .order_by(User.full_name.asc())
            )
        target_users = list((await db.execute(user_stmt)).scalars().all())

    if not target_users:
        return RecapResponse(
            start_date=start_date,
            end_date=end_date,
            summaries=[],
            daily_details=[],
        )

    target_user_ids = [u.id for u in target_users]
    schedules = list(
        (
            await db.execute(
                select(Schedule).where(
                    Schedule.company_id == company_id,
                    Schedule.user_id.in_(target_user_ids),
                    Schedule.work_date.between(start_date, end_date),
                    Schedule.status == "scheduled",
                )
            )
        )
        .scalars()
        .all()
    )
    attendance_rows = list(
        (
            await db.execute(
                select(AttendanceRecord)
                .where(
                    AttendanceRecord.company_id == company_id,
                    AttendanceRecord.user_id.in_(target_user_ids),
                    AttendanceRecord.work_date.between(start_date, end_date),
                )
                .order_by(AttendanceRecord.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    leaves = list(
        (
            await db.execute(
                select(LeaveRecord).where(
                    LeaveRecord.company_id == company_id,
                    LeaveRecord.user_id.in_(target_user_ids),
                    LeaveRecord.work_date.between(start_date, end_date),
                )
            )
        )
        .scalars()
        .all()
    )
    holidays = list(
        (
            await db.execute(
                select(CompanyHoliday).where(
                    CompanyHoliday.company_id == company_id,
                    CompanyHoliday.holiday_date.between(start_date, end_date),
                )
            )
        )
        .scalars()
        .all()
    )

    schedules_map = {(s.user_id, s.work_date): s for s in schedules}
    active_att_map: dict[tuple[uuid.UUID, date], AttendanceRecord] = {}
    rejected_att_map: dict[tuple[uuid.UUID, date], AttendanceRecord] = {}
    for rec in attendance_rows:
        key = (rec.user_id, rec.work_date)
        if rec.status != "invalid_rejected":
            if key not in active_att_map:
                active_att_map[key] = rec
        elif key not in rejected_att_map:
            rejected_att_map[key] = rec
    leaves_map = {(lv.user_id, lv.work_date): lv for lv in leaves}
    holidays_map = {h.holiday_date: h.name for h in holidays}

    all_team_ids = (
        {u.team_id for u in target_users if u.team_id is not None}
        | {s.team_id for s in schedules}
        | {r.team_id for r in attendance_rows if r.team_id is not None}
    )
    all_loc_ids = (
        {u.default_location_id for u in target_users if u.default_location_id is not None}
        | {s.location_id for s in schedules}
        | {r.location_id for r in attendance_rows if r.location_id is not None}
    )

    teams_map: dict[uuid.UUID, Team] = {}
    if all_team_ids:
        teams_map = {
            t.id: t
            for t in (
                await db.execute(select(Team).where(Team.id.in_(all_team_ids)))
            ).scalars().all()
        }
    locations_map: dict[uuid.UUID, Location] = {}
    if all_loc_ids:
        locations_map = {
            loc.id: loc
            for loc in (
                await db.execute(select(Location).where(Location.id.in_(all_loc_ids)))
            ).scalars().all()
        }

    now = utc_now()
    num_days = (end_date - start_date).days + 1
    dates = [start_date + timedelta(days=offset) for offset in range(num_days)]

    summaries: list[RecapEmployeeSummary] = []
    daily_details: list[RecapDailyItem] = []

    for user in target_users:
        user_team = teams_map.get(user.team_id) if user.team_id else None
        summary = RecapEmployeeSummary(
            user_id=user.id,
            employee_code=user.employee_code,
            full_name=user.full_name,
            team_id=user.team_id,
            team_name=user_team.name if user_team else None,
        )
        has_any_row_for_user = False

        for d in dates:
            key = (user.id, d)
            sched = schedules_map.get(key)
            att = active_att_map.get(key)
            rej = rejected_att_map.get(key)
            leave = leaves_map.get(key)
            holiday_name = holidays_map.get(d)

            snap_team_id = (
                att.team_id
                if att and att.team_id
                else (sched.team_id if sched else user.team_id)
            )
            snap_loc_id = (
                att.location_id
                if att and att.location_id
                else (sched.location_id if sched else user.default_location_id)
            )

            if team_id is not None and snap_team_id != team_id:
                continue
            if (
                not _is_admin(actor)
                and _is_supervisor(actor)
                and snap_team_id not in supervised_ids
                and user.id != actor.id
            ):
                continue

            has_any_row_for_user = True
            snap_team = teams_map.get(snap_team_id) if snap_team_id else None
            snap_loc = locations_map.get(snap_loc_id) if snap_loc_id else None
            loc_tz = snap_loc.timezone if snap_loc else DEFAULT_TIMEZONE

            if sched is not None:
                summary.total_scheduled_days += 1

            notes: list[str] = []
            if holiday_name:
                notes.append(f"Hari Libur: {holiday_name}")

            gross_minutes: int | None = None
            late_minutes = 0
            early_leave_minutes = 0
            verification_status: str | None = None
            had_partial_clock_in = False
            attendance_record_id: uuid.UUID | None = None
            clock_in_at: datetime | None = None
            clock_out_at: datetime | None = None

            if leave is not None:
                attendance_status = leave.leave_type
                if att is not None:
                    attendance_record_id = att.id
                    clock_in_at = att.clock_in_at
                    clock_out_at = att.clock_out_at
                    verification_status = att.verification_status
                    if att.clock_in_at is not None:
                        had_partial_clock_in = True
                        notes.append("Sempat melakukan clock-in")
                    if att.clock_in_at is not None and att.clock_out_at is not None:
                        gross_minutes = max(
                            0,
                            int((att.clock_out_at - att.clock_in_at).total_seconds() // 60),
                        )
                if leave.note:
                    notes.append(leave.note)

                if leave.leave_type == "sick":
                    summary.total_sick_days += 1
                elif leave.leave_type == "permission":
                    summary.total_permission_days += 1
                elif leave.leave_type == "annual_leave":
                    summary.total_annual_leave_days += 1
            elif att is not None:
                attendance_record_id = att.id
                clock_in_at = att.clock_in_at
                clock_out_at = att.clock_out_at
                attendance_status = att.status
                verification_status = att.verification_status
                late_minutes = att.late_minutes
                early_leave_minutes = att.early_leave_minutes
                if att.clock_in_at is not None and att.clock_out_at is not None:
                    gross_minutes = max(
                        0,
                        int((att.clock_out_at - att.clock_in_at).total_seconds() // 60),
                    )
                    summary.total_gross_work_minutes += gross_minutes

                if att.status in (
                    "present",
                    "late",
                    "early_leave",
                    "late_and_early_leave",
                ):
                    summary.total_present_days += 1
                    if att.late_minutes > 0 or att.status in (
                        "late",
                        "late_and_early_leave",
                    ):
                        summary.total_late_days += 1
                        summary.total_late_minutes += att.late_minutes
                    if att.early_leave_minutes > 0 or att.status in (
                        "early_leave",
                        "late_and_early_leave",
                    ):
                        summary.total_early_leave_days += 1
                        summary.total_early_leave_minutes += att.early_leave_minutes
                elif att.status == "incomplete":
                    summary.total_incomplete_days += 1
                elif att.status == "absent":
                    summary.total_absent_days += 1
            elif rej is not None:
                attendance_record_id = rej.id
                clock_in_at = rej.clock_in_at
                clock_out_at = rej.clock_out_at
                attendance_status = "invalid_rejected"
                verification_status = rej.verification_status
                summary.total_rejected_days += 1
                if rej.review_note:
                    notes.append(rej.review_note)
            elif sched is not None:
                if sched.end_at < now:
                    attendance_status = "absent"
                    summary.total_absent_days += 1
                else:
                    attendance_status = "scheduled"
                if holiday_name:
                    notes.append("Dijadwalkan masuk pada hari libur")
            elif holiday_name is not None:
                attendance_status = "holiday"
                summary.total_holiday_days += 1
            else:
                attendance_status = "unscheduled"

            daily_details.append(
                RecapDailyItem(
                    work_date=d,
                    user_id=user.id,
                    employee_code=user.employee_code,
                    full_name=user.full_name,
                    team_id=snap_team_id,
                    team_name=snap_team.name if snap_team else None,
                    location_id=snap_loc_id,
                    location_name=snap_loc.name if snap_loc else None,
                    location_timezone=loc_tz,
                    schedule_id=sched.id if sched else None,
                    scheduled_start_at=sched.start_at if sched else None,
                    scheduled_end_at=sched.end_at if sched else None,
                    attendance_record_id=attendance_record_id,
                    clock_in_at=clock_in_at,
                    clock_out_at=clock_out_at,
                    gross_work_minutes=gross_minutes,
                    late_minutes=late_minutes,
                    early_leave_minutes=early_leave_minutes,
                    attendance_status=attendance_status,
                    verification_status=verification_status,
                    leave_type=leave.leave_type if leave else None,
                    had_partial_clock_in=had_partial_clock_in,
                    is_holiday=holiday_name is not None,
                    holiday_name=holiday_name,
                    special_note="; ".join(notes) if notes else None,
                )
            )

        if has_any_row_for_user:
            summaries.append(summary)

    return RecapResponse(
        start_date=start_date,
        end_date=end_date,
        summaries=summaries,
        daily_details=daily_details,
    )


async def _build_lock_responses(
    db: AsyncSession, locks: list[PeriodLock]
) -> list[PeriodLockResponse]:
    if not locks:
        return []
    user_ids = {lk.locked_by for lk in locks} | {
        lk.unlocked_by for lk in locks if lk.unlocked_by is not None
    }
    users_map = {
        u.id: u.full_name
        for u in (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
    }
    return [
        PeriodLockResponse(
            id=lk.id,
            company_id=lk.company_id,
            start_date=lk.start_date,
            end_date=lk.end_date,
            is_locked=lk.is_locked,
            locked_by=lk.locked_by,
            locked_by_name=users_map.get(lk.locked_by),
            locked_at=lk.locked_at,
            unlocked_by=lk.unlocked_by,
            unlocked_by_name=users_map.get(lk.unlocked_by)
            if lk.unlocked_by is not None
            else None,
            unlocked_at=lk.unlocked_at,
            unlock_reason=lk.unlock_reason,
            created_at=lk.created_at,
            updated_at=lk.updated_at,
        )
        for lk in locks
    ]


async def list_period_locks(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    *,
    is_locked: bool | None = None,
) -> PaginatedResponse[PeriodLockResponse]:
    stmt = (
        select(PeriodLock)
        .where(PeriodLock.company_id == company_id)
        .order_by(PeriodLock.start_date.desc(), PeriodLock.created_at.desc())
    )
    if is_locked is not None:
        stmt = stmt.where(PeriodLock.is_locked.is_(is_locked))

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    responses = await _build_lock_responses(db, items)
    return PaginatedResponse[PeriodLockResponse](
        items=responses,
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def create_period_lock(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: PeriodLockCreateRequest,
) -> PeriodLockResponse:
    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date harus lebih besar atau sama dengan start_date",
        )

    pending_reviews = list(
        (
            await db.execute(
                select(AttendanceRecord.id, AttendanceRecord.work_date)
                .where(
                    AttendanceRecord.company_id == company_id,
                    AttendanceRecord.work_date.between(
                        payload.start_date, payload.end_date
                    ),
                    AttendanceRecord.verification_status == "needs_spv_review",
                    AttendanceRecord.status != "invalid_rejected",
                )
                .limit(20)
            )
        ).all()
    )
    pending_corrections = list(
        (
            await db.execute(
                select(AttendanceCorrection.id, AttendanceCorrection.work_date)
                .where(
                    AttendanceCorrection.company_id == company_id,
                    AttendanceCorrection.work_date.between(
                        payload.start_date, payload.end_date
                    ),
                    AttendanceCorrection.status == "pending",
                )
                .limit(20)
            )
        ).all()
    )
    pending_swaps = list(
        (
            await db.execute(
                select(ShiftSwap.id, ShiftSwap.work_date)
                .where(
                    ShiftSwap.company_id == company_id,
                    ShiftSwap.work_date.between(payload.start_date, payload.end_date),
                    ShiftSwap.status.in_(["pending_peer", "pending_spv"]),
                )
                .limit(20)
            )
        ).all()
    )

    if pending_reviews or pending_corrections or pending_swaps:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Tidak dapat mengunci periode karena masih terdapat item yang perlu ditinjau atau pengajuan pending",
                "pending_reviews_count": len(pending_reviews),
                "pending_corrections_count": len(pending_corrections),
                "pending_shift_swaps_count": len(pending_swaps),
                "pending_review_ids": [str(row[0]) for row in pending_reviews],
                "pending_correction_ids": [str(row[0]) for row in pending_corrections],
                "pending_shift_swap_ids": [str(row[0]) for row in pending_swaps],
            },
        )

    now = utc_now()
    lock = PeriodLock(
        company_id=company_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_locked=True,
        locked_by=actor.id,
        locked_at=now,
    )
    db.add(lock)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rentang tanggal bertabrakan dengan periode terkunci lain yang masih aktif",
        ) from exc

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="period_lock.locked",
        entity_type="period_lock",
        entity_id=lock.id,
        new_values={
            "start_date": lock.start_date,
            "end_date": lock.end_date,
            "is_locked": True,
            "locked_at": now,
        },
    )
    await db.commit()
    await db.refresh(lock)
    return (await _build_lock_responses(db, [lock]))[0]


async def unlock_period_lock(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    lock_id: uuid.UUID,
    payload: PeriodLockUnlockRequest,
) -> PeriodLockResponse:
    reason = payload.unlock_reason.strip()
    if len(reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alasan pembukaan kunci periode wajib diisi",
        )

    lock = (
        await db.execute(
            select(PeriodLock).where(
                PeriodLock.id == lock_id,
                PeriodLock.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if lock is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data kunci periode tidak ditemukan",
        )
    if not lock.is_locked:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Periode ini sudah dalam keadaan terbuka",
        )

    now = utc_now()
    lock.is_locked = False
    lock.unlocked_by = actor.id
    lock.unlocked_at = now
    lock.unlock_reason = reason

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="period_lock.unlocked",
        entity_type="period_lock",
        entity_id=lock.id,
        old_values={"is_locked": True},
        new_values={
            "is_locked": False,
            "unlocked_by": str(actor.id),
            "unlocked_at": now,
        },
        reason=reason,
    )
    await db.commit()
    await db.refresh(lock)
    return (await _build_lock_responses(db, [lock]))[0]


async def export_recap(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    *,
    start_date: date,
    end_date: date,
    export_format: str,
    team_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> tuple[bytes, str, str]:
    recap = await get_recap(
        db,
        actor,
        company_id,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
    )

    if export_format == "xlsx":
        content = generate_recap_xlsx(recap.summaries, recap.daily_details)
        media_type = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        filename = f"rekap_absensi_{start_date.isoformat()}_{end_date.isoformat()}.xlsx"
    else:
        content = generate_recap_csv(recap.daily_details)
        media_type = "text/csv; charset=utf-8"
        filename = f"rekap_absensi_{start_date.isoformat()}_{end_date.isoformat()}.csv"

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="recap.exported",
        entity_type="recap",
        entity_id=company_id,
        new_values={
            "format": export_format,
            "start_date": start_date,
            "end_date": end_date,
            "team_id": team_id,
            "user_id": user_id,
            "summary_count": len(recap.summaries),
            "daily_count": len(recap.daily_details),
        },
    )
    await db.commit()
    return content, media_type, filename
