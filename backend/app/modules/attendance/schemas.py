from datetime import date, datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class AttendanceRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    user_full_name: str | None = None
    user_employee_code: str | None = None
    schedule_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    location_id: uuid.UUID | None = None
    location_name: str | None = None
    work_date: date
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    clock_in_meta: dict[str, Any] | None = None
    clock_out_meta: dict[str, Any] | None = None
    clock_in_selfie_url: str | None = None
    clock_out_selfie_url: str | None = None
    status: str
    verification_status: str
    review_flags: list[str]
    late_minutes: int
    early_leave_minutes: int
    gross_work_minutes: int | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_by_name: str | None = None
    review_note: str | None = None
    created_at: datetime
    updated_at: datetime


class AttendanceReviewRequest(BaseModel):
    decision: Literal["verified", "invalid_rejected"]
    review_note: str | None = Field(default=None, max_length=1000)


class RecapDailyItem(BaseModel):
    work_date: date
    user_id: uuid.UUID
    employee_code: str | None = None
    full_name: str
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    location_id: uuid.UUID | None = None
    location_name: str | None = None
    location_timezone: str | None = None
    schedule_id: uuid.UUID | None = None
    scheduled_start_at: datetime | None = None
    scheduled_end_at: datetime | None = None
    attendance_record_id: uuid.UUID | None = None
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    gross_work_minutes: int | None = None
    late_minutes: int = 0
    early_leave_minutes: int = 0
    attendance_status: str
    verification_status: str | None = None
    leave_type: str | None = None
    had_partial_clock_in: bool = False
    is_holiday: bool = False
    holiday_name: str | None = None
    special_note: str | None = None


class RecapEmployeeSummary(BaseModel):
    user_id: uuid.UUID
    employee_code: str | None = None
    full_name: str
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    total_scheduled_days: int = 0
    total_present_days: int = 0
    total_late_days: int = 0
    total_early_leave_days: int = 0
    total_late_minutes: int = 0
    total_early_leave_minutes: int = 0
    total_sick_days: int = 0
    total_permission_days: int = 0
    total_annual_leave_days: int = 0
    total_incomplete_days: int = 0
    total_absent_days: int = 0
    total_rejected_days: int = 0
    total_holiday_days: int = 0
    total_gross_work_minutes: int = 0


class RecapResponse(BaseModel):
    start_date: date
    end_date: date
    summaries: list[RecapEmployeeSummary]
    daily_details: list[RecapDailyItem]


class PeriodLockCreateRequest(BaseModel):
    start_date: date
    end_date: date


class PeriodLockUnlockRequest(BaseModel):
    unlock_reason: str = Field(min_length=3, max_length=1000)


class PeriodLockResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    start_date: date
    end_date: date
    is_locked: bool
    locked_by: uuid.UUID
    locked_by_name: str | None = None
    locked_at: datetime
    unlocked_by: uuid.UUID | None = None
    unlocked_by_name: str | None = None
    unlocked_at: datetime | None = None
    unlock_reason: str | None = None
    created_at: datetime
    updated_at: datetime
