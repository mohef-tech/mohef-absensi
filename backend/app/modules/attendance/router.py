from datetime import date
from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles
from app.modules.attendance import service
from app.modules.attendance.schemas import (
    AttendanceRecordResponse,
    AttendanceReviewRequest,
    PeriodLockCreateRequest,
    PeriodLockResponse,
    PeriodLockUnlockRequest,
    RecapResponse,
)
from app.modules.company.models import User
from app.shared.pagination import (
    PaginatedResponse,
    PaginationParams,
    get_pagination_params,
)

attendance_router = APIRouter(prefix="/api/v1/attendance", tags=["Attendance"])
recaps_router = APIRouter(prefix="/api/v1/recaps", tags=["Recaps"])


@attendance_router.post(
    "/clock-in",
    response_model=AttendanceRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def clock_in(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: str = Form(..., min_length=1, max_length=128),
    latitude: float | None = Form(default=None, ge=-90.0, le=90.0),
    longitude: float | None = Form(default=None, ge=-180.0, le=180.0),
    accuracy_meters: float | None = Form(default=None, ge=0.0),
    selfie: UploadFile | None = File(default=None),
    selfie_key: str | None = Form(default=None, max_length=512),
) -> AttendanceRecordResponse:
    return await service.clock_in(
        db,
        current_user,
        current_user.company_id,
        latitude=latitude,
        longitude=longitude,
        accuracy_meters=accuracy_meters,
        idempotency_key=idempotency_key,
        selfie=selfie,
        selfie_key=selfie_key,
    )


@attendance_router.post(
    "/clock-out",
    response_model=AttendanceRecordResponse,
)
async def clock_out(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: str = Form(..., min_length=1, max_length=128),
    latitude: float | None = Form(default=None, ge=-90.0, le=90.0),
    longitude: float | None = Form(default=None, ge=-180.0, le=180.0),
    accuracy_meters: float | None = Form(default=None, ge=0.0),
    selfie: UploadFile | None = File(default=None),
    selfie_key: str | None = Form(default=None, max_length=512),
) -> AttendanceRecordResponse:
    return await service.clock_out(
        db,
        current_user,
        current_user.company_id,
        latitude=latitude,
        longitude=longitude,
        accuracy_meters=accuracy_meters,
        idempotency_key=idempotency_key,
        selfie=selfie,
        selfie_key=selfie_key,
    )


@attendance_router.get(
    "/me",
    response_model=PaginatedResponse[AttendanceRecordResponse],
)
async def list_my_attendance(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    attendance_status: str | None = Query(default=None, alias="status"),
    verification_status: str | None = Query(default=None),
) -> PaginatedResponse[AttendanceRecordResponse]:
    return await service.list_my_attendance(
        db,
        current_user,
        current_user.company_id,
        pagination,
        start_date=start_date,
        end_date=end_date,
        status_filter=attendance_status,
        verification_status=verification_status,
    )


@attendance_router.get(
    "/pending-reviews",
    response_model=PaginatedResponse[AttendanceRecordResponse],
)
async def list_pending_reviews(
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
) -> PaginatedResponse[AttendanceRecordResponse]:
    return await service.list_pending_reviews(
        db,
        current_user,
        current_user.company_id,
        pagination,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
    )


@attendance_router.post(
    "/{record_id}/review",
    response_model=AttendanceRecordResponse,
)
async def review_attendance_record(
    record_id: uuid.UUID,
    payload: AttendanceReviewRequest,
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AttendanceRecordResponse:
    return await service.review_attendance_record(
        db,
        current_user,
        current_user.company_id,
        record_id,
        payload,
    )


@attendance_router.get(
    "/",
    response_model=PaginatedResponse[AttendanceRecordResponse],
)
async def list_attendance(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
    attendance_status: str | None = Query(default=None, alias="status"),
    verification_status: str | None = Query(default=None),
) -> PaginatedResponse[AttendanceRecordResponse]:
    return await service.list_attendance(
        db,
        current_user,
        current_user.company_id,
        pagination,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
        status_filter=attendance_status,
        verification_status=verification_status,
    )


@recaps_router.get(
    "/",
    response_model=RecapResponse,
)
async def get_recap(
    current_user: Annotated[
        User, Depends(require_roles("admin", "supervisor", "employee"))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    start_date: date = Query(...),
    end_date: date = Query(...),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
) -> RecapResponse:
    return await service.get_recap(
        db,
        current_user,
        current_user.company_id,
        start_date=start_date,
        end_date=end_date,
        team_id=team_id,
        user_id=user_id,
    )


@recaps_router.get(
    "/locks",
    response_model=PaginatedResponse[PeriodLockResponse],
)
async def list_period_locks(
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    is_locked: bool | None = Query(default=None),
) -> PaginatedResponse[PeriodLockResponse]:
    return await service.list_period_locks(
        db,
        current_user.company_id,
        pagination,
        is_locked=is_locked,
    )


@recaps_router.post(
    "/locks",
    response_model=PeriodLockResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_period_lock(
    payload: PeriodLockCreateRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PeriodLockResponse:
    return await service.create_period_lock(
        db,
        current_user,
        current_user.company_id,
        payload,
    )


@recaps_router.post(
    "/locks/{lock_id}/unlock",
    response_model=PeriodLockResponse,
)
async def unlock_period_lock(
    lock_id: uuid.UUID,
    payload: PeriodLockUnlockRequest,
    current_user: Annotated[User, Depends(require_roles("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PeriodLockResponse:
    return await service.unlock_period_lock(
        db,
        current_user,
        current_user.company_id,
        lock_id,
        payload,
    )


@recaps_router.get("/export")
async def export_recap(
    current_user: Annotated[User, Depends(require_roles("admin", "supervisor"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start_date: date = Query(...),
    end_date: date = Query(...),
    export_format: Literal["xlsx", "csv"] = Query(default="xlsx", alias="format"),
    team_id: uuid.UUID | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
) -> Response:
    content, media_type, filename = await service.export_recap(
        db,
        current_user,
        current_user.company_id,
        start_date=start_date,
        end_date=end_date,
        export_format=export_format,
        team_id=team_id,
        user_id=user_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


router = APIRouter()
router.include_router(attendance_router)
router.include_router(recaps_router)
