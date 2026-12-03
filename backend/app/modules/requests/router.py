from datetime import date
from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles
from app.modules.company.models import User
from app.modules.requests import service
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
)
from app.shared.pagination import (
    PaginatedResponse,
    PaginationParams,
    get_pagination_params,
)

router = APIRouter(prefix="/api/v1/requests", tags=["Requests"])


@router.post(
    "/corrections",
    response_model=CorrectionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_correction(
    payload: CorrectionCreateRequest,
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CorrectionResponse:
    return await service.create_correction(
        db, current_user, current_user.company_id, payload
    )


@router.get(
    "/corrections",
    response_model=PaginatedResponse[CorrectionResponse],
)
async def list_corrections(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    correction_status: Literal["pending", "approved", "rejected", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
) -> PaginatedResponse[CorrectionResponse]:
    return await service.list_corrections(
        db,
        current_user,
        current_user.company_id,
        pagination,
        status_filter=correction_status,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
    )


@router.post(
    "/corrections/{correction_id}/review",
    response_model=CorrectionResponse,
)
async def review_correction(
    correction_id: uuid.UUID,
    payload: CorrectionReviewRequest,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CorrectionResponse:
    return await service.review_correction(
        db, current_user, current_user.company_id, correction_id, payload
    )


@router.post(
    "/leaves",
    response_model=LeaveResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_leave(
    payload: LeaveCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LeaveResponse:
    return await service.create_leave(
        db, current_user, current_user.company_id, payload
    )


@router.get(
    "/leaves",
    response_model=PaginatedResponse[LeaveResponse],
)
async def list_leaves(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    user_id: uuid.UUID | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    leave_type: Literal["permission", "sick", "annual_leave"] | None = Query(
        default=None
    ),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
) -> PaginatedResponse[LeaveResponse]:
    return await service.list_leaves(
        db,
        current_user.company_id,
        pagination,
        user_id=user_id,
        team_id=team_id,
        leave_type=leave_type,
        start_date=start_date,
        end_date=end_date,
    )


@router.delete(
    "/leaves/{leave_id}",
    response_model=MessageResponse,
)
async def delete_leave(
    leave_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    return await service.delete_leave(
        db, current_user, current_user.company_id, leave_id
    )


@router.post(
    "/shift-swaps",
    response_model=ShiftSwapResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_shift_swap(
    payload: ShiftSwapCreateRequest,
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ShiftSwapResponse:
    return await service.create_shift_swap(
        db, current_user, current_user.company_id, payload
    )


@router.get(
    "/shift-swaps",
    response_model=PaginatedResponse[ShiftSwapResponse],
)
async def list_shift_swaps(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    swap_status: Literal[
        "pending_peer",
        "pending_spv",
        "approved",
        "rejected_by_peer",
        "rejected_by_spv",
        "cancelled",
        "expired",
    ]
    | None = Query(default=None, alias="status"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
) -> PaginatedResponse[ShiftSwapResponse]:
    return await service.list_shift_swaps(
        db,
        current_user,
        current_user.company_id,
        pagination,
        status_filter=swap_status,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
    )


@router.post(
    "/shift-swaps/{swap_id}/peer-respond",
    response_model=ShiftSwapResponse,
)
async def peer_respond_shift_swap(
    swap_id: uuid.UUID,
    payload: ShiftSwapPeerRespondRequest,
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ShiftSwapResponse:
    return await service.peer_respond_shift_swap(
        db, current_user, current_user.company_id, swap_id, payload
    )


@router.post(
    "/shift-swaps/{swap_id}/review",
    response_model=ShiftSwapResponse,
)
async def review_shift_swap(
    swap_id: uuid.UUID,
    payload: ShiftSwapReviewRequest,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ShiftSwapResponse:
    return await service.review_shift_swap(
        db, current_user, current_user.company_id, swap_id, payload
    )
