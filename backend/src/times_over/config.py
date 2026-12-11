import json
from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class GoogleOAuthConfig:
    client_id: str
    client_secret: str
    redirect_uri: str | None = None


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8080
    database_path: str = "./data/times-over.db"
    static_dir: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    sse_heartbeat_seconds: float = 15.0
    host_stale_seconds: int = 90

    # Persistent users, admin emails & optional Google OAuth SSO
    admin_emails: str = "alcaster0@gmail.com"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    google_oauth_client_file: str | None = None
    session_cookie_name: str = "times_over_session"
    session_ttl_days: int = 90
    dev_auth_enabled: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {email.strip().lower() for email in self.admin_emails.split(",") if email.strip()}

    @property
    def resolved_static_dir(self) -> Path | None:
        if not self.static_dir:
            return None
        path = Path(self.static_dir)
        return path if path.is_dir() else None

    @property
    def resolved_google_oauth(self) -> GoogleOAuthConfig | None:
        if self.google_client_id and self.google_client_secret:
            return GoogleOAuthConfig(
                client_id=self.google_client_id.strip(),
                client_secret=self.google_client_secret.strip(),
                redirect_uri=self.google_redirect_uri.strip() if self.google_redirect_uri else None,
            )

        if self.google_oauth_client_file:
            path = Path(self.google_oauth_client_file)
            if path.is_file():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    section = raw.get("web") or raw.get("installed") or {}
                    client_id = str(section.get("client_id") or "").strip()
                    client_secret = str(section.get("client_secret") or "").strip()
                    redirect_uris = section.get("redirect_uris") or []
                    file_redirect = (
                        str(redirect_uris[0]).strip()
                        if isinstance(redirect_uris, list) and redirect_uris
                        else None
                    )
                    if client_id and client_secret:
                        return GoogleOAuthConfig(
                            client_id=client_id,
                            client_secret=client_secret,
                            redirect_uri=(
                                self.google_redirect_uri.strip()
                                if self.google_redirect_uri
                                else file_redirect
                            ),
                        )
                except OSError, ValueError, TypeError:
                    return None
        return None
