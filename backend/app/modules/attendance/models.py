from __future__ import annotations

from datetime import date, datetime
from typing import Any
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint, JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UUIDTimestampMixin


class AttendanceRecord(UUIDTimestampMixin, Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "idempotency_key",
            name="uq_attendance_company_idempotency",
        ),
        # Satu catatan absensi aktif per karyawan per tanggal kerja; data ditolak tetap tersimpan untuk audit
        Index(
            "uq_attendance_active_user_work_date",
            "company_id",
            "user_id",
            "work_date",
            unique=True,
            postgresql_where=text("status != 'invalid_rejected'"),
        ),
        CheckConstraint(
            "clock_out_at IS NULL OR clock_in_at IS NULL OR clock_out_at >= clock_in_at",
            name="clock_order",
        ),
        CheckConstraint(
            "late_minutes >= 0 AND early_leave_minutes >= 0",
            name="non_negative_minutes",
        ),
        # Proteksi Anti Self-Approval di level database (PRD 2.2)
        CheckConstraint(
            "reviewed_by IS NULL OR reviewed_by != user_id",
            name="no_self_review",
        ),
        CheckConstraint(
            "status IN ('present', 'late', 'early_leave', 'late_and_early_leave', "
            "'incomplete', 'absent', 'invalid_rejected')",
            name="status",
        ),
        CheckConstraint(
            "verification_status IN ('location_verified', 'needs_spv_review', "
            "'manually_approved', 'rejected')",
            name="verification_status",
        ),
        Index("ix_attendance_company_work_date", "company_id", "work_date"),
        Index(
            "ix_attendance_company_team_date", "company_id", "team_id", "work_date"
        ),
        Index(
            "ix_attendance_needs_review",
            "company_id",
            "work_date",
            postgresql_where=text("verification_status = 'needs_spv_review'"),
        ),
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
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Snapshot tim dan lokasi saat absen dicatat (PRD 4.6)
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("teams.id", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("locations.id", ondelete="SET NULL"),
        nullable=True,
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    clock_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    clock_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    clock_in_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    clock_out_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    review_flags: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    late_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    early_leave_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)


class PeriodLock(UUIDTimestampMixin, Base):
    __tablename__ = "period_locks"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="date_order"),
        CheckConstraint(
            "is_locked = true OR (unlocked_by IS NOT NULL AND unlocked_at IS NOT NULL "
            "AND unlock_reason IS NOT NULL)",
            name="unlock_audit",
        ),
        # Mencegah dua periode terkunci saling tumpang tindih pada tenant yang sama (butuh ekstensi btree_gist)
        ExcludeConstraint(
            ("company_id", "="),
            (literal_column("daterange(start_date, end_date, '[]')"), "&&"),
            name="excl_period_locks_no_overlap",
            using="gist",
            where=text("is_locked = true"),
        ),
        Index(
            "ix_period_locks_company_locked",
            "company_id",
            "is_locked",
            "start_date",
            "end_date",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    locked_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    locked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    unlocked_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    unlocked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    unlock_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
