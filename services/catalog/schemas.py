import uuid
from enum import StrEnum

from pydantic import Field, model_validator

from services.platform.schemas import ApiModel


class ResourceType(StrEnum):
    EQUIPMENT = "EQUIPMENT"
    COMPUTE = "COMPUTE"
    ROOM = "ROOM"


class BookingPolicy(ApiModel):
    min_duration_minutes: int = Field(15, ge=15, multiple_of=15)
    max_duration_minutes: int = Field(240, ge=15, multiple_of=15)
    booking_window_days: int = Field(30, ge=1, le=365)
    min_lead_time_minutes: int = Field(0, ge=0)
    requires_approval: bool = False
    max_quantity_per_booking: int | None = Field(None, ge=1)
    cancellation_cutoff_minutes: int = Field(120, ge=0)
    allowed_department_ids: list[uuid.UUID] = Field(default_factory=list)
    required_certification_type_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _durations_ordered(self) -> "BookingPolicy":
        if self.min_duration_minutes > self.max_duration_minutes:
            raise ValueError("minDurationMinutes must not exceed maxDurationMinutes")
        return self


class ResourceInput(ApiModel):
    department_id: uuid.UUID
    name: str = Field(min_length=2, max_length=120)
    type: ResourceType
    category: str = Field(min_length=2, max_length=60)
    description: str | None = Field(None, max_length=4000)
    location: str | None = Field(None, max_length=200)
    capacity: int = Field(ge=1, le=16)
    gpu_model: str | None = Field(None, max_length=120)
    gpu_memory_gb: int | None = Field(None, ge=1)
    policy: BookingPolicy = Field(default_factory=BookingPolicy)


class ResourceOut(ResourceInput):
    id: uuid.UUID
    status: str
    version: int
