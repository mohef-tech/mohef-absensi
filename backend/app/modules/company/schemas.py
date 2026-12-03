from datetime import date, datetime
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.timezone import is_valid_timezone


class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    admin_full_name: str = Field(min_length=1, max_length=255)
    admin_email: EmailStr
    admin_password: str = Field(min_length=8, max_length=128)
    admin_employee_code: str | None = Field(default=None, max_length=64)


class TenantStatusUpdateRequest(BaseModel):
    is_active: bool
    reason: str | None = Field(default=None, max_length=500)


class TenantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool
    settings: dict
    created_at: datetime
    updated_at: datetime


class TenantAdminSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    employee_code: str | None
    email: str
    full_name: str
    roles: list[str]
    must_change_password: bool
    is_active: bool


class TenantCreateResponse(BaseModel):
    tenant: TenantResponse
    admin_user: TenantAdminSummary


class CompanySettingsSchema(BaseModel):
    require_selfie: bool = False
    grace_late_mins: int = Field(default=0, ge=0, le=120)
    grace_early_mins: int = Field(default=0, ge=0, le=120)
    clock_in_before_mins: int = Field(default=60, ge=15, le=180)
    clock_out_after_mins: int = Field(default=240, ge=60, le=360)
    correction_deadline_days: int = Field(default=7, ge=1, le=90)
    selfie_retention_months: int = Field(default=6, ge=1, le=60)


class CompanySettingsUpdateRequest(BaseModel):
    require_selfie: bool | None = None
    grace_late_mins: int | None = Field(default=None, ge=0, le=120)
    grace_early_mins: int | None = Field(default=None, ge=0, le=120)
    clock_in_before_mins: int | None = Field(default=None, ge=15, le=180)
    clock_out_after_mins: int | None = Field(default=None, ge=60, le=360)
    correction_deadline_days: int | None = Field(default=None, ge=1, le=90)
    selfie_retention_months: int | None = Field(default=None, ge=1, le=60)


class CompanySettingsResponse(BaseModel):
    company_id: uuid.UUID
    company_name: str
    settings: CompanySettingsSchema


class LocationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    radius_meters: int = Field(gt=0)
    max_gps_accuracy_meters: int = Field(default=100, gt=0)
    timezone: str = Field(default="Asia/Jakarta", max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if not is_valid_timezone(value):
            raise ValueError(f"Zona waktu tidak valid: {value}")
        return value


class LocationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    radius_meters: int | None = Field(default=None, gt=0)
    max_gps_accuracy_meters: int | None = Field(default=None, gt=0)
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None and not is_valid_timezone(value):
            raise ValueError(f"Zona waktu tidak valid: {value}")
        return value


class LocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    radius_meters: int
    max_gps_accuracy_meters: int
    timezone: str
    created_at: datetime
    updated_at: datetime


class HolidayCreateRequest(BaseModel):
    holiday_date: date
    name: str = Field(min_length=1, max_length=255)


class HolidayUpdateRequest(BaseModel):
    holiday_date: date | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)


class HolidayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    holiday_date: date
    name: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    message: str


ALLOWED_USER_ROLES = {"admin", "supervisor", "employee"}


class SupervisorSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    employee_code: str | None


class TeamCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)


class TeamUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)


class TeamSupervisorAssignRequest(BaseModel):
    user_id: uuid.UUID


class TeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    supervisors: list[SupervisorSummary] = []
    created_at: datetime
    updated_at: datetime


def _validate_roles_list(roles: list[str]) -> list[str]:
    cleaned: list[str] = []
    for role in roles:
        normalized = role.strip().lower()
        if normalized not in ALLOWED_USER_ROLES:
            raise ValueError(f"Peran tidak valid: {role}")
        if normalized not in cleaned:
            cleaned.append(normalized)
    if not cleaned:
        raise ValueError("Minimal satu peran harus dipilih")
    return cleaned


class UserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    employee_code: str | None = Field(default=None, max_length=64)
    team_id: uuid.UUID | None = None
    default_location_id: uuid.UUID | None = None
    roles: list[str] = Field(default_factory=lambda: ["employee"], min_length=1)

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str]) -> list[str]:
        return _validate_roles_list(value)


class UserUpdateRequest(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    employee_code: str | None = Field(default=None, max_length=64)
    team_id: uuid.UUID | None = None
    default_location_id: uuid.UUID | None = None
    roles: list[str] | None = None
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _validate_roles_list(value)


class UserDeactivateRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AdminResetPasswordRequest(BaseModel):
    temporary_password: str = Field(min_length=8, max_length=128)
    reason: str | None = Field(default=None, max_length=500)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    employee_code: str | None
    email: str
    full_name: str
    team_id: uuid.UUID | None
    default_location_id: uuid.UUID | None
    roles: list[str]
    must_change_password: bool
    is_active: bool
    deactivated_at: datetime | None
    created_at: datetime
    updated_at: datetime
