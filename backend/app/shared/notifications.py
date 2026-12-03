import asyncio
from datetime import datetime
import json
import logging
from typing import Annotated, Any
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.email import send_email
from app.core.security import get_current_user
from app.modules.company.models import User
from app.shared.models import Notification, PushSubscription
from app.shared.pagination import (
    PaginatedResponse,
    PaginationParams,
    get_pagination_params,
    paginate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID | None
    user_id: uuid.UUID
    type: str
    title: str
    body: str
    payload: dict[str, Any]
    is_read: bool
    created_at: datetime
    updated_at: datetime


class NotificationListResponse(PaginatedResponse[NotificationResponse]):
    unread_count: int


class NotificationReadAllResponse(BaseModel):
    updated_count: int
    message: str


class PushSubscriptionCreateRequest(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=2048)
    p256dh: str = Field(..., min_length=1, max_length=255)
    auth: str = Field(..., min_length=1, max_length=255)


class PushSubscriptionDeleteRequest(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=2048)


class PushSubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    endpoint: str
    p256dh: str
    auth: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    message: str


async def send_notification(
    db: AsyncSession,
    *,
    company_id: uuid.UUID | None,
    user_id: uuid.UUID,
    notification_type: str,
    title: str,
    body: str,
    payload: dict[str, Any] | None = None,
    send_email_fallback: bool = False,
    email_subject: str | None = None,
    email_body: str | None = None,
    commit: bool = True,
) -> Notification:
    notification = Notification(
        company_id=company_id,
        user_id=user_id,
        type=notification_type,
        title=title,
        body=body,
        payload=payload or {},
        is_read=False,
    )
    db.add(notification)
    await db.flush()

    if settings.VAPID_PRIVATE_KEY:
        subs = list(
            (
                await db.execute(
                    select(PushSubscription).where(PushSubscription.user_id == user_id)
                )
            )
            .scalars()
            .all()
        )
        if subs:
            push_data = json.dumps(
                {
                    "notification_id": str(notification.id),
                    "type": notification_type,
                    "title": title,
                    "body": body,
                    "payload": payload or {},
                }
            )
            vapid_claims = {"sub": settings.VAPID_SUBJECT}
            stale_sub_ids: list[uuid.UUID] = []

            for sub in subs:
                subscription_info = {
                    "endpoint": sub.endpoint,
                    "keys": {
                        "p256dh": sub.p256dh,
                        "auth": sub.auth,
                    },
                }
                try:
                    await asyncio.to_thread(
                        webpush,
                        subscription_info=subscription_info,
                        data=push_data,
                        vapid_private_key=settings.VAPID_PRIVATE_KEY,
                        vapid_claims=vapid_claims,
                    )
                except WebPushException as exc:
                    if exc.status_code in (404, 410):
                        stale_sub_ids.append(sub.id)
                    else:
                        logger.warning(
                            "Web Push gagal untuk user %s endpoint %s: %s",
                            user_id,
                            sub.endpoint,
                            exc,
                        )
                except Exception as exc:
                    logger.warning(
                        "Error pengiriman Web Push untuk user %s: %s", user_id, exc
                    )

            if stale_sub_ids:
                await db.execute(
                    delete(PushSubscription).where(
                        PushSubscription.id.in_(stale_sub_ids)
                    )
                )
                await db.flush()

    if commit:
        await db.commit()
        await db.refresh(notification)

    if send_email_fallback:
        user_email = (
            await db.execute(
                select(User.email).where(User.id == user_id, User.is_active.is_(True))
            )
        ).scalar_one_or_none()
        if user_email:
            await send_email(
                user_email,
                email_subject or title,
                email_body or body,
            )

    return notification


@router.get("/", response_model=NotificationListResponse)
async def list_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends(get_pagination_params)],
    unread_only: bool = Query(default=False),
) -> NotificationListResponse:
    conditions = [Notification.user_id == current_user.id]
    if current_user.company_id is not None:
        conditions.append(Notification.company_id == current_user.company_id)

    stmt = select(Notification).where(*conditions)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc())

    items, total = await paginate(
        db, stmt, page=pagination.page, per_page=pagination.per_page
    )
    unread_count = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Notification)
                .where(*conditions, Notification.is_read.is_(False))
            )
        ).scalar_one()
    )

    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item) for item in items],
        total=total,
        page=pagination.page,
        per_page=pagination.per_page,
        unread_count=unread_count,
    )


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NotificationResponse:
    conditions = [
        Notification.id == notification_id,
        Notification.user_id == current_user.id,
    ]
    if current_user.company_id is not None:
        conditions.append(Notification.company_id == current_user.company_id)

    notification = (
        await db.execute(select(Notification).where(*conditions))
    ).scalar_one_or_none()
    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notifikasi tidak ditemukan",
        )

    if not notification.is_read:
        notification.is_read = True
        await db.commit()
        await db.refresh(notification)

    return NotificationResponse.model_validate(notification)


@router.post("/read-all", response_model=NotificationReadAllResponse)
async def mark_all_notifications_read(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NotificationReadAllResponse:
    conditions = [
        Notification.user_id == current_user.id,
        Notification.is_read.is_(False),
    ]
    if current_user.company_id is not None:
        conditions.append(Notification.company_id == current_user.company_id)

    result = await db.execute(
        update(Notification).where(*conditions).values(is_read=True)
    )
    await db.commit()

    return NotificationReadAllResponse(
        updated_count=int(result.rowcount or 0),
        message="Semua notifikasi telah ditandai dibaca",
    )


@router.post(
    "/push-subscriptions",
    response_model=PushSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_push_subscription(
    payload: PushSubscriptionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PushSubscriptionResponse:
    existing = (
        await db.execute(
            select(PushSubscription).where(
                PushSubscription.endpoint == payload.endpoint
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.user_id = current_user.id
        existing.p256dh = payload.p256dh
        existing.auth = payload.auth
        sub = existing
    else:
        sub = PushSubscription(
            user_id=current_user.id,
            endpoint=payload.endpoint,
            p256dh=payload.p256dh,
            auth=payload.auth,
        )
        db.add(sub)

    await db.commit()
    await db.refresh(sub)
    return PushSubscriptionResponse.model_validate(sub)


@router.delete("/push-subscriptions", response_model=MessageResponse)
async def delete_push_subscription(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    endpoint: str | None = Query(default=None, min_length=1, max_length=2048),
    payload: PushSubscriptionDeleteRequest | None = Body(default=None),
) -> MessageResponse:
    target_endpoint = endpoint or (payload.endpoint if payload is not None else None)
    if not target_endpoint:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Endpoint push subscription wajib diisi",
        )

    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == current_user.id,
            PushSubscription.endpoint == target_endpoint,
        )
    )
    if (result.rowcount or 0) == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Push subscription tidak ditemukan",
        )

    await db.commit()
    return MessageResponse(message="Push subscription berhasil dihapus")
