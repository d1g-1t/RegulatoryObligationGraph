# RegulatoryObligationGraph

Compliance graph for mandatory requirements under Russian law. Normative acts are stored as **act → provision → obligation → control / process / system**. A new edition is diffed, the entry-into-force date and performance deadlines are calculated, and the service shows which obligations and controls each change touches.

> A register and a planning tool, not a legal opinion. Check entry-into-force dates and warnings against the official text of the act.

---

## What this is

A FastAPI backend for compliance teams who keep mandatory requirements — statutes, Government decrees, agency orders, Bank of Russia instructions — in spreadsheets. That usually means:

- a new edition of an act is not linked to internal controls, so it is unclear what has to be rebuilt;
- the entry-into-force date and the last day of a deadline are counted by hand, and the count goes wrong for a subordinate act, for the 1 March / 1 September rule, or when the last day is a holiday or a transferred weekend;
- repeal of a parent statute is not tied to the subordinate acts adopted under it, even though part 8 of art. 3 of 247-FZ says so directly;
- evidence of performance and attestation live apart from the obligation itself.

What the service does:

- **Graph** on networkx (`MultiDiGraph`). A snapshot is cached in Redis, keyed by the tenant revision.
  - **Nodes:** acts, provisions, obligations, and control objects (`CONTROL`, `POLICY`, `PROCESS`, `SYSTEM`, `CONTRACT`, `BUSINESS_UNIT`).
  - **Edges:** `CONTAINS`, `EMPOWERS`, `CLARIFIES`, `ESTABLISHES`, `PRECEDES`, `CONFLICTS`, `IMPLEMENTED_BY`, `DOCUMENTED_IN`, `PERFORMED_IN`, `RUNS_ON`, `OWNED_BY`.
- **Graph algorithms:**
  - impact of a change (BFS with paths and edge kinds);
  - repeal cascade under part 8 of art. 3 of 247-FZ: an act keeps its basis while another empowering act is still in force;
  - obligation conflicts under part 7 of art. 3 of 247-FZ: the act of greater legal force wins; at equal force, performing either is enough; a federal act against a regional act is sent to manual review (part 5 of art. 76 of the Constitution);
  - gaps: obligations without a control, controls without accepted evidence, controls without obligations, clarifications without a target act;
  - a backward plan by the critical-path method: for each obligation, the latest finish given its dependents, the latest start, and an infeasibility flag;
  - cycle detection on `PRECEDES` and `EMPOWERS`;
  - a “safe harbour” under parts 3 and 9 of art. 14 of 247-FZ.
- **Entry into force:**
  - federal statutes under art. 6 of 5-FZ;
  - acts of the President and the Government under items 5–7 of Decree No. 763;
  - acts of federal executive bodies under items 10 and 12 of Decree No. 763 — without state registration there is no legal effect;
  - Bank of Russia acts under part 3 of art. 7 of 86-FZ;
  - tax statutes under item 1 of art. 5 of the Tax Code;
  - the 1 March / 1 September dates and the 90-day rule of part 1 of art. 3 of 247-FZ, with the exceptions in parts 2 and 2.1 and the fields excluded by part 2 of art. 1.
- **Deadlines:** Civil Code arts. 190–193; public holidays under Labor Code art. 112; weekend transfers under the Government decrees for 2025, 2026 and 2027.
- **Sunset** under parts 4–5 of art. 3 of 247-FZ: no more than six years, with one extension of no more than six further years.
- **Structural diff** of editions by article, part, item and sub-item. It reads modality (“must”, “may”, “may not”), changes to deadlines and sanctions, and a severity score. An obligation whose provision disappeared from the new edition is marked.
- **Obligation lifecycle:** tasks, evidence, a second-person review of evidence, attestation bound to accepted evidence, and a full audit trail. An official clarification does not create a new obligation (part 1 of art. 14 of 247-FZ).
- **Celery beat** once a day creates `DUE_SOON`, `OVERDUE` and `SUNSET` alerts. A repeat run is idempotent. Repeal of an act creates `DEROGATION` alerts.

---

## Architecture

```
src/obligation_graph/
  domain/          pure logic, no I/O: calendar, terms, entry_into_force, sunset,
                   provisions, diff, deadlines, graph, lifecycle, legal_basis (norm citations)
  application/     use cases: acts, changes, obligations, assets, insights, accounts,
                   graph (snapshot + cache)
  infrastructure/  SQLAlchemy 2.1 (async, asyncpg), Redis cache, Celery worker/beat
  api/             FastAPI routers, DTOs, dependencies (PASETO v4.local bearer)
  main.py          app factory, error handlers, /health/live, /health/ready
migrations/        Alembic (async), initial schema
scripts/seed_demo.py  fictitious demo data
```

```mermaid
flowchart LR
  Client -->|REST /api/v1| API["FastAPI :8000 → host :21000"]
  API --> APP[Application services]
  APP --> DOM[Domain: graph, diff, entry into force, deadlines]
  APP --> PG[(PostgreSQL 17, internal)]
  APP --> Redis[(Redis snapshot cache, internal)]
  Beat[Celery beat] --> Worker[Celery worker]
  Worker --> PG
  Worker --> Redis
```

Stack: Python 3.14, FastAPI 0.143, Pydantic 2.14, SQLAlchemy 2.1, Alembic 1.20, PostgreSQL 17, Redis, Celery 5.6, networkx 3.7, pyseto (PASETO v4), bcrypt, structlog. Tests: pytest 9, Hypothesis, pytest-cov. Linter: ruff.

Multi-tenancy: every row carries `tenant_id`. Access to another tenant’s object returns 404.

| Role | Rights |
|------|--------|
| `ADMIN`, `COMPLIANCE_OFFICER`, `LEGAL_COUNSEL` | edit |
| `CONTROL_OWNER` | perform: tasks, evidence, status `IMPLEMENTED` |
| `ADMIN`, `COMPLIANCE_OFFICER`, `AUDITOR` | review and attestation |
| `VIEWER` | read-only |

The Compose stack is `postgres`, `redis`, one-shot `migrate`, `api`, `worker` and `beat`. The API listens on container port **8000**.

---

## Quick start

### Prerequisites

- Docker + Docker Compose v2
- `make`
- `curl`
- [uv](https://github.com/astral-sh/uv) and a local PostgreSQL and Redis only if you run the API on the host

### Go

```bash
git clone <repo-url> RegulatoryObligationGraph && cd RegulatoryObligationGraph
make setup
```

One command creates `.env` (secrets, including `ROG_PASETO_SECRET`, are generated), builds the images, starts the stack, applies migrations, and waits for health.

| What | URL |
|------|-----|
| API | http://127.0.0.1:21000 |
| Docs | http://127.0.0.1:21000/docs |
| Health (live) | http://127.0.0.1:21000/health/live |
| Health (ready: Postgres + Redis) | http://127.0.0.1:21000/health/ready |

Demo data: `make seed` (`officer@demo.example` / `demo-password`).

All demo data (acts, organisations, users) is fictitious and is for learning only. The project contains no real INNs, OGRNs or personal data.

### On the host

Publish Postgres and Redis first (`docker-compose.debug.yml`, ports **21001** / **21002**), then:

```bash
uv sync
export ROG_PASETO_SECRET=... \
  ROG_DATABASE_URL=postgresql+asyncpg://rog:change-me@localhost:21001/rog \
  ROG_REDIS_URL=redis://:change-me@localhost:21002/0
uv run alembic upgrade head
uv run python -m scripts.seed_demo        # officer@demo.example / demo-password
uv run uvicorn obligation_graph.main:create_app --factory
uv run celery -A obligation_graph.infrastructure.worker:celery_app worker -B -l info
```

`make local-run` and `make local-worker` wrap the last two commands. Passwords above are the `.env.example` placeholders; `make setup` replaces them.

---

## Non-standard ports (210xx block)

Host ports come from `.env.example` and can be overridden with `*_HOST_PORT` in `.env`.

| Service | Host port | Published by default? |
|---------|-----------|------------------------|
| API | **21000** | yes — `127.0.0.1` only; container port 8000 |
| PostgreSQL | **21001** | no — `docker-compose.debug.yml` |
| Redis | **21002** | no — `docker-compose.debug.yml` |

Postgres and Redis stay on the Compose network so this stack can sit next to other local projects.

```bash
docker compose -f docker-compose.yml -f docker-compose.debug.yml up -d
```

---

## Make targets

`make help` prints the list. `make setup` is `check-deps → env → check-ports → build → up → wait → migrate → urls`.

| Target | Purpose |
|--------|---------|
| `make setup` | Full install from a fresh clone |
| `make env` | Copy `.env.example` → `.env` and generate secrets |
| `make up` / `make down` | Start / stop the stack (data kept on `down`) |
| `make logs` | Tail logs (`make logs s=api`) |
| `make ps` | Service status |
| `make migrate` | `alembic upgrade head` |
| `make seed` | Fictitious demo data |
| `make test` | pytest in the `test` profile, on PostgreSQL + Redis |
| `make lint` / `make fmt` | `ruff check` + format check / format and fix |
| `make check-migrations` | `alembic check` |
| `make shell` | Shell in the API container |
| `make clean` | Stop and remove this project’s containers, volumes and local images |
| `make local-install` / `local-test` / `local-lint` | Host-side uv workflow |
| `make local-run` / `local-worker` | uvicorn, and Celery worker with beat, on the host |

---

## API

Authenticated routes are under `/api/v1`. Auth is a PASETO v4.local bearer token. Liveness and readiness are at `/health/live` and `/health/ready` (not under `/api/v1`).

| Group | Routes |
|-------|--------|
| Auth | `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me` |
| Acts | `POST/GET /acts`, `GET/PATCH /acts/{id}`, `POST/GET /acts/{id}/versions`, `GET /acts/{id}/provisions`, `POST /acts/{id}/links`, `POST /acts/{id}/repeal`, `GET /acts/{id}/sunset` |
| Changes | `GET /changes`, `GET /changes/{id}`, `POST /changes/{id}/triage`, `GET /changes/{id}/impact` |
| Obligations | `POST/GET /obligations`, `GET /obligations/{id}`, `GET …/deadlines`, `POST …/transitions`, `POST …/prerequisites`, `POST …/conflicts`, `POST/GET …/mappings`, `POST …/impact-assessments`, `POST/GET …/tasks`, `POST/GET …/evidence`, `POST/GET …/attestations`, `GET …/graph` |
| Tasks / evidence | `POST /tasks/{id}/complete`, `POST /evidence/{id}/review` |
| Assets | `POST/GET /assets`, `GET /assets/{id}`, `POST /assets/{id}/links` |
| Graph | `GET /graph/gaps`, `GET /graph/conflicts`, `GET /graph/schedule`, `GET /graph/export` |
| Analytics / audit | `GET /analytics/readiness`, `GET /alerts`, `GET /audit/{type}/{id}` |
| Legal | `GET /legal/norms`, `POST /legal/entry-into-force`, `POST /legal/deadlines`, `GET /legal/calendar/{year}` |

`GET /api/v1/legal/norms` returns the verbatim quotations and the norm codes. Swagger UI: http://127.0.0.1:21000/docs

---

## Testing

Integration tests run on real PostgreSQL and Redis. Without the environment variables they are skipped.

```bash
make test   # in the container, on Postgres + Redis from Compose
make lint   # ruff check + ruff format --check
```

On the host, point the test URLs at the debug ports (database `rog_test` from `.env.example`; Redis logical DB 15):

```bash
export ROG_TEST_DATABASE_URL=postgresql+asyncpg://rog:change-me@localhost:21001/rog_test \
  ROG_TEST_REDIS_URL=redis://:change-me@localhost:21002/15
uv run pytest --cov
uv run ruff check . && uv run ruff format --check .
uv run alembic check
```

Inside Compose, the same databases are reached as `postgres:5432` and `redis:6379` (`ROG_TEST_DATABASE_URL` / `ROG_TEST_REDIS_URL` in `.env.example`).

---

## Limitations

- Dates of entry into force and the warnings need to be checked against the official text of the act.
- Edition text is loaded by hand. There is no client for pravo.gov.ru or a commercial legal database. The parser expects the usual “Article N / part / item / sub-item” shape; appendices and tables are parsed approximately.
- A period taken from provision text (“within 30 days”) is a heuristic. Confirm the kind of period and its anchor with an explicit rule.
- An obligation’s deadline is counted from the entry-into-force date of the last published edition of the act. The deadline rule stored when the obligation was created does not change by itself. A deadline change in a new edition shows up in the diff; update the obligation after triage.
- Regional and municipal acts: the entry-into-force procedure is set by the region or the municipality (part 5 of art. 2 of 247-FZ), so the date is entered by hand.
- The production calendar is built in for 2025–2027. Other years use only Labor Code art. 112 and the automatic shift of a holiday that falls on a weekend. Add the next year’s transfer decree when it is adopted.
- A repealed act stops providing a “safe harbour”. A conclusion that a subordinate act no longer applies (`needs_review` when the cascade depth is greater than 1) still needs a lawyer’s check.
- Demo acts, organisations and users are fictitious.

---

## Legal basis

Texts checked against ConsultantPlus on 16 October 2026. Verbatim quotations and norm codes are served by `GET /api/v1/legal/norms`.

| Norm | Edition | What the code implements |
|------|---------|--------------------------|
| Federal Law of 31.07.2020 No. 247-FZ “On mandatory requirements in the Russian Federation”: ч. 2 ст. 1, ч. 3 ст. 2, ч. 1, 2, 2.1, 4, 5, 7, 8 ст. 3, ч. 3 ст. 8, ч. 2 ст. 9, ч. 1, 3, 9 ст. 14 | edition of 26.06.2026 No. 215-FZ | 1 March / 1 September and 90 days, exceptions, validity up to 6 years, conflicts of norms, repeal cascade, official clarifications |
| Federal Law of 14.06.1994 No. 5-FZ, arts. 4 and 6 | edition of 01.05.2019 No. 83-FZ | official publication; entry into force after 10 days |
| Presidential Decree of 23.05.1996 No. 763, items 5, 6, 7, 10 and 12 | edition of 03.03.2022 | acts of the President, the Government and federal executive bodies; state registration |
| Federal Law of 10.07.2002 No. 86-FZ, ч. 3 ст. 7 | edition of 04.08.2026 | entry into force of Bank of Russia acts |
| Tax Code, п. 1 ст. 5 | edition of 04.08.2026 | tax acts: not earlier than one month and the next tax period |
| Civil Code, arts. 190–193 | edition of 10.06.2026 | start and end of a term; shift to a working day |
| Labor Code, art. 112 | edition of 25.05.2026 | public holidays and weekend transfers |
| Government Decrees of 04.10.2024 No. 1335, 24.09.2025 No. 1466, 17.09.2026 No. 1187 | — | weekend transfers for 2025, 2026 and 2027 |
| Constitution, ч. 5 ст. 76, ч. 3 ст. 90, ч. 1 ст. 115 | as amended on 01.07.2020 | hierarchy of acts; federal-versus-regional conflicts |

Case law is not used in the logic and is not cited.

---

## License

MIT — Copyright (c) 2026 Pavel (d1g-1t)
