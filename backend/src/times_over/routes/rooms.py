import asyncio
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from times_over.models import (
    AuthSessionResponse,
    CreateRoomRequest,
    JoinRoomRequest,
    PublicRoomInfo,
    RoomSnapshot,
    SetPhaseRequest,
    UpdateSettingsRequest,
    UserProfile,
)
from times_over.routes.deps import (
    AppContainer,
    get_container,
    get_optional_user,
    require_room_member,
)

router = APIRouter(prefix="/api", tags=["rooms"])


@router.get("/health")
async def health(container: AppContainer = Depends(get_container)) -> dict[str, str]:
    with container.db.read() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok"}


@router.post("/rooms", response_model=AuthSessionResponse, response_model_by_alias=True)
async def create_room(
    body: CreateRoomRequest,
    user: UserProfile | None = Depends(get_optional_user),
    container: AppContainer = Depends(get_container),
) -> AuthSessionResponse:
    return container.room_service.create_room(
        body.display_name,
        body.settings,
        user_id=user.id if user else None,
    )


@router.get("/rooms/{code}/public", response_model=PublicRoomInfo, response_model_by_alias=True)
async def get_public_room(
    code: str,
    container: AppContainer = Depends(get_container),
) -> PublicRoomInfo:
    return container.room_service.get_public_room_info(code)


@router.post("/rooms/{code}/join", response_model=AuthSessionResponse, response_model_by_alias=True)
async def join_room(
    code: str,
    body: JoinRoomRequest,
    user: UserProfile | None = Depends(get_optional_user),
    container: AppContainer = Depends(get_container),
) -> AuthSessionResponse:
    session = container.room_service.join_room(
        code,
        body.display_name,
        user_id=user.id if user else None,
    )
    await container.realtime_service.broadcast_room(session.snapshot.room_id)
    return session


@router.get("/rooms/{code}/state", response_model=RoomSnapshot, response_model_by_alias=True)
async def get_room_state(
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.patch("/rooms/{code}/settings", response_model=RoomSnapshot, response_model_by_alias=True)
async def update_room_settings(
    body: UpdateSettingsRequest,
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.update_settings(room["id"], player, body.settings)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.post("/rooms/{code}/phase", response_model=RoomSnapshot, response_model_by_alias=True)
async def set_setup_phase(
    body: SetPhaseRequest,
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.set_setup_phase(room["id"], player, body.phase)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.post(
    "/rooms/{code}/players/{player_id}/make-host",
    response_model=RoomSnapshot,
    response_model_by_alias=True,
)
async def transfer_host(
    player_id: str,
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.transfer_host(room["id"], player, player_id)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.post(
    "/rooms/{code}/claim-host",
    response_model=RoomSnapshot,
    response_model_by_alias=True,
)
async def claim_host(
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.claim_host(room["id"], player)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.delete(
    "/rooms/{code}/players/{player_id}",
    response_model=RoomSnapshot,
    response_model_by_alias=True,
)
async def kick_player(
    player_id: str,
    delete_entries: bool = Query(default=False, alias="deleteEntries"),
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.kick_player(room["id"], player, player_id, delete_entries=delete_entries)
    container.realtime_service.notify_kicked(room["id"], player_id)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.post("/rooms/{code}/rematch", response_model=RoomSnapshot, response_model_by_alias=True)
async def create_rematch(
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> RoomSnapshot:
    room, player = member
    container.room_service.create_rematch(room["id"], player)
    await container.realtime_service.broadcast_room(room["id"])
    return container.room_service.build_snapshot(room["id"], player["id"])


@router.get("/rooms/{code}/stream")
async def stream_room(
    request: Request,
    member=Depends(require_room_member),
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    room, player = member
    room_id = room["id"]
    player_id = player["id"]
    heartbeat = container.config.sse_heartbeat_seconds

    subscriber = container.realtime_service.subscribe(room_id, player_id)

    async def event_generator() -> AsyncGenerator[str]:
        try:
            initial = container.room_service.build_snapshot(room_id, player_id)
            yield f"event: state\ndata: {initial.model_dump_json(by_alias=True)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    event_name, payload = await asyncio.wait_for(
                        subscriber.queue.get(), timeout=heartbeat
                    )
                    yield f"event: {event_name}\ndata: {payload}\n\n"
                    if event_name == "kicked":
                        break
                except TimeoutError:
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            container.realtime_service.unsubscribe(room_id, subscriber)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
