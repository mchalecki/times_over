import sqlite3
from dataclasses import dataclass

from fastapi import Depends, Header, Query, Request

from times_over.config import AppConfig
from times_over.db import Database
from times_over.errors import AppError
from times_over.models import UserProfile
from times_over.services.auth_service import AuthService
from times_over.services.entry_service import EntryService
from times_over.services.game_service import GameService
from times_over.services.realtime_service import RealtimeService
from times_over.services.room_service import RoomService
from times_over.services.stats_service import StatsService


@dataclass
class AppContainer:
    config: AppConfig
    db: Database
    auth_service: AuthService
    room_service: RoomService
    entry_service: EntryService
    game_service: GameService
    stats_service: StatsService
    realtime_service: RealtimeService


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_optional_user(
    request: Request,
    container: AppContainer = Depends(get_container),
) -> UserProfile | None:
    raw_token = request.cookies.get(container.config.session_cookie_name)
    return container.auth_service.get_user_by_session(raw_token)


def require_authenticated_user(
    user: UserProfile | None = Depends(get_optional_user),
) -> UserProfile:
    if user is None:
        raise AppError(401, "LOGIN_REQUIRED", "Sign in to access this endpoint.")
    return user


def require_admin_user(
    user: UserProfile = Depends(require_authenticated_user),
) -> UserProfile:
    if user.role != "admin":
        raise AppError(403, "ADMIN_ONLY", "Administrator permissions are required.")
    return user


def require_room_member(
    code: str,
    request: Request,
    x_player_token: str | None = Header(default=None, alias="X-Player-Token"),
    token: str | None = Query(default=None),
) -> tuple[sqlite3.Row, sqlite3.Row]:
    container = get_container(request)
    resolved_token = x_player_token or token
    return container.room_service.authenticate(code, resolved_token)
