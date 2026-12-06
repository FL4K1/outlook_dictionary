<div align="center">

# Enterprise Mail Intelligence Platform

**Multi-Tenant Microsoft 365 Ingestion, Fenced Sync Workers, Hybrid Search & AI Reasoning**

[![CI](https://img.shields.io/github/actions/workflow/status/FL4K1/outlook_dictionary/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI)](https://github.com/FL4K1/outlook_dictionary/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)](apps/api)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)](apps/web)
[![MyPy Strict](https://img.shields.io/badge/MyPy-Strict-2A6DB2?style=for-the-badge)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/Ruff-Lint%20%26%20Format-D7FF64?style=for-the-badge&logo=ruff&logoColor=black)](ruff.toml)
[![Zero Known CVEs](https://img.shields.io/badge/pip--audit-0%20CVEs-10B981?style=for-the-badge)](pyproject.toml)

A production-oriented monorepo combining **FastAPI**, **ARQ + Redis**, **PostgreSQL**, **Elasticsearch 8**, **Next.js 16**, and **Microsoft Graph / Entra ID** for tenant-isolated mailbox ingestion, transactional outbox indexing, and hybrid lexical + semantic search.

[Product Walkthrough](#-product-walkthrough) • [Engineering Highlights](#-key-engineering-highlights) • [Architecture](#-system-architecture) • [Verification](#-verification--security) • [Quick Start](#-quick-start)

</div>

---

## 🎯 Why This Platform

Enterprise mailbox search and AI copilots fail in three predictable places: **auth/session edge cases**, **concurrent mailbox sync races**, and **index mapping drift** between workers and search queries.

This repository addresses those failure modes with deterministic systems primitives across a single typed Python + TypeScript monorepo:

- **Zero-Trust Auth & Session Lifecycle** — Microsoft Entra ID OIDC/PKCE authentication paired with short-lived HS256 access tokens, `HttpOnly` `SameSite=Lax` cookie refresh rotation, CSRF header enforcement (`X-Requested-With`), and reuse-detection session family revocation.
- **CAS-Fenced Workers & Transactional Outbox** — Background folder discovery, delta mailbox synchronization, and message projection into Elasticsearch use lease versioning and transactional outbox events to prevent duplicate indexing or silent cursor loss.
- **Hybrid BM25 + Vector Retrieval** — Strict per-tenant Elasticsearch indices (`mail_messages_<tenant_id>`) combine weighted BM25 lexical fields with 1536-dimensional cosine `kNN` semantic search and AI query synthesis.

---

## 📸 Product Walkthrough

<table>
  <tr>
    <td width="50%" align="center">
      <strong>1. Unified Enterprise Sign-In Portal</strong><br/>
      Microsoft 365 (Entra ID PKCE) &amp; Dev Preview Auth (`apps/web`)
    </td>
    <td width="50%" align="center">
      <strong>2. Operations &amp; Discovery Dashboard</strong><br/>
      Connected accounts with deterministic discovery badges &amp; sync guards
    </td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/01-signin.png" alt="Unified Sign-In Portal" width="100%"/></td>
    <td><img src="docs/screenshots/02-dashboard.png" alt="Operations and Discovery Dashboard" width="100%"/></td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <strong>3. Hybrid Mail Search &amp; Result Cards</strong><br/>
      Bearer-authenticated search results with unread indicators &amp; attachments
    </td>
    <td width="50%" align="center">
      <strong>4. OpenAPI 3.1 Backend Control Plane</strong><br/>
      FastAPI Swagger docs covering auth, mail, search, health &amp; metrics
    </td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/03-search-results.png" alt="Hybrid Mail Search Results" width="100%"/></td>
    <td><img src="docs/screenshots/04-api-docs.png" alt="FastAPI OpenAPI Swagger UI" width="100%"/></td>
  </tr>
</table>

---

## ⚡ Key Engineering Highlights

| Capability | Implementation & Package | Engineering Guarantee |
| :--- | :--- | :--- |
| **Entra JWKS & Auth Hardening** | [`jwks.py`](packages/providers/src/mip_providers/identity/jwks.py), [`middleware.py`](apps/api/app/auth/middleware.py) | Validates RS256 Entra ID tokens via `PyJWT[crypto]`, enforces active tenant membership on returning logins, updates session activity timestamps, and returns JSON HTTP `401` errors without leaking raw tokens or stack traces. |
| **Cookie Rotation & CSRF Defense** | [`router.py`](apps/api/app/api/auth/router.py), [`api-client.ts`](apps/web/src/lib/api-client.ts) | Rotates `HttpOnly` refresh cookies scoped to `/auth`, commits token-reuse revocations before rejecting invalid requests, and restricts `/auth/dev-session` strictly to development mode. |
| **AES-256-GCM Token Vault** | [`encryption.py`](apps/api/app/common/encryption.py) | Encrypts stored provider access and refresh tokens with 32-byte DEKs and SHA-256 `key_id` metadata for safe key rotation tracking. |
| **Fenced Discovery & Manual Sync** | [`worker.py`](apps/workers/src/mip_workers/worker.py), [`outbox_worker.py`](apps/workers/src/mip_workers/outbox_worker.py) | Claims mailbox discovery under versioned PostgreSQL leases, deduplicates periodic cron ticks per folder, and keys manual sync events with `event.id` so operator-triggered syncs are never blocked by ARQ's 1-hour `keep_result` window. |
| **Strict Schema & Search Alignment** | [`es_provisioning.py`](apps/workers/src/mip_workers/es_provisioning.py), [`service.py`](apps/api/app/search/service.py) | Provisions `dynamic: strict` per-tenant Elasticsearch indices and aligns API `multi_match` queries (`subject`, `sender.name`, `sender_email`, `participants.*`, `body_preview`, `body.content`) with indexed document shapes. |
| **Prometheus Metrics & Fail-Closed Guards** | [`metrics/router.py`](apps/api/app/api/metrics/router.py), [`metrics_server.py`](apps/workers/src/mip_workers/metrics_server.py), [`config.py`](apps/api/app/common/config.py) | Exposes bearer-protected `/metrics` endpoints on both API and `aiohttp` worker runtime, and rejects default JWT/metrics secrets when `APP_ENV=production`. |

---

## 🏗 System Architecture

```mermaid
flowchart LR
    User(["Browser Client"]) --> Web["Next.js 16 App (apps/web)"]
    Web -->|"REST + Cookie /auth/refresh + Bearer JWT"| API["FastAPI API Control Plane (apps/api)"]
    API -->|"Middleware Auth, RBAC & Outbox"| PG[("PostgreSQL 16 (mip-models)")]
    API -->|"BM25 + kNN Vector Search"| ES[("Elasticsearch 8")]
    API -->|"Rate Limiting & Job Enqueue"| Redis[("Redis 7 + ARQ")]
    API -->|"OAuth2 PKCE + Token Exchange"| Entra["Microsoft Entra ID"]

    Worker["ARQ Workers (apps/workers)"] -->|"Polls Outbox & Claims CAS Leases"| PG
    Worker -->|"Dequeues Jobs"| Redis
    Worker -->|"Delta Sync & Folders"| Graph["Microsoft Graph API"]
    Worker -->|"Projects Canonical Docs & Vectors"| ES
    Worker -->|"NL Query & Embeddings"| AI["AI Gateway (mip-ai / LiteLLM)"]
    Prometheus["Prometheus Scraper"] -->|"Bearer Token /metrics"| API
    Prometheus -->|"Bearer Token :9091/metrics"| Worker
```

---

## 📦 Monorepo Structure

```text
outlook_dictionary/
├── apps/
│   ├── api/                 # FastAPI backend, auth middleware, routers, Alembic migrations & tests
│   ├── workers/             # ARQ background workers, transactional outbox consumer, backfill & ES provisioning
│   ├── web/                 # Next.js 16 (App Router + Turbopack) V1 operations & search UI
│   └── webhook/             # Provider webhook receiver package scaffold
├── packages/
│   ├── models/              # Shared SQLAlchemy 2.0 ORM models (orgs, tenants, users, sessions, mail, outbox)
│   ├── providers/           # Microsoft Entra ID JWKS validator & Graph delta mail provider
│   ├── ai/                  # LLM gateway, embedding factory & query understanding abstractions
│   └── email_parser/        # MIME normalization and attachment/text extraction helpers
├── infra/
│   └── docker/              # Full-stack docker-compose (Postgres, Redis, ES, MinIO, Prometheus, API, Worker, Web)
├── scripts/                 # Development seed utility & dead-letter recovery CLI
├── tests/                   # Monorepo cross-package unit test suite
├── docs/                    # Architecture notes, PR reviews & verified UI screenshots
├── pyproject.toml           # Shared MyPy strict & Pytest configuration
└── Makefile                 # Developer workflow targets (lint, typecheck, test, migrate, docker-up)
```

---

## 🛡 Verification & Security

Every layer in this repository is checked by static analysis, dependency auditing, automated tests, and browser E2E verification:

- **Static Analysis & Strict Typing**:
  - `ruff check .` & `ruff format --check .` pass across all Python files (`line-length = 100`).
  - `mypy --strict` passes with **0 errors** across `mip_models`, `mip_providers`, `mip_ai`, `mip_email_parser`, `app`, and `mip_workers`.
  - Next.js ESLint (`npm run lint`), TypeScript (`npx tsc --noEmit`), and `next build` pass with zero errors.
- **Supply Chain Security**:
  - Migrated Entra JWKS/JWT validation off `python-jose` / `ecdsa` onto `PyJWT[crypto]>=2.15.0`, upgraded `litellm>=1.103.1` and `certifi>=2026.10.18`.
  - `pip-audit` reports **No known vulnerabilities found**.
- **Automated Tests & Browser Verification**:
  - **GitHub Actions Full CI Suite**: **772 passed** across API, worker, model, provider, AI, and integration suites (**7 deferred PR-1.2.3 skips** in `test_middleware_integration.py` and `test_repositories.py`); **267 release-critical** container-backed worker, sync, and search tests execute with **0 skips**, alongside Docker API/worker image build validation.
  - **Local Unit & Security Suites**: **331 passed** in `apps/api/tests` (excluding container integration files) and **274 passed** across worker sync/discovery/outbox/packaging, `mip_ai`, and monorepo `tests/unit` suites.
  - Browser verification run against the live Next.js + FastAPI servers exercised unauthenticated landing, Sign-In Portal, demo session cookie issuance & `/auth/refresh` rotation, Connected Mail Accounts with Discovery Status badges, `POST /mail/accounts/{id}/sync` (`202 Accepted`), hybrid search result rendering, Sign Out revocation (`204 No Content`), and OpenAPI `/docs`.

> **Environment Note**: Live Microsoft Entra ID OAuth redirects, cross-site production cookie attributes (`Secure`), and full Postgres/Redis/Elasticsearch container integration paths require live cloud/container infrastructure configured via `.env`.

---

## 🚀 Quick Start

### 1. Configure Environment Variables

```bash
cp .env.example .env
# Populate JWT_SIGNING_SECRET, ENCRYPTION_DEK (64 hex chars), METRICS_BEARER_TOKEN, and Entra credentials
```

### 2. Full Infrastructure Stack via Docker Compose

```bash
docker compose -f infra/docker/docker-compose.yml up -d
```

This launches **PostgreSQL 16**, **Redis 7**, **Elasticsearch 8**, **MinIO**, **Prometheus**, Alembic auto-migrations, the **FastAPI API** (`:8000`), **ARQ Worker** (`:9091`), and **Next.js UI** (`:3000`).

### 3. Local Development Mode

```bash
# 1. Install monorepo packages & dev tools
uv pip install -e packages/models -e packages/providers -e packages/ai -e packages/email_parser -e "apps/api[dev]" -e apps/workers mypy types-redis

# 2. Run database migrations & seed demo data
python -m mip_workers.migrations upgrade head
python scripts/seed_dev_data.py

# 3. Start FastAPI backend & ARQ worker
uvicorn app.main:app --app-dir apps/api --reload --port 8000
python -m mip_workers

# 4. Start Next.js frontend
cd apps/web && npm ci && npm run dev
```

Open **`http://localhost:3000`** for the UI or **`http://localhost:8000/docs`** for the interactive OpenAPI 3.1 explorer.

### 4. Run Quality & Test Gates

```bash
ruff check . && ruff format --check .
mypy -p mip_models -p mip_providers -p mip_ai -p mip_email_parser -p app -p mip_workers --config-file pyproject.toml
pytest
cd apps/web && npm run lint && npx tsc --noEmit && npm run build
```

---

<div align="center">

Built cleanly with strict types, transactional outbox guarantees, and fail-closed security boundaries.

</div>
