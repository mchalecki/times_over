from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from times_over.errors import AppError
from times_over.models import (
    AuthStatusResponse,
    DevLoginRequest,
    UpdateProfileRequest,
    UserProfile,
)
from times_over.routes.deps import (
    AppContainer,
    get_container,
    get_optional_user,
    require_authenticated_user,
)

OAUTH_STATE_COOKIE = "times_over_oauth_state"

router = APIRouter(tags=["auth"])


def _is_https_request(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _set_session_cookie(
    response: Response, container: AppContainer, request: Request, raw_token: str
) -> None:
    response.set_cookie(
        key=container.config.session_cookie_name,
        value=raw_token,
        max_age=container.config.session_ttl_days * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )


@router.get("/auth/google/login")
async def google_oauth_login(
    request: Request,
    next: str = Query(default="/"),
    container: AppContainer = Depends(get_container),
) -> RedirectResponse:
    callback_url = str(request.url_for("google_oauth_callback"))
    if _is_https_request(request) and callback_url.startswith("http://"):
        callback_url = "https://" + callback_url[len("http://") :]

    authorize_url, state = container.auth_service.start_google_login(
        redirect_uri=callback_url,
        next_path=next,
    )
    res = RedirectResponse(url=authorize_url, status_code=302)
    res.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/auth/google",
    )
    return res


@router.get("/auth/google/callback", name="google_oauth_callback")
async def google_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> RedirectResponse:
    if error:
        res = RedirectResponse(url="/?authError=cancelled", status_code=302)
        res.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/google")
        return res

    if not code or not state:
        res = RedirectResponse(url="/?authError=invalid", status_code=302)
        res.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/google")
        return res

    callback_url = str(request.url_for("google_oauth_callback"))
    if _is_https_request(request) and callback_url.startswith("http://"):
        callback_url = "https://" + callback_url[len("http://") :]

    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE)
    try:
        _, raw_session, next_path = await container.auth_service.finish_google_login(
            code=code,
            state=state,
            cookie_state=cookie_state,
            redirect_uri=callback_url,
        )
    except AppError:
        res = RedirectResponse(url="/?authError=failed", status_code=302)
        res.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/google")
        return res

    res = RedirectResponse(url=next_path, status_code=302)
    res.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/google")
    _set_session_cookie(res, container, request, raw_session)
    return res


@router.get("/api/auth/me", response_model=AuthStatusResponse, response_model_by_alias=True)
async def get_auth_me(
    user: UserProfile | None = Depends(get_optional_user),
    container: AppContainer = Depends(get_container),
) -> AuthStatusResponse:
    return AuthStatusResponse(
        google_oauth_enabled=container.auth_service.google_oauth_config is not None,
        dev_auth_enabled=container.config.dev_auth_enabled,
        user=user,
    )


@router.patch("/api/auth/me", response_model=UserProfile, response_model_by_alias=True)
async def update_auth_me(
    body: UpdateProfileRequest,
    user: UserProfile = Depends(require_authenticated_user),
    container: AppContainer = Depends(get_container),
) -> UserProfile:
    return container.auth_service.update_display_name(user.id, body.display_name)


@router.post("/api/auth/logout")
async def logout(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> dict[str, bool]:
    raw_token = request.cookies.get(container.config.session_cookie_name)
    container.auth_service.revoke_session(raw_token)
    response.delete_cookie(container.config.session_cookie_name, path="/")
    return {"ok": True}


@router.post("/api/auth/dev-login", response_model=UserProfile, response_model_by_alias=True)
async def dev_login(
    body: DevLoginRequest,
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> UserProfile:
    profile, raw_token = container.auth_service.dev_login(body.email, body.display_name)
    _set_session_cookie(response, container, request, raw_token)
    return profile
