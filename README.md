# UniReserve: University GPU Reservation System

Advanced Software Engineering Lab project ([advseproject.space-z.ai](https://advseproject.space-z.ai)).
UniReserve lets students and staff reserve GPUs on shared university GPU nodes. It has approval workflows for restricted nodes, fair-use quotas in GPU-hours, claim / no-show handling and a hard guarantee against double booking. It is our instance of the course reference system (*CampusFlow* in the lab slides).

> **Scope (since Mission 01, requirements v0.2):** GPU reservation only. Rooms and lab equipment are out of scope, but the domain model keeps a resource `type` so they can return without a redesign. See [`docs/requirements.md`](docs/requirements.md) §0.

Stack (per course): FastAPI · PostgreSQL · Redis · Docker / Kubernetes. RabbitMQ is added in Mission 08 (until then notifications go through an outbox table in PostgreSQL, see ADR-001).

## Mission status

| Mission | Title | Status |
|---------|-------|--------|
| 00 | Specify Before You Build | ✅ specification v0.2 (GPU scope); AI spec review exercise pending |
| 01 | Architecture Under Pressure | ✅ architecture v0.2 aligned with the M02 implementation, ADR-001 & ADR-002 accepted, ADR-003 planned; AI architecture review pending |
| 02 | Monolith First | ✅ booking core running in docker-compose, unit/integration/race tests green, race evidence (50 runs, ADR-002 §5), mutation re-run recorded; M02 contract gaps closed and tested; AI boundary runs and C1–C5 change experiments pending |
| 03–14 | … | ⏳ |

## Quick start

Requires Docker with Compose v2.20+.

```bash
docker compose up --build        # API, worker, PostgreSQL, Keycloak, Mailpit, web client
```

| URL | What |
|-----|------|
| http://localhost:8080 | Web client. Sign in as `alice`/`alice` or `bob`/`bob` (students), `maria`/`maria` (Resource Manager, CS), `carl`/`carl` (Cluster Operator, CS) |
| http://localhost:8000/api/v1/docs | API (Swagger UI) |
| http://localhost:8025 | Mailpit: notification e-mails sent by the worker |
| http://localhost:8081 | Keycloak (`admin`/`admin`), stands in for the university SSO |
| http://localhost:8000/metrics | Prometheus metrics of the API (the worker exposes its own on port 9100 inside the network) |

Get a token from the command line (the dev realm allows the password grant):

```bash
TOKEN=$(curl -s -d grant_type=password -d client_id=unireserve-web -d username=alice -d password=alice \
  http://localhost:8081/realms/unireserve/protocol/openid-connect/token | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/resources
```

### Tests

```bash
docker compose --profile test run --rm tests                     # unit + integration (real PostgreSQL)
docker compose --profile test run --rm -e RACE_RUNS=5 tests pytest -s tests/load   # QAS-3 race
docker compose --profile test run --rm tests sh -c "ruff check . && lint-imports"   # lint + boundaries
docker compose --profile test run --rm tests sh scripts/mutation_check.sh           # mutation check of the suite
```

The mutation script breaks one rule at a time (8 mutants) and restores the files afterwards. The 2026-12-19 re-run killed 7 mutants; M11 survives as intended because the PostgreSQL exclusion constraint still enforces INV-4. M1 (node lock removed) is the manual race-test mutation documented in ADR-002 §5.

Or without Docker for the app: `pip install -e ".[dev]"`, start only `docker compose up -d postgres`, then `pytest` (it uses `unireserve_test` on `localhost:5432`).

## Mission 02 deliverables

The course brief is written for CampusFlow (courses, students, enrollments). UniReserve keeps its domain names, which ADR-001 already fixed:

| Brief (CampusFlow) | UniReserve |
|--------------------|------------|
| `services/course/` | [`services/catalog/`](services/catalog/) (GPU nodes) |
| `services/student/` | [`services/identity/`](services/identity/) (users, departments, roles) |
| `services/enrollment/` | [`services/booking/`](services/booking/) |
| `GET /courses` | `GET /api/v1/resources` |
| `POST /enrollments` | `POST /api/v1/bookings` |
| `GET /students/{id}/schedule` | `GET /api/v1/bookings` (own bookings) |

| Deliverable | Content |
|-------------|---------|
| [`services/`](services/) | Modules `platform`, `identity`, `catalog`, `policy`, `booking`, `audit`, `notification`; each exposes `api.py` only |
| [`app/main.py`](app/main.py), [`workers/main.py`](workers/main.py) | Composition root (API) and the worker (expiry, outbox delivery); same image |
| [`migrations/`](migrations/) | Alembic; schema with the invariant constraints and triggers of `architecture.md` §7.1 |
| [`tests/unit/`](tests/unit/) + [`tests/integration/`](tests/integration/) | Unit tests (no DB) + integration tests (real PostgreSQL); [`tests/load/race_last_unit.py`](tests/load/race_last_unit.py) is the QAS-3 race |
| [`scripts/mutation_check.sh`](scripts/mutation_check.sh) | Mutation check: 8 scripted mutants; 7 killed, M11 survives via the database exclusion constraint (defence in depth) |
| [`ci/workflow.yml`](ci/workflow.yml) | Symlink to [`.github/workflows/ci.yml`](.github/workflows/ci.yml): lint, import contracts, unit, integration, race (5 runs), image build |
| [`infrastructure/docker/docker-compose.yml`](infrastructure/docker/docker-compose.yml) | Local environment; the root [`compose.yaml`](compose.yaml) includes it |
| [`diagrams/initial-monolith.svg`](diagrams/initial-monolith.svg) | The monolith inside docker-compose |
| [`docs/adr/ADR-002.md`](docs/adr/ADR-002.md) | Concurrency control for INV-1: per-node row lock, fast-fail pre-check, 50-run race evidence |
| [`docs/agentic/m02-module-boundaries.md`](docs/agentic/m02-module-boundaries.md) | Agentic SE challenge: mutation evaluation (re-run recorded) and the boundary change experiments (C1–C5 and AI runs still pending) |
| [`frontend/`](frontend/) | Thin web client (static HTML/JS, OIDC + PKCE) |

Implemented in Mission 02: users and roles from SSO claims, GPU catalogue (create/get/search), availability and search, booking with the full validation order, row locks and idempotency, cancel, approve/reject, approval queue, audit history, certifications (grant/revoke/list), quota rules and quota status, pending expiry, outbox e-mails with retry, correlation IDs and Prometheus metrics, and a thin web client.

The five M02 contract gaps are closed and covered by tests: the `gpuModel` filter is implemented; `capacity` is capped at 16 in the API schema and by a database migration; `PUT /departments/{id}/quota-rules` returns 404 for an unknown department; `GET /users/me/quota` is filtered to the caller's department; and certification grant/revoke/list is scoped to Resource Managers of the target user's department.

Planned work still open (recorded in [`openapi.yaml`](docs/specifications/openapi.yaml), [`architecture.md`](docs/architecture.md) and [`traceability-matrix.md`](docs/traceability-matrix.md)): claim/release and no-show (FR-USE), the maintenance API, reschedule, resource update/retire, reports, reminders and the invariant checker are not implemented; several of those lack tests.

## Mission 01 deliverables

| Deliverable | Content | Status |
|-------------|---------|--------|
| [`docs/requirements.md`](docs/requirements.md) | **v0.2**: GPU-only scope, GPU-hour quotas, claim semantics, resolved open questions, architecturally significant requirements ASR-1…9 | Draft for team review |
| [`research/quality-attributes.md`](research/quality-attributes.md) | Quality attribute ranking, utility tree, new/revised scenarios (QAS-1, 2b, 4, 8b, 10–13), trade-offs T-1…T-6, risks, hypotheses H5–H7 | Draft |
| [`docs/architecture.md`](docs/architecture.md) | C4 views, operation → module routing, runtime flows, data and deployment views, implemented-vs-planned status, evolution roadmap | **v0.2**, aligned with M02 |
| [`docs/adr/ADR-001.md`](docs/adr/ADR-001.md) | Architecture style: **modular monolith** (alternatives, consequences, validation, revisit triggers) | Accepted (2026-12-18) |
| [`diagrams/architecture_001.svg`](diagrams/architecture_001.svg) | C4 container view (+ [`context.svg`](diagrams/context.svg)) | Draft |
| [`diagrams/workspace.dsl`](diagrams/workspace.dsl) | Structurizr DSL source for all C4 views | Draft |
| [`docs/agentic/m01-ai-architecture-review.md`](docs/agentic/m01-ai-architecture-review.md) | Agentic SE challenge: AI architecture proposal at spec levels L0/L3, critique rubric, experiment E-1 | Template; **runs pending** |
| `research/hypotheses.md` | H1–H7 tracked over the semester | To do |

Planned next: ADR-003 (availability read path), the Mission 02 change experiments (C1–C5) and AI boundary-proposal runs, and the code/test gaps listed under Mission 02. (ADR-002 and the OpenAPI v0.2.0 contract were completed in Mission 02.)

## Mission 00 deliverables

| Deliverable | Content |
|-------------|---------|
| [`docs/requirements.md`](docs/requirements.md) | Problem framing, stakeholders, glossary, functional & non-functional requirements, invariants summary, assumptions / open questions (now v0.2, see above) |
| [`docs/acceptance-criteria.md`](docs/acceptance-criteria.md) | 16 user stories with Gherkin acceptance criteria (**v0.2**, GPU-only scenarios) |
| [`docs/specifications/openapi.yaml`](docs/specifications/openapi.yaml) | OpenAPI 3.1 contract, **v0.2.0**: implemented vs `x-status: planned` operations and recorded code gaps |
| [`docs/specifications/business-rules.md`](docs/specifications/business-rules.md) | Booking state machine, invariants INV-1…7, business rules BR-1…10 (BR-5 in GPU-hours, v0.2), error codes, domain model |
| [`docs/specifications/quality-attribute-scenarios.md`](docs/specifications/quality-attribute-scenarios.md) | Nine 6-part quality attribute scenarios |
| [`docs/specifications/ai-spec-review.md`](docs/specifications/ai-spec-review.md) | Agentic SE challenge: vague prompt + review worksheet |
| [`docs/traceability-matrix.md`](docs/traceability-matrix.md) | Requirement → story/AC → API → design → code → test |
| [`research/research-question.md`](research/research-question.md) | Research question, hypotheses, variables, method |

## Agentic SE log

Every mission records what was delegated to AI, with which inputs and constraints, what came out, what was wrong, how it was validated and what was decided (Agentic Engineering Loop). Documents drafted with AI assistance say so in their *Document history* table, together with the human reviewer.

| Mission | Log |
|---------|-----|
| 00 | [`docs/specifications/ai-spec-review.md`](docs/specifications/ai-spec-review.md) |
| 01 | [`docs/agentic/m01-ai-architecture-review.md`](docs/agentic/m01-ai-architecture-review.md) |
| 02 | [`docs/agentic/m02-module-boundaries.md`](docs/agentic/m02-module-boundaries.md) |

## Repository layout (target)

```
docs/
├── requirements.md, acceptance-criteria.md, traceability-matrix.md
├── architecture.md              architecture description (C4, runtime, data, deployment)
├── adr/                         architecture decision records (ADR-001 …)
├── agentic/                     Agentic SE review logs per mission
└── specifications/              OpenAPI, business rules, quality attribute scenarios
services/        domain modules: platform, identity, catalog, policy, booking, audit, notification (reporting planned)
app/             composition root (FastAPI app)
workers/         scheduled / async jobs: expire_pending + deliver_outbox (no-show, auto-complete, reminders, invariant checker planned)
gateway/         API gateway (Mission 05)
tests/           unit, integration, api, acceptance, property, contract, load, fault
infrastructure/  docker, kubernetes, monitoring
performance/     baseline, scaled, reports
research/        Engineering Research Notebook (raw-data/, hypotheses.md, experimental-design.md)
diagrams/        workspace.dsl (Structurizr), exported SVGs
```

## Validate the API spec

```bash
nix shell nixpkgs#python3Packages.openapi-spec-validator \
  --command openapi-spec-validator docs/specifications/openapi.yaml
# or: pip install openapi-spec-validator
```

## Render the architecture diagrams

The C4 model is maintained as code in [`diagrams/workspace.dsl`](diagrams/workspace.dsl). Re-export the SVGs whenever the model changes.

```bash
docker run -it --rm -p 8080:8080 \
  -v "$PWD/diagrams:/usr/local/structurizr" structurizr/lite
# open http://localhost:8080, then export the "Containers" view as diagrams/architecture_001.svg
# and the "SystemContext" view as diagrams/context.svg
```
