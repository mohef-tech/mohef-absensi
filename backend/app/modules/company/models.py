from __future__ import annotations

from datetime import date, datetime
from typing import Any
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, CreatedAtMixin, UUIDTimestampMixin

DEFAULT_COMPANY_SETTINGS: dict[str, Any] = {
    "require_selfie": False,
    "grace_late_mins": 0,
    "grace_early_mins": 0,
    "clock_in_before_mins": 60,
    "clock_out_after_mins": 240,
    "correction_deadline_days": 7,
    "selfie_retention_months": 6,
}

_DEFAULT_COMPANY_SETTINGS_SQL = (
    '\'{"require_selfie": false, "grace_late_mins": 0, "grace_early_mins": 0, '
    '"clock_in_before_mins": 60, "clock_out_after_mins": 240, '
    '"correction_deadline_days": 7, "selfie_retention_months": 6}\'::jsonb'
)


class Company(UUIDTimestampMixin, Base):
    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: dict(DEFAULT_COMPANY_SETTINGS),
        server_default=text(_DEFAULT_COMPANY_SETTINGS_SQL),
    )

    teams: Mapped[list[Team]] = relationship(back_populates="company")
    locations: Mapped[list[Location]] = relationship(back_populates="company")
    users: Mapped[list[User]] = relationship(back_populates="company")
    holidays: Mapped[list[CompanyHoliday]] = relationship(back_populates="company")


class Team(UUIDTimestampMixin, Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_teams_company_name"),
        Index("ix_teams_company_id", "company_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)

    company: Mapped[Company] = relationship(back_populates="teams")
    members: Mapped[list[User]] = relationship(
        back_populates="team",
        foreign_keys="User.team_id",
    )
    supervisor_links: Mapped[list[TeamSupervisor]] = relationship(
        back_populates="team",
        cascade="all, delete-orphan",
    )


class Location(UUIDTimestampMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_locations_company_name"),
        CheckConstraint(
            "latitude >= -90 AND latitude <= 90", name="latitude_range"
        ),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name="longitude_range"
        ),
        CheckConstraint("radius_meters > 0", name="radius_positive"),
        CheckConstraint(
            "max_gps_accuracy_meters > 0", name="gps_accuracy_positive"
        ),
        Index("ix_locations_company_id", "company_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    latitude: Mapped[float] = mapped_column(Float(53), nullable=False)
    longitude: Mapped[float] = mapped_column(Float(53), nullable=False)
    radius_meters: Mapped[int] = mapped_column(Integer, nullable=False)
    max_gps_accuracy_meters: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default=text("100")
    )
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Jakarta",
        server_default=text("'Asia/Jakarta'"),
    )

    company: Mapped[Company] = relationship(back_populates="locations")


class User(UUIDTimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("company_id", "email", name="uq_users_company_email"),
        UniqueConstraint(
            "company_id", "employee_code", name="uq_users_company_employee_code"
        ),
        # Mencegah duplikasi email Super Admin karena PostgreSQL memperlakukan NULL sebagai unik terpisah
        Index(
            "uq_users_super_admin_email",
            "email",
            unique=True,
            postgresql_where=text("company_id IS NULL"),
        ),
        CheckConstraint(
            "(is_super_admin = true AND company_id IS NULL) OR "
            "(is_super_admin = false AND company_id IS NOT NULL)",
            name="super_admin_company",
        ),
        Index("ix_users_company_team", "company_id", "team_id"),
        Index("ix_users_company_active", "company_id", "is_active"),
    )

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=True,
    )
    employee_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="SET NULL"),
        nullable=True,
    )
    default_location_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("locations.id", ondelete="SET NULL"),
        nullable=True,
    )
    roles: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["employee"],
        server_default=text('\'["employee"]\'::jsonb'),
    )
    is_super_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    company: Mapped[Company | None] = relationship(back_populates="users")
    team: Mapped[Team | None] = relationship(
        back_populates="members",
        foreign_keys=[team_id],
    )
    default_location: Mapped[Location | None] = relationship(
        foreign_keys=[default_location_id]
    )
    supervised_team_links: Mapped[list[TeamSupervisor]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class TeamSupervisor(CreatedAtMixin, Base):
    __tablename__ = "team_supervisors"
    __table_args__ = (Index("ix_team_supervisors_user_id", "user_id"),)

    team_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    team: Mapped[Team] = relationship(back_populates="supervisor_links")
    user: Mapped[User] = relationship(back_populates="supervised_team_links")


class CompanyHoliday(UUIDTimestampMixin, Base):
    __tablename__ = "company_holidays"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "holiday_date", name="uq_company_holidays_company_date"
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    company: Mapped[Company] = relationship(back_populates="holidays")
