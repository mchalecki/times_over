from fastapi import APIRouter, Depends

from times_over.models import (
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
