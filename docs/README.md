# Dokumentacja Time’s Over

Spis dokumentacji projektowej:

- [Koncept gry i UX (game-concept.md)](game-concept.md) — zasady rozgrywki, tryb hybrydowy multi-device, rola hosta i warstwa human-in-the-loop.
- [Architektura i model danych (architecture.md)](architecture.md) — budowa monorepo, schemat bazy SQLite, spójność event-sourced, wyliczanie statystyk.
- [REST API i Real-Time SSE (api-and-realtime.md)](api-and-realtime.md) — pełna lista endpointów, uwierzytelnianie bez kont (`X-Player-Token`), strumień SSE i synchronizacja zegara.
- [Deployment na Coolify (deployment-coolify.md)](deployment-coolify.md) — wdrożenie przez `docker-compose.yml` i `Dockerfile`, wolumen `/data`, kopie zapasowe SQLite.

## Decyzje architektoniczne (ADR)

- [ADR 001 — Python 3.15 + uv + FastAPI + SQLite WAL](decisions/001-python-uv-fastapi-sqlite.md)
- [ADR 002 — Migracja frontendu z Angular 8 na React 19 + Vite](decisions/002-react-vite-frontend.md)
- [ADR 003 — Model zdarzeniowy `turn_events` dla human-in-the-loop i analityki](decisions/003-event-sourced-turns-hitl.md)
- [ADR 004 — Server-Sent Events (SSE) z viewer-scoped snapshots (anti-spoiler)](decisions/004-sse-viewer-scoped-snapshots.md)
- [ADR 005 — Natychmiastowy rewanż, zarządzanie hostem, fuzzy duplikaty i punkty rozszerzeń](decisions/005-rematch-fuzzy-duplicates-and-future-hooks.md)
- [ADR 006 — Opcjonalni stali użytkownicy, Google OAuth SSO, główny admin i system ról](decisions/006-optional-users-google-oauth-roles.md)
- [ADR 007 — Odroczenie rate limitingu oraz plan monitoringu (opcja na przyszłość)](decisions/007-deferred-rate-limiting-and-observability.md)
