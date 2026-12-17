from __future__ import annotations

import os
from fastapi import Request

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import CurrentUser, get_current_v2_user
from app.saas.service import (
    AccountError,
    claim_guest_workspace,
    create_guest_session,
    create_trial_lead,
    get_account,
    get_guest_session,
    login_account,
    change_account_password,
    request_password_reset,
    reset_account_password,
    update_account_profile,
    list_account_sessions,
    revoke_account_session,
    revoke_all_account_sessions,
    register_account,
    resend_account_verification,
    verify_account_email,
)


router = APIRouter()
TRUE_VALUES = {"1", "true", "yes", "on"}


def _bool_env(name: str, *, default: bool) -> bool:
    value = (os.getenv(name) or "").strip()
    return default if not value else value.lower() in TRUE_VALUES


def is_saas_auth_enabled() -> bool:
    default = (os.getenv("AITABLE_ENV") or "development").strip().lower() not in {
        "production",
        "prod",
    }
    return _bool_env("SAAS_AUTH_ENABLED", default=default)


def require_saas_auth_enabled() -> None:
    if not is_saas_auth_enabled():
        raise HTTPException(status_code=404, detail="not found")


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(alias="displayName", min_length=1, max_length=80)
    guest_token: str = Field(default="", alias="guestToken", max_length=4096)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    guest_token: str = Field(default="", alias="guestToken", max_length=4096)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=32, max_length=512)


class ResendVerificationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=32, max_length=512)
    new_password: str = Field(alias="newPassword", min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(alias="currentPassword", min_length=8, max_length=128)
    new_password: str = Field(alias="newPassword", min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    display_name: str = Field(alias="displayName", min_length=1, max_length=80)


class TrialLeadRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    role: str = Field(min_length=1, max_length=80)
    team_size: str = Field(alias="teamSize", min_length=1, max_length=80)
    contact_time: str = Field(alias="contactTime", min_length=1, max_length=80)
    scenario: str = Field(min_length=1, max_length=4000)
    consent: bool


class ClaimGuestRequest(BaseModel):
    guest_token: str = Field(alias="guestToken", min_length=1, max_length=4096)


def _run_account_action(action):
    try:
        data = action()
        return {"code": 0, "message": "ok", "data": data}
    except AccountError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/api/auth/register",
    summary="Create an account and indicate whether email verification is required",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_register_account(req: RegisterRequest):
    if not _bool_env("SAAS_REGISTRATION_ENABLED", default=True):
        raise HTTPException(status_code=403, detail="registration is disabled")
    return _run_account_action(
        lambda: register_account(
            email=req.email,
            password=req.password,
            display_name=req.display_name,
            guest_token=req.guest_token,
        )
    )


@router.post(
    "/api/auth/verify-email",
    summary="Verify one email address and activate the SaaS account",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_verify_account_email(req: VerifyEmailRequest):
    return _run_account_action(lambda: verify_account_email(token=req.token))


@router.post(
    "/api/auth/resend-verification",
    summary="Resend an email verification link without exposing account state",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_resend_account_verification(req: ResendVerificationRequest):
    return _run_account_action(
        lambda: resend_account_verification(email=req.email)
    )


@router.post(
    "/api/public/guest-session",
    summary="Create an isolated, expiring guest workspace",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_create_guest_session():
    return _run_account_action(create_guest_session)


@router.post(
    "/api/auth/login",
    summary="Authenticate one SaaS user",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_login_account(req: LoginRequest, request: Request):
    return _run_account_action(
        lambda: login_account(
            email=req.email,
            password=req.password,
            guest_token=req.guest_token,
            user_agent=request.headers.get("user-agent", ""),
        )
    )


@router.post("/api/auth/forgot-password", dependencies=[Depends(require_saas_auth_enabled)])
async def api_forgot_password(req: ForgotPasswordRequest):
    return _run_account_action(lambda: request_password_reset(email=req.email))


@router.post("/api/auth/reset-password", dependencies=[Depends(require_saas_auth_enabled)])
async def api_reset_password(req: ResetPasswordRequest):
    return _run_account_action(
        lambda: reset_account_password(token=req.token, new_password=req.new_password)
    )


@router.post("/api/auth/change-password", dependencies=[Depends(require_saas_auth_enabled)])
async def api_change_password(
    req: ChangePasswordRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if current_user.auth_kind != "saas":
        raise HTTPException(status_code=403, detail="a SaaS account is required")
    return _run_account_action(
        lambda: change_account_password(
            user_id=current_user.user_id,
            current_password=req.current_password,
            new_password=req.new_password,
        )
    )


@router.patch("/api/auth/me", dependencies=[Depends(require_saas_auth_enabled)])
async def api_update_current_account(
    req: UpdateProfileRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if current_user.auth_kind != "saas":
        raise HTTPException(status_code=403, detail="a SaaS account is required")
    return _run_account_action(
        lambda: update_account_profile(
            user_id=current_user.user_id,
            display_name=req.display_name,
        )
    )


@router.get(
    "/api/auth/me",
    summary="Get the signed-in SaaS user",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_get_current_account(
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if current_user.auth_kind == "guest":
        session = get_guest_session(current_user.user_id)
        if session is None:
            raise HTTPException(status_code=401, detail="guest session is unavailable")
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "authKind": "guest",
                "guestSession": session,
            },
        }
    user = get_account(current_user.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="account is unavailable")
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "authKind": "saas",
            "user": user,
        },
    }


@router.post(
    "/api/auth/claim-guest",
    summary="Claim guest tables into the signed-in SaaS account",
    dependencies=[Depends(require_saas_auth_enabled)],
)
async def api_claim_guest_workspace(
    req: ClaimGuestRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if current_user.auth_kind != "saas":
        raise HTTPException(status_code=403, detail="a SaaS account is required")
    return _run_account_action(
        lambda: claim_guest_workspace(
            guest_token=req.guest_token,
            user_id=current_user.user_id,
        )
    )


@router.get("/api/auth/sessions", dependencies=[Depends(require_saas_auth_enabled)])
async def api_list_sessions(current_user: CurrentUser = Depends(get_current_v2_user)):
    return _run_account_action(lambda: {"sessions": list_account_sessions(user_id=current_user.user_id)})


@router.delete("/api/auth/sessions/{session_id}", dependencies=[Depends(require_saas_auth_enabled)])
async def api_revoke_session(session_id: str, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _run_account_action(lambda: {"revoked": revoke_account_session(user_id=current_user.user_id, session_id=session_id)})

@router.post("/api/auth/logout", dependencies=[Depends(require_saas_auth_enabled)])
async def api_logout_account(current_user: CurrentUser = Depends(get_current_v2_user)):
    return _run_account_action(lambda: {"loggedOut": revoke_account_session(user_id=current_user.user_id, session_id=current_user.session_id or "")})

@router.post("/api/auth/logout-all", dependencies=[Depends(require_saas_auth_enabled)])
async def api_logout_all_account(current_user: CurrentUser = Depends(get_current_v2_user)):
    return _run_account_action(lambda: {"revokedCount": revoke_all_account_sessions(user_id=current_user.user_id, except_session_id=current_user.session_id or "")})


@router.post(
    "/api/public/trial-leads",
    summary="Create a public trial lead",
)
async def api_create_trial_lead(req: TrialLeadRequest):
    return _run_account_action(lambda: create_trial_lead(req.model_dump(by_alias=True)))
