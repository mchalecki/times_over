import json
import urllib.parse
from pathlib import Path

from fastapi.testclient import TestClient

from times_over.config import AppConfig, GoogleOAuthConfig
from times_over.main import create_app
from times_over.services.auth_service import GoogleUserInfo


def _make_oauth_app(
    db_path: str,
    users_by_code: dict[str, GoogleUserInfo],
    *,
    oauth_file: str | None = None,
):
    async def fake_exchange(
        _cfg: GoogleOAuthConfig,
        code: str,
        code_verifier: str,
        redirect_uri: str,
    ) -> GoogleUserInfo:
        assert code_verifier
        assert redirect_uri
        return users_by_code[code]

    cfg = AppConfig(
        database_path=db_path,
        admin_emails="alcaster0@gmail.com",
        google_client_id=None if oauth_file else "test-client-id.apps.googleusercontent.com",
        google_client_secret=None if oauth_file else "test-client-secret",
        google_redirect_uri=(
            None if oauth_file else "https://timesover.chalecki.pl/auth/google/callback"
        ),
        google_oauth_client_file=oauth_file,
    )
    return create_app(cfg, google_exchange_fn=fake_exchange)


def _login_with_fake_google(client: TestClient, code: str, next_path: str = "/") -> None:
    start = client.get(
        f"/auth/google/login?next={urllib.parse.quote(next_path)}",
        follow_redirects=False,
    )
    assert start.status_code == 302
    loc = urllib.parse.urlparse(start.headers["location"])
    qs = urllib.parse.parse_qs(loc.query)
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["redirect_uri"] == ["https://timesover.chalecki.pl/auth/google/callback"]
    state = qs["state"][0]

    cb = client.get(
        f"/auth/google/callback?code={code}&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"] == next_path


def test_google_sso_primary_admin_roles_and_optional_room_link(tmp_path: Path) -> None:
    db_path = str(tmp_path / "auth.db")
    fake_users = {
        "code-admin": GoogleUserInfo(
            sub="sub-admin-1",
            email="alcaster0@gmail.com",
            email_verified=True,
            name="Marek",
            picture="https://example.com/admin.png",
        ),
        "code-regular": GoogleUserInfo(
            sub="sub-user-2",
            email="ania@example.com",
            email_verified=True,
            name="Ania",
        ),
        "code-preassigned": GoogleUserInfo(
            sub="sub-user-3",
            email="kuba@example.com",
            email_verified=True,
            name="Kuba Google",
        ),
    }
    # 1. Anonymous user sees user=None and can still create rooms without logging in
    with TestClient(_make_oauth_app(db_path, fake_users)) as anon_client:
        me = anon_client.get("/api/auth/me").json()
        assert me["googleOauthEnabled"] is True
        assert me["user"] is None

        anon_room = anon_client.post("/api/rooms", json={"displayName": "Gość"})
        assert anon_room.status_code == 200
        assert anon_room.json()["snapshot"]["me"]["userId"] is None

        # Forged state on callback must fail cleanly without creating a session
        bad_cb = anon_client.get(
            "/auth/google/callback?code=code-admin&state=forged",
            follow_redirects=False,
        )
        assert bad_cb.status_code == 302
        assert bad_cb.headers["location"] == "/?authError=failed"
        assert anon_client.get("/api/auth/me").json()["user"] is None

    # 2. Primary admin signs in via Google OAuth
    with TestClient(_make_oauth_app(db_path, fake_users)) as admin_client:
        _login_with_fake_google(admin_client, "code-admin", next_path="/admin")
        me_admin = admin_client.get("/api/auth/me").json()["user"]
        assert me_admin["email"] == "alcaster0@gmail.com"
        assert me_admin["role"] == "admin"
        assert me_admin["isPrimaryAdmin"] is True

        # Update persistent display name
        updated = admin_client.patch("/api/auth/me", json={"displayName": "Alcaster"}).json()
        assert updated["displayName"] == "Alcaster"

        # Authenticated room creation links user_id & user_role
        created = admin_client.post("/api/rooms", json={"displayName": "Alcaster"}).json()
        assert created["snapshot"]["me"]["userId"] == me_admin["id"]
        assert created["snapshot"]["me"]["userRole"] == "admin"

        # Pre-assign super_user role to Kuba BEFORE he ever signs in
        pre = admin_client.post(
            "/api/admin/users/preassign",
            json={"email": "kuba@example.com", "role": "super_user"},
        )
        assert pre.status_code == 200
        kuba_row = next(u for u in pre.json()["users"] if u["email"] == "kuba@example.com")
        assert kuba_row["role"] == "super_user"
        assert kuba_row["hasLoggedIn"] is False

        # Primary admin cannot be demoted
        demote = admin_client.patch(
            f"/api/admin/users/{me_admin['id']}/role",
            json={"role": "user"},
        )
        assert demote.status_code == 409
        assert demote.json()["code"] == "PRIMARY_ADMIN_LOCKED"

    # 3. Regular user signs in -> defaults to 'user' and is blocked from admin endpoints
    with TestClient(_make_oauth_app(db_path, fake_users)) as user_client:
        _login_with_fake_google(user_client, "code-regular", next_path="/")
        me_user = user_client.get("/api/auth/me").json()["user"]
        assert me_user["role"] == "user"
        assert user_client.get("/api/admin/users").status_code == 403

    # 4. Admin promotes Ania from 'user' -> 'super_user'
    with TestClient(_make_oauth_app(db_path, fake_users)) as admin_client:
        _login_with_fake_google(admin_client, "code-admin", next_path="/")
        # Persistent custom displayName is preserved across re-login!
        assert admin_client.get("/api/auth/me").json()["user"]["displayName"] == "Alcaster"

        users_list = admin_client.get("/api/admin/users").json()
        assert [r["slug"] for r in users_list["roles"]] == ["user", "super_user", "admin"]
        ania_id = next(u["id"] for u in users_list["users"] if u["email"] == "ania@example.com")

        promoted = admin_client.patch(
            f"/api/admin/users/{ania_id}/role", json={"role": "super_user"}
        )
        assert promoted.status_code == 200
        ania_after = next(u for u in promoted.json()["users"] if u["id"] == ania_id)
        assert ania_after["role"] == "super_user"

        # Invalid role slug rejected cleanly
        assert (
            admin_client.patch(
                f"/api/admin/users/{ania_id}/role", json={"role": "nonexistent_role"}
            ).status_code
            == 400
        )

        # Logout revokes session
        assert admin_client.post("/api/auth/logout").status_code == 200
        assert admin_client.get("/api/auth/me").json()["user"] is None

    # 5. Pre-assigned Kuba signs in for the first time -> inherits super_user & Google name
    with TestClient(_make_oauth_app(db_path, fake_users)) as kuba_client:
        _login_with_fake_google(kuba_client, "code-preassigned", next_path="/")
        me_kuba = kuba_client.get("/api/auth/me").json()["user"]
        assert me_kuba["role"] == "super_user"
        assert me_kuba["displayName"] == "Kuba Google"


def test_oauth_config_loads_from_json_file(tmp_path: Path) -> None:
    oauth_json = tmp_path / "client-oauth.json"
    oauth_json.write_text(
        json.dumps(
            {
                "web": {
                    "client_id": "file-client-id.apps.googleusercontent.com",
                    "client_secret": "file-secret",
                    "redirect_uris": ["https://timesover.chalecki.pl/auth/google/callback"],
                }
            }
        ),
        encoding="utf-8",
    )
    app = _make_oauth_app(
        str(tmp_path / "file.db"),
        users_by_code={},
        oauth_file=str(oauth_json),
    )
    with TestClient(app) as client:
        me = client.get("/api/auth/me").json()
        assert me["googleOauthEnabled"] is True
        start = client.get("/auth/google/login", follow_redirects=False)
        assert start.status_code == 302
        assert "file-client-id.apps.googleusercontent.com" in start.headers["location"]
