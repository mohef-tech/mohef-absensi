from datetime import date
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles
from app.modules.company.models import User
from app.modules.schedules import service
from app.modules.schedules.schemas import (
    MessageResponse,
    ScheduleCreateRequest,
    ScheduleHistoryResponse,
    ScheduleResponse,
    ScheduleUpdateRequest,
)
from app.shared.pagination import (
    PaginatedResponse,
    PaginationParams,
    get_pagination_params,
)

router = APIRouter(prefix="/api/v1/schedules", tags=["Schedules"])


@router.get(
    "/",
    response_model=PaginatedResponse[ScheduleResponse],
)
async def list_schedules(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
    schedule_status: str | None = Query(default=None, alias="status"),
) -> PaginatedResponse[ScheduleResponse]:
    return await service.list_schedules(
        db,
        current_user,
        current_user.company_id,
        pagination,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
        status_filter=schedule_status,
    )


@router.post(
    "/",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_schedule(
    payload: ScheduleCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ScheduleResponse:
    return await service.create_schedule(
        db, current_user, current_user.company_id, payload
    )


@router.patch(
    "/{schedule_id}",
    response_model=ScheduleResponse,
)
async def update_schedule(
    schedule_id: uuid.UUID,
    payload: ScheduleUpdateRequest,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ScheduleResponse:
    return await service.update_schedule(
        db, current_user, current_user.company_id, schedule_id, payload
    )


@router.delete(
    "/{schedule_id}",
    response_model=MessageResponse,
)
async def delete_schedule(
    schedule_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    reason: str | None = Query(default=None, max_length=500),
) -> MessageResponse:
    return await service.delete_schedule(
        db, current_user, current_user.company_id, schedule_id, reason=reason
    )


@router.get(
    "/{schedule_id}/histories",
    response_model=list[ScheduleHistoryResponse],
)
async def list_schedule_histories(
    schedule_id: uuid.UUID,
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ScheduleHistoryResponse]:
    return await service.list_schedule_histories(
        db, current_user, current_user.company_id, schedule_id
    )
