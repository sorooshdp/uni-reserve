import re
import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Body, Depends, Query, Response
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from services.catalog.api import certification_type_names
from services.identity.api import (
    STAFF,
    STUDENT,
    CurrentUser,
    authorize,
    can,
    current_user,
    department_exists,
    get_user_info,
)
from services.platform.clock import Clock, get_clock
from services.platform.db import get_session
from services.platform.errors import DomainError, forbidden, not_found
from services.platform.schemas import ApiModel, UtcDateTime
from services.policy.api import week_bounds
from services.policy.models import Certification, QuotaRule
from services.policy.ports import UsageReader, get_usage_reader

router = APIRouter(tags=["policies"])


class QuotaStatus(ApiModel):
    category: str
    department_id: uuid.UUID
    week: str
    limit_hours: float
    used_hours: float
    remaining_hours: float


class QuotaRuleIO(ApiModel):
    category: str = Field(min_length=2, max_length=60)
    role: str = Field(pattern=f"^({STUDENT}|{STAFF})$")
    hours_per_week: float = Field(ge=0)


class CertificationOut(ApiModel):
    id: uuid.UUID
    user_id: str
    certification_type_id: uuid.UUID
    certification_name: str | None
    granted_by: str
    granted_at: UtcDateTime
    valid_until: date | None
    revoked_at: UtcDateTime | None


class GrantCertification(ApiModel):
    certification_type_id: uuid.UUID
    valid_until: date | None = None


def _parse_week(week: str | None, now: datetime) -> datetime:
    if week is None:
        return now
    m = re.fullmatch(r"(\d{4})-W(\d{2})", week)
    if not m:
        raise DomainError("VALIDATION_ERROR", 422, "week must look like 2026-W50")
    try:
        return datetime.fromisocalendar(int(m[1]), int(m[2]), 1).replace(tzinfo=UTC)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", 422, str(exc)) from exc


@router.get("/users/me/quota", response_model=list[QuotaStatus], operation_id="getMyQuota")
def get_my_quota(
    week: str | None = Query(None),
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    usage: UsageReader = Depends(get_usage_reader),
) -> list[QuotaStatus]:
    ws, we = week_bounds(_parse_week(week, clock.now()))
    iso = ws.isocalendar()
    label = f"{iso.year}-W{iso.week:02d}"
    rules = session.scalars(
        select(QuotaRule)
        .where(
            QuotaRule.role == user.base_role,
            QuotaRule.department_id == user.department_id,
        )
        .order_by(QuotaRule.category, QuotaRule.department_id)
    )
    result = []
    for rule in rules:
        used = usage.gpu_hours(session, user.id, rule.category, ws, we)
        result.append(
            QuotaStatus(
                category=rule.category,
                department_id=rule.department_id,
                week=label,
                limit_hours=rule.gpu_hours_per_week,
                used_hours=round(used, 2),
                remaining_hours=round(max(0.0, rule.gpu_hours_per_week - used), 2),
            )
        )
    return result


@router.get(
    "/departments/{department_id}/quota-rules",
    response_model=list[QuotaRuleIO],
    operation_id="listQuotaRules",
)
def list_quota_rules(
    department_id: uuid.UUID,
    _: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[QuotaRuleIO]:
    rules = session.scalars(
        select(QuotaRule)
        .where(QuotaRule.department_id == department_id)
        .order_by(QuotaRule.category, QuotaRule.role)
    )
    return [
        QuotaRuleIO(category=r.category, role=r.role, hours_per_week=r.gpu_hours_per_week)
        for r in rules
    ]


@router.put(
    "/departments/{department_id}/quota-rules",
    response_model=list[QuotaRuleIO],
    operation_id="replaceQuotaRules",
)
def replace_quota_rules(
    department_id: uuid.UUID,
    rules: list[QuotaRuleIO] = Body(...),
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[QuotaRuleIO]:
    authorize(user, "quota.manage")
    if not department_exists(session, department_id):
        raise not_found("Department")
    authorize(user, "quota.manage", department_id)
    keys = {(r.category, r.role) for r in rules}
    if len(keys) != len(rules):
        raise DomainError("VALIDATION_ERROR", 422, "Duplicate (category, role) pair")
    session.execute(delete(QuotaRule).where(QuotaRule.department_id == department_id))
    session.add_all(
        QuotaRule(
            department_id=department_id,
            category=r.category,
            role=r.role,
            gpu_hours_per_week=r.hours_per_week,
        )
        for r in rules
    )
    session.commit()
    return list_quota_rules(department_id, user, session)


def _resolve_user_id(user_id: str, user: CurrentUser) -> str:
    return user.id if user_id == "me" else user_id


def _authorize_managed_user(session: Session, target_id: str, manager: CurrentUser) -> None:
    """A Resource Manager may manage certifications only for users in their departments."""
    target = get_user_info(session, target_id)
    if target is None:
        raise not_found("User")
    authorize(manager, "certification.manage", target.department_id)


def _cert_out(session: Session, certs: list[Certification]) -> list[CertificationOut]:
    names = certification_type_names(session, {c.certification_type_id for c in certs})
    return [
        CertificationOut(
            id=c.id,
            user_id=c.user_id,
            certification_type_id=c.certification_type_id,
            certification_name=names.get(c.certification_type_id),
            granted_by=c.granted_by,
            granted_at=c.granted_at,
            valid_until=c.valid_until,
            revoked_at=c.revoked_at,
        )
        for c in certs
    ]


@router.get(
    "/users/{user_id}/certifications",
    response_model=list[CertificationOut],
    operation_id="listCertifications",
)
def list_certifications(
    user_id: str,
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[CertificationOut]:
    target = _resolve_user_id(user_id, user)
    if target != user.id:
        if not can(user, "certification.manage"):
            raise forbidden("Only own certifications, or as a Resource Manager")
        _authorize_managed_user(session, target, user)
    certs = list(
        session.scalars(
            select(Certification)
            .where(Certification.user_id == target)
            .order_by(Certification.granted_at)
        )
    )
    return _cert_out(session, certs)


@router.post(
    "/users/{user_id}/certifications",
    response_model=CertificationOut,
    status_code=201,
    operation_id="grantCertification",
)
def grant_certification(
    user_id: str,
    body: GrantCertification,
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
) -> CertificationOut:
    authorize(user, "certification.manage")
    target = _resolve_user_id(user_id, user)
    _authorize_managed_user(session, target, user)
    if not certification_type_names(session, {body.certification_type_id}):
        raise not_found("Certification type")
    cert = Certification(
        user_id=target,
        certification_type_id=body.certification_type_id,
        granted_by=user.id,
        valid_until=body.valid_until,
    )
    session.add(cert)
    session.commit()
    session.refresh(cert)
    return _cert_out(session, [cert])[0]


@router.delete(
    "/users/{user_id}/certifications/{certification_id}",
    status_code=204,
    operation_id="revokeCertification",
)
def revoke_certification(
    user_id: str,
    certification_id: uuid.UUID,
    user: CurrentUser = Depends(current_user),
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> Response:
    authorize(user, "certification.manage")
    target = _resolve_user_id(user_id, user)
    _authorize_managed_user(session, target, user)
    cert = session.get(Certification, certification_id)
    if cert is None or cert.user_id != target:
        raise not_found("Certification")
    if cert.revoked_at is None:
        cert.revoked_at = clock.now()
        session.commit()
    return Response(status_code=204)
