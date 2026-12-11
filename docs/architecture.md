# Architektura systemu i model danych

## Przegląd komponentów

```mermaid
flowchart LR
    subgraph Phones["Telefony graczy (React 19 + Vite)"]
        P1["Prezentujący / Host"]
        P2["Pozostali gracze"]
    end

    subgraph App["Kontener aplikacji (Python 3.15 · FastAPI · Uvicorn --workers 1)"]
        SPA["Static SPA (/app/static)"]
        REST["REST API (/api/*)"]
        SSE["RealtimeService (SSE Hub)"]
        TMR["TurnTimerManager (asyncio)"]
        DB[("SQLite WAL (/data/times-over.db)")]
    end

    P1 <-->|"JSON + X-Player-Token"| REST
    P2 <-->|"JSON + X-Player-Token"| REST
    SSE -->|"Snapshot z currentEntry"| P1
    SSE -->|"Snapshot z currentEntry=null"| P2
    REST <--> DB
    TMR <--> DB
    REST --> SSE
    TMR --> SSE
    SPA -.-> Phones
```

## Model bazy danych (SQLite WAL)

Baza działa w trybie `WAL` (`PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 5000`), a wszystkie zapisy wykonywane są atomowo w transakcji `BEGIN IMMEDIATE` chronionej blokadą `threading.RLock`.

```mermaid
erDiagram
    ROOMS ||--o{ TEAMS : has
    ROOMS ||--o{ PLAYERS : has
    TEAMS ||--o{ PLAYERS : assigns
    ROOMS ||--o{ ENTRIES : contains
    PLAYERS ||--o{ ENTRIES : authors
    ROOMS ||--o{ TURNS : runs
    TEAMS ||--o{ TURNS : plays
    PLAYERS ||--o{ TURNS : presents
    TURNS ||--o{ TURN_EVENTS : records
    ENTRIES ||--o{ TURN_EVENTS : shown_in
    TURN_EVENTS ||--o{ TURN_CORRECTIONS : audited_by
    PLAYERS ||--o{ TURN_CORRECTIONS : edits
```

### Tabele i odpowiedzialność

1. **`rooms`**: metadane pokoju (`code`, `phase`, `host_player_id`, `settings_json`, `current_round`, `active_team_index`, `active_turn_id`, `parent_room_id`, `rematch_room_code`).
2. **`teams`**: nazwy i kolejność (`position`) drużyn w pokoju.
3. **`players`**: uczestnicy bez kont (`display_name`, `token_hash` SHA-256, `is_host`, opcjonalny `team_id`, `last_seen_at`).
4. **`entries`**: hasła dodane przez graczy (`author_player_id`, `text`, `normalized_text`, flaga `removed_as_duplicate`).
5. **`turns`**: tury z serwerowym czasem (`started_at`, `ends_at`, `duration_ms`, `penalty_ms`, `status`: `ACTIVE | SUMMARY | COMPLETED`, `ended_reason`).
6. **`turn_events`**: serce stanu gry i analityki — każde pojawienie się hasła w turze (`initial_outcome`, `final_outcome`, `was_corrected`, `shown_at`, `resolved_at`, `duration_ms`).
7. **`turn_corrections`**: pełna historia korekt human-in-the-loop (`previous_outcome`, `new_outcome`, `changed_by_player_id`, `created_at`).
8. **`schema_migrations`**: wersje zastosowanych plików SQL z `backend/src/times_over/migrations/`.
9. **`roles`, `users`, `user_sessions`, `oauth_states`** *(migracja `003`)*: opcjonalni stali użytkownicy logujący się przez Google OAuth 2.0 + PKCE, rozszerzalna tabela ról (`user`, `super_user`, `admin`), sesje `HttpOnly` oraz opcjonalne powiązania `players.user_id` i `rooms.owner_user_id`.

## Niezmiennik spójności (Event-Sourced State)

- **Pozostała pula w rundzie `R`**: wszystkie aktywne hasła (`removed_as_duplicate = 0`), dla których w `turn_events` dla `(room_id, round_number = R)` nie istnieje wpis z `final_outcome = 'GUESSED'`.
- **Dostępne hasła w bieżącej turze `T`**: pozostała pula w rundzie minus hasła już pokazane w turze `T` (dzięki czemu pominięte hasło nie wraca natychmiast w tej samej turze, lecz po jej zamknięciu wraca do puli rundy).
- **Punkty drużyny w rundzie `R`**: liczba zdarzeń `turn_events` z `final_outcome = 'GUESSED'` w turach danej drużyny dla rundy `R`.
- **Telemetria trudności**: `initial_outcome` nigdy nie jest nadpisywane podczas korekt — dzięki temu wiemy zarówno ile razy hasło sprawiło trudność na żywo, jak i jaki był ostateczny wynik po korekcie.

## Odporność na restart i zegar serwerowy

- Każda tura ma wyznaczony na serwerze znacznik `ends_at` (epoch ms).
- `TurnTimerManager` planuje `asyncio.Task` kończący turę dokładnie o `ends_at` i rozsyłający aktualizację przez SSE.
- Przy starcie aplikacji (`lifespan`) `recover_active_timers()` odtwarza timery dla trwających tur z SQLite, a `_expire_active_turn_if_needed()` działa dodatkowo leniwie przy każdym odczycie/akcji.
- Frontend otrzymuje w każdym snapshocie `serverNow` i wylicza `clockOffsetMs = serverNow - Date.now()`, co eliminuje rozbieżności zegarów między telefonami.
