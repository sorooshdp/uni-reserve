# Business Rules, Invariants and Booking State Machine

> Mission 00 · Version **0.2** (GPU scope) · Applies to: UniReserve GPU booking core

> **v0.2 changes:** BR-5 and quotas are counted in **GPU-hours** (`quantity × duration`), not booked hours; the domain model describes GPU nodes (`gpuModel`, `gpuMemoryGb`, category = GPU class); "check-in / check-out" are called **claim / release** (same endpoints and state names); §3 notes where the ADR-002 locks and fast-fail pre-check sit relative to the validation order. See [`requirements.md`](../requirements.md) §9 and [`ADR-002`](../adr/ADR-002.md).

Invariants are written so that each one can later become:
- a **database constraint** where possible (Mission 02),
- a **property-based test** (Mission 12, Specification-based Testing),
- a **runtime check / alert** (Mission 11, Observability).

---

## 1. Booking state machine

```
                    ┌───────────── reject ─────────────► REJECTED
                    │
 request ──► PENDING ──── approve ──► CONFIRMED ── check-in ──► CHECKED_IN ── check-out / end ──► COMPLETED
    │           │                       │  │
    │           ├── 48h / start ──► EXPIRED │  └── start+15min, no check-in ──► NO_SHOW
    │           │                          │
    │           └── cancel ──────────────► CANCELLED ◄── cancel (user) / maintenance / retire (system)
    │                                      ▲
    └── (no approval needed) ──► CONFIRMED─┘
```

| From | Event | Actor | To | Guard |
|------|-------|-------|----|-------|
| — | `request` | User | `PENDING` | All BR-* pass, resource `requiresApproval = true` |
| — | `request` | User | `CONFIRMED` | All BR-* pass, resource `requiresApproval = false` |
| `PENDING` | `approve` | Resource Manager (owning dept.) | `CONFIRMED` | BR-3, BR-4, BR-7 re-checked |
| `PENDING` | `reject` | Resource Manager | `REJECTED` | Reason required |
| `PENDING` | `expire` | System | `EXPIRED` | now ≥ min(createdAt + 48 h, start) |
| `PENDING` / `CONFIRMED` | `cancel` | Booker, Manager, System | `CANCELLED` | `cancelReason` ∈ {`USER`, `MANAGER`, `MAINTENANCE`, `RESOURCE_RETIRED`} |
| `CONFIRMED` | `claim` (check-in) | Booker or Technician | `CHECKED_IN` | start − 15 min ≤ now ≤ start + 15 min |
| `CONFIRMED` | `mark-no-show` | System | `NO_SHOW` | now > start + 15 min and not claimed |
| `CHECKED_IN` | `release` (check-out) | Booker or Technician | `COMPLETED` | now < end; `end` is truncated up to the next 15 min boundary (releases the rest) |
| `CHECKED_IN` | `auto-complete` | System | `COMPLETED` | now ≥ end |

**Active states** (hold capacity): `PENDING`, `CONFIRMED`, `CHECKED_IN`.
**Terminal states**: `REJECTED`, `CANCELLED`, `EXPIRED`, `NO_SHOW`, `COMPLETED`.

Any other transition is invalid and must return `409 INVALID_STATE_TRANSITION`.

---

## 2. Invariants

### INV-1: Capacity is never exceeded
For every resource `r` and every instant `t`:

```
Σ { b.quantity | b.resource = r, b.state ∈ ACTIVE, b.start ≤ t < b.end }  ≤  r.capacity
```

- *Example:* GPU node with capacity 8. Bookings A (5 GPUs, 10:00–12:00) and B (3 GPUs, 11:00–13:00) are fine. A further request for 1 GPU at 11:30 must be rejected with `CAPACITY_EXCEEDED`.
- *Why it matters:* this is the system's core promise (BG-1). Violations are severity-1 incidents.
- *Enforcement:* must hold under concurrency. Application-level "check then insert" is **not sufficient** without serialisation per resource (e.g. row lock on the resource, `SERIALIZABLE` transaction, or an exclusion constraint for capacity-1 resources). The mechanism is an architecture decision for Mission 01/02 (ADR).
- *Test idea:* property-based test that generates random sequences of create/cancel/approve operations and asserts INV-1 after each step; a concurrency test with 200 parallel requests for the last unit (QAS-3).

### INV-2: No booking during maintenance
No active booking of resource `r` overlaps a maintenance block of `r`.
- Creating a maintenance block over active bookings first cancels them (FR-MNT-2) in the same transaction.

### INV-3: Well-formed bookings
`start < end`; `start` and `end` are multiples of 15 min in UTC; `1 ≤ quantity ≤ resource.capacity`; `end − start ≤ 14 days` (absolute system limit, independent of policy).

### INV-4: No self-overlap
A user never has two active bookings for the same resource whose intervals overlap. (Prevents one user grabbing all units through multiple requests and bypassing `maxQuantityPerBooking`.)

### INV-5: Legal state transitions only
State changes only follow §1. Terminal states are immutable. `updatedAt` is monotonically increasing per booking.

### INV-6: Idempotent creation
For a given `(userId, idempotencyKey)` there is at most one booking. A repeated request with the same key and the same body returns the stored response; with a *different* body it returns `422 IDEMPOTENCY_KEY_REUSED`.

### INV-7: Complete, append-only audit
Each state transition writes exactly one audit entry in the same transaction. Audit entries are never updated or deleted (retention purge after 2 years is the only exception, done by a privileged job).

---

## 3. Business rules (validated on request / approval)

| ID | Rule | Default | Error code | HTTP |
|----|------|---------|------------|------|
| BR-1 | `minDuration ≤ end − start ≤ maxDuration` | 15 min / 4 h | `DURATION_OUT_OF_RANGE` | 422 |
| BR-2 | `now + minLeadTime ≤ start ≤ now + bookingWindowDays` | 0 / 30 days | `OUTSIDE_BOOKING_WINDOW` | 422 |
| BR-3 | Valid, unexpired certification if `requiredCertification` is set (checked at request **and** approval) | — | `CERTIFICATION_REQUIRED` | 403 on request, 409 on approval |
| BR-4 | User's department ∈ `allowedDepartments` if the list is non-empty | empty = all | `DEPARTMENT_NOT_ALLOWED` | 403 |
| BR-5 | GPU-hours already booked in the ISO week of `start` for this GPU class + `quantity × duration` of the new booking ≤ quota for the user's base role | per GPU class | `QUOTA_EXCEEDED` | 422 |
| BR-6 | User not suspended | — | `USER_SUSPENDED` | 403 |
| BR-7 | Resource not retired | — | `RESOURCE_RETIRED` | 409 |
| BR-8 | `quantity ≤ maxQuantityPerBooking` | = capacity | `QUANTITY_TOO_LARGE` | 422 |
| BR-9 | Cancellation after `start − cancellationCutoff` is a *late cancellation* (flag only) | 2 h | — (flag) | — |
| BR-10 | ≥ 3 no-shows in 30 days → suspended for 14 days | — | — | — |

Invariant violations detected at request time are reported as:

| Invariant | Error code | HTTP |
|-----------|------------|------|
| INV-1 | `CAPACITY_EXCEEDED` | 409 |
| INV-2 | `RESOURCE_UNDER_MAINTENANCE` | 409 |
| INV-3 | `INVALID_INTERVAL` / `INVALID_QUANTITY` | 422 |
| INV-4 | `OVERLAPPING_OWN_BOOKING` | 409 |
| INV-5 | `INVALID_STATE_TRANSITION` | 409 |
| INV-6 | `IDEMPOTENCY_KEY_REUSED` | 422 |

**Order of validation** (so that error responses are deterministic and testable):
authentication → authorisation → INV-3 → BR-7 → BR-6 → BR-4 → BR-3 → BR-1 → BR-2 → BR-8 → BR-5 → INV-4 → INV-2 → INV-1.
Cheap, user-specific checks come first; the capacity check (needs locking) comes last.

**Where the locks sit (ADR-002, implemented in `services/booking/service.py`):** the BR chain
and `INV-4 → INV-2 → INV-1` are first run **without locks** as a fast-fail pre-check. If they
pass, the transaction takes the **per-user row lock, then the per-node row lock** (fixed order,
no deadlocks) and re-runs the same checks authoritatively; only then does it insert the booking.
A stale pre-check can therefore only reject a request, never confirm an over-capacity one.

**Manager override** (OQ-8): with `override: true` and a reason, a Resource Manager may bypass BR-1, BR-2, BR-5 and BR-8 for a booking on their department's resource. Invariants and BR-3, BR-4, BR-6, BR-7 can never be overridden.

---

## 4. Domain model (conceptual)

```
Department 1───* GPU Node (Resource) *───0..1 CertificationType
     │              │  1
     │              ├───* MaintenanceBlock
     │              └───* Booking *───1 User *───* Certification ──1 CertificationType
     │                       │1
     │                       └───* AuditEntry
     └───* QuotaRule (GPU class × role → GPU-hours/week)

Category = GPU class (e.g. gpu-rtx, gpu-a100). In v0.2 a Resource is a GPU node
(type COMPUTE only); EQUIPMENT and ROOM are kept in the model for later types.
```

| Entity | Key attributes |
|--------|----------------|
| Department | id, code, name |
| Resource (GPU node) | id, departmentId, name, type (`COMPUTE` in v0.2; `EQUIPMENT`\|`ROOM` reserved), category (GPU class), gpuModel, gpuMemoryGb, location, capacity (number of GPUs), policy{minDuration, maxDuration, bookingWindowDays, minLeadTime, requiresApproval, maxQuantityPerBooking, cancellationCutoff, allowedDepartments[], requiredCertificationTypeId}, status (`ACTIVE`\|`RETIRED`), version |
| Booking | id, resourceId, userId, start, end, quantity (GPUs), purpose, state, cancelReason, lateCancellation, idempotencyKey, createdAt, updatedAt, version |
| MaintenanceBlock | id, resourceId, start, end, reason, createdBy |
| User | id (SSO subject), email, displayName, departmentId, baseRole, scopedRoles[], strikes[] (planned), suspendedUntil |
| Certification | userId, certificationTypeId, grantedBy, validUntil, revokedAt |
| QuotaRule | departmentId, category (GPU class), role, gpuHoursPerWeek (API field `hoursPerWeek`) |
| AuditEntry | id, bookingId, actorId, at, fromState, toState, reason, override |

## Document history

| Version | Date | Change | Produced by |
|---------|------|--------|-------------|
| 0.1 | 2026-12-03 | Initial business rules, invariants and state machine (Mission 00) | Team |
| 0.2 | 2026-12-19 | GPU scope: BR-5 in GPU-hours; domain model with `gpuModel`/`gpuMemoryGb` and GPU classes; claim/release wording; ADR-002 lock/pre-check note | Updated with an AI assistant from requirements v0.2 and the M02 implementation; **reviewed by: Soroosh Dadashi** |
