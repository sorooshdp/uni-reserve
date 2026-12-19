# UniReserve: Requirements Specification

> Mission 01 (*Architecture Under Pressure*): update of the Mission 00 specification
> Version 0.2 · Status: Draft for team review · Last updated: 2026-12-14

UniReserve is our instance of the course reference system (CampusFlow in the lab slides). From v0.2 on, it is a **university-wide GPU reservation system**: students and staff reserve GPUs on shared GPU nodes owned by departments. It is the single system all lab missions build on, from a 100-user pilot in one department up to 100,000 users across the whole university.

Related documents:

- [`acceptance-criteria.md`](acceptance-criteria.md): user stories with Gherkin acceptance criteria (**needs v0.2 update, see §9**)
- [`quality-attributes.md`](../research/quality-attributes.md): quality attribute priorities, utility tree, trade-offs (Mission 01)
- [`architecture.md`](architecture.md) and [`adr/`](adr/): architecture and decisions (Mission 01)
- [`specifications/`](specifications/): OpenAPI contract, business rules and invariants, quality attribute scenarios
- [`traceability-matrix.md`](traceability-matrix.md): requirement → story → API → design → code → test

---

## 0. What changed in v0.2

| # | Change | Reason |
|---|--------|--------|
| C-1 | **Scope reduced to GPU reservation.** Rooms and lab equipment are out of scope. | Team decision (Mission 01): keep the hardest part of the problem (high contention, fairness, peak load), drop breadth. |
| C-2 | The `type` field stays in the domain model and API; v1 accepts only `COMPUTE`. | Re-adding other resource types later must not need a redesign (NFR-MAINT-1). |
| C-3 | `category` = **GPU class** (e.g. `gpu-a100`, `gpu-rtx`). Hardware attributes added (GPU model, GPU memory). | Users choose by GPU class; quotas are naturally per class. |
| C-4 | **Quotas are counted in GPU-hours** (quantity × duration), not booked hours. | 8 GPUs for 4 h must cost more than 1 GPU for 4 h. Otherwise BR-5 does not prevent hogging. |
| C-5 | **Check-in = explicit "claim"** via the API; check-out = early release. | Nobody is physically present at a GPU node; no-show detection needs a defined signal. |
| C-6 | **Count-based units**: a booking holds *N* GPUs of a node, not specific GPU indices. | Simplest model that satisfies INV-1; index assignment only matters with provisioning (out of scope, OQ-7). |
| C-7 | Certifications kept, reinterpreted as **cluster onboarding** (e.g. "A100 fair-use training"). | Keeps the approval and eligibility flows (BR-3, FR-APR-4), which are architecturally interesting. |
| C-8 | FR-AVL-2 (search by free GPUs) and FR-POL-2 (quotas) **promoted to Must**. | Both are central to the GPU use case (problems P1, P3). |
| C-9 | Growth table re-estimated for a GPU fleet (§1.5). | v0.1 assumed 20,000 resources; a GPU fleet is ~two orders of magnitude smaller, so load concentrates on far fewer rows. |
| C-10 | New §8: architecturally significant requirements (input to Mission 01). | Mission 01 requires every architecture decision to trace back to requirements and acceptance criteria. |

No requirement IDs were removed or renumbered, so existing traceability links stay valid.

---

## 1. Problem framing

### 1.1 Current situation (as-is)

GPU servers are bought by departments and research groups and shared informally: spreadsheets, chat channels ("who is on gpu-03?"), e-mail to the group admin, or simply logging in and checking `nvidia-smi`. This causes:

| # | Problem | Consequence |
|---|---------|-------------|
| P1 | No single view of which GPU nodes exist and when GPUs are free | Users ask around; GPUs sit idle in one group while another waits |
| P2 | Conflicting use: two users start jobs on the same GPUs | Out-of-memory crashes, lost training runs, conflicts between groups |
| P3 | No enforcement of fair use | A few users monopolise GPUs for days, especially before deadlines |
| P4 | Reserved-but-unused GPUs are invisible | Reserved slots are wasted with no consequence |
| P5 | No usage data | Departments cannot justify buying GPUs or plan capacity |
| P6 | Access to expensive nodes (e.g. A100) is approved by e-mail | Slow, untraceable, lost when staff are away |

### 1.2 Goal (to-be)

A single, trustworthy GPU reservation service where **a confirmed booking is a guarantee**: the GPUs will be free, the user is allowed to use them, and nobody else holds them at the same time.

### 1.3 Business goals and success measures

| ID | Goal | Measure (end of first full semester) |
|----|------|--------------------------------------|
| BG-1 | Eliminate conflicting GPU reservations | 0 confirmed bookings exceeding node capacity (verified by invariant check job) |
| BG-2 | Increase GPU utilisation | Used GPU-hours / available GPU-hours up ≥ 20 % vs. baseline survey |
| BG-3 | Reduce waste from no-shows | No-show rate < 10 % of confirmed bookings |
| BG-4 | Reduce admin effort for approvals | Median approval decision time < 24 h; no approvals by e-mail |
| BG-5 | Provide usage evidence for planning | Monthly GPU utilisation report per department available self-service |

### 1.4 Scope

**In scope:**

- Catalogue of GPU nodes owned by departments (GPU class, model, memory, number of GPUs)
- Availability view and search by free GPUs
- Time-slot booking of *N* GPUs on one node
- Booking policies: duration limits, booking window, GPU-hour quotas, onboarding certification, approval
- Approval workflow for restricted GPU classes
- Claim (check-in), early release (check-out) and no-show handling
- Maintenance blocks (driver / CUDA updates, hardware faults)
- Notifications (e-mail)
- Audit log and utilisation reports

**Out of scope (explicitly):**

- Rooms, lab equipment and any non-GPU resource (v0.2 scope reduction; model stays extensible, C-2)
- Provisioning or enforcement on the machine: creating accounts, SSH keys, containers, Slurm/Kubernetes jobs, or blocking unbooked use. UniReserve grants only the *time reservation* (OQ-7)
- Assigning specific GPU indices (C-6, OQ-10)
- Bookings spanning several nodes (multi-node training), see OQ-4
- Payment, charge-back, invoicing
- Recurring bookings (OQ-3)
- Native mobile apps

### 1.5 Growth scenario

The mission narrative requires growth from 100 to 100,000 users. GPU fleet sizes below are **estimates (Assumption, OQ-14)** to be confirmed with central IT.

| Stage | Users | GPU fleet | Peak traffic (estimate) |
|-------|-------|-----------|-------------------------|
| Pilot (1 department) | 100 | ~5 nodes / ~30 GPUs | < 5 req/s |
| Faculty rollout | 5,000 | ~40 nodes / ~250 GPUs | ~50 req/s |
| University-wide | 100,000 | ~200 nodes / ~1,200 GPUs | ~500 req/s; spikes ~2,000 req/s when popular slots open (e.g. Monday 08:00, deadline weeks) |

**Architectural consequence:** compared to v0.1 (20,000 resources), the same traffic now hits ~100× fewer resources. At a 2,000 req/s spike that is ~10 req/s per node on average, and much more on popular classes (A100). Write contention per node (INV-1), not data volume, is the main scaling risk. See §8 and `quality-attributes.md`.

---

## 2. Stakeholders

| ID | Stakeholder | Role in system | Main concerns |
|----|-------------|----------------|---------------|
| SH-1 | **Student** (BSc/MSc/PhD) | Books GPUs for coursework and thesis experiments | Find free GPUs quickly, fair access, clear rules |
| SH-2 | **Academic staff / Researcher** | Books GPUs, often more and longer | Reliable reservations for experiments and paper deadlines |
| SH-3 | **Resource Manager** (per department) | Owns the department's GPU nodes, sets policies and quotas, approves requests | Fairness, utilisation, low admin effort |
| SH-4 | **Cluster Operator** (role `TECHNICIAN`) | Operates GPU nodes, records maintenance, can claim/release on behalf of users | Know who uses which node, block nodes for updates and repairs |
| SH-5 | **System Administrator** (central IT) | Operates the platform, manages roles and departments | Availability, security, observability |
| SH-6 | **Department Head / University Management** | Consumes reports | GPU utilisation evidence for purchasing |
| SH-7 | **Data Protection Officer** | Indirect | GDPR-style handling of personal data, retention |
| SH-8 | **University Identity Provider (SSO)** | External system | Authentication, user attributes (department, role) |
| SH-9 | **University Mail Service** | External system | Delivery of notifications |

Roles used in the system (unchanged, so the API contract stays stable): `STUDENT`, `STAFF`, `RESOURCE_MANAGER` (department-scoped), `TECHNICIAN` (department-scoped; called *Cluster Operator* in prose), `SYSTEM_ADMIN`.

---

## 3. Glossary

| Term | Definition |
|------|------------|
| **GPU node** (Resource) | A bookable GPU server owned by exactly one department. Resource `type` = `COMPUTE`. |
| **GPU class** (`category`) | Grouping of nodes with comparable GPUs, e.g. `gpu-a100`, `gpu-v100`, `gpu-rtx`. Quotas and search work per class. |
| **Capacity** | Number of GPUs in a node (typically 1–8). |
| **GPU unit** | One GPU of a node. Units of a node are interchangeable (count-based, C-6). |
| **Booking** | A reservation of `quantity` GPUs on one node for a half-open interval `[start, end)`. |
| **Active booking** | A booking in state `PENDING`, `CONFIRMED` or `CHECKED_IN`. Active bookings **hold capacity**. |
| **GPU-hour** | `quantity × duration in hours`. Unit for quotas and reports. |
| **Claim** (check-in) | Explicit API call by the booker (or a Cluster Operator) stating that the reserved GPUs are being used. State `CHECKED_IN`. |
| **Release** (check-out) | Ending a claimed booking early; remaining time (rounded up to 15 min) is freed. |
| **Slot granularity** | Bookings start and end on multiples of 15 minutes (UTC-aligned). |
| **Booking policy** | Per-node rules: min/max duration, booking window, approval requirement, eligibility, cancellation cutoff, max GPUs per booking. |
| **Quota** | Maximum booked GPU-hours per user per GPU class per ISO week. |
| **Certification** | Record that a user completed a cluster onboarding (e.g. "A100 fair-use training"). Granted by a Resource Manager, optionally expiring. |
| **Maintenance block** | Interval during which a node cannot be booked (driver/CUDA update, hardware fault). |
| **No-show** | A confirmed booking not claimed within 15 min after start. |
| **Strike** | Penalty counter; one per no-show. |

---

## 4. Functional requirements

Priority uses MoSCoW: **M** = Must, **S** = Should, **C** = Could. Column *v0.2*: `=` unchanged · `Δ` reworded for GPU scope · `↑` promoted.

### 4.1 Identity and access (FR-AUTH)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-AUTH-1 | The system shall authenticate users via the university SSO (OIDC). No local passwords. | M | = |
| FR-AUTH-2 | The system shall derive a user's department and base role (`STUDENT`/`STAFF`) from SSO claims on each login. | M | = |
| FR-AUTH-3 | A System Administrator shall grant and revoke `RESOURCE_MANAGER` and `TECHNICIAN` (Cluster Operator) roles scoped to a department. | M | Δ |
| FR-AUTH-4 | Every API operation shall enforce role- and department-based authorisation as defined in the OpenAPI spec (`x-roles`). | M | = |

### 4.2 GPU node catalogue (FR-RES)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-RES-1 | A Resource Manager shall create, update and retire GPU nodes of their department, with: name, GPU class, GPU model, GPU memory (GB), number of GPUs (capacity), location (data centre / rack), description, booking policy, and optional required certification. Resource types other than `COMPUTE` shall be rejected in v1. | M | Δ |
| FR-RES-2 | Any authenticated user shall list and search GPU nodes by text, GPU class, GPU model, department and location. | M | Δ |
| FR-RES-3 | Retiring a node shall prevent new bookings and cancel future active bookings with reason `RESOURCE_RETIRED`, notifying affected users. | M | = |
| FR-RES-4 | A node shall expose its booking policy to users so they understand the rules before booking. | S | = |
| FR-RES-5 | A Resource Manager shall attach usage guides to a node (access instructions, installed software stack). | C | Δ |

### 4.3 Availability (FR-AVL)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-AVL-1 | A user shall view the availability of a GPU node for a time range (max 31 days), returned as free/busy intervals with remaining GPUs. | M | Δ |
| FR-AVL-2 | A user shall search for nodes of a GPU class that have at least *N* free GPUs for a given interval. | **M** (was S) | ↑ |
| FR-AVL-3 | Availability shall not reveal the identity of other bookers to users without manager rights (privacy). | M | = |

### 4.4 Booking (FR-BKG)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-BKG-1 | A user shall request a booking of *N* GPUs on one node for an interval, with an optional purpose text. | M | Δ |
| FR-BKG-2 | The system shall validate a request against all business rules (§5) and reject it with a specific machine-readable error code if any rule fails. | M | = |
| FR-BKG-3 | If the node does not require approval and all rules pass, the booking shall be `CONFIRMED` immediately; otherwise it shall be `PENDING`. | M | = |
| FR-BKG-4 | Booking creation shall be idempotent: repeating a request with the same `Idempotency-Key` within 24 h returns the original result and creates no new booking. | M | = |
| FR-BKG-5 | A user shall list their own bookings filtered by state and time range. | M | = |
| FR-BKG-6 | A user shall cancel their own `PENDING` or `CONFIRMED` booking. Cancelling later than the node's cancellation cutoff counts as a late cancellation (recorded, no strike in v1). | M | = |
| FR-BKG-7 | A user shall change the interval or number of GPUs of a `PENDING` or `CONFIRMED` booking as an atomic cancel-and-rebook (the original is kept if the new request fails). | S | Δ |
| FR-BKG-8 | When a request fails only because capacity is full, the user shall be able to join a waitlist; when GPUs free up, the first waitlisted user is notified and has 30 min to confirm. | C | = |

### 4.5 Approval (FR-APR)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-APR-1 | A Resource Manager shall see all `PENDING` bookings for their department's nodes, oldest first. | M | = |
| FR-APR-2 | A Resource Manager shall approve or reject a `PENDING` booking; rejection requires a reason. | M | = |
| FR-APR-3 | A `PENDING` booking not decided within 48 h, or by its start time (whichever comes first), shall become `EXPIRED` and release its GPUs. | M | = |
| FR-APR-4 | Approval shall re-check eligibility at decision time (the onboarding certification may have been revoked meanwhile). | M | = |

### 4.6 Usage: claim, release, no-show (FR-USE)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-USE-1 | The booker or a Cluster Operator shall **claim** a `CONFIRMED` booking by an explicit API call from 15 min before start until 15 min after start. | M | Δ |
| FR-USE-2 | A `CONFIRMED` booking not claimed by start + 15 min shall become `NO_SHOW`, release its remaining time, and add one strike to the booker. | M | Δ |
| FR-USE-3 | A user with ≥ 3 strikes in the last 30 days shall be suspended from creating new bookings for 14 days. | S | = |
| FR-USE-4 | A `CHECKED_IN` booking shall become `COMPLETED` when the user **releases** it or automatically at its end time. Early release frees the remaining time. | M | Δ |

### 4.7 Maintenance (FR-MNT)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-MNT-1 | A Resource Manager or Cluster Operator shall create a maintenance block for a node with a reason (e.g. driver update, hardware fault). | M | Δ |
| FR-MNT-2 | Creating a maintenance block that overlaps active bookings shall require explicit confirmation and then cancel those bookings with reason `MAINTENANCE`, notifying the users. | M | = |

### 4.8 Certifications and quotas (FR-POL)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-POL-1 | A Resource Manager shall grant and revoke onboarding certifications to users, optionally with an expiry date. | M | Δ |
| FR-POL-2 | A Resource Manager shall configure weekly **GPU-hour** quotas per GPU class and per base role. | **M** (was S) | ↑ Δ |
| FR-POL-3 | A user shall see their used and remaining GPU-hours per GPU class for the current week. | S | Δ |

### 4.9 Notifications (FR-NOT)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-NOT-1 | The system shall e-mail the booker when a booking is confirmed, rejected, expired, cancelled by the system, or marked no-show. | M | = |
| FR-NOT-2 | The system shall send a reminder 1 h before a confirmed booking starts. | S | = |
| FR-NOT-3 | The system shall notify Resource Managers of new pending requests (immediately or as a daily digest, configurable). | S | = |
| FR-NOT-4 | Notification delivery failures shall not fail or delay the booking operation that triggered them. | M | = |

### 4.10 Audit and reporting (FR-AUD / FR-REP)

| ID | Requirement | Prio | v0.2 |
|----|-------------|------|------|
| FR-AUD-1 | Every booking state change shall be recorded in an append-only audit log with actor, timestamp, previous state, new state and reason. | M | = |
| FR-AUD-2 | A Resource Manager shall view the audit history of any booking on their department's nodes. | M | = |
| FR-REP-1 | A Resource Manager / Department Head shall get a utilisation report per node and month in GPU-hours: available, booked, used (claimed) and no-show. | S | Δ |
| FR-REP-2 | Reports shall be exportable as CSV. | C | = |

---

## 5. Business rules and invariants (summary)

Full definitions, rationale and enforcement points are in [`specifications/business-rules.md`](specifications/business-rules.md) (BR-5 and the check-in wording must be updated there, see §9).

**Invariants** must hold *at every point in time* for the stored data, under any concurrency. Unchanged from v0.1:

| ID | Invariant |
|----|-----------|
| **INV-1** | For every GPU node and every instant *t*, the sum of `quantity` over active bookings covering *t* is ≤ the node's `capacity`. **GPU capacity is never exceeded.** |
| **INV-2** | No active booking overlaps a maintenance block of the same node. |
| **INV-3** | Every booking satisfies `start < end`, both aligned to 15 min, and `1 ≤ quantity ≤ capacity`. |
| **INV-4** | A user never has two active bookings on the same node with overlapping intervals. |
| **INV-5** | A booking's state only changes along the state machine in `business-rules.md`; terminal states (`REJECTED`, `CANCELLED`, `EXPIRED`, `NO_SHOW`, `COMPLETED`) never change again. |
| **INV-6** | One `Idempotency-Key` per user maps to at most one booking. |
| **INV-7** | The audit log is append-only; every state change has exactly one audit entry. |

**Business rules** checked when a booking is requested or approved:

| ID | Rule | v0.2 |
|----|------|------|
| BR-1 | Duration within the node's `[minDuration, maxDuration]`. | = |
| BR-2 | Start is at least `minLeadTime` (default 0) in the future and at most `bookingWindowDays` (default 30) ahead. | = |
| BR-3 | If the node requires an onboarding certification, the user holds a valid, unexpired one at request time *and* at approval time. | Δ |
| BR-4 | If the node is restricted to departments, the user belongs to one of them. | = |
| BR-5 | GPU-hours already booked by the user in the ISO week of `start` for this GPU class + `quantity × duration` of the new booking ≤ the user's quota for that class and role. | **Δ** (was hours) |
| BR-6 | The user is not suspended (FR-USE-3). | = |
| BR-7 | The node is not retired. | = |
| BR-8 | `quantity ≤ maxQuantityPerBooking` (default = capacity). | = |

---

## 6. Non-functional requirements

Each NFR is refined into a measurable six-part scenario in [`specifications/quality-attribute-scenarios.md`](specifications/quality-attribute-scenarios.md). Prioritisation and trade-offs are in [`quality-attributes.md`](../research/quality-attributes.md) (Mission 01).

| ID | Quality attribute | Requirement | Scenario |
|----|-------------------|-------------|----------|
| NFR-PERF-1 | Performance | Availability queries and GPU search: p95 ≤ 300 ms, p99 ≤ 800 ms at 500 req/s. | QAS-1 |
| NFR-PERF-2 | Performance | Booking creation: p95 ≤ 500 ms at 100 req/s sustained, **including when traffic concentrates on a few popular nodes**. | QAS-2 |
| NFR-CONS-1 | Consistency / correctness | Under any concurrency INV-1…INV-7 hold; with 200 concurrent requests for the last free GPU of a node, exactly one succeeds. | QAS-3 |
| NFR-SCAL-1 | Scalability | Grow from 100 to 100,000 users by adding instances, without redesigning the booking core; throughput scales ≥ 70 % linearly up to 4 API instances. | QAS-4 |
| NFR-AVAIL-1 | Availability | 99.5 % monthly availability for booking and availability APIs during semester; RTO ≤ 15 min, RPO ≤ 1 min. | QAS-5 |
| NFR-REL-1 | Reliability | Failure of the mail service must not affect booking operations; notifications are delivered at-least-once within 5 min after recovery. | QAS-6 |
| NFR-SEC-1 | Security | All endpoints authenticated (except health); authorisation enforced server-side; OWASP API Top 10 reviewed. | QAS-7 |
| NFR-PRIV-1 | Privacy | Other users' identities are visible only to managers / operators of the owning department; personal data in audit logs retained ≤ 2 years. | QAS-7 |
| NFR-MAINT-1 | Maintainability / Modifiability | A new booking-policy rule, or a new resource type (re-adding rooms/equipment), can be added by changing ≤ 1 module plus tests, within 2 person-days. | QAS-8 |
| NFR-OBS-1 | Observability | Every request has a correlation ID; RED metrics (rate, errors, duration) per endpoint; an invariant-violation or error-rate alert fires within 5 min. | QAS-9 |
| NFR-USAB-1 | Usability | A first-time student can find and book free GPUs in ≤ 2 min without help (measured on the API-level flow plus any thin client). | — |
| NFR-PORT-1 | Deployability | Whole system runs locally with one `docker compose up`; production target is Kubernetes. | — |
| NFR-TIME-1 | Correctness (time) | All times stored and exchanged in UTC (RFC 3339); clients render in the university's local time zone. DST transitions must not create or lose slots. | — |

QAS-1 and QAS-4 still use v0.1 data volumes (20,000 resources, 2 M bookings). They are re-estimated for the GPU fleet in `quality-attributes.md` (see §9).

### 6.1 Quality attribute priorities

The initial v0.1 ranking is kept below as input. The **justified ranking, utility tree and trade-off analysis** now live in `quality-attributes.md` and support ADR-001.

1. **Consistency of bookings** (INV-1)
2. **Availability** of booking during peak release times
3. **Performance** of availability search (read-heavy, ~20:1 read:write)
4. **Modifiability** (departments keep inventing new policies)
5. **Observability**
6. Scalability beyond the faculty stage

Known tensions (sharper with the GPU scope): strict per-node serialisation for INV-1 vs. throughput when everyone targets the same few nodes; caching availability vs. showing GPUs as free when they are already taken.

---

## 7. Assumptions and open questions

Decisions made to remove ambiguity are marked **Assumption** and should be confirmed with the instructor or a stakeholder. If one changes, update this file and the traceability matrix.

| ID | Question | Current answer | Status |
|----|----------|----------------|--------|
| OQ-1 | Does a `PENDING` booking hold capacity? | **Assumption: yes.** Otherwise two conflicting requests could both be approved. Pending bookings expire after 48 h (FR-APR-3). | Kept |
| OQ-2 | Do staff get priority over students (pre-emption)? | **Assumption: no pre-emption in v1.** Priority via different quotas / booking windows per role. | Kept |
| OQ-3 | Recurring bookings (e.g. weekly course lab on GPUs)? | Out of scope for v1; the data model must allow a `seriesId` later. | Kept |
| OQ-4 | Can a booking span several nodes (multi-node training)? | **No in v1.** One booking = GPUs on one node. Users book each node separately (not atomic). | Δ |
| OQ-5 | Late cancellation penalties? | Recorded, no strike in v1. | Kept |
| OQ-6 | Time zone of the university? | Single time zone; stored in UTC. | Kept |
| OQ-7 | Is a booking enforced on the machine (provisioning, blocking unbooked use)? | **No.** Reservation only; integration with Slurm/Kubernetes is future work. | Δ |
| OQ-8 | Can a manager override rules (e.g. extra GPU-hours for a visitor)? | **Assumption: yes**, via `override=true` with a mandatory reason, recorded in the audit log. INV-1…INV-4 can never be overridden. | Kept |
| OQ-9 | What does "check-in" mean for a remote GPU node? | **Decided: explicit claim API call** (existing `check-in` endpoint, renamed in prose only). Automatic detection via GPU telemetry is future work. | New |
| OQ-10 | Count-based GPUs or specific GPU indices? | **Decided: count-based** in v1. Index assignment becomes relevant only with provisioning (OQ-7). | New |
| OQ-11 | Keep certifications? | **Decided: yes**, as cluster onboarding. Can be switched off per node (`requiredCertificationTypeId = null`). | New |
| OQ-12 | Training jobs often run longer than 4 h. What max duration? | **Assumption:** per-node policy; default stays 4 h, managers may set up to 24 h. Absolute limit 14 days (INV-3) unchanged. | New, confirm |
| OQ-13 | Quota unit? | **Decided: GPU-hours** (quantity × duration) per GPU class and ISO week. | New |
| OQ-14 | Real fleet size per stage? | **Assumption:** estimates in §1.5. Confirm with central IT; affects QAS-1/QAS-4 numbers. | New, confirm |

---

## 8. Architecturally significant requirements (input to Mission 01)

Requirements that shape the architecture. Each Mission 01 decision (ADR) must cite the rows it addresses. Decision IDs below are **planned** and confirmed in `architecture.md` / `adr/`.

| ASR | From | Why it is architecturally significant | Scenario / AC | Addressed by (planned) |
|-----|------|----------------------------------------|---------------|------------------------|
| ASR-1 GPU capacity never exceeded under concurrency | INV-1, NFR-CONS-1, FR-BKG-1 | Needs serialisation per node that works across 2+ API instances; few hot nodes make contention high | QAS-3, AC-3.2, AC-5.1 | ADR-002 concurrency control (row lock / serializable / slot table / exclusion constraint) |
| ASR-2 Fast, read-heavy availability and GPU search | NFR-PERF-1, FR-AVL-1, FR-AVL-2 | ~20:1 read:write, spikes at popular times; staleness must stay ≤ 5 s | QAS-1, AC-2.1 | ADR-003 availability read path (Redis cache) |
| ASR-3 Growth 100 → 100,000 users without redesign | NFR-SCAL-1 | Requires a stateless API that scales horizontally and a booking core that is not redesigned | QAS-4 | ADR-001 architecture style (modular monolith) |
| ASR-4 Booking, state change and audit are atomic | INV-2, INV-7, FR-AUD-1, FR-MNT-2 | Simplest with one database transaction; argues against splitting booking and audit into separate services early | AC-15.1, AC-11.2 | ADR-001 |
| ASR-5 New policy rules without touching the booking core | NFR-MAINT-1, FR-BKG-2 | Needs a validator-chain module boundary between `booking` and `policy` | QAS-8 | ADR-001 module boundaries |
| ASR-6 Notifications never block bookings | FR-NOT-4, NFR-REL-1 | Requires asynchronous delivery; RabbitMQ only arrives in Mission 08 | QAS-6, AC-14.2 | Transactional outbox in PostgreSQL + worker (M01), RabbitMQ (M08) |
| ASR-7 Time-driven state changes | FR-APR-3, FR-USE-2, FR-USE-4, FR-NOT-2 | Needs a worker process; jobs must not run twice when replicated | AC-8.1, AC-10.3 | Worker container in `architecture.md` |
| ASR-8 Department-scoped authorisation | FR-AUTH-4, NFR-SEC-1, NFR-PRIV-1 | Central, deny-by-default policy used by every module | QAS-7, AC-7.3, AC-13.2 | `identity` module + authorisation policy (`architecture.md`) |
| ASR-9 Detect silent invariant violations | NFR-OBS-1 | Needs correlation IDs, metrics and an invariant-checker job from the start | QAS-9 | `architecture.md`; detailed in Mission 11 |

---

## 9. Impact on other artefacts (to do in Mission 01)

| Artefact | Required change |
|----------|-----------------|
| `acceptance-criteria.md` | Replace `SEM-01` (microscope, department PHY) with an approval-required GPU node, e.g. `GPU-A100-01`, capacity 4, `requiresApproval: true`, `requiredCertification: "A100-onboarding"`. Affected: AC-1.1, AC-1.3, AC-6.x, AC-7.x, AC-8.x, AC-11.x, AC-13.1, AC-13.3, AC-15.x. Use GPU classes (`gpu-a100`, `gpu-rtx`) instead of category `gpu`. Rewrite AC-12.x in GPU-hours. Add scenarios for FR-AVL-2 (now Must) and a GPU-hour quota case (e.g. 4 GPUs × 3 h = 12 GPU-hours). Reword check-in/out as claim/release in AC-10.x. |
| `specifications/business-rules.md` | BR-5 in GPU-hours; check-in/check-out described as claim/release; domain model: `Resource` gains `gpuModel`, `gpuMemoryGB`; `QuotaRule.hoursPerWeek` → `gpuHoursPerWeek`. |
| `specifications/openapi.yaml` | `ResourceInput`: add `gpuModel`, `gpuMemoryGB`; capacity maximum 1024 → 16; reject non-`COMPUTE` types (422 `VALIDATION_ERROR`); `listResources`: add `gpuModel` filter; `QuotaRule` / `QuotaStatus` in GPU-hours; category examples → GPU classes. Bump to 0.2.0 and re-validate. |
| `specifications/quality-attribute-scenarios.md` | Re-estimate QAS-1 and QAS-4 environment for ~200 nodes; add a hot-node variant of QAS-2 (load concentrated on 5 % of nodes). |
| `traceability-matrix.md` | Fill the design column from §8; set status `SPEC` → `DES` for rows covered by Mission 01 decisions; mark FR-AVL-2 and FR-POL-2 as Must. |
| `research/` | Use the GPU-only spec for the L0–L3 levels in `experimental-design.md`; record the architecture hypothesis (H5) from Mission 01. |

---

## Document history

| Version | Date | Change | Produced by |
|---------|------|--------|-------------|
| 0.1 | 2026-12-03 | Initial specification (Mission 00) | Team |
| 0.2 | 2026-12-14 | GPU-only scope, GPU-hour quotas, claim semantics, ASR table (Mission 01) | Drafted with an AI assistant from v0.1 and the Mission 01 brief; **reviewed by: Soroosh Dadashi** |
