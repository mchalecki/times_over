from fastapi import APIRouter, Depends, Query

from times_over.models import (
    AdminRevokeSessionsResponse,
    AdminRoomsResponse,
    AdminUsersResponse,
    PreassignUserRequest,
    RoleInfo,
    UpdateUserRoleRequest,
    UserProfile,
)
from times_over.routes.deps import AppContainer, get_container, require_admin_user

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/roles", response_model=list[RoleInfo], response_model_by_alias=True)
async def list_roles(
    _admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> list[RoleInfo]:
    return container.auth_service.list_roles()


@router.get("/users", response_model=AdminUsersResponse, response_model_by_alias=True)
async def list_users(
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminUsersResponse:
    return container.auth_service.list_admin_users(admin)


@router.patch(
    "/users/{user_id}/role",
    response_model=AdminUsersResponse,
    response_model_by_alias=True,
)
async def update_user_role(
    user_id: str,
    body: UpdateUserRoleRequest,
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminUsersResponse:
    return container.auth_service.set_user_role(admin, user_id, body.role)


@router.post(
    "/users/preassign",
    response_model=AdminUsersResponse,
    response_model_by_alias=True,
)
async def preassign_user(
    body: PreassignUserRequest,
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminUsersResponse:
    return container.auth_service.preassign_user(
        admin,
        email=body.email,
        role_slug=body.role,
        display_name=body.display_name,
    )


@router.delete(
    "/users/{user_id}",
    response_model=AdminUsersResponse,
    response_model_by_alias=True,
)
async def delete_preassigned_user(
    user_id: str,
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminUsersResponse:
    return container.auth_service.delete_preassigned_user(admin, user_id)


@router.post(
    "/users/{user_id}/revoke-sessions",
    response_model=AdminRevokeSessionsResponse,
    response_model_by_alias=True,
)
async def revoke_user_sessions(
    user_id: str,
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminRevokeSessionsResponse:
    return container.auth_service.revoke_user_sessions(admin, user_id)


@router.get("/rooms", response_model=AdminRoomsResponse, response_model_by_alias=True)
async def list_recent_rooms(
    limit: int = Query(default=10, ge=1, le=50),
    admin: UserProfile = Depends(require_admin_user),
    container: AppContainer = Depends(get_container),
) -> AdminRoomsResponse:
    return container.auth_service.list_recent_rooms(
        admin,
        limit=limit,
        realtime_service=container.realtime_service,
    )
