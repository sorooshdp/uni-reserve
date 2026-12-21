# UniReserve: Architecture

> Mission 01 (*Architecture Under Pressure*) · **Version 0.2 (Mission 02 implemented baseline)** · Last updated: 2026-12-19
> Scope: GPU reservation only ([`requirements.md`](requirements.md) v0.2)
> Status: architecture decided (ADR-001 and ADR-002 accepted); §5–§8 describe the Mission 02 implementation and mark features that are still planned.

This document describes the architecture of UniReserve and why it looks the way it does. Every element is traced back to a quality attribute scenario (QAS), an architecturally significant requirement (ASR) or an acceptance criterion (AC). It is the reference for all later missions and is evaluated with ATAM in Mission 13.

| Read this together with | For |
|-------------------------|-----|
| [`requirements.md`](requirements.md) §8 | ASR-1…ASR-9 |
| [`quality-attributes.md`](../research/quality-attributes.md) | Priorities, utility tree, trade-offs T-1…T-6, risks R-1…R-5 |
| [`adr/ADR-001.md`](adr/ADR-001.md) | Architecture style: modular monolith (Accepted) |
| [`adr/ADR-002.md`](adr/ADR-002.md) | INV-1 concurrency control: per-node row lock (Accepted) |
| [`specifications/business-rules.md`](specifications/business-rules.md) | State machine, invariants, validation order |
| [`specifications/openapi.yaml`](specifications/openapi.yaml) | API contract v0.2.0 (implemented vs `x-status: planned`) |
| [`traceability-matrix.md`](traceability-matrix.md) | Requirement → code → test status in M02 |
| [`../diagrams/workspace.dsl`](../diagrams/workspace.dsl) | C4 model source (Structurizr DSL) |

---

## 1. Architectural drivers (summary)

| Driver | Source | What it demands |
|--------|--------|-----------------|
| **K-1 Consistency** (never traded) | INV-1…7, QAS-3, QAS-10 | Every booking decision is made against committed data in one database transaction, serialised per GPU node |
| **K-2 Security & privacy** (never traded) | NFR-SEC-1, NFR-PRIV-1, QAS-7 | Server-side, deny-by-default authorisation; anonymous availability |
| **1 Availability at peak** | QAS-10, QAS-2b, QAS-5, QAS-6 | Hot nodes and failing dependencies (mail) must not take the system down |
| **2 Read performance** | QAS-1 | Fast availability view and GPU search (~20:1 read:write) |
| **3 Modifiability** | QAS-8, QAS-8b | New policy rules and resource types without touching the booking core |
| **4 Observability** | QAS-9 | Correlation IDs, RED metrics, invariant checker from the start |
| **5 Scalability** | QAS-4 | Stateless API that scales horizontally; booking core unchanged |

**Main pressure:** with the GPU scope, users grow ~1,000× but GPUs only ~40×. The architecture is under pressure from **many concurrent writes on few database rows** (popular nodes at slot release), not from data volume ([`quality-attributes.md`](../research/quality-attributes.md) §1).

**Constraints:** course stack (FastAPI, PostgreSQL, Redis; RabbitMQ only from Mission 08; Docker → Kubernetes), one `docker compose up` (NFR-PORT-1), small team, one semester.

---

## 2. Relation to the course reference architecture

The Mission 01 brief starts from *Student → Web Application → FastAPI → PostgreSQL + Redis*: "simple, but extensible". UniReserve keeps that shape and adds only what the requirements force:

| Element | Course diagram | UniReserve | Why |
|---------|:-:|:-:|-----|
| Web client | ✓ | ✓ (thin static frontend + Swagger UI) | UI is outside course scope (NFR-USAB-1); the M02 frontend is a thin login/demo client and Swagger UI documents the API |
| FastAPI | ✓ | ✓ modular monolith | ADR-001 |
| PostgreSQL | ✓ | ✓ | Single source of truth for all invariants (K-1) |
| Redis | ✓ | ✓ **planned / optional** | Hypothesis H6: not needed at faculty stage. Decided by measurement (ADR-003) |
| Worker | — | **added** | Time-driven transitions (ASR-7) and outbox delivery (ASR-6) cannot run inside a request |
| University SSO, Mail | — | **external** | FR-AUTH-1, FR-NOT-1 |

---

## 3. Context view (C4 Level 1)

![UniReserve system context](../diagrams/context.svg)

| Actor / system | Interaction | Requirements |
|----------------|-------------|--------------|
| Student / Staff | Search GPU nodes, view availability, book, cancel, claim, release, view quota | FR-RES-2, FR-AVL-*, FR-BKG-*, FR-USE-*, FR-POL-3 |
| Resource Manager | Manage nodes and policies, quotas, certifications, approve/reject, audit, reports | FR-RES-1/3, FR-APR-*, FR-POL-1/2, FR-AUD-2, FR-REP-* |
| Cluster Operator (`TECHNICIAN`) | Maintenance blocks; claim/release on behalf of users | FR-MNT-*, FR-USE-1 |
| University SSO (OIDC) | Authenticates users; department and base role come from token claims | FR-AUTH-1, FR-AUTH-2 |
| University Mail (SMTP) | Delivers notifications; may be down without affecting bookings | FR-NOT-*, QAS-6 |

**Out of scope:** UniReserve does not provision anything on GPU nodes (no Slurm/Kubernetes jobs, SSH accounts or blocking of unbooked use; OQ-7).

---

## 4. Container view (C4 Level 2)

![UniReserve container view](../diagrams/architecture_001.svg)

| Container | Technology | Responsibility | State | Scaling | Supports |
|-----------|------------|----------------|-------|---------|----------|
| **Web Client** | Browser SPA (static `frontend/` served by nginx) + Swagger UI | UI; OIDC sign-in (authorization code + PKCE); sends bearer token | None on server | Static files / CDN | NFR-USAB-1 |
| **API** | Python 3.12, FastAPI, Uvicorn | All HTTP endpoints of `openapi.yaml`; validation; booking transactions | **Stateless**: no sessions or caches in memory | Horizontal from M07 (behind a load balancer) | ASR-1, 3, 4, 5, 8 |
| **Worker** | Python 3.12, same image as API, different entry point (`workers/main.py`) | **Implemented in M02:** pending-booking expiry (`expire_pending`) and outbox delivery (`deliver_outbox`). **Planned:** no-show, auto-complete, reminders, invariant checker | Stateless; work claimed from DB with `FOR UPDATE SKIP LOCKED` | 1 replica in M02, ≥ 2 from M07 | ASR-6, 7, 9; QAS-6, 9, 11 |
| **Database** | PostgreSQL 16 (+ `btree_gist`) | Bookings, catalogue, policy, audit, outbox, idempotency keys; constraints and locks | All persistent state | Single primary until M10; replicas for reads/failover later | K-1, ASR-1, 4 |
| **Cache** *(planned)* | Redis 7 | Availability cache, TTL ≤ 5 s, invalidated after commit | Disposable; can be flushed anytime | Single node; Sentinel in M10 | QAS-1 (if H6 fails) |

**Container rules:**

1. **The database decides.** A booking decision is never made from the cache or from in-memory data (§3.3 in `quality-attributes.md`).
2. **The API and the worker communicate only through the database** (outbox table, booking states). Neither calls the other directly. This keeps both independently restartable and replicable.
3. **The cache is optional.** The system must behave correctly with Redis stopped. Only latency may change.

---

## 5. Component view of the API (C4 Level 3)

The modules, their responsibilities and the enforced dependency rules are defined in [ADR-001 §3](adr/ADR-001.md) and checked in CI by `lint-imports` (`.importlinter`, 6 contracts) plus `tests/unit/test_module_boundaries.py`.

```
identity ◄── catalog ◄── policy ◄── booking ──► audit
                                       │
                                       └──────► notification
all modules ──► platform             (reporting is planned; not created in M02)
```

### 5.1 Code layout (as implemented in M02)

```
services/
├── platform/        db.py, clock.py, config.py, errors.py (RFC 9457), logging.py,
│                    observability.py (correlation ID, RED metrics, /metrics), schemas.py
├── identity/        api.py · routes.py (/users/me) · auth.py (JWT/JWKS) · authz.py · models.py
├── catalog/         api.py · routes.py (/resources) · models.py · schemas.py
├── policy/          api.py · routes.py (quota, certifications) · validators.py (BR-1…BR-8)
│                    models.py · ports.py (UsageReader)
├── booking/         api.py · routes.py (availability, bookings, approvals, audit read)
│                    service.py (create/cancel/approve/reject, expire_pending)
│                    state_machine.py · availability.py · interval.py · usage_reader.py
│                    schemas.py · models.py
├── audit/           api.py · models.py
└── notification/    api.py (enqueue, deliver_due) · sender.py (SMTP) · models.py (outbox)
app/main.py          composition root: routers, error handlers, middleware, wires UsageReader
workers/main.py      scheduler: expire_pending + deliver_outbox; Prometheus metrics on :9100
migrations/versions/0001_initial_schema.py   all tables, constraints, triggers
scripts/seed.py      development fixtures (CS/PHY, GPU-01, GPU-02, A100-01, alice/bob/maria/carl)
```

- `<module>/api.py` is the only file other modules may import (`tests/unit/test_module_boundaries.py`; ADR-001 rule 1).
- `routes.py` holds the FastAPI routers; `app/main.py` includes all of them and is the only place that knows all modules.
- Not present in M02 (planned): `services/reporting/`, `policy/quota.py` / `certifications.py` / `strikes.py` (logic lives in `routes.py`, `validators.py`, `models.py`), `booking/approval.py` / `maintenance.py` / `resources.py`, `notification/outbox.py` / `templates/`, worker jobs `mark_no_show.py` / `auto_complete.py` / `reminders.py` / `invariant_checker.py`.

### 5.2 Operation → module routing

| Operation(s) (`operationId`) | Module | Status in M02 |
|------------------------------|--------|---------------|
| `getHealth` | `app/main.py` (platform) | Implemented |
| `getCurrentUser` | identity | Implemented |
| `listResources`, `getResource`, `createResource` | catalog | Implemented (`COMPUTE` only; capacity 1–16; `gpuModel` filter supported) |
| `updateResource`, `retireResource` | planned: booking + catalog | **Planned** (`x-status: planned`) |
| `getResourceAvailability`, `searchAvailability` | booking | Implemented |
| `listMaintenanceBlocks`, `createMaintenanceBlock` | planned: booking | **Planned** (table and availability marking exist) |
| `createBooking`, `listBookings`, `getBooking`, `cancelBooking` | booking | Implemented |
| `rescheduleBooking`, `checkInBooking`, `checkOutBooking` | planned: booking | **Planned** |
| `getApprovalQueue`, `approveBooking`, `rejectBooking` | booking | Implemented |
| `getBookingAudit` | booking → audit | Implemented (`booking` checks visibility, 404 otherwise, then reads `audit`) |
| `getMyQuota`, `listQuotaRules`, `replaceQuotaRules`, `listCertifications`, `grantCertification`, `revokeCertification` | policy | Implemented (quota filtered to caller's department; department-scoped certifications) |
| `getUtilizationReport` | planned: reporting | **Planned** |

---

## 6. Runtime views

### 6.1 Create a booking (`POST /bookings`), the critical path

The concurrency mechanism is decided in ADR-002 ([`adr/ADR-002.md`](adr/ADR-002.md), **Accepted**) and implemented in `services/booking/service.py` (`create_booking`, `_validate`, `_check_invariants`). The validation order follows [`business-rules.md`](specifications/business-rules.md) §3 so that error codes stay deterministic.

```mermaid
sequenceDiagram
    autonumber
    actor U as User (Web Client)
    participant API as API (booking)
    participant POL as policy
    participant DB as PostgreSQL
    U->>API: POST /bookings (Bearer token, Idempotency-Key)
    API->>API: authenticate JWT, authorise (identity)
    API->>DB: look up (userId, Idempotency-Key)
    alt key already used
        API-->>U: stored response (same body) or 422 IDEMPOTENCY_KEY_REUSED
    end
    API->>POL: INV-3, BR-7, BR-6, BR-4, BR-3, BR-1, BR-2, BR-8 (no lock)
    API->>DB: pre-check BR-5, INV-4, INV-2, INV-1 on committed data (no lock)
    alt pre-check fails
        API-->>U: 409 / 422 with code (fast-fail)
    end
    API->>DB: BEGIN, lock user, lock node row (FOR UPDATE)
    API->>DB: re-check BR-7, BR-5, INV-4, INV-2, INV-1
    API->>DB: INSERT idempotency key, booking, audit entry, outbox message
    API->>DB: COMMIT
    API-->>U: 201 CONFIRMED or PENDING
```

| Phase | What happens | Why |
|-------|--------------|-----|
| 1. Authenticate, authorise | JWT signature (cached JWKS), `iss`, `aud`, `exp`; `identity.authorize()` | K-2, FR-AUTH-4 |
| 2. Idempotency look-up | Same key + same body hash → stored response; different body → `422` | INV-6, AC-4.1, AC-4.2 |
| 3. Lock-free validation | Cheap, user-specific rules first | Keeps lock hold time short (sensitivity point S-1) |
| 4. **Fast-fail pre-check** | Same checks as phase 6 on committed data, without a lock | QAS-10: most requests at a full node are rejected without waiting for the lock. A stale read can only cause a false *rejection*, never a false *confirmation* |
| 5. Locks | Per-user lock, then node row via `catalog.lock_resource()`. **Fixed order: user → node** (prevents deadlocks) | INV-1 across instances (ASR-1); quota across nodes (QAS-12) |
| 6. Re-check under lock | Node status (a retire may have happened), GPU-hours, own overlap, maintenance, capacity | Authoritative decision |
| 7. Writes, one transaction | Idempotency row, booking, audit entry (`audit.record`), outbox message (`notification.enqueue`) | ASR-4, INV-7, FR-NOT-4 |
| 8. After commit | Increment decision metrics. No cache exists in M02; if ADR-003 adds Redis, the availability cache entry for the node is invalidated after commit | QAS-1 freshness ≤ 5 s |

Timeouts: `lock_timeout` (default 2000 ms) and `statement_timeout` (default 5000 ms) are set per transaction with `SET LOCAL` (`services/platform/db.py`, `services/platform/config.py`). On SQLSTATE `55P03` or `57014` the service returns `503 TEMPORARILY_UNAVAILABLE` with `Retry-After: 1`, never an unhandled `5xx` (QAS-3, S-4).

### 6.2 Race for the last GPU (QAS-3, AC-5.1)

Node `GPU-01`, 7 of 8 GPUs booked; 200 concurrent requests for 1 GPU, spread over 2+ API instances.

1. Most requests pass phase 4 (capacity looks free) and queue on the node row lock in PostgreSQL. The lock is shared by all API instances, because it is in the database.
2. The first request to get the lock re-checks (7 + 1 ≤ 8), inserts and commits → `201`.
3. Each following request gets the lock, re-checks (8 + 1 > 8) → `409 CAPACITY_EXCEEDED`.
4. Requests arriving after the commit fail already at phase 4, without the lock.

Result: exactly one `201`, 199 × `409`, no `5xx`. This is test `tests/load/race_last_unit.py` (2 uvicorn workers, 200 concurrent requests, `RACE_RUNS=5` in CI; the M02 evidence ran 50 runs — all passed, see ADR-002 §5). Note: a local 5-run invocation observed one intermittent `httpx.ReadError` on run 5; it is recorded as an open investigation in the traceability matrix, not counted as a successful run.

### 6.3 Approve a request (AC-7.1, AC-7.4)

`BEGIN` → lock the booking row → state must be `PENDING` (else `409 INVALID_STATE_TRANSITION`) → re-check BR-7, BR-4, BR-3 (the approval chain in `services/policy/validators.py`) → `PENDING → CONFIRMED` + audit + outbox → `COMMIT`. No node lock is needed, because a pending booking already holds its GPUs (OQ-1). A planned retire or maintenance block will also lock the booking rows it cancels, so the two serialise.

### 6.4 Worker jobs (implemented vs planned; AC-8.1, AC-10.3, QAS-11)

`workers/main.py` currently runs two jobs every `UNIRESERVE_WORKER_INTERVAL_SECONDS` (default 5 s), each claiming rows with `FOR UPDATE SKIP LOCKED`:

- **`expire_pending`** (`services/booking/service.py`): `PENDING` bookings whose `expires_at <= now` (set at creation to `min(now + 48 h, start)`) become `EXPIRED`, with audit entry and outbox notification. Safe with several workers because of `SKIP LOCKED` (QAS-11).
- **`deliver_outbox`** (`services/notification/api.py::deliver_due`): sends due outbox messages through SMTP, retries with exponential back-off, records `attempts` and `last_error`.

**Planned (not implemented in M02):** the no-show job (AC-10.3, strikes), auto-complete, reminders (AC-14.1) and the invariant checker job. The planned no-show flow is: select `CONFIRMED` bookings with `start + 15 min < now()` using `FOR UPDATE SKIP LOCKED LIMIT 100`; for each one, in its own transaction `CONFIRMED → NO_SHOW`, add a strike, audit, outbox, and suspend the user on the third strike in 30 days (BR-10).

### 6.5 Mail service down (QAS-6, AC-14.2)

The booking commits with its outbox row (`notification.enqueue`, same transaction). The SMTP outage is noticed only by the worker's `deliver_outbox` job (`deliver_due`, `services/notification/api.py`): on failure it increments `attempts` and sets `next_attempt_at` with exponential back-off (`2^attempts` seconds, capped at 1 min, so delivery happens ≤ 5 min after recovery with the 5 s worker interval). Booking latency is unaffected. Delivery is at-least-once; each message has a stable `Message-ID` header so duplicates can be counted (QAS-6 allows ≤ 1 %). Tested in `tests/integration/test_worker_jobs.py` and `test_consistency.py::test_asr4_failed_outbox_write_rolls_back_booking_and_audit`.

---

## 7. Data view

Each module owns its tables (ADR-001 rule 6). Only the module's own code reads or writes them.

| Module | Tables (all created in `migrations/versions/0001_initial_schema.py`) |
|--------|--------|
| identity | `departments`, `users` (incl. `suspended_until`), `scoped_roles` |
| catalog | `resources` (capacity, status, `version`, policy columns, `gpu_model`, `gpu_memory_gb`), `certification_types` |
| policy | `certifications`, `quota_rules` (`gpu_hours_per_week`) — `strikes` is **planned**, not created |
| booking | `bookings`, `maintenance_blocks`, `idempotency_keys` |
| audit | `audit_entries` (append-only trigger) |
| notification | `outbox` (retry columns + partial index) |
| reporting | none — read-only views are **planned** (`services/reporting/` not created) |

### 7.1 Where each invariant is enforced (as implemented)

| Invariant | Database | Application | Test (implemented) |
|-----------|----------|-------------|--------------------|
| INV-1 capacity | — (cross-row sum, not expressible as a constraint) | User row lock → node row lock + fast-fail pre-check + re-check under lock (`services/booking/service.py`, ADR-002) | `tests/integration/test_create_booking.py::test_inv1_capacity_exceeded_reports_remaining`, `::test_half_open_intervals_allow_adjacent_bookings`; `tests/load/race_last_unit.py::test_race_for_the_last_gpu` (intermittent `httpx.ReadError` seen locally; open investigation). Property test and runtime invariant checker are planned |
| INV-2 maintenance | Table + GiST index exist | `booking` checks `maintenance_blocks` in pre-check and under lock; maintenance API is **planned** | `tests/unit/booking/test_interval_and_availability.py::test_timeline_merges_equal_neighbours_and_marks_maintenance` (unit only) |
| INV-3 well-formed | `CHECK` start < end, 15-min alignment, ≤ 14 days, quantity ≥ 1 | `services/booking/interval.py` (`check_interval`, `check_quantity`) | `tests/unit/booking/test_interval_and_availability.py`; `tests/integration/test_consistency.py::test_inv3_check_constraints`; `tests/integration/test_create_booking.py::test_rule_violations_are_422` |
| INV-4 no self-overlap | `EXCLUDE USING gist (user_id WITH =, resource_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (state IN ('PENDING','CONFIRMED','CHECKED_IN'))`; service maps `23P01` to the same code | Pre-check in `_check_invariants` for a clean error code | `tests/integration/test_create_booking.py::test_inv4_no_self_overlap`; `tests/integration/test_consistency.py::test_inv4_exclusion_constraint_is_the_backstop` |
| INV-5 legal transitions | Trigger `bookings_terminal_immutable` rejects updates of terminal rows | `state_machine.py` (`next_state`) is the only code that changes `state` | `tests/unit/booking/test_state_machine.py`; `tests/integration/test_lifecycle.py::test_cancel_twice_is_invalid_transition`; `tests/integration/test_consistency.py::test_inv5_terminal_bookings_are_immutable` |
| INV-6 idempotency | Primary key `(user_id, key)` on `idempotency_keys` | Body hash comparison + replay in `services/booking/service.py` (`_request_hash`, `_replay`, 24 h TTL) | `tests/integration/test_create_booking.py::test_inv6_idempotent_replay_and_key_reuse`, `::test_idempotency_key_is_required` |
| INV-7 audit | Trigger `audit_entries_no_update_delete` rejects UPDATE/DELETE | `audit.record()` inside the caller's transaction | `tests/integration/test_lifecycle.py::test_audit_history_has_one_entry_per_transition`; `tests/integration/test_consistency.py::test_inv7_audit_entries_cannot_be_updated_or_deleted`, `::test_asr4_failed_outbox_write_rolls_back_booking_and_audit` |

### 7.2 Key indexes (implemented in `0001_initial_schema.py`)

- `bookings`: GiST on `(resource_id, tstzrange(start_at, end_at))`; B-tree `(state, start_at)` for worker jobs; `(user_id, start_at)` for quota and "my bookings"; plus the partial `EXCLUDE` constraint for INV-4.
- `maintenance_blocks`: GiST on `(resource_id, tstzrange(start_at, end_at))`.
- `outbox`: partial index on `next_attempt_at WHERE sent_at IS NULL`.
- `resources`: `(category)` and `(department_id)`; `certifications`: `(user_id)`; `audit_entries`: `(booking_id)`.
- All timestamps are `timestamptz` in UTC (NFR-TIME-1).

---

## 8. Deployment view

### 8.1 Local / Mission 02 (`docker compose up`, NFR-PORT-1)

| Service | Image | Purpose | Status in M02 |
|---------|-------|---------|---------------|
| `postgres` | `postgres:16` | Database (application DB + `unireserve_test` created by init script) | Implemented |
| `migrate` | `unireserve:local` (runtime target) | One-shot `alembic upgrade head && python -m scripts.seed` | Implemented |
| `api` | `unireserve:local` (`uvicorn app.main:app`) | API, port 8000, writes every endpoint except planned ones | Implemented |
| `worker` | same image (`python -m workers.main`) | Background jobs `expire_pending`, `deliver_outbox`; metrics on :9100 | Implemented |
| `frontend` | `nginx:1.27-alpine` serving `frontend/` | Thin web client, port 8080 (Keycloak login) | Implemented (thin) |
| `keycloak` | `quay.io/keycloak/keycloak:26.0.7` | Fake university SSO with test users (alice, bob, maria, carl) matching the Gherkin background | Implemented |
| `mailpit` | `axllent/mailpit:v1.21` | Fake SMTP; tests read sent mails through its API | Implemented |
| `redis` | `redis:7.4-alpine` (compose profile `cache`) | Only if ADR-003 / H6 requires it | **Planned / off by default** |
| `tests` | `unireserve:dev` (compose profile `test`) | Runs `pytest tests/unit tests/integration` and the mutation script | Implemented |

### 8.2 Target (Kubernetes, M05 → M10)

`api` Deployment with HPA behind an Ingress (M07) · `worker` Deployment with ≥ 2 replicas (M07) · PostgreSQL with streaming replication and automated failover (M10, e.g. CloudNativePG) · RabbitMQ (M08) · API gateway (M05) · Prometheus, Grafana, Loki, OpenTelemetry collector (M11). The `deployment` view in `workspace.dsl` covers the local environment only; add a Kubernetes environment when it exists.

---

## 9. Cross-cutting concepts

| Concept | Decision | Supports |
|---------|----------|----------|
| **Authentication** | No separate auth service. The external SSO authenticates; the API only **validates** JWTs (signature via cached JWKS, `iss`, `aud`, `exp`) in `identity`. The course brief asks this explicitly: a separate service would add a network hop to every request without any requirement that needs it. In M05 the gateway may take over token validation. | FR-AUTH-1, NFR-SEC-1 |
| **Authorisation** | Central policy in `identity.authz` (`authorize` / `can`, deny by default); routes depend on `current_user` and call it; other users' bookings and certifications return `404` (not `403`) | FR-AUTH-4, NFR-PRIV-1, QAS-7 |
| **Errors** | RFC 9457 Problem Details with `code` and `correlationId`; handlers in `services/platform/errors.py` map `DomainError`, validation errors, HTTP exceptions and unhandled exceptions (`INTERNAL_ERROR`) | FR-BKG-2, `openapi.yaml` |
| **Time** | One injectable clock (`services/platform/clock.py`, `Clock`/`SystemClock`, FastAPI dependency `get_clock`); UTC everywhere (`UtcDateTime`, `to_utc`) | QAS-13, NFR-TIME-1 |
| **Transactions** | One transaction per command. Locks, audit and outbox inside; SMTP is only called by the worker outside the booking transaction | K-1, S-1 |
| **Observability** | **Implemented:** `ObservabilityMiddleware` (generate/propagate `X-Correlation-ID`), structured JSON logs, `/metrics` with RED metrics per route, worker job/item counters on :9100. **Planned:** invariant checker job and alerts (M11). Known gap: an unhandled 500 loses the correlation ID in the problem body | NFR-OBS-1, QAS-9 |
| **Configuration** | Environment variables prefixed `UNIRESERVE_` (`services/platform/config.py`); no secrets in the image | NFR-PORT-1 |
| **Connection pools** | Single SQLAlchemy engine pool: `db_pool_size=20`, `db_max_overflow=10`. Separate bulkhead pools are **planned** for M06 (QAS-2b, R-1) | QAS-2b, R-1 |

---

## 10. Quality attribute coverage

| Scenario | Tactic | Where | Decided in | Verified in |
|----------|--------|-------|------------|-------------|
| QAS-3 race for last GPU | Per-node row lock + re-check | booking, DB | ADR-002 (Accepted) | M02 race test (`tests/load/race_last_unit.py`, 50-run evidence in ADR-002 §5; 5 runs in CI) |
| QAS-10 Monday release | Fast-fail pre-check, `lock_timeout` | booking | ADR-002 | pre-check implemented; spike test in M06 (H7) |
| QAS-2b hot nodes | Short transactions, bulkhead pools | API, DB | ADR-002 | short transactions implemented; bulkhead pools + M06 benchmark pending |
| QAS-12 quota under parallel requests | Per-user lock, lock order user → node | booking | ADR-002 | lock implemented; concurrency test pending (M12) |
| QAS-11 jobs once | `FOR UPDATE SKIP LOCKED` | worker | this document | implemented in `expire_pending` / `deliver_due`; multi-worker test M07 |
| QAS-1 availability / search | GiST index; Redis cache if needed | booking, cache | ADR-003 (planned) | M06 (H6) |
| QAS-2 sustained booking load | Indexes, short transactions | booking, DB | ADR-002 | M06 |
| QAS-4 growth | Stateless API, horizontal scaling; cache / read replica | API | ADR-001 | M07 |
| QAS-5 DB failure | Writes refused (`503` + `Retry-After`) until failover; replication later | API, DB | T-4; ADR in M10 | M10 |
| QAS-6 mail down | Transactional outbox + retry with back-off | notification, worker | ADR-001 §3.3 | `tests/integration/test_worker_jobs.py` (`test_outbox_delivery_and_retry_with_backoff`, `test_mail_outage_does_not_affect_bookings`) |
| QAS-7 unauthorised access | Central deny-by-default policy, `404` for others' data | identity | this document | unit + integration role tests in M02; authz matrix in M04 |
| QAS-8 / 8b modifiability | Validator chain; `catalog` boundary; import-linter | policy, catalog | ADR-001 | 6 lint contracts + `test_module_boundaries.py`; change experiments M03 pending |
| QAS-9 silent violation | Invariant checker + correlation IDs | worker, platform | this document | correlation IDs + `/metrics` tested; invariant checker M11 |
| QAS-13 testability | Injectable clock | platform | this document | `tests/unit/platform/test_platform.py`; clock fixture in integration tests |

---

## 11. Decisions

| ID | Decision | Status | Record |
|----|----------|--------|--------|
| D-1 | Modular monolith, one database | **Accepted** (2026-12-18) | [ADR-001](adr/ADR-001.md) |
| D-2 | INV-1 concurrency control: node row lock, fast-fail pre-check, per-user lock, lock order user → node | **Accepted** (2026-12-19), implemented in M02 | [ADR-002](adr/ADR-002.md) |
| D-3 | Availability read path: PostgreSQL first, Redis only if measurements require it | Planned (not yet written) | ADR-003 (planned) |
| D-4 | Token validation inside the API, no auth service | Proposed; implemented in `services/identity/auth.py` | §9 (candidate ADR-004) |
| D-5 | Transactional outbox in PostgreSQL until Mission 08 | Implemented in M02 (`services/notification/`); ADR planned for M08 | ADR-001 §3.3 |
| D-6 | Worker as a separate process from the same image | Proposed; implemented in M02 (`workers/main.py`) | ADR-001 §3.3 |
| D-7 | Single PostgreSQL primary until Mission 10; writes refused during failover | Accepted risk (R-3) | `quality-attributes.md` T-4 |

---

## 12. Evolution roadmap

The architecture is meant to grow by **adding infrastructure around the monolith**, not by redesigning the booking core.

| Mission | Change | Architecture impact |
|---------|--------|--------------------|
| M02 Monolith | API + worker + PostgreSQL in compose (plus migrate, frontend, Keycloak, Mailpit); CI with unit/integration tests, import-linter and 5-run race test | **Implemented baseline** (this version); pending items recorded in [`traceability-matrix.md`](traceability-matrix.md) |
| M03 Maintainability | QAS-8 / 8b change experiments | Validates module boundaries |
| M04 API design | Review of contract, pagination, errors, authorisation matrix | `openapi.yaml` v0.3 |
| M05 API gateway | Three APIs behind one public API. Candidates: core (identity, catalog, policy, booking, audit), reporting, notification | New ADR; extraction follows module boundaries (ADR-001 §5.2) |
| M06 Performance | Load and spike tests; Redis if H6 fails; fast-fail if H7 confirms | ADR-003; tuning of S-1…S-4 |
| M07 Load balancing | N API replicas; ≥ 2 worker replicas | QAS-4, QAS-11 |
| M08 Async | Worker publishes outbox to RabbitMQ; notification consumer | Booking code unchanged |
| M09 Fault tolerance | Timeouts, retries, circuit breakers for SMTP and IdP | |
| M10 High availability | PostgreSQL replication + failover; Redis Sentinel | QAS-5, closes R-3 |
| M11 Observability | Traces (OpenTelemetry), dashboards, SLOs, invariant alert | QAS-9 |
| M12 Testing | Six test families against the scenarios in this document | |
| M13 ATAM | Evaluates this document with the utility tree in `quality-attributes.md` | |

---

## 13. Risks and open questions

| ID | Risk / question | Mitigation / next step |
|----|-----------------|------------------------|
| R-1 | Hot-node lock queueing exhausts the connection pool (QAS-10, QAS-2b) | Fast-fail pre-check, `lock_timeout`, statement timeout are implemented (ADR-002); bulkhead pools and measurement in M06 |
| R-2 | Quota overrun with parallel requests on different nodes (QAS-12) | **Decided: hard quota** with a per-user lock (ADR-002), always locked before the node. Concurrency test still planned for M12 |
| R-3 | Single PostgreSQL primary | Accepted until M10 |
| R-4 | Duplicate job execution with several workers (QAS-11) | `SKIP LOCKED` + state guard |
| R-5 | Fleet size estimates wrong (OQ-14) | Confirm with central IT |
| R-6 | Module boundaries erode | import-linter (6 contracts) in CI from M02; change experiments in M03 |
| R-7 | IdP outage blocks new sign-ins | Already-issued tokens stay valid until `exp`; JWKS cached. Logged-out users cannot sign in (accepted) |
| OQ | Does the course require a real web client, or is Swagger UI acceptable? | Ask the instructor |

---

## 14. Impact on other artefacts

| Artefact | Change | Status in v0.2 |
|----------|--------|----------------|
| `traceability-matrix.md` | Real code/test paths and statuses per requirement | Updated (Mission 01/02 docs commit; M02 contract gaps closed and retested) |
| `specifications/openapi.yaml` | GPU fields, `QuotaStatus.departmentId`, missing error codes, `x-status: planned` on unimplemented operations, five M02 contract gaps documented then closed | Updated to 0.2.0 (gap descriptions removed) |
| `specifications/business-rules.md` | BR-5 in GPU-hours; GPU domain model; ADR-002 lock/pre-check note | Updated to 0.2 |
| `adr/ADR-002.md` | Concurrency decision, evidence and status | Accepted (2026-12-19) |
| `README.md` | Mission 01/02 deliverables and how to run the stack | See `README.md` |

---

## Document history

| Version | Date | Change | Produced by |
|---------|------|--------|-------------|
| 0.1 | 2026-12-14 | Initial version: context, container and component views, runtime flows, data, deployment, roadmap | Drafted with an AI assistant from requirements v0.2, quality-attributes.md and ADR-001; **reviewed by: Soroosh Dadashi** |
| 0.2 | 2026-12-19 | Alignment with the Mission 02 implementation: actual code layout and operation status, worker jobs, tables/indexes/tests, compose services, ADR-001/ADR-002 accepted, M02 evidence and known gaps | Updated with an AI assistant from the repository code, tests and ADR-002; **reviewed by: Soroosh Dadashi** |
| 0.2.1 | 2026-12-21 | Closed the five M02 contract gaps (catalogue filter/capacity, quota rules and quota status, certification scope) and updated operation status | Updated with an AI assistant; **reviewed by: Soroosh Dadashi** |
