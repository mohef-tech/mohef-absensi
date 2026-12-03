from datetime import date
import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, extract, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.email import send_email
from app.core.security import hash_password
from app.core.timezone import utc_now
from app.modules.auth.models import UserSession
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    CompanyHoliday,
    Location,
    Team,
    TeamSupervisor,
    User,
)
from app.modules.company.schemas import (
    AdminResetPasswordRequest,
    CompanySettingsResponse,
    CompanySettingsSchema,
    CompanySettingsUpdateRequest,
    HolidayCreateRequest,
    HolidayResponse,
    HolidayUpdateRequest,
    LocationCreateRequest,
    LocationResponse,
    LocationUpdateRequest,
    MessageResponse,
    SupervisorSummary,
    TeamCreateRequest,
    TeamResponse,
    TeamSupervisorAssignRequest,
    TeamUpdateRequest,
    TenantAdminSummary,
    TenantCreateRequest,
    TenantCreateResponse,
    TenantResponse,
    TenantStatusUpdateRequest,
    UserCreateRequest,
    UserDeactivateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.modules.requests.models import AttendanceCorrection, ShiftSwap
from app.modules.schedules.models import Schedule, ScheduleHistory
from app.shared.audit import record_audit_log
from app.shared.pagination import PaginatedResponse, PaginationParams, paginate


async def create_tenant(
    db: AsyncSession,
    actor: User,
    payload: TenantCreateRequest,
) -> TenantCreateResponse:
    company_name = payload.name.strip()
    admin_email = payload.admin_email.strip().lower()
    admin_name = payload.admin_full_name.strip()
    admin_code = (
        payload.admin_employee_code.strip()
        if payload.admin_employee_code
        else None
    )

    company = Company(
        name=company_name,
        is_active=True,
        settings=dict(DEFAULT_COMPANY_SETTINGS),
    )
    db.add(company)
    await db.flush()

    admin_user = User(
        company_id=company.id,
        employee_code=admin_code,
        email=admin_email,
        password_hash=hash_password(payload.admin_password),
        full_name=admin_name,
        roles=["admin"],
        is_super_admin=False,
        must_change_password=True,
        is_active=True,
    )
    db.add(admin_user)
    await db.flush()

    await record_audit_log(
        db,
        company_id=company.id,
        actor_id=actor.id,
        action="tenant.created",
        entity_type="company",
        entity_id=company.id,
        new_values={
            "name": company.name,
            "is_active": company.is_active,
            "admin_user_id": admin_user.id,
            "admin_email": admin_user.email,
        },
    )
    await db.commit()
    await db.refresh(company)
    await db.refresh(admin_user)

    return TenantCreateResponse(
        tenant=TenantResponse.model_validate(company),
        admin_user=TenantAdminSummary.model_validate(admin_user),
    )


async def list_tenants(
    db: AsyncSession,
    pagination: PaginationParams,
    search: str | None = None,
    is_active: bool | None = None,
) -> PaginatedResponse[TenantResponse]:
    stmt = select(Company).order_by(Company.created_at.desc())
    if search:
        stmt = stmt.where(Company.name.ilike(f"%{search.strip()}%"))
    if is_active is not None:
        stmt = stmt.where(Company.is_active == is_active)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    return PaginatedResponse[TenantResponse](
        items=[TenantResponse.model_validate(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def get_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> TenantResponse:
    company = (
        await db.execute(select(Company).where(Company.id == tenant_id))
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perusahaan tidak ditemukan",
        )
    return TenantResponse.model_validate(company)


async def update_tenant_status(
    db: AsyncSession,
    actor: User,
    tenant_id: uuid.UUID,
    payload: TenantStatusUpdateRequest,
) -> TenantResponse:
    company = (
        await db.execute(select(Company).where(Company.id == tenant_id))
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perusahaan tidak ditemukan",
        )

    old_is_active = company.is_active
    company.is_active = payload.is_active

    if not payload.is_active:
        now = utc_now()
        user_ids_subq = select(User.id).where(User.company_id == company.id)
        await db.execute(
            update(UserSession)
            .where(
                UserSession.user_id.in_(user_ids_subq),
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    await record_audit_log(
        db,
        company_id=company.id,
        actor_id=actor.id,
        action="tenant.status_updated",
        entity_type="company",
        entity_id=company.id,
        old_values={"is_active": old_is_active},
        new_values={"is_active": payload.is_active},
        reason=payload.reason,
    )
    await db.commit()
    await db.refresh(company)
    return TenantResponse.model_validate(company)


async def get_company_settings(
    db: AsyncSession,
    company_id: uuid.UUID,
) -> CompanySettingsResponse:
    company = (
        await db.execute(select(Company).where(Company.id == company_id))
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perusahaan tidak ditemukan",
        )

    merged = {**DEFAULT_COMPANY_SETTINGS, **(company.settings or {})}
    return CompanySettingsResponse(
        company_id=company.id,
        company_name=company.name,
        settings=CompanySettingsSchema(**merged),
    )


async def update_company_settings(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: CompanySettingsUpdateRequest,
) -> CompanySettingsResponse:
    company = (
        await db.execute(select(Company).where(Company.id == company_id))
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perusahaan tidak ditemukan",
        )

    old_settings = {**DEFAULT_COMPANY_SETTINGS, **(company.settings or {})}
    updates = payload.model_dump(exclude_unset=True)
    new_settings = CompanySettingsSchema(**{**old_settings, **updates}).model_dump()

    company.settings = dict(new_settings)
    await record_audit_log(
        db,
        company_id=company.id,
        actor_id=actor.id,
        action="company.settings_updated",
        entity_type="company",
        entity_id=company.id,
        old_values=old_settings,
        new_values=new_settings,
    )
    await db.commit()
    await db.refresh(company)

    return CompanySettingsResponse(
        company_id=company.id,
        company_name=company.name,
        settings=CompanySettingsSchema(**company.settings),
    )


async def list_locations(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    search: str | None = None,
) -> PaginatedResponse[LocationResponse]:
    stmt = (
        select(Location)
        .where(Location.company_id == company_id)
        .order_by(Location.name.asc())
    )
    if search:
        stmt = stmt.where(Location.name.ilike(f"%{search.strip()}%"))

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    return PaginatedResponse[LocationResponse](
        items=[LocationResponse.model_validate(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def _get_location_or_404(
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
            detail="Lokasi tidak ditemukan",
        )
    return location


async def get_location(
    db: AsyncSession, company_id: uuid.UUID, location_id: uuid.UUID
) -> LocationResponse:
    location = await _get_location_or_404(db, company_id, location_id)
    return LocationResponse.model_validate(location)


async def create_location(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: LocationCreateRequest,
) -> LocationResponse:
    name = payload.name.strip()
    existing = (
        await db.execute(
            select(Location.id).where(
                Location.company_id == company_id,
                Location.name == name,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama lokasi sudah terdaftar di perusahaan ini",
        )

    location = Location(
        company_id=company_id,
        name=name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        radius_meters=payload.radius_meters,
        max_gps_accuracy_meters=payload.max_gps_accuracy_meters,
        timezone=payload.timezone,
    )
    db.add(location)
    await db.flush()

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="location.created",
        entity_type="location",
        entity_id=location.id,
        new_values={
            "name": location.name,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "radius_meters": location.radius_meters,
            "max_gps_accuracy_meters": location.max_gps_accuracy_meters,
            "timezone": location.timezone,
        },
    )
    await db.commit()
    await db.refresh(location)
    return LocationResponse.model_validate(location)


async def update_location(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    location_id: uuid.UUID,
    payload: LocationUpdateRequest,
) -> LocationResponse:
    location = await _get_location_or_404(db, company_id, location_id)
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        updates["name"] = updates["name"].strip()
        duplicate = (
            await db.execute(
                select(Location.id).where(
                    Location.company_id == company_id,
                    Location.name == updates["name"],
                    Location.id != location.id,
                )
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Nama lokasi sudah terdaftar di perusahaan ini",
            )

    old_values = {
        "name": location.name,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "radius_meters": location.radius_meters,
        "max_gps_accuracy_meters": location.max_gps_accuracy_meters,
        "timezone": location.timezone,
    }
    for key, value in updates.items():
        setattr(location, key, value)

    new_values = {
        "name": location.name,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "radius_meters": location.radius_meters,
        "max_gps_accuracy_meters": location.max_gps_accuracy_meters,
        "timezone": location.timezone,
    }
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="location.updated",
        entity_type="location",
        entity_id=location.id,
        old_values=old_values,
        new_values=new_values,
    )
    await db.commit()
    await db.refresh(location)
    return LocationResponse.model_validate(location)


async def delete_location(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    location_id: uuid.UUID,
) -> MessageResponse:
    location = await _get_location_or_404(db, company_id, location_id)
    old_values = {
        "name": location.name,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "radius_meters": location.radius_meters,
        "timezone": location.timezone,
    }

    try:
        await db.delete(location)
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Lokasi masih digunakan oleh data jadwal atau absensi",
        ) from exc

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="location.deleted",
        entity_type="location",
        entity_id=location_id,
        old_values=old_values,
    )
    await db.commit()
    return MessageResponse(message="Lokasi berhasil dihapus")


async def list_holidays(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    year: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> PaginatedResponse[HolidayResponse]:
    stmt = (
        select(CompanyHoliday)
        .where(CompanyHoliday.company_id == company_id)
        .order_by(CompanyHoliday.holiday_date.asc())
    )
    if year is not None:
        stmt = stmt.where(extract("year", CompanyHoliday.holiday_date) == year)
    if start_date is not None:
        stmt = stmt.where(CompanyHoliday.holiday_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(CompanyHoliday.holiday_date <= end_date)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    return PaginatedResponse[HolidayResponse](
        items=[HolidayResponse.model_validate(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def _get_holiday_or_404(
    db: AsyncSession, company_id: uuid.UUID, holiday_id: uuid.UUID
) -> CompanyHoliday:
    holiday = (
        await db.execute(
            select(CompanyHoliday).where(
                CompanyHoliday.id == holiday_id,
                CompanyHoliday.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if holiday is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hari libur tidak ditemukan",
        )
    return holiday


async def get_holiday(
    db: AsyncSession, company_id: uuid.UUID, holiday_id: uuid.UUID
) -> HolidayResponse:
    holiday = await _get_holiday_or_404(db, company_id, holiday_id)
    return HolidayResponse.model_validate(holiday)


async def create_holiday(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: HolidayCreateRequest,
) -> HolidayResponse:
    existing = (
        await db.execute(
            select(CompanyHoliday.id).where(
                CompanyHoliday.company_id == company_id,
                CompanyHoliday.holiday_date == payload.holiday_date,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tanggal hari libur sudah terdaftar di perusahaan ini",
        )

    holiday = CompanyHoliday(
        company_id=company_id,
        holiday_date=payload.holiday_date,
        name=payload.name.strip(),
    )
    db.add(holiday)
    await db.flush()

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="holiday.created",
        entity_type="company_holiday",
        entity_id=holiday.id,
        new_values={
            "holiday_date": holiday.holiday_date,
            "name": holiday.name,
        },
    )
    await db.commit()
    await db.refresh(holiday)
    return HolidayResponse.model_validate(holiday)


async def update_holiday(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    holiday_id: uuid.UUID,
    payload: HolidayUpdateRequest,
) -> HolidayResponse:
    holiday = await _get_holiday_or_404(db, company_id, holiday_id)
    updates = payload.model_dump(exclude_unset=True)
    if "holiday_date" in updates and updates["holiday_date"] is not None:
        duplicate = (
            await db.execute(
                select(CompanyHoliday.id).where(
                    CompanyHoliday.company_id == company_id,
                    CompanyHoliday.holiday_date == updates["holiday_date"],
                    CompanyHoliday.id != holiday.id,
                )
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tanggal hari libur sudah terdaftar di perusahaan ini",
            )
    if "name" in updates and updates["name"] is not None:
        updates["name"] = updates["name"].strip()

    old_values = {
        "holiday_date": holiday.holiday_date,
        "name": holiday.name,
    }
    for key, value in updates.items():
        setattr(holiday, key, value)

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="holiday.updated",
        entity_type="company_holiday",
        entity_id=holiday.id,
        old_values=old_values,
        new_values={
            "holiday_date": holiday.holiday_date,
            "name": holiday.name,
        },
    )
    await db.commit()
    await db.refresh(holiday)
    return HolidayResponse.model_validate(holiday)


async def delete_holiday(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    holiday_id: uuid.UUID,
) -> MessageResponse:
    holiday = await _get_holiday_or_404(db, company_id, holiday_id)
    old_values = {
        "holiday_date": holiday.holiday_date,
        "name": holiday.name,
    }
    await db.delete(holiday)
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="holiday.deleted",
        entity_type="company_holiday",
        entity_id=holiday_id,
        old_values=old_values,
    )
    await db.commit()
    return MessageResponse(message="Hari libur berhasil dihapus")


def _to_team_response(team: Team) -> TeamResponse:
    supervisors = [
        SupervisorSummary.model_validate(link.user)
        for link in team.supervisor_links
        if link.user is not None
    ]
    supervisors.sort(key=lambda item: item.full_name.lower())
    return TeamResponse(
        id=team.id,
        company_id=team.company_id,
        name=team.name,
        supervisors=supervisors,
        created_at=team.created_at,
        updated_at=team.updated_at,
    )


async def _get_team_or_404(
    db: AsyncSession, company_id: uuid.UUID, team_id: uuid.UUID
) -> Team:
    stmt = (
        select(Team)
        .options(selectinload(Team.supervisor_links).selectinload(TeamSupervisor.user))
        .where(Team.id == team_id, Team.company_id == company_id)
    )
    team = (await db.execute(stmt)).scalar_one_or_none()
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tim tidak ditemukan",
        )
    return team


async def list_teams(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    search: str | None = None,
) -> PaginatedResponse[TeamResponse]:
    stmt = (
        select(Team)
        .options(selectinload(Team.supervisor_links).selectinload(TeamSupervisor.user))
        .where(Team.company_id == company_id)
        .order_by(Team.name.asc())
    )
    if search:
        stmt = stmt.where(Team.name.ilike(f"%{search.strip()}%"))

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    return PaginatedResponse[TeamResponse](
        items=[_to_team_response(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def get_team(
    db: AsyncSession, company_id: uuid.UUID, team_id: uuid.UUID
) -> TeamResponse:
    team = await _get_team_or_404(db, company_id, team_id)
    return _to_team_response(team)


async def create_team(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: TeamCreateRequest,
) -> TeamResponse:
    name = payload.name.strip()
    existing = (
        await db.execute(
            select(Team.id).where(
                Team.company_id == company_id,
                Team.name == name,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama tim sudah terdaftar di perusahaan ini",
        )

    team = Team(company_id=company_id, name=name)
    db.add(team)
    await db.flush()

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="team.created",
        entity_type="team",
        entity_id=team.id,
        new_values={"name": team.name},
    )
    await db.commit()
    team = await _get_team_or_404(db, company_id, team.id)
    return _to_team_response(team)


async def update_team(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    team_id: uuid.UUID,
    payload: TeamUpdateRequest,
) -> TeamResponse:
    team = await _get_team_or_404(db, company_id, team_id)
    new_name = payload.name.strip()
    duplicate = (
        await db.execute(
            select(Team.id).where(
                Team.company_id == company_id,
                Team.name == new_name,
                Team.id != team.id,
            )
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nama tim sudah terdaftar di perusahaan ini",
        )

    old_name = team.name
    team.name = new_name
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="team.updated",
        entity_type="team",
        entity_id=team.id,
        old_values={"name": old_name},
        new_values={"name": new_name},
    )
    await db.commit()
    team = await _get_team_or_404(db, company_id, team.id)
    return _to_team_response(team)


async def delete_team(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    team_id: uuid.UUID,
) -> MessageResponse:
    team = await _get_team_or_404(db, company_id, team_id)
    old_name = team.name
    try:
        await db.delete(team)
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tim masih digunakan oleh data jadwal atau absensi",
        ) from exc

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="team.deleted",
        entity_type="team",
        entity_id=team_id,
        old_values={"name": old_name},
    )
    await db.commit()
    return MessageResponse(message="Tim berhasil dihapus")


async def assign_team_supervisor(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    team_id: uuid.UUID,
    payload: TeamSupervisorAssignRequest,
) -> TeamResponse:
    team = await _get_team_or_404(db, company_id, team_id)
    user = (
        await db.execute(
            select(User).where(
                User.id == payload.user_id,
                User.company_id == company_id,
                User.is_super_admin.is_(False),
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengguna tidak ditemukan di perusahaan ini",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengguna tidak aktif tidak dapat ditugaskan sebagai supervisor",
        )
    if "supervisor" not in (user.roles or []):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pengguna tidak memiliki peran supervisor",
        )

    existing = (
        await db.execute(
            select(TeamSupervisor).where(
                TeamSupervisor.team_id == team.id,
                TeamSupervisor.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Supervisor sudah ditugaskan pada tim ini",
        )

    db.add(TeamSupervisor(team_id=team.id, user_id=user.id))
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="team.supervisor_assigned",
        entity_type="team",
        entity_id=team.id,
        new_values={"supervisor_user_id": user.id, "supervisor_email": user.email},
    )
    await db.commit()
    db.expire(team, ["supervisor_links"])
    team = await _get_team_or_404(db, company_id, team.id)
    return _to_team_response(team)


async def unassign_team_supervisor(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    team_id: uuid.UUID,
    user_id: uuid.UUID,
) -> MessageResponse:
    await _get_team_or_404(db, company_id, team_id)
    link = (
        await db.execute(
            select(TeamSupervisor).where(
                TeamSupervisor.team_id == team_id,
                TeamSupervisor.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Penugasan supervisor pada tim ini tidak ditemukan",
        )

    await db.delete(link)
    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="team.supervisor_unassigned",
        entity_type="team",
        entity_id=team_id,
        old_values={"supervisor_user_id": user_id},
    )
    await db.commit()
    return MessageResponse(message="Supervisor berhasil dilepas dari tim")


async def _validate_team_and_location(
    db: AsyncSession,
    company_id: uuid.UUID,
    team_id: uuid.UUID | None,
    location_id: uuid.UUID | None,
) -> None:
    if team_id is not None:
        team_exists = (
            await db.execute(
                select(Team.id).where(
                    Team.id == team_id,
                    Team.company_id == company_id,
                )
            )
        ).scalar_one_or_none()
        if team_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tim tidak ditemukan di perusahaan ini",
            )
    if location_id is not None:
        location_exists = (
            await db.execute(
                select(Location.id).where(
                    Location.id == location_id,
                    Location.company_id == company_id,
                )
            )
        ).scalar_one_or_none()
        if location_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Lokasi default tidak ditemukan di perusahaan ini",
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
            detail="Karyawan tidak ditemukan",
        )
    return user


async def list_users(
    db: AsyncSession,
    company_id: uuid.UUID,
    pagination: PaginationParams,
    search: str | None = None,
    team_id: uuid.UUID | None = None,
    role: str | None = None,
    is_active: bool | None = None,
) -> PaginatedResponse[UserResponse]:
    stmt = (
        select(User)
        .where(
            User.company_id == company_id,
            User.is_super_admin.is_(False),
        )
        .order_by(User.full_name.asc())
    )
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                User.employee_code.ilike(pattern),
            )
        )
    if team_id is not None:
        stmt = stmt.where(User.team_id == team_id)
    if role:
        stmt = stmt.where(User.roles.contains([role.strip().lower()]))
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    return PaginatedResponse[UserResponse](
        items=[UserResponse.model_validate(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
    )


async def get_user(
    db: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID
) -> UserResponse:
    user = await _get_company_user_or_404(db, company_id, user_id)
    return UserResponse.model_validate(user)


async def create_user(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    payload: UserCreateRequest,
) -> UserResponse:
    email = payload.email.strip().lower()
    employee_code = (
        payload.employee_code.strip() if payload.employee_code else None
    )

    email_exists = (
        await db.execute(
            select(User.id).where(
                User.company_id == company_id,
                func.lower(User.email) == email,
            )
        )
    ).scalar_one_or_none()
    if email_exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email sudah terdaftar di perusahaan ini",
        )

    if employee_code is not None:
        code_exists = (
            await db.execute(
                select(User.id).where(
                    User.company_id == company_id,
                    User.employee_code == employee_code,
                )
            )
        ).scalar_one_or_none()
        if code_exists is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Kode karyawan sudah terdaftar di perusahaan ini",
            )

    await _validate_team_and_location(
        db, company_id, payload.team_id, payload.default_location_id
    )

    user = User(
        company_id=company_id,
        employee_code=employee_code,
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        team_id=payload.team_id,
        default_location_id=payload.default_location_id,
        roles=list(payload.roles),
        is_super_admin=False,
        must_change_password=True,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        new_values={
            "email": user.email,
            "full_name": user.full_name,
            "employee_code": user.employee_code,
            "team_id": user.team_id,
            "default_location_id": user.default_location_id,
            "roles": user.roles,
        },
    )
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)


async def update_user(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
) -> UserResponse:
    user = await _get_company_user_or_404(db, company_id, user_id)
    updates = payload.model_dump(exclude_unset=True)
    reason = updates.pop("reason", None)
    if isinstance(reason, str):
        reason = reason.strip() or None

    old_email = user.email
    email_changed = False
    if "email" in updates and updates["email"] is not None:
        new_email = str(updates["email"]).strip().lower()
        if new_email != old_email:
            if not reason:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Alasan perubahan wajib diisi saat mengubah email karyawan",
                )
            duplicate_email = (
                await db.execute(
                    select(User.id).where(
                        User.company_id == company_id,
                        func.lower(User.email) == new_email,
                        User.id != user.id,
                    )
                )
            ).scalar_one_or_none()
            if duplicate_email is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email sudah terdaftar di perusahaan ini",
                )
            updates["email"] = new_email
            email_changed = True
        else:
            updates["email"] = old_email

    if "employee_code" in updates:
        raw_code = updates["employee_code"]
        new_code = raw_code.strip() if isinstance(raw_code, str) and raw_code.strip() else None
        if new_code is not None:
            duplicate_code = (
                await db.execute(
                    select(User.id).where(
                        User.company_id == company_id,
                        User.employee_code == new_code,
                        User.id != user.id,
                    )
                )
            ).scalar_one_or_none()
            if duplicate_code is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Kode karyawan sudah terdaftar di perusahaan ini",
                )
        updates["employee_code"] = new_code

    if "full_name" in updates and updates["full_name"] is not None:
        updates["full_name"] = updates["full_name"].strip()

    target_team_id = updates.get("team_id", user.team_id)
    target_location_id = updates.get(
        "default_location_id", user.default_location_id
    )
    await _validate_team_and_location(
        db,
        company_id,
        target_team_id if "team_id" in updates else None,
        target_location_id if "default_location_id" in updates else None,
    )

    old_values = {
        "email": user.email,
        "full_name": user.full_name,
        "employee_code": user.employee_code,
        "team_id": user.team_id,
        "default_location_id": user.default_location_id,
        "roles": list(user.roles or []),
    }

    for key, value in updates.items():
        setattr(user, key, value)

    if "roles" in updates and "supervisor" not in (user.roles or []):
        await db.execute(
            delete(TeamSupervisor).where(TeamSupervisor.user_id == user.id)
        )

    new_values = {
        "email": user.email,
        "full_name": user.full_name,
        "employee_code": user.employee_code,
        "team_id": user.team_id,
        "default_location_id": user.default_location_id,
        "roles": list(user.roles or []),
    }

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="user.updated",
        entity_type="user",
        entity_id=user.id,
        old_values=old_values,
        new_values=new_values,
        reason=reason,
    )
    await db.commit()
    await db.refresh(user)

    if email_changed:
        subject = "Pemberitahuan Perubahan Email Akun - Mohef Absensi"
        body = (
            f"Halo {user.full_name},\n\n"
            f"Email akun Anda telah diperbarui oleh Admin dari {old_email} menjadi {user.email}.\n"
            f"Alasan: {reason}"
        )
        await send_email(old_email, subject, body)
        await send_email(user.email, subject, body)

    return UserResponse.model_validate(user)


async def deactivate_user(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UserDeactivateRequest,
) -> UserResponse:
    user = await _get_company_user_or_404(db, company_id, user_id)
    if user.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tidak dapat menonaktifkan akun sendiri",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Akun karyawan sudah berstatus nonaktif",
        )

    now = utc_now()
    reason = payload.reason.strip() if payload.reason else None

    user.is_active = False
    user.deactivated_at = now

    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    future_schedules = list(
        (
            await db.execute(
                select(Schedule).where(
                    Schedule.company_id == company_id,
                    Schedule.user_id == user.id,
                    Schedule.status == "scheduled",
                    Schedule.start_at > now,
                )
            )
        )
        .scalars()
        .all()
    )
    for schedule in future_schedules:
        old_status = schedule.status
        schedule.status = "cancelled"
        db.add(
            ScheduleHistory(
                schedule_id=schedule.id,
                change_source="user_deactivation",
                old_data={"status": old_status},
                new_data={"status": "cancelled"},
                changed_by=actor.id,
                reason=reason,
            )
        )

    await db.execute(
        update(AttendanceCorrection)
        .where(
            AttendanceCorrection.company_id == company_id,
            AttendanceCorrection.user_id == user.id,
            AttendanceCorrection.status == "pending",
        )
        .values(status="cancelled")
    )
    await db.execute(
        update(ShiftSwap)
        .where(
            ShiftSwap.company_id == company_id,
            or_(
                ShiftSwap.requester_id == user.id,
                ShiftSwap.target_user_id == user.id,
            ),
            ShiftSwap.status.in_(["pending_peer", "pending_spv"]),
        )
        .values(status="cancelled")
    )

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="user.deactivated",
        entity_type="user",
        entity_id=user.id,
        old_values={"is_active": True, "deactivated_at": None},
        new_values={
            "is_active": False,
            "deactivated_at": now,
            "cancelled_schedules_count": len(future_schedules),
        },
        reason=reason,
    )
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)


async def admin_reset_user_password(
    db: AsyncSession,
    actor: User,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: AdminResetPasswordRequest,
) -> MessageResponse:
    user = await _get_company_user_or_404(db, company_id, user_id)
    now = utc_now()
    reason = payload.reason.strip() if payload.reason else None
    old_must_change = user.must_change_password

    user.password_hash = hash_password(payload.temporary_password)
    user.must_change_password = True

    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    await record_audit_log(
        db,
        company_id=company_id,
        actor_id=actor.id,
        action="user.password_reset_by_admin",
        entity_type="user",
        entity_id=user.id,
        old_values={"must_change_password": old_must_change},
        new_values={"must_change_password": True, "sessions_revoked": True},
        reason=reason,
    )
    await db.commit()

    await send_email(
        user.email,
        "Reset Password oleh Admin - Mohef Absensi",
        (
            f"Halo {user.full_name},\n\n"
            f"Password akun Anda telah direset sementara oleh Admin perusahaan.\n"
            f"Silakan masuk menggunakan password sementara dari Admin dan segera ganti password Anda.\n"
            + (f"Alasan: {reason}" if reason else "")
        ),
    )

    return MessageResponse(
        message="Password sementara berhasil ditetapkan dan sesi lama telah dicabut"
    )
