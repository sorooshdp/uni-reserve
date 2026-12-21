"""Authentication, current user, resource catalogue (FR-AUTH-1/2/4, FR-RES-1/2, AC-1.x)."""

import uuid

from scripts import seed
from tests.integration.helpers import ALICE, GPU_01, MARIA, code
from tests.support import auth, make_token

API = "/api/v1"


def test_health_is_public(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    assert r.headers["X-Correlation-ID"]


def test_missing_and_invalid_tokens_are_401(client):
    assert code(client.get(f"{API}/users/me")) == "UNAUTHENTICATED"
    wrong_aud = {"Authorization": f"Bearer {make_token(seed.ALICE, audience='other')}"}
    r = client.get(f"{API}/users/me", headers=wrong_aud)
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/problem+json"
    expired = {"Authorization": f"Bearer {make_token(seed.ALICE, expires_in=-120)}"}
    assert client.get(f"{API}/users/me", headers=expired).status_code == 401


def test_token_without_department_claim_is_403(client):
    r = client.get(f"{API}/users/me", headers=auth(seed.ALICE, department=""))
    assert r.status_code == 403


def test_current_user_from_claims_and_local_roles(client):
    me = client.get(f"{API}/users/me", headers=MARIA).json()
    assert me["id"] == seed.MARIA
    assert me["baseRole"] == "STAFF"
    assert me["scopedRoles"] == [{"role": "RESOURCE_MANAGER", "departmentId": str(seed.CS)}]


def test_first_login_creates_user_and_department(client):
    new_user = str(uuid.uuid4())
    r = client.get(f"{API}/users/me", headers=auth(new_user, department="MATH", base_role="STAFF"))
    assert r.status_code == 200
    assert r.json()["baseRole"] == "STAFF"


def test_ac_1_1_filter_by_category(client):
    names = [
        r["name"]
        for r in client.get(f"{API}/resources?category=gpu-rtx", headers=ALICE).json()["items"]
    ]
    assert names == ["GPU-01", "GPU-02"]


def test_ac_1_1_filter_by_gpu_model(client):
    r = client.get(f"{API}/resources", params={"gpuModel": "a100"}, headers=ALICE)
    assert [item["name"] for item in r.json()["items"]] == ["A100-01"]
    missing = client.get(f"{API}/resources", params={"gpuModel": "H100"}, headers=ALICE)
    assert missing.json()["items"] == []


def test_ac_1_2_retired_resources_hidden_by_default(client, session):
    from services.catalog.models import Resource

    session.get(Resource, uuid.UUID(GPU_01)).status = "RETIRED"
    session.commit()
    items = client.get(f"{API}/resources?category=gpu-rtx", headers=ALICE).json()["items"]
    assert [r["name"] for r in items] == ["GPU-02"]
    with_retired = client.get(
        f"{API}/resources?category=gpu-rtx&includeRetired=true", headers=ALICE
    ).json()["items"]
    assert len(with_retired) == 2


def test_ac_1_3_policy_is_visible(client):
    a100 = client.get(f"{API}/resources/{seed.RESOURCES[2]['id']}", headers=ALICE)
    assert a100.status_code == 200
    assert a100.headers["ETag"] == '"1"'
    policy = a100.json()["policy"]
    assert policy["requiresApproval"] is True
    assert policy["requiredCertificationTypeId"] == str(seed.A100_ONBOARDING)


def _node(**overrides):
    return {
        "departmentId": str(seed.CS),
        "name": "GPU-99",
        "type": "COMPUTE",
        "category": "gpu-rtx",
        "capacity": 2,
        "gpuModel": "NVIDIA L4",
        "gpuMemoryGb": 24,
        **overrides,
    }


def test_resource_manager_creates_node_in_own_department(client):
    r = client.post(f"{API}/resources", json=_node(), headers=MARIA)
    assert r.status_code == 201
    assert r.headers["Location"].endswith(r.json()["id"])
    assert r.json()["policy"]["maxDurationMinutes"] == 240


def test_create_node_is_denied_for_students_and_other_departments(client):
    assert client.post(f"{API}/resources", json=_node(), headers=ALICE).status_code == 403
    other = _node(departmentId=str(seed.PHY))
    assert client.post(f"{API}/resources", json=other, headers=MARIA).status_code == 403


def test_only_compute_nodes_in_v1(client):
    r = client.post(f"{API}/resources", json=_node(type="ROOM"), headers=MARIA)
    assert r.status_code == 422
    assert code(r) == "VALIDATION_ERROR"


def test_capacity_is_bounded_to_16(client):
    created = client.post(f"{API}/resources", json=_node(capacity=16), headers=MARIA)
    assert created.status_code == 201
    too_big = client.post(f"{API}/resources", json=_node(name="GPU-17", capacity=17), headers=MARIA)
    assert too_big.status_code == 422
    assert code(too_big) == "VALIDATION_ERROR"


def test_metrics_endpoint_exposes_red_metrics(client):
    client.get(f"{API}/health")
    body = client.get("/metrics").text
    assert "unireserve_http_requests_total" in body
