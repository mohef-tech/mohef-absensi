from __future__ import annotations

from datetime import date, datetime
from typing import Any
import uuid

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import (
    Base,
    CreatedAtMixin,
    UUIDPrimaryKeyMixin,
    UUIDTimestampMixin,
)


class Schedule(UUIDTimestampMixin, Base):
    __tablename__ = "schedules"
    __table_args__ = (
        # Maksimal 1 shift aktif per karyawan per tanggal kerja (PRD 4.2)
        Index(
            "uq_schedules_active_user_work_date",
            "company_id",
            "user_id",
            "work_date",
            unique=True,
            postgresql_where=text("status = 'scheduled'"),
        ),
        CheckConstraint("end_at > start_at", name="time_order"),
        CheckConstraint("status IN ('scheduled', 'cancelled')", name="status"),
        Index("ix_schedules_company_work_date", "company_id", "work_date"),
        Index("ix_schedules_company_team_date", "company_id", "team_id", "work_date"),
        # Mendukung pengecekan bentrok lintas hari pada pengajuan tukar shift
        Index("ix_schedules_user_window", "user_id", "start_at", "end_at"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Snapshot tim dan lokasi saat jadwal dibuat/diperbarui (PRD 4.2 & 4.6)
    team_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="scheduled",
        server_default=text("'scheduled'"),
    )

    histories: Mapped[list[ScheduleHistory]] = relationship(
        back_populates="schedule",
        cascade="all, delete-orphan",
    )


class ScheduleHistory(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Riwayat perubahan jadwal kerja secara append-only."""

    __tablename__ = "schedule_histories"
    __table_args__ = (
        Index(
            "ix_schedule_histories_schedule_created",
            "schedule_id",
            desc("created_at"),
        ),
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="CASCADE"),
        nullable=False,
    )
    change_source: Mapped[str] = mapped_column(String(32), nullable=False)
    old_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    new_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    schedule: Mapped[Schedule] = relationship(back_populates="histories")
