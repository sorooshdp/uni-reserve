"""Public interface of the identity module. Other modules import only this file."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.identity.auth import current_user
from services.identity.authz import (
    RESOURCE_MANAGER,
    STAFF,
    STUDENT,
    SYSTEM_ADMIN,
    TECHNICIAN,
    CurrentUser,
    authorize,
    can,
)
from services.identity.models import Department, User

__all__ = [
    "RESOURCE_MANAGER",
    "STAFF",
    "STUDENT",
    "SYSTEM_ADMIN",
    "TECHNICIAN",
    "CurrentUser",
    "UserInfo",
    "authorize",
    "can",
    "current_user",
    "department_exists",
    "get_user_info",
    "lock_user",
]


@dataclass(frozen=True)
class UserInfo:
    id: str
    email: str
    display_name: str
    department_id: uuid.UUID
    base_role: str
    suspended_until: datetime | None


def department_exists(session: Session, department_id: uuid.UUID) -> bool:
    return session.get(Department, department_id) is not None


def get_user_info(session: Session, user_id: str) -> UserInfo | None:
    user = session.get(User, user_id)
    if user is None:
        return None
    return UserInfo(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        department_id=user.department_id,
        base_role=user.base_role,
        suspended_until=user.suspended_until,
    )


def lock_user(session: Session, user_id: str) -> UserInfo:
    """Row lock on the user for the rest of the transaction (ADR-002: always user, then node)."""
    session.execute(select(User.id).where(User.id == user_id).with_for_update())
    session.expire_all()
    info = get_user_info(session, user_id)
    assert info is not None
    return info
