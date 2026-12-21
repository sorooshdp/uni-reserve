import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from services.platform.db import Base


class CertificationType(Base):
    """Cluster onboarding, e.g. "A100 fair-use training" (C-7)."""

    __tablename__ = "certification_types"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class Resource(Base):
    """A GPU node. `capacity` = number of GPUs; the booking policy is stored inline."""

    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("capacity BETWEEN 1 AND 16", name="capacity_range"),
        CheckConstraint("min_duration_minutes <= max_duration_minutes", name="duration_order"),
        CheckConstraint("status IN ('ACTIVE', 'RETIRED')", name="status_values"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(60), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    capacity: Mapped[int] = mapped_column(Integer)
    gpu_model: Mapped[str | None] = mapped_column(String(120))
    gpu_memory_gb: Mapped[int | None] = mapped_column(Integer)

    min_duration_minutes: Mapped[int] = mapped_column(Integer, default=15)
    max_duration_minutes: Mapped[int] = mapped_column(Integer, default=240)
    booking_window_days: Mapped[int] = mapped_column(Integer, default=30)
    min_lead_time_minutes: Mapped[int] = mapped_column(Integer, default=0)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    max_quantity_per_booking: Mapped[int | None] = mapped_column(Integer)
    cancellation_cutoff_minutes: Mapped[int] = mapped_column(Integer, default=120)
    allowed_department_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), default=list)
    required_certification_type_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("certification_types.id")
    )

    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
