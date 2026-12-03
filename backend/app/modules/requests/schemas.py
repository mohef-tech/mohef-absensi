from datetime import date, datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CorrectionCreateRequest(BaseModel):
    work_date: date
    proposed_clock_in_at: datetime | None = None
    proposed_clock_out_at: datetime | None = None
    reason: str = Field(..., min_length=1, max_length=2000)
    attendance_record_id: uuid.UUID | None = None
    technical_evidence: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_proposed_times(self) -> "CorrectionCreateRequest":
        if self.proposed_clock_in_at is None and self.proposed_clock_out_at is None:
            raise ValueError(
                "Minimal salah satu dari proposed_clock_in_at atau proposed_clock_out_at wajib diisi"
            )
        if (
            self.proposed_clock_in_at is not None
            and self.proposed_clock_out_at is not None
        ):
            in_cmp = self.proposed_clock_in_at
            out_cmp = self.proposed_clock_out_at
            if (in_cmp.tzinfo is None) == (out_cmp.tzinfo is None):
                if out_cmp <= in_cmp:
                    raise ValueError(
                        "proposed_clock_out_at harus lebih besar dari proposed_clock_in_at"
                    )
        return self


class CorrectionReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_note: str | None = Field(default=None, max_length=1000)


class CorrectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    user_full_name: str | None = None
    user_employee_code: str | None = None
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    attendance_record_id: uuid.UUID | None = None
    work_date: date
    proposed_clock_in_at: datetime | None = None
    proposed_clock_out_at: datetime | None = None
    reason: str
    technical_evidence: dict[str, Any] | None = None
    status: str
    reviewed_by: uuid.UUID | None = None
    reviewed_by_name: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    created_at: datetime
    updated_at: datetime


class LeaveCreateRequest(BaseModel):
    user_id: uuid.UUID
    work_date: date
    leave_type: Literal["permission", "sick", "annual_leave"]
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("leave_type", mode="before")
    @classmethod
    def normalize_leave_type(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip().lower()
            aliases = {
                "permit": "permission",
                "leave": "annual_leave",
            }
            return aliases.get(normalized, normalized)
        return value


class LeaveResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID
    user_full_name: str | None = None
    user_employee_code: str | None = None
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    work_date: date
    leave_type: str
    note: str | None = None
    recorded_by: uuid.UUID
    recorded_by_name: str | None = None
    created_at: datetime
    updated_at: datetime


class ShiftSwapCreateRequest(BaseModel):
    target_user_id: uuid.UUID
    work_date: date
    reason: str = Field(..., min_length=1, max_length=2000)


class ShiftSwapPeerRespondRequest(BaseModel):
    decision: Literal["accepted", "rejected"]


class ShiftSwapReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_note: str | None = Field(default=None, max_length=1000)


class ShiftSwapScheduleSummary(BaseModel):
    schedule_id: uuid.UUID
    location_id: uuid.UUID
    location_name: str | None = None
    start_at: datetime
    end_at: datetime
    status: str


class ShiftSwapResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    requester_id: uuid.UUID
    requester_full_name: str | None = None
    requester_employee_code: str | None = None
    target_user_id: uuid.UUID
    target_user_full_name: str | None = None
    target_user_employee_code: str | None = None
    team_id: uuid.UUID | None = None
    team_name: str | None = None
    work_date: date
    requester_schedule_id: uuid.UUID
    target_schedule_id: uuid.UUID
    requester_schedule: ShiftSwapScheduleSummary | None = None
    target_schedule: ShiftSwapScheduleSummary | None = None
    reason: str
    status: str
    peer_responded_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_by_name: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    message: str
