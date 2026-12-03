from datetime import date
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles, require_super_admin
from app.modules.company import service
from app.modules.company.models import User
from app.modules.company.schemas import (
    AdminResetPasswordRequest,
    CompanySettingsResponse,
    CompanySettingsUpdateRequest,
    HolidayCreateRequest,
    HolidayResponse,
    HolidayUpdateRequest,
    LocationCreateRequest,
    LocationResponse,
    LocationUpdateRequest,
    MessageResponse,
    TeamCreateRequest,
    TeamResponse,
    TeamSupervisorAssignRequest,
    TeamUpdateRequest,
    TenantCreateRequest,
    TenantCreateResponse,
    TenantResponse,
    TenantStatusUpdateRequest,
    UserCreateRequest,
    UserDeactivateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.shared.pagination import PaginatedResponse, PaginationParams, get_pagination_params

super_admin_router = APIRouter(
    prefix="/api/v1/super-admin",
    tags=["Super Admin"],
)
company_router = APIRouter(
    prefix="/api/v1/company",
    tags=["Company"],
)


@super_admin_router.post(
    "/tenants",
    response_model=TenantCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_tenant(
    payload: TenantCreateRequest,
    current_user: Annotated[User, Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantCreateResponse:
    return await service.create_tenant(db, current_user, payload)


@super_admin_router.get(
    "/tenants",
    response_model=PaginatedResponse[TenantResponse],
)
async def list_tenants(
    _current_user: Annotated[User, Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> PaginatedResponse[TenantResponse]:
    return await service.list_tenants(
        db, pagination, search=search, is_active=is_active
    )


@super_admin_router.get(
    "/tenants/{tenant_id}",
    response_model=TenantResponse,
)
async def get_tenant(
    tenant_id: uuid.UUID,
    _current_user: Annotated[User, Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantResponse:
    return await service.get_tenant(db, tenant_id)


@super_admin_router.patch(
    "/tenants/{tenant_id}/status",
    response_model=TenantResponse,
)
async def update_tenant_status(
    tenant_id: uuid.UUID,
    payload: TenantStatusUpdateRequest,
    current_user: Annotated[User, Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantResponse:
    return await service.update_tenant_status(db, current_user, tenant_id, payload)


@company_router.get(
    "/settings",
    response_model=CompanySettingsResponse,
)
async def get_settings(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CompanySettingsResponse:
    return await service.get_company_settings(db, current_user.company_id)


@company_router.put(
    "/settings",
    response_model=CompanySettingsResponse,
)
@company_router.patch(
    "/settings",
    response_model=CompanySettingsResponse,
)
async def update_settings(
    payload: CompanySettingsUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CompanySettingsResponse:
    return await service.update_company_settings(
        db, current_user, current_user.company_id, payload
    )


@company_router.get(
    "/locations",
    response_model=PaginatedResponse[LocationResponse],
)
async def list_locations(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    search: str | None = Query(default=None),
) -> PaginatedResponse[LocationResponse]:
    return await service.list_locations(
        db, current_user.company_id, pagination, search=search
    )


@company_router.post(
    "/locations",
    response_model=LocationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_location(
    payload: LocationCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LocationResponse:
    return await service.create_location(
        db, current_user, current_user.company_id, payload
    )


@company_router.get(
    "/locations/{location_id}",
    response_model=LocationResponse,
)
async def get_location(
    location_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LocationResponse:
    return await service.get_location(db, current_user.company_id, location_id)


@company_router.patch(
    "/locations/{location_id}",
    response_model=LocationResponse,
)
async def update_location(
    location_id: uuid.UUID,
    payload: LocationUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LocationResponse:
    return await service.update_location(
        db, current_user, current_user.company_id, location_id, payload
    )


@company_router.delete(
    "/locations/{location_id}",
    response_model=MessageResponse,
)
async def delete_location(
    location_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.delete_location(
        db, current_user, current_user.company_id, location_id
    )


@company_router.get(
    "/holidays",
    response_model=PaginatedResponse[HolidayResponse],
)
async def list_holidays(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    year: int | None = Query(default=None, ge=2000, le=2100),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
) -> PaginatedResponse[HolidayResponse]:
    return await service.list_holidays(
        db,
        current_user.company_id,
        pagination,
        year=year,
        start_date=start_date,
        end_date=end_date,
    )


@company_router.post(
    "/holidays",
    response_model=HolidayResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_holiday(
    payload: HolidayCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HolidayResponse:
    return await service.create_holiday(
        db, current_user, current_user.company_id, payload
    )


@company_router.get(
    "/holidays/{holiday_id}",
    response_model=HolidayResponse,
)
async def get_holiday(
    holiday_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HolidayResponse:
    return await service.get_holiday(db, current_user.company_id, holiday_id)


@company_router.patch(
    "/holidays/{holiday_id}",
    response_model=HolidayResponse,
)
async def update_holiday(
    holiday_id: uuid.UUID,
    payload: HolidayUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HolidayResponse:
    return await service.update_holiday(
        db, current_user, current_user.company_id, holiday_id, payload
    )


@company_router.delete(
    "/holidays/{holiday_id}",
    response_model=MessageResponse,
)
async def delete_holiday(
    holiday_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.delete_holiday(
        db, current_user, current_user.company_id, holiday_id
    )


@company_router.get(
    "/teams",
    response_model=PaginatedResponse[TeamResponse],
)
async def list_teams(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    search: str | None = Query(default=None),
) -> PaginatedResponse[TeamResponse]:
    return await service.list_teams(
        db, current_user.company_id, pagination, search=search
    )


@company_router.post(
    "/teams",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_team(
    payload: TeamCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeamResponse:
    return await service.create_team(
        db, current_user, current_user.company_id, payload
    )


@company_router.get(
    "/teams/{team_id}",
    response_model=TeamResponse,
)
async def get_team(
    team_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeamResponse:
    return await service.get_team(db, current_user.company_id, team_id)


@company_router.patch(
    "/teams/{team_id}",
    response_model=TeamResponse,
)
async def update_team(
    team_id: uuid.UUID,
    payload: TeamUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeamResponse:
    return await service.update_team(
        db, current_user, current_user.company_id, team_id, payload
    )


@company_router.delete(
    "/teams/{team_id}",
    response_model=MessageResponse,
)
async def delete_team(
    team_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.delete_team(
        db, current_user, current_user.company_id, team_id
    )


@company_router.post(
    "/teams/{team_id}/supervisors",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_team_supervisor(
    team_id: uuid.UUID,
    payload: TeamSupervisorAssignRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TeamResponse:
    return await service.assign_team_supervisor(
        db, current_user, current_user.company_id, team_id, payload
    )


@company_router.delete(
    "/teams/{team_id}/supervisors/{user_id}",
    response_model=MessageResponse,
)
async def unassign_team_supervisor(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.unassign_team_supervisor(
        db, current_user, current_user.company_id, team_id, user_id
    )


@company_router.get(
    "/users",
    response_model=PaginatedResponse[UserResponse],
)
async def list_users(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    search: str | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    role: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> PaginatedResponse[UserResponse]:
    return await service.list_users(
        db,
        current_user.company_id,
        pagination,
        search=search,
        team_id=team_id,
        role=role,
        is_active=is_active,
    )


@company_router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    payload: UserCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    return await service.create_user(
        db, current_user, current_user.company_id, payload
    )


@company_router.get(
    "/users/{user_id}",
    response_model=UserResponse,
)
async def get_user(
    user_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    return await service.get_user(db, current_user.company_id, user_id)


@company_router.patch(
    "/users/{user_id}",
    response_model=UserResponse,
)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    return await service.update_user(
        db, current_user, current_user.company_id, user_id, payload
    )


@company_router.post(
    "/users/{user_id}/deactivate",
    response_model=UserResponse,
)
async def deactivate_user(
    user_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: UserDeactivateRequest | None = None,
) -> UserResponse:
    return await service.deactivate_user(
        db,
        current_user,
        current_user.company_id,
        user_id,
        payload or UserDeactivateRequest(),
    )


@company_router.post(
    "/users/{user_id}/reset-password",
    response_model=MessageResponse,
)
async def reset_user_password(
    user_id: uuid.UUID,
    payload: AdminResetPasswordRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.admin_reset_user_password(
        db, current_user, current_user.company_id, user_id, payload
    )


router = APIRouter()
router.include_router(super_admin_router)
router.include_router(company_router)
