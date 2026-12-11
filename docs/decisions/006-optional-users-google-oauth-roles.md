# ADR 006: Opcjonalni stali użytkownicy, Google OAuth SSO, główny admin i rozszerzalny system ról

- **Status**: Zaakceptowane
- **Data**: 2026-12-11

## Kontekst

Gra **Time’s Over** musi pozostać w 100% otwarta dla anonimowych graczy przy stole (dołączanie samym nickiem, bez barier). Jednocześnie potrzebujemy fundamentu pod przyszłe funkcje wymagające zaufania lub budżetu API (np. deduplikacja LLM, generowanie obrazków do haseł, klasyfikacja słów), a także zapamiętywania stałego nicku dla chętnych graczy.

## Decyzja

1. **Opcjonalne konta w SQLite (`003_users_roles_and_oauth.sql`)**:
   - Rozdzielono sesyjnych graczy w pokoju (`players`) od stałych użytkowników (`users`).
   - Kolumny `players.user_id` oraz `rooms.owner_user_id` są opcjonalne (`NULL` dla graczy anonimowych).
2. **Rozszerzalna tabela ról (`roles`)**:
   - Role nie są zaszyte w ograniczeniu `CHECK`, lecz w osobnej tabeli `roles(slug, name, description, sort_order)` referencjonowanej kluczem obcym z `users.role`.
   - Startowe role: `user` (zwykły), `super_user` (zaufany / pod przyszłe funkcje), `admin` (zarządzanie użytkownikami i rolami). Dodanie kolejnych ról w przyszłości sprowadza się do dopisania wiersza w migracji SQL.
3. **Google OAuth 2.0 + PKCE bez ciężkich zależności natywnych**:
   - Endpointy `/auth/google/login` oraz `/auth/google/callback` (dopasowane wprost do `https://timesover.chalecki.pl/auth/google/callback`) realizują przepływ Authorization Code + PKCE (`S256`) oraz podwójną weryfikację stanu CSRF (`oauth_states` + cookie `HttpOnly`) z użyciem czystego `httpx` (bez C-extension/Rust na Python 3.15).
   - Sesje użytkowników są przechowywane w `user_sessions` (hash SHA-256) z cookie `HttpOnly; SameSite=Lax; Secure` (na HTTPS).
   - Konfiguracja obsługuje zmienne środowiskowe (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` — zalecane w Coolify) oraz opcjonalny lokalny plik JSON (`GOOGLE_OAUTH_CLIENT_FILE`, trzymany w ignorowanym `secrets/`).
4. **Główny administrator i panel `/admin`**:
   - Adresy z `ADMIN_EMAILS` (domyślnie `alcaster0@gmail.com`) otrzymują rolę `admin` automatycznie przy logowaniu i są chronione przed przypadkową degradacją (`PRIMARY_ADMIN_LOCKED`).
   - Panel `/admin` pozwala zmieniać role istniejącym użytkownikom oraz nadawać role z wyprzedzeniem po adresie e-mail (`POST /api/admin/users/preassign`) przed pierwszym logowaniem przez Google.

## Konsekwencje

- Goście anonimowi nadal grają jednym kliknięciem bez konta.
- Dodanie przyszłych funkcji płatnych/LLM będzie wymagało jedynie sprawdzenia roli właściciela pokoju (`owner_user_id` → `role IN ('super_user', 'admin')`).
- Sekrety OAuth nigdy nie trafiają do Gita ani obrazu Dockera (`.gitignore` + `.dockerignore` dla `secrets/` i `*oauth*.json`).
