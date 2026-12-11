import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from times_over.config import AppConfig
from times_over.db import Database
from times_over.errors import AppError
from times_over.routes import admin as admin_routes
from times_over.routes import auth as auth_routes
from times_over.routes import entries as entries_routes
from times_over.routes import game as game_routes
from times_over.routes import rooms as rooms_routes
from times_over.routes import stats as stats_routes
from times_over.routes.deps import AppContainer
from times_over.services.auth_service import AuthService, GoogleExchangeFn
from times_over.services.entry_service import EntryService
from times_over.services.game_service import GameService
from times_over.services.realtime_service import RealtimeService
from times_over.services.room_service import RoomService
from times_over.services.stats_service import StatsService


def create_app(
    config: AppConfig | None = None,
    *,
    google_exchange_fn: GoogleExchangeFn | None = None,
) -> FastAPI:
    cfg = config or AppConfig()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        container: AppContainer = app.state.container
        container.realtime_service.recover_active_timers()
        try:
            yield
        finally:
            await container.realtime_service.shutdown()
            container.db.close()

    app = FastAPI(title="Time's Over API", version="2.0.0", lifespan=lifespan)

    db = Database(cfg.database_path)
    auth_service = AuthService(db, cfg, google_exchange_fn=google_exchange_fn)
    room_service = RoomService(db, host_stale_ms=cfg.host_stale_seconds * 1000)
    entry_service = EntryService(db)
    game_service = GameService(db, room_service)
    stats_service = StatsService(db)
    realtime_service = RealtimeService(room_service)

    app.state.container = AppContainer(
        config=cfg,
        db=db,
        auth_service=auth_service,
        room_service=room_service,
        entry_service=entry_service,
        game_service=game_service,
        stats_service=stats_service,
        realtime_service=realtime_service,
    )

    if cfg.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    app.include_router(auth_routes.router)
    app.include_router(admin_routes.router)
    app.include_router(rooms_routes.router)
    app.include_router(entries_routes.router)
    app.include_router(game_routes.router)
    app.include_router(stats_routes.router)

    static_dir = cfg.resolved_static_dir
    if static_dir is not None:
        _mount_spa(app, static_dir)

    return app


def _mount_spa(app: FastAPI, static_dir: Path) -> None:
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    index_file = static_dir / "index.html"
    resolved_root = static_dir.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if (
            full_path.startswith("api/")
            or full_path == "api"
            or full_path.startswith("auth/")
            or full_path == "auth"
        ):
            return JSONResponse(
                status_code=404,
                content={"code": "NOT_FOUND", "message": "Endpoint not found."},
            )
        candidate = (static_dir / full_path).resolve()
        if full_path and candidate.is_file() and resolved_root in candidate.parents:
            return FileResponse(candidate)
        if index_file.is_file():
            return FileResponse(index_file)
        return JSONResponse(
            status_code=404,
            content={"code": "NOT_FOUND", "message": "Frontend build not found."},
        )


app = create_app()
