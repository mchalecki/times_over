# AGENTS.md — Przewodnik projektu Time’s Over

Ten plik opisuje architekturę, konwencje oraz niezmienniki domenowe projektu **Time’s Over** dla agentów AI i współtwórców.

## Architektura w skrócie

Monorepo z dwoma głównymi katalogami:
- `backend/` — **Python 3.15** (`uv`), **FastAPI**, **Pydantic v2**, stdlib **`sqlite3` (WAL)**, **SSE**.
- `frontend/` — **React 19**, **Vite**, **TypeScript**, CSS bez zewnętrznego frameworka UI.
- `docs/` — dokumentacja domeny, architektury, API, Coolify oraz ADR-y (`docs/decisions/`).

W produkcji (`Dockerfile` / `docker-compose.yml`) działa **jeden kontener** z jednym workerem `uvicorn --workers 1`, który serwuje `/api/*` oraz statyczny build `frontend/dist` z `/app/static`, zapisując bazę SQLite w `/data/times-over.db`.

## Niezmienniki domenowe (NIE łamać!)

1. **Brak sztywnych zasad rund we frontendzie**: nie wpisuj w UI sztywnych opisów typu „Runda 2 = jedno słowo” czy „Runda 3 = kalambury”. Rundy są neutralne (`Runda {{number}}`), bo zasady przy stole są elastyczne.
2. **Logowanie zawsze opcjonalne**: gracz bez konta nadal podaje tylko nick (`displayName`) i otrzymuje token pokoju w `localStorage` (`X-Player-Token`). Opcjonalne konta stałe (`users` + Google OAuth SSO + tabela `roles`) nigdy nie mogą blokować anonimowego tworzenia ani dołączania do gry. Sekrety OAuth (`secrets/`, `*oauth*.json`) nigdy nie trafiają do Gita ani Dockera.
3. **Anti-spoiler po stronie backendu**:
   - W fazie `LOBBY` snapshot zwraca `myEntries` wyłącznie autora — nigdy treści haseł innych graczy.
   - Podczas aktywnej tury (`TurnStatus.ACTIVE`) pole `activeTurn.currentEntry` jest wypełniane **wyłącznie** dla `presenter_player_id`; wszyscy pozostali gracze (w tym host, dopóki nie kliknie `TAKEOVER`) otrzymują `currentEntry: null`.
   - Endpoint `GET /api/rooms/{code}/stats` jest zablokowany (`409 GAME_NOT_FINISHED`) do czasu wejścia pokoju w fazę `FINISHED`.
4. **Event-sourced punktacja i talia (`turn_events`)**:
   - Nie dodawaj mutowalnych kolumn `score` ani JSON-owej tablicy `entries_left`.
   - Punkty rundy oraz pozostałe hasła są zawsze wyliczane z `turn_events.final_outcome = 'GUESSED'`.
   - `initial_outcome` pozostaje niezmienne po rozstrzygnięciu zdarzenia (surowa telemetria do statystyk), a korekty human-in-the-loop zmieniają wyłącznie `final_outcome`, `was_corrected` i dopisują audyt do `turn_corrections`.
5. **Pojedynczy worker**: SSE pub/sub (`RealtimeService`) i serwerowe timery (`asyncio.Task`) działają w jednym procesie. Nigdy nie ustawiaj `--workers > 1` bez wprowadzenia zewnętrznego brokera.
6. **Binarne zależności na Python 3.15**: unikaj pakietów wymagających kompilacji Rusta/C++ bez gotowych kół `cp315` (np. nie zamieniaj jawnych `uvicorn` + `uvloop` + `httptools` na `uvicorn[standard]` dopóki `watchfiles` nie ma kół dla `cp315`).

## Komendy weryfikacji

Przed zakończeniem zmian uruchamiaj:

```bash
# Backend: lint + testy
cd backend && uv run ruff check src tests && uv run pytest -v

# Frontend: typecheck + build + testy
cd frontend && npm run build && npm test
```

## Konwencje kodu

- **Backend**: Pydantic v2 z `CamelModel` (wewnątrz Pythona `snake_case`, w JSON-ie `camelCase`). Wszystkie zapisy w SQLite przez `db.transaction()` (`BEGIN IMMEDIATE`). Zmiany schematu bazy dodawaj wyłącznie jako nowy numerowany plik w `backend/src/times_over/migrations/00X_opis.sql`.
- **Frontend**: zachowuj istniejącą paletę kolorów (`frontend/src/styles/global.css`) i wszystkie teksty utrzymuj równolegle w `frontend/src/i18n/pl.json` oraz `en.json` (polski jest językiem domyślnym). Używaj natywnych prymitywów webowych (`<dialog>` z `showModal()`, semantycznych `<table>`, natywnego `<select>`).
- **Dokumentacja**: przy istotnych zmianach architektury aktualizuj `docs/` i dodaj nowy ADR w `docs/decisions/`.
