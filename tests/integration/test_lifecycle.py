"""Cancel, approve, reject, privacy, audit history, quotas, certifications
(FR-BKG-5/6, FR-APR-1..4, FR-AUD-1/2, FR-POL-1..3)."""

import uuid
from datetime import timedelta

from sqlalchemy import select

from scripts import seed
from services.notification.models import OutboxMessage
from services.policy.models import Certification, QuotaRule
from tests.integration.helpers import A100_01, ALICE, BOB, CARL, GPU_01, MARIA, book, code
from tests.support import auth

API = "/api/v1"


def _certify(session, user_id):
    cert = Certification(
        user_id=user_id, certification_type_id=seed.A100_ONBOARDING, granted_by=seed.MARIA
    )
    session.add(cert)
    session.commit()
    return cert


def _pending(client, session):
    _certify(session, seed.ALICE)
    r = book(client, ALICE, resource=A100_01, quantity=2)
    assert r.json()["state"] == "PENDING", r.json()
    return r.json()["id"]


def test_owner_cancels_and_late_cancellation_is_flagged(client, clock):
    early = book(client, ALICE).json()
    r = client.post(
        f"{API}/bookings/{early['id']}/cancel", json={"reason": "plans changed"}, headers=ALICE
    )
    assert r.status_code == 200
    assert r.json()["state"] == "CANCELLED"
    assert r.json()["cancelReason"] == "USER"
    assert r.json()["lateCancellation"] is False
    # Cutoff 2 h: cancelling 1 h before start is late (BR-9, flag only)
    soon = book(client, ALICE, start="2026-12-07T10:00:00Z", end="2026-12-07T11:00:00Z").json()
    late = client.post(f"{API}/bookings/{soon['id']}/cancel", headers=ALICE).json()
    assert late["lateCancellation"] is True


def test_cancel_twice_is_invalid_transition(client):
    b = book(client, ALICE).json()
    client.post(f"{API}/bookings/{b['id']}/cancel", headers=ALICE)
    r = client.post(f"{API}/bookings/{b['id']}/cancel", headers=ALICE)
    assert r.status_code == 409
    assert code(r) == "INVALID_STATE_TRANSITION"


def test_cancel_frees_capacity(client):
    b = book(client, BOB, quantity=8).json()
    assert code(book(client, ALICE)) == "CAPACITY_EXCEEDED"
    client.post(f"{API}/bookings/{b['id']}/cancel", headers=BOB)
    assert book(client, ALICE).status_code == 201


def test_other_students_cannot_see_or_cancel(client):
    b = book(client, ALICE).json()
    assert client.get(f"{API}/bookings/{b['id']}", headers=BOB).status_code == 404
    assert client.post(f"{API}/bookings/{b['id']}/cancel", headers=BOB).status_code == 404
    assert client.get(f"{API}/bookings/{b['id']}/audit", headers=BOB).status_code == 404


def test_manager_cancel_notifies_booker(client, session):
    b = book(client, ALICE).json()
    r = client.post(f"{API}/bookings/{b['id']}/cancel", headers=MARIA)
    assert r.json()["cancelReason"] == "MANAGER"
    subjects = session.scalars(select(OutboxMessage.subject)).all()
    assert any("cancelled by a Resource Manager" in s for s in subjects)


def test_technician_sees_department_bookings_but_cannot_cancel(client):
    b = book(client, ALICE).json()
    assert client.get(f"{API}/bookings/{b['id']}", headers=CARL).status_code == 200
    assert client.post(f"{API}/bookings/{b['id']}/cancel", headers=CARL).status_code == 403


def test_list_bookings_shows_only_own_unless_department_staff(client):
    book(client, ALICE)
    book(client, BOB)
    mine = client.get(f"{API}/bookings", headers=ALICE).json()["items"]
    assert {b["userId"] for b in mine} == {seed.ALICE}
    # resourceId filter is ignored for students (still own only)
    filtered = client.get(f"{API}/bookings?resourceId={GPU_01}", headers=ALICE).json()["items"]
    assert len(filtered) == 1
    dept = client.get(f"{API}/bookings?resourceId={GPU_01}", headers=CARL).json()["items"]
    assert len(dept) == 2
    by_state = client.get(f"{API}/bookings?state=CANCELLED", headers=ALICE).json()["items"]
    assert by_state == []


def test_approval_queue_and_approve(client, session):
    booking_id = _pending(client, session)
    queue = client.get(f"{API}/approval-queue", headers=MARIA).json()["items"]
    assert [b["id"] for b in queue] == [booking_id]
    assert client.get(f"{API}/approval-queue", headers=ALICE).status_code == 403
    r = client.post(f"{API}/bookings/{booking_id}/approve", json={"comment": "ok"}, headers=MARIA)
    assert r.status_code == 200
    assert r.json()["state"] == "CONFIRMED"
    assert r.json()["expiresAt"] is None
    again = client.post(f"{API}/bookings/{booking_id}/approve", headers=MARIA)
    assert code(again) == "INVALID_STATE_TRANSITION"


def test_student_cannot_approve_own_booking(client, session):
    """QAS-7: a student approving their own request gets 403."""
    booking_id = _pending(client, session)
    assert client.post(f"{API}/bookings/{booking_id}/approve", headers=ALICE).status_code == 403


def test_approval_rechecks_certification(client, session, clock):
    booking_id = _pending(client, session)
    cert = session.scalars(select(Certification)).one()
    cert.revoked_at = clock.now()
    session.commit()
    r = client.post(f"{API}/bookings/{booking_id}/approve", headers=MARIA)
    assert r.status_code == 409
    assert code(r) == "CERTIFICATION_REQUIRED"


def test_reject_requires_reason(client, session):
    booking_id = _pending(client, session)
    r = client.post(f"{API}/bookings/{booking_id}/reject", json={}, headers=MARIA)
    assert r.status_code == 422
    assert code(r) == "REASON_REQUIRED"
    r = client.post(
        f"{API}/bookings/{booking_id}/reject", json={"reason": "No capacity"}, headers=MARIA
    )
    assert r.json()["state"] == "REJECTED"
    assert r.json()["decisionComment"] == "No capacity"


def test_audit_history_has_one_entry_per_transition(client, session, clock):
    """INV-7 / FR-AUD-1: owner and department manager see the full history."""
    booking_id = _pending(client, session)
    clock.advance(timedelta(minutes=5))
    client.post(f"{API}/bookings/{booking_id}/approve", json={"comment": "fine"}, headers=MARIA)
    clock.advance(timedelta(minutes=5))
    client.post(f"{API}/bookings/{booking_id}/cancel", headers=ALICE)
    for who in (ALICE, MARIA):
        history = client.get(f"{API}/bookings/{booking_id}/audit", headers=who).json()
        assert [(e["fromState"], e["toState"]) for e in history] == [
            (None, "PENDING"),
            ("PENDING", "CONFIRMED"),
            ("CONFIRMED", "CANCELLED"),
        ]
        assert history[1]["actorId"] == seed.MARIA


def test_my_quota(client):
    book(client, ALICE, quantity=2)  # 2 GPUs x 2 h = 4 GPU-hours
    quota = client.get(f"{API}/users/me/quota", headers=ALICE).json()
    rtx = next(q for q in quota if q["category"] == "gpu-rtx")
    assert rtx == {
        "category": "gpu-rtx",
        "departmentId": str(seed.CS),
        "week": "2026-W50",
        "limitHours": 40.0,
        "usedHours": 4.0,
        "remainingHours": 36.0,
    }


def test_my_quota_is_filtered_to_callers_department(client, session):
    session.add(
        QuotaRule(
            department_id=seed.PHY,
            category="gpu-rtx",
            role="STUDENT",
            gpu_hours_per_week=999,
        )
    )
    session.commit()
    quota = client.get(f"{API}/users/me/quota", headers=ALICE).json()
    assert quota
    assert {q["departmentId"] for q in quota} == {str(seed.CS)}
    assert all(q["limitHours"] != 999 for q in quota)


def test_quota_rules_replace_and_unknown_department(client):
    rules = [
        {"category": "gpu-rtx", "role": "STUDENT", "hoursPerWeek": 50},
        {"category": "gpu-rtx", "role": "STAFF", "hoursPerWeek": 100},
    ]
    expected = sorted(rules, key=lambda r: (r["category"], r["role"]))
    replaced = client.put(f"{API}/departments/{seed.CS}/quota-rules", json=rules, headers=MARIA)
    assert replaced.status_code == 200
    assert replaced.json() == expected
    listed = client.get(f"{API}/departments/{seed.CS}/quota-rules", headers=ALICE).json()
    assert listed == expected
    other_department = client.put(
        f"{API}/departments/{seed.PHY}/quota-rules", json=rules, headers=MARIA
    )
    assert other_department.status_code == 403
    unknown = client.put(f"{API}/departments/{uuid.uuid4()}/quota-rules", json=rules, headers=MARIA)
    assert unknown.status_code == 404
    assert code(unknown) == "NOT_FOUND"


def test_certification_grant_and_list(client):
    r = client.post(
        f"{API}/users/{seed.ALICE}/certifications",
        json={"certificationTypeId": str(seed.A100_ONBOARDING)},
        headers=MARIA,
    )
    assert r.status_code == 201
    assert r.json()["certificationName"] == "A100 fair-use training"
    own = client.get(f"{API}/users/me/certifications", headers=ALICE).json()
    assert len(own) == 1
    assert client.get(f"{API}/users/{seed.ALICE}/certifications", headers=BOB).status_code == 403
    denied = client.post(
        f"{API}/users/{seed.BOB}/certifications",
        json={"certificationTypeId": str(seed.A100_ONBOARDING)},
        headers=ALICE,
    )
    assert denied.status_code == 403
    revoked = client.delete(
        f"{API}/users/{seed.ALICE}/certifications/{r.json()['id']}", headers=MARIA
    )
    assert revoked.status_code == 204
    assert client.get(f"{API}/users/me/certifications", headers=ALICE).json()[0]["revokedAt"]


def test_certification_management_is_department_scoped(client, session):
    phy_user = str(uuid.uuid4())
    phy_auth = auth(phy_user, department="PHY", base_role="STUDENT")
    assert client.get(f"{API}/users/me", headers=phy_auth).status_code == 200
    grant = client.post(
        f"{API}/users/{phy_user}/certifications",
        json={"certificationTypeId": str(seed.A100_ONBOARDING)},
        headers=MARIA,
    )
    assert grant.status_code == 403
    assert client.get(f"{API}/users/{phy_user}/certifications", headers=MARIA).status_code == 403
    cert = Certification(
        user_id=phy_user,
        certification_type_id=seed.A100_ONBOARDING,
        granted_by=seed.MARIA,
    )
    session.add(cert)
    session.commit()
    cert_id = cert.id
    revoked = client.delete(f"{API}/users/{phy_user}/certifications/{cert_id}", headers=MARIA)
    assert revoked.status_code == 403
    session.expire_all()
    assert session.get(Certification, cert_id).revoked_at is None
