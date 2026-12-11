# Deployment na Coolify

Aplikacja jest zaprojektowana jako **pojedynczy lekki kontener Docker** (React + Vite zbudowany statycznie i serwowany przez FastAPI + Python 3.15 + SQLite WAL), bez potrzeby uruchamiania PostgreSQL ani Redisa.

## Wariant 1 (zalecany): Docker Compose w Coolify

Repozytorium zawiera gotowy plik [`docker-compose.yml`](../docker-compose.yml):

1. W panelu **Coolify** utwórz nowy zasób z repozytorium Git i wybierz **Build Pack: Docker Compose**.
2. Wskaż plik `docker-compose.yml` w katalogu głównym.
3. Dla serwisu `app` ustaw domenę (np. `https://timesover.twojadomena.pl`) z portem aplikacji **`8080`** (Coolify automatycznie podpina Traefika do wyeksponowanego portu `8080` bez kolizji z portami hosta).
4. Wolumen trwały `times_over_data:/data` jest już zdefiniowany w `docker-compose.yml` — baza `/data/times-over.db` (wraz z plikami `-wal` i `-shm`) przetrwa restarty i kolejne redeploye.
5. Uruchom **Deploy**.

## Wariant 2: Standalone Dockerfile w Coolify

Jeśli wolisz build pack **Dockerfile**:
1. Wybierz **Build Pack: Dockerfile** (domyślny `Dockerfile` z root repozytorium).
2. Ustaw **Ports Exposes: `8080`**.
3. W zakładce **Storages** dodaj 1 Persistent Volume:
   - Destination Path: `/data`
4. Opcjonalne zmienne środowiskowe (mają już sensowne wartości domyślne w `Dockerfile`):
   - `DATABASE_PATH=/data/times-over.db`
   - `STATIC_DIR=/app/static`
   - `PORT=8080`

## Konfiguracja opcjonalnego logowania Google OAuth na Coolify

Nie wrzucaj pliku `secrets/timesover-prod-oauth.json` do repozytorium ani obrazu Dockera — w panelu Coolify ustaw sekrety jako **Environment Variables** (zakładka *Environment Variables* aplikacji):

| Zmienna | Przykład / wartość |
| --- | --- |
| `ADMIN_EMAILS` | `alcaster0@gmail.com` |
| `GOOGLE_CLIENT_ID` | `...apps.googleusercontent.com` (z pliku JSON) |
| `GOOGLE_CLIENT_SECRET` | `GOCSPX-...` (z pliku JSON) |
| `GOOGLE_REDIRECT_URI` | `https://timesover.chalecki.pl/auth/google/callback` |

W Google Cloud Console w jednym kliencie Web OAuth możesz mieć jednocześnie:
- **Authorised JavaScript origins**: `https://timesover.chalecki.pl` (oraz opcjonalnie `http://localhost:5173` do testów lokalnych),
- **Authorised redirect URIs**: `https://timesover.chalecki.pl/auth/google/callback` (oraz opcjonalnie `http://localhost:5173/auth/google/callback`).

Lokalnie możesz też wskazać niecommitowany plik JSON: `GOOGLE_OAUTH_CLIENT_FILE=../secrets/timesover-prod-oauth.json` (katalog `secrets/` i wzorzec `*oauth*.json` są w `.gitignore` oraz `.dockerignore`).

## Ważne uwagi operacyjne

- **Zawsze 1 replika i `--workers 1`**: kontener domyślnie uruchamia `uvicorn --workers 1`, ponieważ hub SSE oraz timery tur są trzymane w pamięci procesu, a SQLite WAL działa najbezpieczniej w jednym procesie.
- **SSE przez Traefik / reverse proxy**: endpoint `/api/rooms/{code}/stream` zwraca `X-Accel-Buffering: no`, `Cache-Control: no-cache` oraz heartbeat co 15 s, dzięki czemu Traefik w Coolify nie buforuje i nie zrywa strumienia na żywo.
- **Healthcheck**: kontener sprawdza co 30 s `GET http://127.0.0.1:8080/api/health` (weryfikuje zarówno FastAPI, jak i dostęp do SQLite).
- **PWA (`manifest.webmanifest`)**: FastAPI serwuje `/manifest.webmanifest` z nagłówkiem `application/manifest+json` oraz ikony z `/icons/*`, dzięki czemu gracze na iOS i Androidzie mogą dodać aplikację do ekranu głównego w trybie `standalone`.
- **Monitoring i rate limiting (przyszłość)**: świadomie odroczone w bieżącej wersji — zob. [ADR 007](decisions/007-deferred-rate-limiting-and-observability.md). Doraźny podgląd ostatnich pokoi i aktywnych połączeń SSE jest dostępny w panelu `/admin`.
- **Backup bazy SQLite**: w wolumenie `/data` znajduje się plik `times-over.db`. Najbezpieczniejszy backup online można wykonać komendą SQLite z poziomu kontenera:
  ```bash
  python -c "import sqlite3; src=sqlite3.connect('/data/times-over.db'); dst=sqlite3.connect('/data/backup.db'); src.backup(dst); dst.close(); src.close()"
  ```

## Test lokalny Docker Compose

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build
# Otwórz http://localhost:8080
```
