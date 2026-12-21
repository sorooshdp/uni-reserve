import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from services.catalog.api import _info, get_resource, to_resource_out
from services.catalog.models import CertificationType, Resource
from services.catalog.schemas import ResourceInput, ResourceOut, ResourceType
from services.identity.api import CurrentUser, authorize, current_user
from services.platform.db import get_session
from services.platform.errors import DomainError, not_found
from services.platform.schemas import Page, decode_cursor, next_cursor

router = APIRouter(tags=["resources"])


@router.get("/resources", response_model=Page[ResourceOut], operation_id="listResources")
def list_resources(
    q: str | None = Query(None, max_length=100),
    type: ResourceType | None = None,
    category: str | None = None,
    gpu_model: str | None = Query(None, alias="gpuModel"),
    department_id: uuid.UUID | None = Query(None, alias="departmentId"),
    location: str | None = None,
    include_retired: bool = Query(False, alias="includeRetired"),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    _: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> Page[ResourceOut]:
    stmt = select(Resource).order_by(Resource.name, Resource.id)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(or_(Resource.name.ilike(pattern), Resource.description.ilike(pattern)))
    if type is not None:
        stmt = stmt.where(Resource.type == type.value)
    if category:
        stmt = stmt.where(Resource.category == category)
    if gpu_model:
        stmt = stmt.where(Resource.gpu_model.ilike(f"%{gpu_model}%"))
    if department_id:
        stmt = stmt.where(Resource.department_id == department_id)
    if location:
        stmt = stmt.where(Resource.location.ilike(f"%{location}%"))
    if not include_retired:
        stmt = stmt.where(Resource.status == "ACTIVE")
    offset = decode_cursor(cursor)
    rows = list(session.scalars(stmt.offset(offset).limit(limit)))
    items = [to_resource_out(_info(r)) for r in rows]
    return Page(items=items, next_cursor=next_cursor(offset, limit, len(rows)))


@router.post(
    "/resources",
    response_model=ResourceOut,
    status_code=201,
    operation_id="createResource",
)
def create_resource(
    body: ResourceInput,
    response: Response,
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> ResourceOut:
    authorize(user, "resource.create", body.department_id)
    if body.type != ResourceType.COMPUTE:
        raise DomainError("VALIDATION_ERROR", 422, "Only COMPUTE resources are accepted in v1")
    p = body.policy
    if p.max_quantity_per_booking is not None and p.max_quantity_per_booking > body.capacity:
        raise DomainError("VALIDATION_ERROR", 422, "maxQuantityPerBooking exceeds capacity")
    if p.required_certification_type_id and not session.get(
        CertificationType, p.required_certification_type_id
    ):
        raise DomainError("VALIDATION_ERROR", 422, "Unknown requiredCertificationTypeId")
    resource = Resource(
        department_id=body.department_id,
        name=body.name,
        type=body.type.value,
        category=body.category,
        description=body.description,
        location=body.location,
        capacity=body.capacity,
        gpu_model=body.gpu_model,
        gpu_memory_gb=body.gpu_memory_gb,
        **p.model_dump(),
    )
    session.add(resource)
    session.commit()
    response.headers["Location"] = f"/api/v1/resources/{resource.id}"
    info = get_resource(session, resource.id)
    assert info is not None
    return to_resource_out(info)


@router.get("/resources/{resource_id}", response_model=ResourceOut, operation_id="getResource")
def get_resource_route(
    resource_id: uuid.UUID,
    response: Response,
    _: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> ResourceOut:
    info = get_resource(session, resource_id)
    if info is None:
        raise not_found("Resource")
    response.headers["ETag"] = f'"{info.version}"'
    return to_resource_out(info)
