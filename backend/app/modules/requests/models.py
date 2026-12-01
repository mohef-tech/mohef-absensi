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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UUIDTimestampMixin


class AttendanceCorrection(UUIDTimestampMixin, Base):
    __tablename__ = "attendance_corrections"
    __table_args__ = (
        # Satu pengajuan pending per karyawan per tanggal kerja; pengajuan ulang setelah ditolak/batal diperbolehkan
        Index(
            "uq_corrections_pending_user_work_date",
            "company_id",
            "user_id",
            "work_date",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        CheckConstraint(
            "proposed_clock_in_at IS NOT NULL OR proposed_clock_out_at IS NOT NULL",
            name="has_proposal",
        ),
        CheckConstraint(
            "proposed_clock_in_at IS NULL OR proposed_clock_out_at IS NULL "
            "OR proposed_clock_out_at > proposed_clock_in_at",
            name="time_order",
        ),
        CheckConstraint(
            "reviewed_by IS NULL OR reviewed_by != user_id",
            name="no_self_review",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="status",
        ),
        Index(
            "ix_corrections_company_status_date",
            "company_id",
            "status",
            "work_date",
        ),
        Index("ix_corrections_user_date", "user_id", "work_date"),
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
    attendance_record_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("attendance_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    proposed_clock_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    proposed_clock_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    technical_evidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ShiftSwap(UUIDTimestampMixin, Base):
    __tablename__ = "shift_swaps"
    __table_args__ = (
        CheckConstraint("requester_id != target_user_id", name="distinct_users"),
        CheckConstraint(
            "requester_schedule_id != target_schedule_id", name="distinct_schedules"
        ),
        CheckConstraint(
            "reviewed_by IS NULL OR (reviewed_by != requester_id AND reviewed_by != target_user_id)",
            name="no_self_review",
        ),
        CheckConstraint(
            "status IN ('pending_peer', 'pending_spv', 'approved', "
            "'rejected_by_peer', 'rejected_by_spv', 'cancelled', 'expired')",
            name="status",
        ),
        Index(
            "ix_shift_swaps_company_status_date",
            "company_id",
            "status",
            "work_date",
        ),
        Index("ix_shift_swaps_requester", "requester_id", "status"),
        Index("ix_shift_swaps_target", "target_user_id", "status"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    target_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    requester_schedule_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    target_schedule_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending_peer",
        server_default=text("'pending_peer'"),
    )
    peer_responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class LeaveRecord(UUIDTimestampMixin, Base):
    __tablename__ = "leave_records"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "user_id",
            "work_date",
            name="uq_leave_records_company_user_date",
        ),
        CheckConstraint(
            "leave_type IN ('permission', 'sick', 'annual_leave')",
            name="leave_type",
        ),
        Index("ix_leave_records_company_date", "company_id", "work_date"),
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
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    leave_type: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
