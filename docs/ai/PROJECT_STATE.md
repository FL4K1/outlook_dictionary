# Project State

> One-page engineering dashboard summarizing the current verified repository state.

---

## Current Status

| Field | Value |
| :--- | :--- |
| **Current Version** | v0.4.0 |
| **Current Branch** | `main` |
| **Current Milestone** | V1 Product Experience, Security & CI Hardening (PR-3.5+) |
| **Backend Control Plane** | FastAPI + PostgreSQL 16 + Redis 7 + ARQ + Elasticsearch 8 |
| **Frontend Application** | Next.js 16 (App Router + Turbopack) |

---

## Subsystem Verification Summary

### Verified Passing (CI, Static, Unit & UI)

- **Lint & Format**: `ruff check .` and `ruff format --check .` pass across the repository.
- **Strict Type Checking**: `mypy --strict` passes with zero errors across `mip_models`, `mip_providers`, `mip_ai`, `mip_email_parser`, `app`, and `mip_workers`.
- **Vulnerability Scan**: `pip-audit` reports zero known advisories (`PyJWT[crypto]>=2.15.0`, `litellm>=1.103.1`, `certifi>=2026.10.18`, no `python-jose`/`ecdsa`).
- **GitHub Actions Full CI (`postgres`, `redis`, `elasticsearch`)**: **772 passed** (**7 deferred PR-1.2.3 skips** in `test_middleware_integration.py` and `test_repositories.py`); **267 release-critical** container-backed tests pass with **0 skips**, plus API & worker Docker image builds pass.
- **API Unit & Security Suite (local)**: **331/331** tests pass in `apps/api/tests` (excluding container integration suites).
- **Worker & Shared Package Unit Suites (local)**: **274/274** non-container unit tests pass across worker sync/discovery/outbox/packaging and `mip_ai` / `tests/unit` suites.
- **Next.js Frontend**: `npm run lint`, `npx tsc --noEmit`, and `npm run build` pass cleanly; live UI sign-in, session refresh, account discovery badges, manual sync, search cards, sign-out, and `/docs` verified in browser.

### Environment-Gated Paths (Tested in CI / Live Stack)

- Live Microsoft Entra ID OAuth redirects and Graph API delta fetches (requires tenant credentials).
- Cross-site HTTPS production cookie flags (`Secure=True` under `APP_ENV=production`).
- Live PostgreSQL + Redis + Elasticsearch container integration tests and Docker multi-stage image builds (configured in `.github/workflows/ci.yml`).
