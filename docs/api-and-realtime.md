# REST API i synchronizacja na żywo (SSE)

Wszystkie payloady JSON używają konwencji **`camelCase`** (serializacja Pydantic v2 z aliasami).

## Uwierzytelnianie bez kont

1. `POST /api/rooms` lub `POST /api/rooms/{code}/join` zwraca `playerToken`.
2. Klient zapisuje `playerToken` w `localStorage` w mapie per kod pokoju.
3. Wszystkie wywołania REST przekazują nagłówek `X-Player-Token: <token>`.
4. Połączenie SSE (`EventSource`) przekazuje token w query stringu `?token=<token>` (natywny `EventSource` nie obsługuje własnych nagłówków).

## Endpointy REST

### Pokoje i sesja

| Metoda | Ścieżka | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `GET` | `/api/health` | brak | Healthcheck serwera i SQLite (`{"status":"ok"}`) |
| `POST` | `/api/rooms` | brak | Tworzy pokój + hosta, zwraca `AuthSessionResponse` |
| `GET` | `/api/rooms/{code}/public` | brak | Publiczny podgląd pokoju (faza, liczba graczy i haseł) |
| `POST` | `/api/rooms/{code}/join` | brak | Dołącza gracza po samym nicku, zwraca `AuthSessionResponse` |
| `GET` | `/api/rooms/{code}/state` | członek | Zwraca spersonalizowany `RoomSnapshot` |
| `GET` | `/api/rooms/{code}/stream` | członek | Strumień SSE (`event: state`) z aktualizacjami na żywo |
| `PATCH` | `/api/rooms/{code}/settings` | host | Zmienia ustawienia pokoju (przed startem gry) |
| `POST` | `/api/rooms/{code}/phase` | host | Przełącza fazy konfiguracji (`LOBBY` ↔ `TEAMS`) |
| `POST` | `/api/rooms/{code}/players/{playerId}/make-host` | host | Przekazuje rolę hosta innemu graczowi w dowolnej fazie |
| `POST` | `/api/rooms/{code}/claim-host` | członek | Awaryjnie przejmuje rolę hosta, gdy obecny host jest nieaktywny (≥ 90 s) |
| `DELETE` | `/api/rooms/{code}/players/{playerId}` | host | Usuwa gracza z lobby/drużyn (opcjonalnie `?deleteEntries=true`) |
| `POST` | `/api/rooms/{code}/rematch` | host | Tworzy powiązany pokój rewanżowy (klonuje graczy z tokenami i drużyny; faza `FINISHED`) |

### Hasła (`LOBBY` i korekty w trakcie gry)

| Metoda | Ścieżka | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `POST` | `/api/rooms/{code}/entries` | członek | Dodaje hasło (wykrywanie dokładnych i bliskich duplikatów; opcjonalne `allowSimilar: true`) |
| `PATCH` | `/api/rooms/{code}/entries/{entryId}` | autor/host (lobby) lub host (ujawnione w grze) | Poprawia literówkę hasła (w grze wyłącznie dla haseł już pokazanych w `turn_events`) |
| `POST` | `/api/rooms/{code}/entries/{entryId}/remove` | host | Oznacza już ujawnione hasło jako duplikat (`removed_as_duplicate = 1`), usuwając je z dalszych rund |
| `DELETE` | `/api/rooms/{code}/entries/{entryId}` | autor lub host | Usuwa pojedyncze hasło w lobby |
| `DELETE` | `/api/rooms/{code}/entries` | host | Czyści wszystkie hasła w pokoju |

### Rozgrywka i Human-in-the-loop

| Metoda | Ścieżka | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `POST` | `/api/rooms/{code}/start` | host | Zapisuje drużyny (i ew. przypisania graczy), deduplikuje przy `remove_silently`, startuje Rundę 1 |
| `POST` | `/api/rooms/{code}/turns/start` | członek | Rozpoczyna turę na telefonie wywołującego (staje się `presenter_player_id`) |
| `POST` | `/api/rooms/{code}/turns/{turnId}/action` | prezentujący lub host | Akcje `GUESS`, `SKIP`, `END_EARLY`, `TAKEOVER` (ostatnia tylko host) |
| `POST` | `/api/rooms/{code}/turns/{turnId}/events/{eventId}/toggle` | prezentujący lub host | Przełącza wynik hasła w podsumowaniu tury (`GUESSED` ↔ `SKIPPED`/`TIMEOUT`) |
| `POST` | `/api/rooms/{code}/turns/{turnId}/close` | prezentujący lub host | Zatwierdza podsumowanie tury i przesuwa kolejkę / kończy rundę |
| `POST` | `/api/rooms/{code}/turns/reopen-previous` | poprz. prezentujący lub host | Otwiera ponownie ostatnią turę bieżącej rundy (z `WAITING` lub `ROUND_SUMMARY`) |
| `POST` | `/api/rooms/{code}/rounds/next` | host | Przechodzi do następnej rundy lub kończy grę (`FINISHED`) |

### Statystyki

| Metoda | Ścieżka | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `GET` | `/api/rooms/{code}/stats` | członek | Zwraca `RoomStats` (dostępne po wejściu w fazę `FINISHED`; wcześniej `409 GAME_NOT_FINISHED`) |

### Opcjonalne konta, Google OAuth SSO i Panel Admina

| Metoda | Ścieżka | Autoryzacja | Opis |
| --- | --- | --- | --- |
| `GET` | `/auth/google/login` | brak | Rozpoczyna logowanie Google OAuth 2.0 + PKCE (opcjonalne `?next=/...`) |
| `GET` | `/auth/google/callback` | brak | Obsługuje callback Google OAuth, tworzy/aktualizuje `users`, ustawia `HttpOnly` cookie sesyjne |
| `GET` | `/api/auth/me` | opcjonalna | Zwraca status Google OAuth oraz zalogowanego użytkownika (lub `user: null` dla gościa) |
| `PATCH` | `/api/auth/me` | zalogowany | Zmienia stały `displayName` użytkownika |
| `POST` | `/api/auth/logout` | brak | Unieważnia sesję w `user_sessions` i usuwa cookie |
| `GET` | `/api/admin/roles` | admin | Lista zdefiniowanych ról z tabeli `roles` |
| `GET` | `/api/admin/users` | admin | Lista wszystkich użytkowników + katalog ról |
| `PATCH` | `/api/admin/users/{userId}/role` | admin | Zmienia rolę użytkownika (z blokadą degradacji głównego admina) |
| `POST` | `/api/admin/users/preassign` | admin | Nadaje rolę z wyprzedzeniem po adresie e-mail przed pierwszym logowaniem Google |
| `DELETE` | `/api/admin/users/{userId}` | admin | Usuwa błędnie pre-przypisanego użytkownika przed jego pierwszym logowaniem (`hasLoggedIn = false`) |
| `POST` | `/api/admin/users/{userId}/revoke-sessions` | admin | Unieważnia wszystkie aktywne sesje (`user_sessions`) wskazanego użytkownika |
| `GET` | `/api/admin/rooms` | admin | Bezspoilerowy podgląd ostatnich pokoi (`?limit=10`, domyślnie 10, maks. 50) + liczba aktywnych SSE |

## Strumień SSE i Anti-Spoiler

- Nagłówki odpowiedzi: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`.
- Co 15 s wysyłana jest ramka komentarza `: heartbeat\n\n`, która utrzymuje połączenie aktywne przez reverse proxy (Traefik/Caddy/Nginx).
- Przy każdej mutacji `RealtimeService.broadcast_room(room_id)` buduje osobny `RoomSnapshot` dla każdego subskrybenta:
  - tylko autor otrzymuje swoje `myEntries` w fazie `LOBBY`/`TEAMS`,
  - tylko `presenter_player_id` otrzymuje `activeTurn.currentEntry` podczas `ACTIVE`.

## Kody błędów API

Błędy domenowe zwracają jednolity JSON `{"code": "...", "message": "..."}`, m.in.:
- `401 AUTH_REQUIRED` / `INVALID_TOKEN`
- `403 HOST_ONLY` / `NOT_PRESENTER` / `FORBIDDEN` / `ENTRY_NOT_REVEALED`
- `404 ROOM_NOT_FOUND` / `ENTRY_NOT_FOUND` / `PLAYER_NOT_FOUND` / `NO_PREVIOUS_TURN`
- `409 DUPLICATE_ENTRY` / `NEAR_DUPLICATE_ENTRY` / `INVALID_PHASE` / `TURN_ALREADY_ACTIVE` / `HOST_STILL_ACTIVE` / `GAME_NOT_FINISHED` / `PRIMARY_ADMIN_LOCKED` / `USER_ALREADY_ACTIVE` / `CANNOT_REVOKE_OWN_SESSIONS`
