# ADR 007: Odroczenie rate limitingu oraz plan monitoringu (opcja na przyszłość)

- **Status**: Zaakceptowane (implementacja odroczona)
- **Data**: 2026-12-11

## Kontekst

Aplikacja **Time’s Over** działa publicznie pod domeną `https://timesover.chalecki.pl` za Cloudflare jako pojedynczy kontener Docker na Coolify (`uvicorn --workers 1`, SQLite WAL, hub SSE w pamięci procesu).

Rozważano natychmiastowe wdrożenie rate limitingu per IP (w Cloudflare WAF i/lub w FastAPI). Jednak przy obecnym charakterze użycia (kameralne rozgrywki towarzyskie) kluczowa jest specyfika gry przy stole: **10–15 graczy na jednej domówce korzysta z tego samego Wi-Fi, czyli dzieli jeden publiczny adres IP**. Zbyt restrykcyjny limiter po IP — szczególnie na darmowym planie Cloudflare WAF (1 reguła, sztywne okno 10 s, liczenie wyłącznie po IP) — stwarza ryzyko zablokowania grupy znajomych jednocześnie skanujących kod QR albo szybko klikających akcje w trakcie tury.

Dodatkowo przed wdrażaniem sztywnych progów limitowania warto najpierw mieć podstawowy monitoring rzeczywistego ruchu i zasobów.

## Decyzja

1. **Nie wdrażamy na tym etapie rate limitingu** ani w FastAPI, ani w Cloudflare WAF.
2. **Doraźna obserwowalność w `/admin`**: zamiast ciężkiego stacku metryk dodano bezspoilerowy podgląd ostatnich pokoi (`GET /api/admin/rooms`) wraz z łączną liczbą pokoi i aktywnych połączeń SSE, co pozwala administratorowi ręcznie weryfikować ruch na serwerze.
3. **Kierunek na przyszłość — Monitoring + dwuwarstwowy Rate Limiting** (do uruchomienia, gdy wzrośnie ruch publiczny lub przed włączeniem płatnych funkcji LLM dla ról `super_user`/`admin`):
   - **Monitoring i alerty**:
     - zewnętrzny check dostępności `/api/health` (np. Uptime Kuma / Coolify health notifications),
     - strukturalne logi JSON i/lub lekkie metryki (aktywne pokoje, liczba otwartych strumieni SSE, rozmiar pliku `/data/times-over.db`, czasy odpowiedzi i odsetek kodów 4xx/5xx),
     - cykliczny backup wolumenu `/data` na Coolify oraz automatyczne sprzątanie w tle wygasłych `user_sessions`, `oauth_states` i porzuconych pustych pokoi `LOBBY` starszych niż np. 7 dni.
   - **Rate limiting (po zebraniu bazowych danych z monitoringu)**:
     - **FastAPI (warstwa główna)** z odczytem `CF-Connecting-IP` (fallback `X-Forwarded-For`): okna minutowe wyłącznie dla endpointów tworzenia zasobów i logowania (`POST /api/rooms`, `POST /api/rooms/{code}/join`, `GET /auth/google/login`) oraz limit równoczesnych połączeń SSE na pokój / globalnie — przy jednoczesnym braku limitu (lub bardzo wysokim suficie) dla szybkich akcji w trakcie tury (`GUESS`, `SKIP`), aby nie blokować graczy za wspólnym NAT-em Wi-Fi;
     - **Cloudflare WAF (opcjonalna tarcza brzegowa)**: 1 darmowa reguła na planie Free (okno 10 s) zawężona wyłącznie do `POST /api/rooms` jako bezpiecznik przed botami zanim ruch dotrze do VPS-a.

## Konsekwencje

- Brak ryzyka fałszywych blokad podczas wspólnych gier na jednym Wi-Fi oraz prostszy kod backendu bez dodatkowych zależności.
- Ryzyko nadużyć publicznych endpointów (`POST /api/rooms`, połączenia SSE) pozostaje świadomie zaakceptowane do czasu wdrożenia monitoringu i/lub wprowadzenia kosztownych integracji (np. API LLM).
- Zespół ma jasno zdefiniowany, dwuetapowy plan rozwoju: najpierw monitoring i sprzątanie bazy, potem precyzyjny rate limiting dostosowany do realnego profilu ruchu.
