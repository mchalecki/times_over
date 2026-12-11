# Time’s Over — Backend

Lekki serwer gry w **Python 3.15** zarządzany przez **`uv`**, oparty o **FastAPI**, **Pydantic v2**, wbudowany moduł **`sqlite3`** (tryb WAL) oraz **Server-Sent Events (SSE)**.

## Wymagania

- [`uv`](https://docs.astral.sh/uv/) (zalecane `>= 0.13`, automatycznie zarządza CPython 3.15 z pliku `.python-version`)

## Uruchomienie lokalne

```bash
cd backend
uv sync
uv run uvicorn times_over.main:app --reload --host 127.0.0.1 --port 8080
```

Tryb produkcyjny z serwowaniem zbudowanego frontendu:

```bash
STATIC_DIR=../frontend/dist DATABASE_PATH=./data/times-over.db \
  uv run uvicorn times_over.main:app --host 0.0.0.0 --port 8080 --workers 1
```

> **Ważne:** Zawsze uruchamiaj z `--workers 1`. Subskrypcje SSE oraz timery aktywnych tur działają w pamięci jednego procesu, a SQLite WAL w jednym procesie gwarantuje brak konfliktów zapisu przy minimalnym zużyciu pamięci (~50–80 MB RAM).

## Testy i linting

```bash
cd backend
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest -v
```

## Zmienne środowiskowe

| Zmienna | Domyślna wartość | Opis |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | Adres nasłuchu Uvicorn |
| `PORT` | `8080` | Port HTTP |
| `DATABASE_PATH` | `./data/times-over.db` | Ścieżka do pliku SQLite (katalog tworzony automatycznie) |
| `STATIC_DIR` | *(puste)* | Ścieżka do zbudowanego `frontend/dist` (włącza serwowanie SPA) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Lista dozwolonych originów CORS (puste w trybie single-origin) |
| `SSE_HEARTBEAT_SECONDS` | `15` | Interwał pustych ramek keep-alive dla połączeń SSE |
| `ADMIN_EMAILS` | `alcaster0@gmail.com` | Lista głównych adresów admina (oddzielona przecinkami) |
| `GOOGLE_CLIENT_ID` | *(puste)* | Google OAuth Web Client ID (zalecane na Coolify) |
| `GOOGLE_CLIENT_SECRET` | *(puste)* | Google OAuth Web Client Secret |
| `GOOGLE_REDIRECT_URI` | *(dynamiczny)* | Np. `https://timesover.chalecki.pl/auth/google/callback` |
| `GOOGLE_OAUTH_CLIENT_FILE` | *(puste)* | Alternatywna ścieżka do lokalnego JSON-a z Google Cloud (np. `../secrets/timesover-prod-oauth.json`) |
| `DEV_AUTH_ENABLED` | `false` | Tylko do lokalnych testów bez Google (nigdy nie włączać na produkcji!) |

## Struktura modułów

```text
backend/
├── pyproject.toml                  # Konfiguracja projektu uv, FastAPI, pytest, ruff
├── .python-version                 # 3.15
├── src/times_over/
│   ├── main.py                     # Fabryka aplikacji FastAPI, lifespan, SPA fallback
│   ├── config.py                   # Pydantic Settings (env)
│   ├── db.py                       # Wrapper sqlite3 WAL + runner migracji SQL
│   ├── migrations/
│   │   └── 001_initial.sql         # Schemat bazy danych i indeksy
│   ├── models.py                   # Kontrakty Pydantic v2 (camelCase JSON)
│   ├── errors.py                   # Domenowy wyjątek AppError
│   ├── routes/                     # Endpointy HTTP i SSE (rooms, entries, game, stats)
│   └── services/
│       ├── room_service.py         # Pokoje, sesje tokenowe, snapshoty anti-spoiler
│       ├── entry_service.py        # Hasła, polityki duplikatów, prywatność w lobby
│       ├── game_service.py         # Drużyny, cykl tury, human-in-the-loop, rundy
│       ├── stats_service.py        # Agregacje statystyk po grze
│       └── realtime_service.py     # SSE pub/sub i asyncio TurnTimerManager
└── tests/                          # Testy integracyjne i jednostkowe (pytest)
```

## Migracje bazy danych

Migracje znajdują się w `src/times_over/migrations/` jako numerowane pliki SQL (`001_initial.sql`, `002_*.sql`, …). Przy starcie aplikacji `Database.run_migrations()` sprawdza tabelę `schema_migrations` i wykonuje brakujące pliki atomowo w transakcji `BEGIN IMMEDIATE`.

Pełna specyfikacja API i modelu danych znajduje się w [../docs/architecture.md](../docs/architecture.md) oraz [../docs/api-and-realtime.md](../docs/api-and-realtime.md).
