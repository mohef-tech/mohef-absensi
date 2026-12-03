from datetime import date, datetime, time
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ScheduleCreateRequest(BaseModel):
    user_id: uuid.UUID
    work_date: date
    start_time: time
    end_time: time
    location_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class ScheduleUpdateRequest(BaseModel):
    work_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    location_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    user_full_name: str | None = None
    user_employee_code: str | None = None
    team_id: uuid.UUID
    team_name: str | None = None
    location_id: uuid.UUID
    location_name: str | None = None
    location_timezone: str | None = None
    work_date: date
    start_at: datetime
    end_at: datetime
    local_start_time: str
    local_end_time: str
    is_overnight: bool
    status: str
    created_at: datetime
    updated_at: datetime


class ScheduleHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    schedule_id: uuid.UUID
    change_source: str
    old_data: dict[str, Any] | None
    new_data: dict[str, Any]
    changed_by: uuid.UUID | None
    changed_by_name: str | None = None
    reason: str | None
    created_at: datetime


class MessageResponse(BaseModel):
    message: str
