# Traceability Matrix

> Mission 00 · Version 0.1 → **Updated in Mission 01/02 → v0.2**
> Links every requirement → user story / acceptance criteria → API operation → design element → code → test.

**Status legend:** `SPEC` = specified only · `DES` = designed, not implemented · `IMPL` = implemented, partially tested or with noted gaps · `TEST` = implemented and covered by passing automated tests.
Paths below are the files that actually exist at the time of writing. "—" means no implementation/test exists yet.

## What changed in v0.2

| # | Change |
|---|--------|
| T-1 | **Design element** and **Code** columns now point at the real module layout under `services/` and `workers/`, replacing the earlier planned paths. |
| T-2 | **Statuses set from the implementation and the test suite** at the time of writing, not from the plan. `IMPL` marks partial implementations and the gap is stated in the row. |
| T-3 | **Priority corrected**: `FR-AVL-2` and `FR-POL-2` are **Must** in requirements v0.2 (were Should in v0.1). Marked `↑`. |
| T-4 | **New AC rows added**: `AC-2.4` (FR-AVL-2), `AC-12.4` (FR-POL-2/BR-5, GPU-hours), `AC-13.1b` (scope: non-`COMPUTE` rejection). See [`acceptance-criteria.md`](acceptance-criteria.md) v0.2. |
| T-5 | **INV-1/NFR-CONS-1 enforcement point** now records the mechanism from [`adr/ADR-002.md`](adr/ADR-002.md): per-node row lock (`FOR UPDATE` on the resource row), fast-fail pre-check, plus per-user lock for quotas. |
| T-6 | Terminology updated from room/equipment examples to GPU wording where the v0.1 text was resource-type-specific. |
| T-7 | All five M02 contract/implementation gaps closed: `gpuModel` filter, capacity cap 16 (API + migration `0002`), 404 on unknown department quota PUT, caller-department quota filter, and department-scoped certification management. |

---

## 1. Functional requirements

| Req | Prio (v0.2) | Story / AC | API operation(s) | Design element | Code | Test | Status |
|-----|:--:|-----------|------------------|----------------|------|------|:--:|
| FR-AUTH-1 | M | US-16 / AC-16.1 | all (`bearerAuth`) | `identity`: JWT validation | `services/identity/auth.py`, `services/platform/schemas.py` | `tests/unit/identity/test_auth.py::test_valid_token_is_accepted`, `::test_invalid_tokens_are_rejected`; `tests/integration/test_identity_and_catalog.py::test_missing_and_invalid_tokens_are_401` | TEST |
| FR-AUTH-2 | M | US-16 / AC-16.2 | `getCurrentUser` | `identity`: SSO claim mapping, first-login user/department upsert | `services/identity/routes.py`, `services/identity/models.py` | `tests/integration/test_identity_and_catalog.py::test_current_user_from_claims_and_local_roles`, `::test_first_login_creates_user_and_department`, `::test_token_without_department_claim_is_403` | TEST |
| FR-AUTH-3 | M | — | — (not implemented) | `identity`: scoped roles (`scoped_roles` table exists; no admin endpoints) | `services/identity/models.py` | — | SPEC |
| FR-AUTH-4 | M | AC-7.3, AC-7.5, AC-9.4, AC-13.2, AC-15.3 | all (`x-roles`) | `identity`: authorisation policy, FastAPI dependency on every route | `services/identity/authz.py`, route deps in `services/*/routes.py` | `tests/unit/identity/test_auth.py::test_deny_by_default`, `::test_roles_are_department_scoped`, `::test_technician_views_but_does_not_approve`, `::test_admin_views_everything_but_does_not_approve`; role checks across `tests/integration/test_identity_and_catalog.py` and `test_lifecycle.py` | IMPL (endpoint × role matrix not exhaustive) |
| FR-RES-1 | M | US-13 / AC-13.1, AC-13.1b, AC-13.2, AC-13.4 | `createResource`; `updateResource` planned | `catalog`: create/get/list; non-`COMPUTE` types rejected; capacity 1–16 | `services/catalog/routes.py`, `services/catalog/api.py`, `services/catalog/models.py`, `services/catalog/schemas.py` | `tests/integration/test_identity_and_catalog.py::test_resource_manager_creates_node_in_own_department`, `::test_create_node_is_denied_for_students_and_other_departments`, `::test_only_compute_nodes_in_v1`, `::test_capacity_is_bounded_to_16`; `tests/integration/test_consistency.py::test_resource_capacity_check_constraint` | IMPL (create + `COMPUTE`-only + capacity bound done; `updateResource` and AC-13.4 missing) |
| FR-RES-2 | M | US-1 / AC-1.1, AC-1.2 | `listResources`, `getResource` | `catalog`: search by text/type/category/GPU model/department/location | `services/catalog/routes.py` (`list_resources`) | `tests/integration/test_identity_and_catalog.py::test_ac_1_1_filter_by_category`, `::test_ac_1_1_filter_by_gpu_model`, `::test_ac_1_2_retired_resources_hidden_by_default` | TEST |
| FR-RES-3 | M | US-13 / AC-13.3 | `retireResource` | `booking` (cancels future bookings) + `catalog` status change | — (not implemented) | — | DES |
| FR-RES-4 | S | US-1 / AC-1.3 | `getResource` | `catalog`: `BookingPolicy` in `ResourceOut` | `services/catalog/schemas.py`, `services/catalog/routes.py` | `tests/integration/test_identity_and_catalog.py::test_ac_1_3_policy_is_visible` | TEST |
| FR-RES-5 | C | — | — | — | — | — | SPEC |
| FR-AVL-1 | M | US-2 / AC-2.1, AC-2.3 | `getResourceAvailability` | `booking`: availability timeline | `services/booking/availability.py`, `services/booking/routes.py` | `tests/unit/booking/test_interval_and_availability.py::test_timeline_matches_ac_2_1`, `::test_fourteen_days_is_the_limit`; `tests/integration/test_availability.py::test_ac_2_1_remaining_capacity_is_shown`, `::test_ac_2_3_range_limit` | TEST |
| FR-AVL-2 | **M** ↑ (was S) | US-2 / AC-2.4 | `searchAvailability` | `booking`: search nodes of a GPU class with ≥ N free GPUs | `services/booking/routes.py`, `services/booking/availability.py` | `tests/integration/test_availability.py::test_search_finds_nodes_with_enough_free_gpus` | TEST |
| FR-AVL-3 | M | US-2 / AC-2.2 | `getResourceAvailability` | `booking`: anonymous projection | `services/booking/routes.py`, `services/booking/schemas.py` | `tests/integration/test_availability.py::test_ac_2_2_other_bookers_are_anonymous` | TEST |
| FR-BKG-1 | M | US-3 / AC-3.1 | `createBooking` | `booking`: create use case under node lock | `services/booking/service.py` (`create_booking`), `services/booking/routes.py` | `tests/integration/test_create_booking.py::test_booking_without_approval_is_confirmed_with_audit_and_outbox`, `::test_booking_on_restricted_node_is_pending_and_holds_capacity` | TEST |
| FR-BKG-2 | M | US-3 / AC-3.2–3.6 | `createBooking` | `policy`: ordered validator chain, called through `services/policy/ports.py` | `services/policy/validators.py` (`run_chain`), `services/policy/ports.py` | `tests/unit/policy/test_validators.py::test_chain_order_matches_business_rules`, `::test_first_violation_follows_order`; `tests/integration/test_create_booking.py::test_rule_violations_are_422`, `::test_validation_order_is_deterministic` | TEST |
| FR-BKG-3 | M | US-3 / AC-3.1, US-6 / AC-6.1 | `createBooking` | `booking`: state machine | `services/booking/state_machine.py`, `services/booking/service.py` | `tests/unit/booking/test_state_machine.py::test_initial_state_depends_on_approval`, `::test_legal_transitions`; `tests/integration/test_create_booking.py::test_booking_without_approval_is_confirmed_with_audit_and_outbox`, `::test_booking_on_restricted_node_is_pending_and_holds_capacity` | TEST |
| FR-BKG-4 | M | US-4 / AC-4.1–4.3 | `createBooking`; `rescheduleBooking` planned | `booking`: idempotency keys (`idempotency_keys` table, 24 h TTL) | `services/booking/service.py` (`_request_hash`, `_replay`), `services/booking/models.py` (`IdempotencyKey`), `migrations/versions/0001_initial_schema.py` | `tests/integration/test_create_booking.py::test_inv6_idempotent_replay_and_key_reuse`, `::test_idempotency_key_is_required` | TEST (create only; `rescheduleBooking` not implemented) |
| FR-BKG-5 | M | — | `listBookings`, `getBooking` | `booking`: visibility-scoped queries | `services/booking/routes.py`, `services/booking/service.py` (`get_visible`) | `tests/integration/test_lifecycle.py::test_list_bookings_shows_only_own_unless_department_staff`, `::test_other_students_cannot_see_or_cancel` | TEST |
| FR-BKG-6 | M | US-9 / AC-9.1–9.4 | `cancelBooking` | `booking`: cancel use case + state machine | `services/booking/service.py` (`cancel_booking`), `services/booking/state_machine.py`, `services/booking/routes.py` | `tests/integration/test_lifecycle.py::test_owner_cancels_and_late_cancellation_is_flagged`, `::test_cancel_twice_is_invalid_transition`, `::test_cancel_frees_capacity`, `::test_other_students_cannot_see_or_cancel`, `::test_manager_cancel_notifies_booker` | TEST |
| FR-BKG-7 | S | — | `rescheduleBooking` | `booking`: atomic cancel-and-rebook | — (not implemented) | — | DES |
| FR-BKG-8 | C | — | — | waitlist | — | — | SPEC |
| FR-APR-1 | M | US-7 | `getApprovalQueue` | `booking`: approval queue query | `services/booking/routes.py` (`get_approval_queue`) | `tests/integration/test_lifecycle.py::test_approval_queue_and_approve` | TEST |
| FR-APR-2 | M | US-7 / AC-7.1, AC-7.2 | `approveBooking`, `rejectBooking` | `booking`: decision use cases + state machine | `services/booking/service.py` (`approve_booking`, `reject_booking`), `services/booking/routes.py` | `tests/integration/test_lifecycle.py::test_approval_queue_and_approve`, `::test_reject_requires_reason`, `::test_student_cannot_approve_own_booking` | TEST |
| FR-APR-3 | M | US-8 / AC-8.1, AC-8.2 | — (worker job) | `booking`: `expire_pending`; `worker`: job loop | `services/booking/service.py` (`expire_pending`), `workers/main.py` | `tests/integration/test_worker_jobs.py::test_pending_booking_expires_after_48_hours` (AC-8.2 start-time expiry not separately asserted) | IMPL |
| FR-APR-4 | M | US-7 / AC-7.4 | `approveBooking` | `booking`: re-validates through `policy` approval chain at decision time | `services/booking/service.py` (`_decide`), `services/policy/validators.py` (`run_approval_chain`) | `tests/integration/test_lifecycle.py::test_approval_rechecks_certification`; `tests/unit/policy/test_validators.py::test_approval_chain_reports_conflicts` | TEST |
| FR-USE-1 | M | US-10 / AC-10.1, AC-10.2 | `checkInBooking` | `booking`: claim window | — (not implemented) | — | DES |
| FR-USE-2 | M | US-10 / AC-10.3 | — (worker job) | `worker`: no-show job | — (not implemented) | — | DES |
| FR-USE-3 | S | US-10 / AC-10.4 | `createBooking` | `policy`: suspension check (BR-6); strike accumulation not implemented | `services/policy/validators.py` (`br6_not_suspended`) | `tests/unit/policy/test_validators.py::test_br6_suspension_ends`; `tests/integration/test_create_booking.py::test_br6_suspended_user` | IMPL (check only; no strikes table/accumulation) |
| FR-USE-4 | M | US-10 / AC-10.5 | `checkOutBooking` | `booking`: release + auto-complete worker | — (not implemented) | — | DES |
| FR-MNT-1 | M | US-11 / AC-11.1 | `createMaintenanceBlock`, `listMaintenanceBlocks` | `booking`: maintenance; table and availability marking exist | `services/booking/availability.py` (marks maintenance), migration table `maintenance_blocks` | `tests/unit/booking/test_interval_and_availability.py::test_timeline_merges_equal_neighbours_and_marks_maintenance` | DES (no API) |
| FR-MNT-2 | M | US-11 / AC-11.2 | `createMaintenanceBlock` | `booking`: transactional cancel under node lock | — (not implemented) | — | DES |
| FR-POL-1 | M | US-6 / AC-6.2, AC-6.3 | `listCertifications`, `grantCertification`, `revokeCertification` | `policy`: certifications; grant/revoke/list scoped to the manager's department | `services/policy/routes.py`, `services/policy/models.py` | `tests/integration/test_lifecycle.py::test_certification_grant_and_list`, `::test_certification_management_is_department_scoped`, `::test_approval_rechecks_certification`; `tests/integration/test_create_booking.py::test_br3_certification_required` | TEST |
| FR-POL-2 | **M** ↑ (was S) | US-12 / AC-12.1, AC-12.4 | `listQuotaRules`, `replaceQuotaRules` | `policy`: weekly GPU-hour quotas, enforced by BR-5 | `services/policy/routes.py`, `services/policy/models.py`, `services/policy/validators.py` (`br5_quota`) | `tests/unit/policy/test_validators.py::test_br5_counts_gpu_hours_not_hours`; `tests/integration/test_create_booking.py::test_br5_quota_in_gpu_hours`, `::test_manager_override_bypasses_quota_but_not_invariants`; `tests/integration/test_lifecycle.py::test_quota_rules_replace_and_unknown_department` | TEST |
| FR-POL-3 | S | US-12 / AC-12.2 | `getMyQuota` | `policy`: used/remaining GPU-hours for the week, filtered to caller's department | `services/policy/routes.py` (`get_my_quota`), `services/booking/usage_reader.py` | `tests/integration/test_lifecycle.py::test_my_quota`, `::test_my_quota_is_filtered_to_callers_department` | TEST |
| FR-NOT-1 | M | US-7 / AC-7.1, US-11 / AC-11.2 | — (events via outbox) | `notification`: outbox + SMTP sender; `worker` delivers | `services/notification/models.py`, `services/notification/sender.py`, `services/booking/service.py` (`_notify`), `workers/main.py` | `tests/integration/test_lifecycle.py::test_manager_cancel_notifies_booker`; `tests/integration/test_worker_jobs.py::test_outbox_delivery_and_retry_with_backoff` | IMPL (confirmed/approved/rejected/cancelled/expired enqueued; delivery tested) |
| FR-NOT-2 | S | US-14 / AC-14.1 | — (scheduled) | `worker`: reminder job | — (not implemented) | — | DES |
| FR-NOT-3 | S | — | — | `notification`: manager digest | — (not implemented) | — | SPEC |
| FR-NOT-4 | M | US-14 / AC-14.2 | `createBooking` | `booking` writes outbox in the same transaction; `worker` delivers with retry/back-off | `services/booking/service.py` (`_notify`), `services/notification/models.py`, `workers/main.py` | `tests/integration/test_consistency.py::test_asr4_failed_outbox_write_rolls_back_booking_and_audit`; `tests/integration/test_worker_jobs.py::test_outbox_delivery_and_retry_with_backoff`, `::test_mail_outage_does_not_affect_bookings` | TEST |
| FR-AUD-1 | M | US-15 / AC-15.1 | all state-changing ops | `audit`, written in the caller's transaction (INV-7) | `services/booking/service.py` (`_transition`), `services/audit/models.py`, `services/audit/api.py` | `tests/integration/test_create_booking.py::test_booking_without_approval_is_confirmed_with_audit_and_outbox`; `tests/integration/test_lifecycle.py::test_audit_history_has_one_entry_per_transition`; `tests/integration/test_consistency.py::test_inv7_audit_entries_cannot_be_updated_or_deleted` | TEST |
| FR-AUD-2 | M | US-15 / AC-15.1, AC-15.3 | `getBookingAudit` | `booking` checks visibility (404 for others) then reads `audit` | `services/booking/routes.py` (`get_booking_audit`), `services/booking/service.py` (`get_visible`), `services/audit/api.py` | `tests/integration/test_lifecycle.py::test_audit_history_has_one_entry_per_transition`, `::test_other_students_cannot_see_or_cancel` | TEST |
| FR-REP-1 | S | US-15 / AC-15.2 | `getUtilizationReport` | `reporting` (planned read-only views), GPU-hours fields | — (not implemented) | — | DES |
| FR-REP-2 | C | — | `getUtilizationReport` (text/csv) | `reporting` (planned) | — (not implemented) | — | SPEC |

---

## 2. Invariants and business rules

| Rule | Story / AC | API operation(s) | Enforcement point | Test | Status |
|------|-----------|------------------|--------------------|------|:--:|
| INV-1 | AC-3.2, AC-3.3, AC-5.1, AC-6.1 | `createBooking`, `approveBooking` | Per-node row lock (`SELECT ... FOR UPDATE` on the resource row) + fast-fail pre-check; per-user lock for quota, per ADR-002; implemented in `services/booking/service.py` (`_check_invariants`, `create_booking`) | `tests/integration/test_create_booking.py::test_inv1_capacity_exceeded_reports_remaining`, `::test_half_open_intervals_allow_adjacent_bookings`; `tests/load/race_last_unit.py::test_race_for_the_last_gpu` (flaky in local runs; see review) | TEST (runtime invariant checker job not implemented) |
| INV-2 | AC-11.1, AC-11.2 | `createBooking` (maintenance create planned) | Availability timeline reads `maintenance_blocks`; maintenance API not implemented | `tests/unit/booking/test_interval_and_availability.py::test_timeline_merges_equal_neighbours_and_marks_maintenance` | DES |
| INV-3 | AC-3.4, AC-3.5 | `createBooking` | Request validation (`services/booking/interval.py`) + DB CHECK constraints | `tests/unit/booking/test_interval_and_availability.py`; `tests/integration/test_consistency.py::test_inv3_check_constraints`; `tests/integration/test_create_booking.py::test_rule_violations_are_422` | TEST |
| INV-4 | AC-3.6 | `createBooking` | Validator + `EXCLUDE USING gist` constraint (`services/booking/service.py` handles `23P01`) | `tests/integration/test_create_booking.py::test_inv4_no_self_overlap`; `tests/integration/test_consistency.py::test_inv4_exclusion_constraint_is_the_backstop` | TEST |
| INV-5 | AC-9.3 | all transition endpoints | State machine (`services/booking/state_machine.py`) | `tests/unit/booking/test_state_machine.py::test_terminal_states_never_change`; `tests/integration/test_lifecycle.py::test_cancel_twice_is_invalid_transition`; `tests/integration/test_consistency.py::test_inv5_terminal_bookings_are_immutable` | TEST |
| INV-6 | AC-4.1, AC-4.2 | `createBooking` | `idempotency_keys` unique key + request hash in `services/booking/service.py` | `tests/integration/test_create_booking.py::test_inv6_idempotent_replay_and_key_reuse` | TEST |
| INV-7 | AC-15.1 | all state changes | Audit insert in the same transaction (`services/booking/service.py` `_transition`, `services/audit/models.py`) | `tests/integration/test_lifecycle.py::test_audit_history_has_one_entry_per_transition`; `tests/integration/test_consistency.py::test_asr4_failed_outbox_write_rolls_back_booking_and_audit`, `::test_inv7_audit_entries_cannot_be_updated_or_deleted` | TEST |
| BR-1 | AC-3.4 | `createBooking` | `services/policy/validators.py::br1_duration` | `tests/unit/policy/test_validators.py::test_br1_duration_bounds`; `tests/integration/test_create_booking.py::test_rule_violations_are_422` | TEST |
| BR-2 | AC-3.4 | `createBooking` | `services/policy/validators.py::br2_booking_window` | `tests/unit/policy/test_validators.py::test_br2_booking_window_bounds` | TEST |
| BR-3 | AC-6.2, AC-6.3, AC-7.4 | `createBooking`, `approveBooking` | `services/policy/validators.py::br3_certification` | `tests/unit/policy/test_validators.py::test_br3_only_when_required`; `tests/integration/test_create_booking.py::test_br3_certification_required`; `tests/integration/test_lifecycle.py::test_approval_rechecks_certification` | TEST |
| BR-4 | — | `createBooking` | `services/policy/validators.py::br4_department_allowed` | `tests/unit/policy/test_validators.py::test_br4_empty_list_means_all_departments`; `tests/integration/test_create_booking.py::test_br4_department_restriction` | TEST |
| BR-5 | AC-12.1, AC-12.3, AC-12.4 | `createBooking` | `services/policy/validators.py::br5_quota`, counts **GPU-hours** (`quantity × duration`) | `tests/unit/policy/test_validators.py::test_br5_counts_gpu_hours_not_hours`; `tests/integration/test_create_booking.py::test_br5_quota_in_gpu_hours`, `::test_manager_override_bypasses_quota_but_not_invariants` | TEST |
| BR-6 | AC-10.4 | `createBooking` | `services/policy/validators.py::br6_not_suspended` | `tests/unit/policy/test_validators.py::test_br6_suspension_ends`; `tests/integration/test_create_booking.py::test_br6_suspended_user` | TEST (suspension flag must be set externally; no strike system) |
| BR-7 | AC-13.3 | `createBooking` | `services/policy/validators.py::br7_not_retired` | `tests/unit/policy/test_validators.py::test_br7_retired` | TEST |
| BR-8 | — | `createBooking` | `services/policy/validators.py::br8_quantity` | `tests/unit/policy/test_validators.py::test_br8_defaults_to_capacity` | TEST |
| BR-9 | AC-9.2 | `cancelBooking` | `services/booking/service.py` (`cancel_booking` late-cancellation flag) | `tests/integration/test_lifecycle.py::test_owner_cancels_and_late_cancellation_is_flagged` | TEST |
| BR-10 | AC-10.4 | — (no-show worker planned) | — (not implemented) | — | DES |

---

## 3. Non-functional requirements

| NFR | Scenario | Design tactic | Verification | Mission | Status |
|-----|----------|----------------|--------------|---------|:--:|
| NFR-PERF-1 | QAS-1 | Indexed PostgreSQL read path; Redis cache only if H6 fails (ADR-003, planned) | availability/booking load tests | M06, M07 | DES (no benchmark yet) |
| NFR-PERF-2 | QAS-2, QAS-2b | Short transactions, bulkhead connection pool (`services/platform/config.py`) | booking load test | M06 | DES (no benchmark yet) |
| NFR-CONS-1 | QAS-3, QAS-10, QAS-12 | Per-node row lock + fast-fail pre-check + per-user lock (ADR-002) | `tests/integration/test_create_booking.py`; `tests/load/race_last_unit.py` | M02, M12 | TEST (race test intermittently fails on `httpx.ReadError`; not yet proven non-flaky) |
| NFR-SCAL-1 | QAS-4 | Stateless API, horizontal scaling, read replicas later | scaling experiment | M07 | DES |
| NFR-AVAIL-1 | QAS-5 | Single primary until M10; writes refused (`503` + `Retry-After`) during failover | fault injection | M09, M10 | DES |
| NFR-REL-1 | QAS-6 | Transactional outbox (PostgreSQL) + worker retry with back-off; RabbitMQ from M08 | `tests/integration/test_worker_jobs.py::test_outbox_delivery_and_retry_with_backoff`, `::test_mail_outage_does_not_affect_bookings` | M08, M09 | IMPL (transactional outbox/retry tested; no broker yet) |
| NFR-SEC-1 | QAS-7 | OIDC/JWT, central authz in `identity`, deny by default | `tests/unit/identity/test_auth.py`; integration role checks | M04, M05 | IMPL (OWASP checklist/review not done) |
| NFR-PRIV-1 | QAS-7, AC-2.2 | Anonymous availability projections, 404 for others' bookings; retention job planned | `tests/integration/test_availability.py::test_ac_2_2_other_bookers_are_anonymous`; `tests/integration/test_lifecycle.py::test_other_students_cannot_see_or_cancel` | M04 | IMPL (retention job not implemented) |
| NFR-MAINT-1 | QAS-8, QAS-8b | Validator chain in `policy`; module boundaries via `services/*/api.py`; import-linter contracts | `tests/unit/test_module_boundaries.py`; `scripts/mutation_check.sh` | M02/M03 | IMPL (boundary tests + mutation script exist; change experiment pending) |
| NFR-OBS-1 | QAS-9 | Correlation IDs, RED metrics, structured logs (`services/platform/logging.py`, `observability.py`); invariant checker job and alerts planned | `tests/integration/test_identity_and_catalog.py::test_metrics_endpoint_exposes_red_metrics` | M11 | IMPL (metrics endpoint tested; no invariant checker/alerts; correlation ID lost on unhandled 500) |
| NFR-USAB-1 | — | Thin API/Swagger client in M02 | manual/API flow | — | SPEC |
| NFR-PORT-1 | — | `docker compose` services: postgres, one-shot migrate, api, worker, keycloak, mailpit, frontend; optional redis and tests profile | `docker compose` smoke run | M02, M05 | IMPL (local stack starts; CI automated smoke missing) |
| NFR-TIME-1 | QAS-13 | UTC everywhere, tz-aware types, injectable clock (`services/platform/clock.py`, `schemas.py`) | `tests/unit/platform/test_platform.py`; `tests/unit/booking/test_interval_and_availability.py::test_to_utc_rejects_naive_and_converts_offsets`; `tests/integration/test_create_booking.py::test_timestamps_need_an_offset` | M02 | TEST |

---

## 4. Coverage check

- Every `M` (must) functional requirement has at least one acceptance criterion or an explicit planned item, except `FR-AUTH-3` (admin role management — no AC yet) and `FR-BKG-5` (list bookings — still without a Gherkin scenario).
- `FR-AVL-2` and `FR-POL-2` are now `M` and have scenarios (`AC-2.4`, `AC-12.4`).
- Acceptance scenarios without an automated test yet include `AC-7.1` (notification assertion), `AC-8.2` (start-time expiry), `AC-11.*`, `AC-13.3`, `AC-13.4`, `AC-14.1`, `AC-15.2` — these correspond to the `DES`/`SPEC` or partially tested `IMPL` rows above.
- **Reverse check (`openapi.yaml` ↔ routes)** now passes for the implemented operations: every `operationId` in `services/*/routes.py` and `app/main.py` exists in [`specifications/openapi.yaml`](specifications/openapi.yaml) v0.2.0 and vice versa. Eight specified operations are marked `x-status: planned` (`updateResource`, `retireResource`, maintenance list/create, `rescheduleBooking`, check-in, check-out, utilisation report). The five earlier contract/implementation gaps (GPU-model filter, capacity maximum 16, unknown department on `PUT quota-rules` 404, quota department filter, and department-scoped certification management) are closed and covered by tests; no contract/implementation gap remains recorded.

## Document history

| Version | Date | Change | Produced by |
|---------|------|--------|-------------|
| 0.1 | 2026-12-03 | Initial traceability matrix (Mission 00) | Team |
| 0.2 | 2026-12-19 | Design/code paths and statuses corrected to match the actual implementation and test suite; FR-AVL-2/FR-POL-2 → Must; new AC rows; INV-1 mechanism from ADR-002; OpenAPI reverse check recorded as open | Drafted with an AI assistant from the repository code/tests; **reviewed by: Soroosh Dadashi** |
| 0.2.1 | 2026-12-19 | OpenAPI v0.2.0 written: implemented/planned operations and five recorded code gaps; reverse check closed for implemented operations | Updated with an AI assistant; **reviewed by: Soroosh Dadashi** |
| 0.2.2 | 2026-12-21 | Closed the five M02 contract gaps with integration/database tests and migration `0002`; updated statuses, OpenAPI descriptions, README and architecture notes | Updated with an AI assistant; **reviewed by: Soroosh Dadashi** |
