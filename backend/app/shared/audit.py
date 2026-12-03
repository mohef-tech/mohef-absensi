from datetime import date, datetime
from typing import Any
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.models import AuditLog


def _serialize_json_value(value: Any) -> Any:
    if isinstance(value, (uuid.UUID, date, datetime)):
        return value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    if isinstance(value, dict):
        return {str(k): _serialize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_serialize_json_value(item) for item in value]
    return value


async def record_audit_log(
    db: AsyncSession,
    *,
    company_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        company_id=company_id,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=_serialize_json_value(old_values) if old_values is not None else None,
        new_values=_serialize_json_value(new_values) if new_values is not None else None,
        reason=reason,
    )
    db.add(entry)
    await db.flush()
    return entry
