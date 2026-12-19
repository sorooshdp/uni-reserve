# User Stories and Acceptance Criteria

> Mission 00 (Gherkin baseline) · **Updated in Mission 01 → v0.2** · Scope: GPU reservation only
> Format: user story + Gherkin scenarios. Every scenario has an ID (`AC-<story>.<n>`) referenced by [`traceability-matrix.md`](traceability-matrix.md); scenarios backed by automated tests are listed there.

## What changed in v0.2

Confirmed: the v0.1 file still describes the pre-scope-reduction system (`SEM-01`, an electron microscope in department `PHY`, booked hours instead of GPU-hours). This is exactly the drift [`requirements.md`](requirements.md) §9 flagged. Changes below:

| # | Change |
|---|--------|
| D-1 | Replaced `SEM-01` (microscope, dept `PHY`) with **`A100-01`** (GPU node, dept **`CS`**), `requiresApproval: true`, `requiredCertification: "A100 fair-use training"`. Affects US-1, 6, 7, 8, 11, 13, 15. |
| D-2 | `maria` is `RESOURCE_MANAGER` of `CS`; `carl` is `TECHNICIAN` of `CS` (not a resource manager). AC-7.3 now uses `carl` as technician; cross-department tests use `PHY`. These names match `scripts/seed.py`. |
| D-3 | `GPU-01` (dept `CS`) now has `category: "gpu-rtx"`; `A100-01` has `category: "gpu-a100"` — distinct GPU classes, so category-filter scenarios are meaningful (AC-1.1). |
| D-4 | US-10 reworded as **claim / release** instead of check-in / check-out (requirements v0.2 C-5). The API `operationId`s (`checkInBooking`, `checkOutBooking`) are unchanged — only the Gherkin verbs and the story wording change. |
| D-5 | US-12 (quotas) rewritten in **GPU-hours** (`quantity × duration`, requirements v0.2 C-4). Added **AC-12.4**, which only a GPU-hours quota catches (a single large booking that a plain hour-count would miss). |
| D-6 | **AC-2.4 added**: `FR-AVL-2` (search by free GPUs) was promoted to Must in requirements v0.2 and had no scenario before. |
| D-7 | **AC-13.1b added**: a non-`COMPUTE` resource type must be rejected (`422`), since requirements v0.2 restricts the catalogue to `COMPUTE`. `AC-13.1` now creates a GPU node, not the generic `XRD-01`. |
| D-8 | US-15 / AC-15.2 utilisation fields renamed to GPU-hours (`availableGpuHours`, `bookedGpuHours`, `usedGpuHours`, `noShowGpuHours`), matching `FR-REP-1` v0.2. |

No AC IDs were removed or renumbered; only `AC-12.4` and `AC-13.1b` are new and `AC-2.4` fills a gap. Existing links in `traceability-matrix.md` stay valid (updated separately, see that file's v0.2 changes).

**Common background used by the scenarios** (unless a scenario says otherwise):

```gherkin
Background:
  Given the current time is "2026-12-07T09:00:00Z"
  And department "CS" exists
  And department "PHY" exists
  And resource "GPU-01" of department "CS" has type COMPUTE, category "gpu-rtx", capacity 8,
      maxDuration 4h, minDuration 15m, bookingWindowDays 30, requiresApproval false
  And resource "GPU-02" of department "CS" has type COMPUTE, category "gpu-rtx", capacity 4
  And resource "A100-01" of department "CS" has type COMPUTE, category "gpu-a100", capacity 4,
      maxDuration 8h, requiresApproval true, requiredCertification "A100 fair-use training"
  And user "alice" is a STUDENT in department "CS"
  And user "bob" is a STUDENT in department "CS"
  And user "maria" is a RESOURCE_MANAGER of department "CS"
  And user "carl" is a TECHNICIAN of department "CS"
```

---

## US-1: Search resources
**As a** student, **I want to** search for resources by type, category and department **so that** I can find a GPU class I can use without asking around.
*Requirements:* FR-RES-2, FR-RES-4

```gherkin
Scenario: AC-1.1 Filter by GPU class
  When alice searches resources with category "gpu-a100"
  Then the result contains "A100-01"
  And the result does not contain "GPU-01"

Scenario: AC-1.2 Retired resources are hidden by default
  Given resource "GPU-02" of department "CS" is RETIRED
  When alice searches resources with category "gpu-rtx"
  Then the result does not contain "GPU-02"

Scenario: AC-1.3 Policy is visible
  When alice views resource "A100-01"
  Then she sees requiresApproval = true and requiredCertification = "A100 fair-use training"
```

## US-2: See availability
**As a** user, **I want to** see when GPUs are free **so that** I can pick a slot that will succeed.
*Requirements:* FR-AVL-1, FR-AVL-2, FR-AVL-3

```gherkin
Scenario: AC-2.1 Remaining capacity is shown
  Given bob has a CONFIRMED booking of 5 units on "GPU-01" from "2026-12-08T10:00Z" to "2026-12-08T12:00Z"
  When alice requests availability of "GPU-01" from "2026-12-08T08:00Z" to "2026-12-08T14:00Z"
  Then the interval 10:00–12:00 shows remainingCapacity 3
  And the intervals 08:00–10:00 and 12:00–14:00 show remainingCapacity 8

Scenario: AC-2.2 Other bookers are anonymous
  When alice requests availability of "GPU-01"
  Then the response contains no user identifiers or names

Scenario: AC-2.3 Range limit
  When alice requests availability of "GPU-01" for a range of 32 days
  Then the response is 422 with code "RANGE_TOO_LARGE"

Scenario: AC-2.4 Search by free GPUs (new, FR-AVL-2 — promoted to Must in v0.2)
  Given bob has a CONFIRMED booking of 3 units on "GPU-01" from "10:00" to "12:00" on 2026-12-08
  When alice searches availability for category "gpu-rtx" with quantity 5 from "10:00" to "12:00" on 2026-12-08
  Then the result contains "GPU-01" with remainingCapacity 5
  When alice searches availability for category "gpu-rtx" with quantity 6 for the same interval
  Then the result does not contain "GPU-01"
```

## US-3: Book a GPU node that needs no approval
**As a** student, **I want to** book GPUs for a time slot **so that** I can run my experiment with a guaranteed reservation.
*Requirements:* FR-BKG-1, FR-BKG-2, FR-BKG-3, INV-1, INV-3, BR-1, BR-2, BR-8

```gherkin
Scenario: AC-3.1 Immediate confirmation
  When alice books 2 units of "GPU-01" from "2026-12-08T10:00Z" to "2026-12-08T12:00Z"
  Then the response is 201
  And the booking state is CONFIRMED
  And an audit entry "null -> CONFIRMED" by alice exists

Scenario: AC-3.2 Capacity exceeded
  Given bob has a CONFIRMED booking of 7 units on "GPU-01" from "10:00" to "12:00" on 2026-12-08
  When alice books 2 units of "GPU-01" from "11:00" to "13:00" on 2026-12-08
  Then the response is 409 with code "CAPACITY_EXCEEDED"
  And no booking is created

Scenario: AC-3.3 Adjacent bookings do not conflict (half-open intervals)
  Given bob has a CONFIRMED booking of 8 units on "GPU-01" from "10:00" to "12:00" on 2026-12-08
  When alice books 1 unit of "GPU-01" from "12:00" to "13:00" on 2026-12-08
  Then the response is 201

Scenario Outline: AC-3.4 Invalid intervals and durations
  When alice books 1 unit of "GPU-01" from "<start>" to "<end>"
  Then the response is <status> with code "<code>"
  Examples:
    | start                | end                  | status | code                   |
    | 2026-12-08T12:00Z    | 2026-12-08T10:00Z    | 422    | INVALID_INTERVAL       |
    | 2026-12-08T10:07Z    | 2026-12-08T11:00Z    | 422    | INVALID_INTERVAL       |
    | 2026-12-08T10:00Z    | 2026-12-08T15:00Z    | 422    | DURATION_OUT_OF_RANGE  |
    | 2026-12-06T10:00Z    | 2026-12-06T11:00Z    | 422    | OUTSIDE_BOOKING_WINDOW |
    | 2027-01-20T10:00Z    | 2027-01-20T11:00Z    | 422    | OUTSIDE_BOOKING_WINDOW |

Scenario: AC-3.5 Quantity larger than capacity
  When alice books 9 units of "GPU-01"
  Then the response is 422 with code "INVALID_QUANTITY"

Scenario: AC-3.6 No overlapping own booking
  Given alice has a CONFIRMED booking of 1 unit on "GPU-01" from "10:00" to "12:00" on 2026-12-08
  When alice books 1 unit of "GPU-01" from "11:00" to "13:00" on 2026-12-08
  Then the response is 409 with code "OVERLAPPING_OWN_BOOKING"
```

## US-4: Safe retries
**As a** user on a flaky connection, **I want** a retried booking request not to create a second booking **so that** I don't waste capacity or quota.
*Requirements:* FR-BKG-4, INV-6

```gherkin
Scenario: AC-4.1 Same key, same body
  When alice sends POST /bookings with Idempotency-Key "k-123" and a valid body
  And alice sends the same request again with Idempotency-Key "k-123"
  Then both responses are 201 with the same booking id
  And exactly one booking exists for alice

Scenario: AC-4.2 Same key, different body
  Given alice has sent POST /bookings with Idempotency-Key "k-123"
  When alice sends POST /bookings with Idempotency-Key "k-123" and a different interval
  Then the response is 422 with code "IDEMPOTENCY_KEY_REUSED"

Scenario: AC-4.3 Missing key
  When alice sends POST /bookings without an Idempotency-Key header
  Then the response is 400 with code "IDEMPOTENCY_KEY_REQUIRED"
```

## US-5: Concurrency guarantee
**As a** resource manager, **I want** the system to never double-book a GPU node, even when many people book at once, **so that** a confirmation can be trusted.
*Requirements:* NFR-CONS-1, INV-1, QAS-3, QAS-10

```gherkin
Scenario: AC-5.1 Race for the last GPU
  Given "GPU-01" has 7 of 8 units booked from "10:00" to "12:00" on 2026-12-08
  When 200 different users concurrently book 1 unit of "GPU-01" for that interval
  Then exactly 1 response is 201
  And 199 responses are 409 with code "CAPACITY_EXCEEDED"
  And no response is 5xx
  And INV-1 holds for "GPU-01"
```

## US-6: Request a restricted GPU node
**As a** researcher, **I want to** request time on the A100 node **so that** the resource manager can approve it if I'm onboarded.
*Requirements:* FR-BKG-3, BR-3, BR-4, OQ-1, OQ-11

```gherkin
Scenario: AC-6.1 Onboarded user gets a pending booking that holds capacity
  Given alice holds a valid certification "A100 fair-use training"
  When alice books "A100-01" from "2026-12-09T09:00Z" to "2026-12-09T11:00Z"
  Then the response is 201 with state PENDING
  And availability of "A100-01" from 09:00 to 11:00 shows remainingCapacity 3

Scenario: AC-6.2 User without onboarding is rejected immediately
  Given bob holds no certification "A100 fair-use training"
  When bob books "A100-01"
  Then the response is 403 with code "CERTIFICATION_REQUIRED"

Scenario: AC-6.3 Expired onboarding
  Given alice's certification "A100 fair-use training" expired on "2026-12-01"
  When alice books "A100-01"
  Then the response is 403 with code "CERTIFICATION_REQUIRED"
```

## US-7: Approve or reject requests
**As a** resource manager, **I want to** see and decide pending requests for my department **so that** only eligible use happens.
*Requirements:* FR-APR-1, FR-APR-2, FR-APR-4, FR-AUTH-4

```gherkin
Scenario: AC-7.1 Approve
  Given alice has a PENDING booking on "A100-01"
  When maria approves it
  Then the booking state is CONFIRMED
  And alice is notified "booking confirmed"

Scenario: AC-7.2 Reject requires a reason
  Given alice has a PENDING booking on "A100-01"
  When maria rejects it without a reason
  Then the response is 422 with code "REASON_REQUIRED"
  When maria rejects it with reason "Node reserved for a scheduled benchmark"
  Then the booking state is REJECTED and capacity is released

Scenario: AC-7.3 Technicians cannot decide
  Given user "carl" is a TECHNICIAN of department "CS"
  When carl approves alice's PENDING booking on "A100-01"
  Then the response is 403

Scenario: AC-7.4 Onboarding revoked before approval
  Given alice has a PENDING booking on "A100-01"
  And alice's certification "A100 fair-use training" has been revoked
  When maria approves it
  Then the response is 409 with code "CERTIFICATION_REQUIRED"
  And the booking stays PENDING

Scenario: AC-7.5 Students cannot approve
  When alice approves her own PENDING booking
  Then the response is 403
```

## US-8: Pending requests expire
**As a** user, **I want** undecided requests to expire **so that** capacity isn't blocked forever.
*Requirements:* FR-APR-3

```gherkin
Scenario: AC-8.1 Expire after 48h
  Given alice created a PENDING booking on "A100-01" at "2026-12-07T09:00Z" starting "2026-12-20T09:00Z"
  When the time becomes "2026-12-09T09:00Z"
  Then the booking state is EXPIRED
  And alice is notified "request expired"

Scenario: AC-8.2 Expire at start time if sooner
  Given alice created a PENDING booking at "2026-12-07T09:00Z" starting "2026-12-07T15:00Z"
  When the time becomes "2026-12-07T15:00Z"
  Then the booking state is EXPIRED
```

## US-9: Cancel a booking
**As a** user, **I want to** cancel a booking I no longer need **so that** others can use the GPUs.
*Requirements:* FR-BKG-6, BR-9, INV-5

```gherkin
Scenario: AC-9.1 Cancel in time
  Given alice has a CONFIRMED booking on "GPU-01" starting "2026-12-08T10:00Z"
  When alice cancels it at "2026-12-07T09:00Z"
  Then the booking state is CANCELLED with cancelReason USER and lateCancellation false

Scenario: AC-9.2 Late cancellation is flagged
  Given the cancellationCutoff of "GPU-01" is 2h
  And alice has a CONFIRMED booking on "GPU-01" starting "2026-12-07T10:00Z"
  When alice cancels it at "2026-12-07T09:00Z"
  Then the booking state is CANCELLED and lateCancellation is true

Scenario: AC-9.3 Terminal states are final
  Given alice has a COMPLETED booking
  When alice cancels it
  Then the response is 409 with code "INVALID_STATE_TRANSITION"

Scenario: AC-9.4 Users cannot cancel others' bookings
  Given bob has a CONFIRMED booking
  When alice cancels bob's booking
  Then the response is 404
```

## US-10: Claim, release, no-shows
**As a** researcher, **I want** to claim my reserved GPUs when I start using them, and no-shows to be released automatically, **so that** idle reservations don't waste GPU capacity.
*Requirements:* FR-USE-1, FR-USE-2, FR-USE-3, FR-USE-4, BR-10

> *v0.2 wording:* "check-in" → **claim** (`POST /bookings/{id}/check-in`, same endpoint), "check-out" → **release** (`POST /bookings/{id}/check-out`, same endpoint). See [`requirements.md`](requirements.md) C-5.

```gherkin
Scenario: AC-10.1 Claim window
  Given alice has a CONFIRMED booking on "GPU-01" from "10:00" to "12:00" today
  When alice claims it at "09:50"
  Then the booking state is CHECKED_IN

Scenario: AC-10.2 Too early
  Given alice has a CONFIRMED booking on "GPU-01" from "10:00" to "12:00" today
  When alice claims it at "09:30"
  Then the response is 409 with code "CHECK_IN_WINDOW_CLOSED"

Scenario: AC-10.3 No-show
  Given alice has a CONFIRMED booking on "GPU-01" from "10:00" to "12:00" today
  When the time becomes "10:16" and alice has not claimed it
  Then the booking state is NO_SHOW
  And alice has 1 strike
  And the 10:15–12:00 capacity is available again

Scenario: AC-10.4 Suspension after 3 no-shows
  Given alice has 3 strikes within the last 30 days
  When alice books 1 unit of "GPU-01"
  Then the response is 403 with code "USER_SUSPENDED"

Scenario: AC-10.5 Early release frees time
  Given alice is CHECKED_IN on "GPU-01" from "10:00" to "12:00"
  When alice releases it at "10:40"
  Then the booking state is COMPLETED with end "10:45"
  And availability from 10:45 to 12:00 includes alice's units again
```

## US-11: Maintenance
**As a** cluster operator, **I want to** block a GPU node for repairs or driver updates **so that** nobody books a node that isn't working.
*Requirements:* FR-MNT-1, FR-MNT-2, INV-2

```gherkin
Scenario: AC-11.1 Block without conflicts
  When maria creates a maintenance block on "A100-01" from "2026-12-10T08:00Z" to "2026-12-10T17:00Z"
  Then booking "A100-01" in that interval returns 409 with code "RESOURCE_UNDER_MAINTENANCE"

Scenario: AC-11.2 Block over existing bookings needs confirmation
  Given alice has a CONFIRMED booking on "A100-01" on 2026-12-10 from 09:00 to 11:00
  When maria creates a maintenance block over that interval without confirmCancellations
  Then the response is 409 with code "CONFLICTING_BOOKINGS" listing alice's booking
  When maria repeats the request with confirmCancellations = true
  Then the block is created
  And alice's booking is CANCELLED with cancelReason MAINTENANCE
  And alice is notified
```

## US-12: Quotas
**As a** department, **we want** weekly GPU-hour quotas on scarce classes **so that** access is fair.
*Requirements:* FR-POL-2 (Must, promoted in v0.2), FR-POL-3, BR-5

> *v0.2 wording:* quotas are counted in **GPU-hours** (`quantity × duration`), not booked hours. See [`requirements.md`](requirements.md) C-4.

```gherkin
Scenario: AC-12.1 Quota exceeded
  Given the quota for category "gpu-rtx" and role STUDENT is 20 GPU-hours per week
  And alice has CONFIRMED "gpu-rtx" bookings totalling 18 GPU-hours this week
  When alice books 2 units of "GPU-01" for 2 hours this week
  Then the response is 422 with code "QUOTA_EXCEEDED"
  # 2 units x 2h = 4 GPU-hours; 18 + 4 = 22 > 20

Scenario: AC-12.2 Remaining quota visible
  When alice requests her quota status
  Then she sees category "gpu-rtx" with used 18 GPU-hours and remaining 2 GPU-hours

Scenario: AC-12.3 Cancelled bookings don't count
  Given alice cancels a 1-hour booking of 2 units of "gpu-rtx" this week (2 GPU-hours)
  Then her used quota decreases by 2 GPU-hours

Scenario: AC-12.4 Quota counts GPU-hours, not booking count (new, tests C-4 directly)
  Given the quota for category "gpu-rtx" and role STUDENT is 20 GPU-hours per week
  And alice has no "gpu-rtx" bookings this week
  When alice books 8 units of "GPU-01" for 3 hours this week in a single request
  Then the response is 422 with code "QUOTA_EXCEEDED"
  # 8 units x 3h = 24 GPU-hours > 20, even though it is only one booking
  # (within GPU-01 capacity 8 and maxDuration 4h, so BR-5 is the rule that fails)
```

## US-13: Manage the GPU catalogue
**As a** resource manager, **I want to** add, edit and retire GPU nodes and their policies **so that** the catalogue matches reality.
*Requirements:* FR-RES-1, FR-RES-3

```gherkin
Scenario: AC-13.1 Create a GPU node
  When maria creates resource "GPU-V100-01" in department "CS" with type COMPUTE, category "gpu-v100", capacity 2
  Then the response is 201 and the resource is searchable

Scenario: AC-13.1b Non-COMPUTE types are rejected (new, v0.2 scope reduction)
  When maria creates a resource in department "CS" with type ROOM
  Then the response is 422 with code "VALIDATION_ERROR"

Scenario: AC-13.2 Cannot manage other departments
  When maria creates a resource in department "PHY"
  Then the response is 403

Scenario: AC-13.3 Retire cancels future bookings
  Given alice has a CONFIRMED future booking on "A100-01"
  When maria retires "A100-01"
  Then alice's booking is CANCELLED with cancelReason RESOURCE_RETIRED
  And booking "A100-01" returns 409 with code "RESOURCE_RETIRED"

Scenario: AC-13.4 Capacity cannot drop below existing commitments
  Given "GPU-01" has 6 units booked at some future time
  When a manager sets the capacity of "GPU-01" to 4
  Then the response is 409 with code "CAPACITY_BELOW_COMMITTED"
```

## US-14: Notifications
**As a** user, **I want** e-mails about my bookings **so that** I don't miss changes.
*Requirements:* FR-NOT-1, FR-NOT-2, FR-NOT-4, QAS-6

```gherkin
Scenario: AC-14.1 Reminder
  Given alice has a CONFIRMED booking starting at "14:00"
  When the time becomes "13:00"
  Then alice receives a reminder e-mail

Scenario: AC-14.2 Mail outage does not block booking
  Given the mail service is unavailable
  When alice books 1 unit of "GPU-01"
  Then the response is 201 within normal latency
  And the confirmation e-mail is delivered after the mail service recovers
```

## US-15: Audit trail and reports
**As a** department head, **I want** usage reports and a full history **so that** I can justify GPU purchases and resolve disputes.
*Requirements:* FR-AUD-1, FR-AUD-2, FR-REP-1, INV-7

```gherkin
Scenario: AC-15.1 Every transition is audited
  Given alice books "A100-01" and maria approves it and alice claims it and releases it
  When maria views the audit history of that booking
  Then she sees 4 entries in order: null->PENDING, PENDING->CONFIRMED, CONFIRMED->CHECKED_IN, CHECKED_IN->COMPLETED

Scenario: AC-15.2 Monthly utilisation in GPU-hours (v0.2, FR-REP-1)
  When maria requests the utilisation report for "A100-01" for "2026-12"
  Then she receives availableGpuHours, bookedGpuHours, usedGpuHours and noShowGpuHours

Scenario: AC-15.3 Students cannot read audit history of others
  When alice requests the audit history of bob's booking
  Then the response is 404
```

## US-16: Authentication
**As the** university, **we want** all access via central SSO **so that** accounts are managed in one place.
*Requirements:* FR-AUTH-1, FR-AUTH-2, NFR-SEC-1

```gherkin
Scenario: AC-16.1 No token
  When an anonymous client calls GET /resources
  Then the response is 401

Scenario: AC-16.2 Department from SSO claims
  Given the SSO token for "alice" contains department "MATH"
  When alice calls GET /users/me
  Then her department is "MATH"
```

---

## Document history

| Version | Date | Change | Produced by |
|---------|------|--------|-------------|
| 0.1 | 2026-12-03 | Initial acceptance criteria (Mission 00) | Team |
| 0.2 | 2026-12-19 | GPU-only scope: SEM-01 → A100-01, GPU-hour quotas, claim/release wording, AC-2.4/12.4/13.1b added | Drafted with an AI assistant from v0.1 and requirements.md v0.2; **reviewed by: Soroosh Dadashi** |
