"""Database-level guarantees and atomicity (ASR-4, INV-4, INV-5, INV-7)."""

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from scripts import seed
from services.audit.models import AuditEntry
from services.booking.models import Booking
from services.notification.models import OutboxMessage
from tests.integration.helpers import ALICE, GPU_01, book


def _count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_asr4_failed_outbox_write_rolls_back_booking_and_audit(app, session, monkeypatch):
    """State change, audit entry and outbox message commit together or not at all."""
    from services.notification import api as notification

    def broken_enqueue(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(notification, "enqueue", broken_enqueue)
    with TestClient(app, raise_server_exceptions=False) as client:
        r = book(client, ALICE)
    assert r.status_code == 500
    assert _count(session, Booking) == 0
    assert _count(session, AuditEntry) == 0
    assert _count(session, OutboxMessage) == 0


def test_inv7_audit_entries_cannot_be_updated_or_deleted(client, session):
    book(client, ALICE)
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("UPDATE audit_entries SET actor_id = 'someone else'"))
    session.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("DELETE FROM audit_entries"))
    session.rollback()


def test_inv5_terminal_bookings_are_immutable(client, session):
    b = book(client, ALICE).json()
    client.post(f"/api/v1/bookings/{b['id']}/cancel", headers=ALICE)
    with pytest.raises(DBAPIError, match="terminal state"):
        session.execute(
            text("UPDATE bookings SET state = 'CONFIRMED' WHERE id = :id"), {"id": b["id"]}
        )
    session.rollback()


def _raw_booking(start_hour: int, end_hour: int, state: str = "CONFIRMED") -> Booking:
    t = datetime(2026, 12, 8, tzinfo=UTC)
    return Booking(
        id=uuid.uuid4(),
        resource_id=uuid.UUID(GPU_01),
        user_id=seed.ALICE,
        start_at=t.replace(hour=start_hour),
        end_at=t.replace(hour=end_hour),
        quantity=1,
        state=state,
        created_at=t,
        updated_at=t,
    )


def test_inv4_exclusion_constraint_is_the_backstop(session):
    session.add(_raw_booking(10, 12))
    session.commit()
    session.add(_raw_booking(11, 13))
    with pytest.raises(DBAPIError, match="ex_bookings_no_self_overlap"):
        session.commit()
    session.rollback()
    # Inactive bookings do not count
    session.add(_raw_booking(11, 13, state="CANCELLED"))
    session.commit()


def test_inv3_check_constraints(session):
    bad = _raw_booking(10, 12)
    bad.start_at = bad.start_at.replace(minute=7)
    session.add(bad)
    with pytest.raises(DBAPIError, match="aligned_15_min"):
        session.commit()
    session.rollback()


def test_resource_capacity_check_constraint(session):
    from services.catalog.models import Resource

    resource = session.get(Resource, uuid.UUID(GPU_01))
    resource.capacity = 17
    with pytest.raises(DBAPIError, match="capacity_range"):
        session.commit()
    session.rollback()
