from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sqlite3
import urllib.parse
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx

from times_over.config import AppConfig, GoogleOAuthConfig
from times_over.db import Database, now_ms
from times_over.errors import AppError
from times_over.models import (
    AdminRevokeSessionsResponse,
    AdminRoomItem,
    AdminRoomsResponse,
    AdminUserItem,
    AdminUsersResponse,
    RoleInfo,
    RoomPhase,
    UserProfile,
)

if TYPE_CHECKING:
    from times_over.services.realtime_service import RealtimeService

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
OAUTH_STATE_TTL_MS = 10 * 60 * 1000  # 10 minutes


@dataclass(frozen=True)
class GoogleUserInfo:
    sub: str
    email: str
    email_verified: bool
    name: str
    picture: str | None = None


GoogleExchangeFn = Callable[[GoogleOAuthConfig, str, str, str], Awaitable[GoogleUserInfo]]


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def sanitize_next_path(next_path: str | None) -> str:
    if not next_path:
        return "/"
    trimmed = next_path.strip()
    if (
        not trimmed.startswith("/")
        or trimmed.startswith("//")
        or "\r" in trimmed
        or "\n" in trimmed
    ):
        return "/"
    return trimmed


def _normalize_email(email: str) -> str:
    clean = email.strip().lower()
    if "@" not in clean or "." not in clean.split("@", 1)[-1] or " " in clean:
        raise AppError(400, "INVALID_EMAIL", "Please provide a valid email address.")
    return clean


async def default_google_exchange(
    oauth_cfg: GoogleOAuthConfig,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> GoogleUserInfo:
    async with httpx.AsyncClient(timeout=10.0) as client:
        token_res = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": oauth_cfg.client_id,
                "client_secret": oauth_cfg.client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
        if token_res.status_code != 200:
            raise AppError(
                502,
                "GOOGLE_TOKEN_EXCHANGE_FAILED",
                "Google authentication failed while exchanging authorization code.",
            )
        token_data = token_res.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise AppError(
                502,
                "GOOGLE_TOKEN_EXCHANGE_FAILED",
                "Google did not return an access token.",
            )

        userinfo_res = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_res.status_code != 200:
            raise AppError(
                502,
                "GOOGLE_USERINFO_FAILED",
                "Failed to fetch user profile from Google.",
            )
        info = userinfo_res.json()

    sub = str(info.get("sub") or "").strip()
    email = str(info.get("email") or "").strip()
    if not sub or not email:
        raise AppError(502, "GOOGLE_USERINFO_INCOMPLETE", "Google profile missing sub or email.")

    return GoogleUserInfo(
        sub=sub,
        email=email,
        email_verified=bool(info.get("email_verified")),
        name=str(info.get("name") or email.split("@", 1)[0]).strip(),
        picture=str(info["picture"]).strip() if info.get("picture") else None,
    )


class AuthService:
    def __init__(
        self,
        db: Database,
        config: AppConfig,
        google_exchange_fn: GoogleExchangeFn | None = None,
    ) -> None:
        self.db = db
        self.config = config
        self._google_exchange = google_exchange_fn or default_google_exchange

    @property
    def google_oauth_config(self) -> GoogleOAuthConfig | None:
        return self.config.resolved_google_oauth

    def is_primary_admin_email(self, email: str) -> bool:
        return email.strip().lower() in self.config.admin_email_set

    def start_google_login(
        self, *, redirect_uri: str, next_path: str | None = None
    ) -> tuple[str, str]:
        """Create PKCE + CSRF state and return (google_authorize_url, state)."""
        oauth_cfg = self.google_oauth_config
        if oauth_cfg is None:
            raise AppError(503, "GOOGLE_OAUTH_NOT_CONFIGURED", "Google login is not configured.")

        safe_next = sanitize_next_path(next_path)
        state = secrets.token_urlsafe(24)
        code_verifier = secrets.token_urlsafe(48)
        challenge = _pkce_challenge(code_verifier)
        ts = now_ms()
        expires_at = ts + OAUTH_STATE_TTL_MS

        with self.db.transaction() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (ts,))
            conn.execute(
                """
                INSERT INTO oauth_states (state, code_verifier, next_path, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (state, code_verifier, safe_next, ts, expires_at),
            )

        effective_redirect = oauth_cfg.redirect_uri or redirect_uri
        params = urllib.parse.urlencode(
            {
                "client_id": oauth_cfg.client_id,
                "redirect_uri": effective_redirect,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "prompt": "select_account",
            }
        )
        return f"{GOOGLE_AUTH_URL}?{params}", state

    async def finish_google_login(
        self,
        *,
        code: str,
        state: str,
        cookie_state: str | None,
        redirect_uri: str,
    ) -> tuple[UserProfile, str, str]:
        """Validate state, exchange code with Google, upsert user, create session.

        Returns (user_profile, raw_session_token, next_path).
        """
        oauth_cfg = self.google_oauth_config
        if oauth_cfg is None:
            raise AppError(503, "GOOGLE_OAUTH_NOT_CONFIGURED", "Google login is not configured.")

        if not cookie_state or not secrets.compare_digest(cookie_state, state):
            raise AppError(400, "INVALID_OAUTH_STATE", "Invalid OAuth state cookie.")

        ts = now_ms()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
            if row is not None:
                conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            if row is None or row["expires_at"] < ts:
                raise AppError(400, "INVALID_OAUTH_STATE", "OAuth login state expired or invalid.")
            code_verifier = row["code_verifier"]
            next_path = row["next_path"]

        effective_redirect = oauth_cfg.redirect_uri or redirect_uri
        info = await self._google_exchange(oauth_cfg, code, code_verifier, effective_redirect)
        if not info.email_verified:
            raise AppError(
                403, "EMAIL_NOT_VERIFIED", "Your Google email address must be verified to sign in."
            )

        profile = self._upsert_user(
            email=info.email,
            google_sub=info.sub,
            default_display_name=info.name,
            avatar_url=info.picture,
        )
        session_token = self.create_session(profile.id)
        return profile, session_token, next_path

    def dev_login(self, email: str, display_name: str | None = None) -> tuple[UserProfile, str]:
        if not self.config.dev_auth_enabled:
            raise AppError(404, "NOT_FOUND", "Dev login is disabled.")
        clean_email = _normalize_email(email)
        fallback_name = (display_name or "").strip() or clean_email.split("@", 1)[0]
        profile = self._upsert_user(
            email=clean_email,
            google_sub=None,
            default_display_name=fallback_name,
            avatar_url=None,
        )
        token = self.create_session(profile.id)
        return profile, token

    def _upsert_user(
        self,
        *,
        email: str,
        google_sub: str | None,
        default_display_name: str,
        avatar_url: str | None,
    ) -> UserProfile:
        clean_email = _normalize_email(email)
        clean_name = (default_display_name.strip() or clean_email.split("@", 1)[0])[:40]
        is_primary = self.is_primary_admin_email(clean_email)
        ts = now_ms()

        with self.db.transaction() as conn:
            existing: sqlite3.Row | None = None
            if google_sub:
                existing = conn.execute(
                    "SELECT * FROM users WHERE google_sub = ?", (google_sub,)
                ).fetchone()
            if existing is None:
                existing = conn.execute(
                    "SELECT * FROM users WHERE email = ?", (clean_email,)
                ).fetchone()

            if existing is None:
                user_id = str(uuid.uuid4())
                role = "admin" if is_primary else "user"
                conn.execute(
                    """
                    INSERT INTO users (
                        id, google_sub, email, display_name, avatar_url,
                        role, created_at, updated_at, last_login_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        google_sub,
                        clean_email,
                        clean_name,
                        avatar_url,
                        role,
                        ts,
                        ts,
                        ts,
                    ),
                )
            else:
                user_id = existing["id"]
                role = "admin" if is_primary else existing["role"]
                resolved_sub = existing["google_sub"] or google_sub
                resolved_avatar = avatar_url if avatar_url is not None else existing["avatar_url"]
                # Keep custom display_name on repeat logins; fill from Google on first real login
                # only if it was just the auto email prefix from pre-assignment.
                resolved_name = existing["display_name"]
                if existing["last_login_at"] is None and clean_name:
                    email_prefix = clean_email.split("@", 1)[0]
                    if resolved_name == email_prefix:
                        resolved_name = clean_name
                conn.execute(
                    """
                    UPDATE users
                    SET google_sub = ?,
                        email = ?,
                        display_name = ?,
                        avatar_url = ?,
                        role = ?,
                        updated_at = ?,
                        last_login_at = ?
                    WHERE id = ?
                    """,
                    (
                        resolved_sub,
                        clean_email,
                        resolved_name,
                        resolved_avatar,
                        role,
                        ts,
                        ts,
                        user_id,
                    ),
                )

            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_profile(row)

    def create_session(self, user_id: str) -> str:
        raw_token = secrets.token_urlsafe(36)
        token_digest = _hash_token(raw_token)
        ts = now_ms()
        expires_at = ts + self.config.session_ttl_days * 24 * 60 * 60 * 1000
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO user_sessions (
                    id, user_id, token_hash, created_at, expires_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), user_id, token_digest, ts, expires_at, ts),
            )
        return raw_token

    def get_user_by_session(self, raw_token: str | None) -> UserProfile | None:
        if not raw_token:
            return None
        digest = _hash_token(raw_token)
        ts = now_ms()
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.id AS session_id, s.expires_at
                FROM user_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (digest,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] < ts:
                conn.execute("DELETE FROM user_sessions WHERE id = ?", (row["session_id"],))
                return None
            conn.execute(
                "UPDATE user_sessions SET last_seen_at = ? WHERE id = ?",
                (ts, row["session_id"]),
            )
            # Ensure configured primary admin always stays admin even if env changed later
            if self.is_primary_admin_email(row["email"]) and row["role"] != "admin":
                conn.execute(
                    "UPDATE users SET role = 'admin', updated_at = ? WHERE id = ?",
                    (ts, row["id"]),
                )
                row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            return self._row_to_profile(row)

    def revoke_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        digest = _hash_token(raw_token)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (digest,))

    def update_display_name(self, user_id: str, display_name: str) -> UserProfile:
        clean_name = display_name.strip()
        if not clean_name:
            raise AppError(400, "INVALID_NAME", "Display name cannot be empty.")
        ts = now_ms()
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?",
                (clean_name[:40], ts, user_id),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise AppError(404, "USER_NOT_FOUND", "User not found.")
        return self._row_to_profile(row)

    def list_roles(self) -> list[RoleInfo]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT slug, name, description, sort_order FROM roles ORDER BY sort_order ASC"
            ).fetchall()
        return [
            RoleInfo(
                slug=r["slug"],
                name=r["name"],
                description=r["description"],
                sort_order=r["sort_order"],
            )
            for r in rows
        ]

    def list_admin_users(self, actor: UserProfile) -> AdminUsersResponse:
        self._require_admin(actor)
        roles = self.list_roles()
        ts = now_ms()
        with self.db.read() as conn:
            rows = conn.execute(
                """
                SELECT u.*,
                       COALESCE(rc.cnt, 0) AS rooms_created_count,
                       COALESCE(sc.cnt, 0) AS active_sessions_count
                FROM users u
                LEFT JOIN (
                    SELECT owner_user_id, COUNT(*) AS cnt
                    FROM rooms
                    WHERE owner_user_id IS NOT NULL
                    GROUP BY owner_user_id
                ) rc ON rc.owner_user_id = u.id
                LEFT JOIN (
                    SELECT user_id, COUNT(*) AS cnt
                    FROM user_sessions
                    WHERE expires_at >= ?
                    GROUP BY user_id
                ) sc ON sc.user_id = u.id
                ORDER BY
                    CASE u.role
                        WHEN 'admin' THEN 0
                        WHEN 'super_user' THEN 1
                        ELSE 2
                    END,
                    COALESCE(u.last_login_at, u.created_at) DESC
                """,
                (ts,),
            ).fetchall()

        users = [
            AdminUserItem(
                id=r["id"],
                email=r["email"],
                display_name=r["display_name"],
                avatar_url=r["avatar_url"],
                role=r["role"],
                is_primary_admin=self.is_primary_admin_email(r["email"]),
                has_logged_in=r["last_login_at"] is not None,
                rooms_created_count=r["rooms_created_count"],
                active_sessions_count=r["active_sessions_count"],
                created_at=r["created_at"],
                last_login_at=r["last_login_at"],
            )
            for r in rows
        ]
        return AdminUsersResponse(roles=roles, users=users)

    def set_user_role(
        self, actor: UserProfile, target_user_id: str, role_slug: str
    ) -> AdminUsersResponse:
        self._require_admin(actor)
        clean_role = role_slug.strip().lower()
        ts = now_ms()

        with self.db.transaction() as conn:
            role_row = conn.execute(
                "SELECT slug FROM roles WHERE slug = ?", (clean_role,)
            ).fetchone()
            if role_row is None:
                raise AppError(400, "INVALID_ROLE", f"Unknown role: {clean_role}")

            target = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
            if target is None:
                raise AppError(404, "USER_NOT_FOUND", "User not found.")

            if self.is_primary_admin_email(target["email"]) and clean_role != "admin":
                raise AppError(
                    409,
                    "PRIMARY_ADMIN_LOCKED",
                    "Primary admin role cannot be revoked.",
                )
            if target["id"] == actor.id and clean_role != "admin":
                raise AppError(
                    409,
                    "CANNOT_DEMOTE_SELF",
                    "You cannot remove your own admin role.",
                )

            conn.execute(
                "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
                (clean_role, ts, target_user_id),
            )
        return self.list_admin_users(actor)

    def preassign_user(
        self,
        actor: UserProfile,
        *,
        email: str,
        role_slug: str,
        display_name: str | None = None,
    ) -> AdminUsersResponse:
        """Create or update a persistent user by email before their first Google SSO login."""
        self._require_admin(actor)
        clean_email = _normalize_email(email)
        clean_role = role_slug.strip().lower()
        ts = now_ms()

        with self.db.transaction() as conn:
            role_row = conn.execute(
                "SELECT slug FROM roles WHERE slug = ?", (clean_role,)
            ).fetchone()
            if role_row is None:
                raise AppError(400, "INVALID_ROLE", f"Unknown role: {clean_role}")

            existing = conn.execute(
                "SELECT * FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
            if existing is not None:
                if self.is_primary_admin_email(existing["email"]) and clean_role != "admin":
                    raise AppError(
                        409,
                        "PRIMARY_ADMIN_LOCKED",
                        "Primary admin role cannot be revoked.",
                    )
                new_name = (
                    display_name.strip()[:40]
                    if display_name and display_name.strip()
                    else existing["display_name"]
                )
                conn.execute(
                    "UPDATE users SET role = ?, display_name = ?, updated_at = ? WHERE id = ?",
                    (clean_role, new_name, ts, existing["id"]),
                )
            else:
                effective_role = "admin" if self.is_primary_admin_email(clean_email) else clean_role
                name = (
                    display_name.strip()[:40]
                    if display_name and display_name.strip()
                    else clean_email.split("@", 1)[0][:40]
                )
                conn.execute(
                    """
                    INSERT INTO users (
                        id, google_sub, email, display_name, avatar_url,
                        role, created_at, updated_at, last_login_at
                    ) VALUES (?, NULL, ?, ?, NULL, ?, ?, ?, NULL)
                    """,
                    (str(uuid.uuid4()), clean_email, name, effective_role, ts, ts),
                )
        return self.list_admin_users(actor)

    def delete_preassigned_user(
        self, actor: UserProfile, target_user_id: str
    ) -> AdminUsersResponse:
        """Delete a pre-assigned user entry that has never signed in (e.g., email typo)."""
        self._require_admin(actor)
        with self.db.transaction() as conn:
            target = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
            if target is None:
                raise AppError(404, "USER_NOT_FOUND", "User not found.")
            if self.is_primary_admin_email(target["email"]) or target["id"] == actor.id:
                raise AppError(
                    409,
                    "PRIMARY_ADMIN_LOCKED",
                    "Primary admin or your own account cannot be deleted.",
                )
            if target["last_login_at"] is not None or target["google_sub"] is not None:
                raise AppError(
                    409,
                    "USER_ALREADY_ACTIVE",
                    "Only pending pre-assigned users who have never logged in can be deleted.",
                )
            has_rooms = conn.execute(
                "SELECT 1 FROM rooms WHERE owner_user_id = ? LIMIT 1", (target_user_id,)
            ).fetchone()
            has_players = conn.execute(
                "SELECT 1 FROM players WHERE user_id = ? LIMIT 1", (target_user_id,)
            ).fetchone()
            if has_rooms is not None or has_players is not None:
                raise AppError(
                    409,
                    "USER_HAS_ACTIVITY",
                    "Users linked to rooms or players cannot be deleted.",
                )
            conn.execute("DELETE FROM users WHERE id = ?", (target_user_id,))
        return self.list_admin_users(actor)

    def revoke_user_sessions(
        self, actor: UserProfile, target_user_id: str
    ) -> AdminRevokeSessionsResponse:
        """Invalidate all active persistent sessions for a target user."""
        self._require_admin(actor)
        with self.db.transaction() as conn:
            target = conn.execute("SELECT id FROM users WHERE id = ?", (target_user_id,)).fetchone()
            if target is None:
                raise AppError(404, "USER_NOT_FOUND", "User not found.")
            if target["id"] == actor.id:
                raise AppError(
                    409,
                    "CANNOT_REVOKE_OWN_SESSIONS",
                    "Use Sign out to end your own session.",
                )
            cur = conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (target_user_id,))
            revoked_count = int(cur.rowcount or 0)
        users_resp = self.list_admin_users(actor)
        return AdminRevokeSessionsResponse(
            revoked_count=revoked_count,
            roles=users_resp.roles,
            users=users_resp.users,
        )

    def list_recent_rooms(
        self,
        actor: UserProfile,
        *,
        limit: int = 10,
        realtime_service: RealtimeService | None = None,
    ) -> AdminRoomsResponse:
        """Return spoiler-free metadata for the most recently active rooms."""
        self._require_admin(actor)
        safe_limit = max(1, min(limit, 50))
        with self.db.read() as conn:
            total_row = conn.execute("SELECT COUNT(*) AS cnt FROM rooms").fetchone()
            total_rooms = int(total_row["cnt"]) if total_row is not None else 0
            rows = conn.execute(
                """
                SELECT r.id,
                       r.code,
                       r.phase,
                       r.current_round,
                       r.settings_json,
                       r.created_at,
                       r.updated_at,
                       u.display_name AS owner_display_name,
                       (SELECT COUNT(*) FROM players p WHERE p.room_id = r.id) AS player_count,
                       (
                           SELECT COUNT(*)
                           FROM entries e
                           WHERE e.room_id = r.id AND e.removed_as_duplicate = 0
                       ) AS entry_count
                FROM rooms r
                LEFT JOIN users u ON u.id = r.owner_user_id
                ORDER BY r.updated_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

        items: list[AdminRoomItem] = []
        for r in rows:
            total_rounds = 3
            try:
                settings_raw = json.loads(r["settings_json"])
                if isinstance(settings_raw, dict):
                    parsed = settings_raw.get("number_of_rounds") or settings_raw.get(
                        "numberOfRounds"
                    )
                    if isinstance(parsed, int) and parsed >= 1:
                        total_rounds = parsed
            except Exception:
                total_rounds = 3
            items.append(
                AdminRoomItem(
                    code=r["code"],
                    phase=RoomPhase(r["phase"]),
                    player_count=int(r["player_count"]),
                    entry_count=int(r["entry_count"]),
                    current_round=int(r["current_round"]),
                    total_rounds=total_rounds,
                    owner_display_name=r["owner_display_name"],
                    active_connections=(
                        realtime_service.count_room_subscribers(r["id"])
                        if realtime_service is not None
                        else 0
                    ),
                    created_at=r["created_at"],
                    updated_at=r["updated_at"],
                )
            )

        active_total = (
            realtime_service.count_total_subscribers() if realtime_service is not None else 0
        )
        return AdminRoomsResponse(
            total_rooms=total_rooms,
            active_sse_connections=active_total,
            rooms=items,
        )

    def _require_admin(self, actor: UserProfile) -> None:
        if actor.role != "admin":
            raise AppError(403, "ADMIN_ONLY", "Administrator permissions are required.")

    def _row_to_profile(self, row: sqlite3.Row) -> UserProfile:
        return UserProfile(
            id=row["id"],
            email=row["email"],
            display_name=row["display_name"],
            avatar_url=row["avatar_url"],
            role=row["role"],
            is_primary_admin=self.is_primary_admin_email(row["email"]),
            created_at=row["created_at"],
            last_login_at=row["last_login_at"],
        )
