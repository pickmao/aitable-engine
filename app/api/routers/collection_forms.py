from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.capability_context import capability_context_for_user
from app.auth import CurrentUser, get_current_v2_user
from app.gateway import CapabilityGateway
from app.services.collection_form_service_v2 import get_public_form_v2, submit_public_form_v2


router = APIRouter()
MAX_FORM_BODY_BYTES = 256 * 1024


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FormIdentityInput(_StrictModel):
    nameColumnId: str | None = Field(default=None, max_length=200)
    employeeIdColumnId: str | None = Field(default=None, max_length=200)


class FormFieldInput(_StrictModel):
    columnId: str = Field(min_length=1, max_length=200)
    label: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=1000)
    required: bool = False


class FormDraftCreateInput(_StrictModel):
    tableId: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    successMessage: str | None = Field(default=None, max_length=1000)
    identityMode: Literal["anonymous", "declared_identity"] = "anonymous"
    repeatPolicy: Literal["allow", "employee_id_once"] = "allow"
    identity: FormIdentityInput | None = None
    fields: list[FormFieldInput] | None = Field(default=None, max_length=100)


class FormDraftUpdateInput(_StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    successMessage: str | None = Field(default=None, max_length=1000)
    identityMode: Literal["anonymous", "declared_identity"] | None = None
    repeatPolicy: Literal["allow", "employee_id_once"] | None = None
    identity: FormIdentityInput | None = None
    fields: list[FormFieldInput] | None = Field(default=None, max_length=100)


class PublicSubmissionInput(_StrictModel):
    idempotencyKey: str = Field(min_length=8, max_length=128)
    values: dict[str, Any]


async def _limit_form_body(request: Request) -> None:
    content_length = request.headers.get("content-length")
    try:
        declared_size = int(content_length) if content_length else 0
    except ValueError:
        declared_size = 0
    if declared_size > MAX_FORM_BODY_BYTES:
        from app.services.collection_form_service_v2 import CollectionFormError
        raise CollectionFormError("request_too_large", "请求体不能超过 256 KB", status_code=413)
    body = await request.body()
    if len(body) > MAX_FORM_BODY_BYTES:
        from app.services.collection_form_service_v2 import CollectionFormError
        raise CollectionFormError("request_too_large", "请求体不能超过 256 KB", status_code=413)


def _forms(current_user: CurrentUser):
    return CapabilityGateway(capability_context_for_user(current_user)).collection_forms


def _ok(data: Any) -> dict[str, Any]:
    return {"code": 0, "message": "ok", "data": data}


@router.post("/api/v2/forms/drafts", dependencies=[Depends(_limit_form_body)])
async def create_form_draft(req: FormDraftCreateInput, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _ok(_forms(current_user).create_draft(req.model_dump(exclude_none=True)))


@router.get("/api/v2/table/{table_id}/forms")
async def list_table_forms(table_id: str, current_user: CurrentUser = Depends(get_current_v2_user)):
    forms = _forms(current_user).list_for_table(table_id)
    return _ok({"forms": forms, "count": len(forms)})


@router.get("/api/v2/forms/{form_id}")
async def get_form(form_id: str, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _ok(_forms(current_user).get(form_id))


@router.patch("/api/v2/forms/{form_id}", dependencies=[Depends(_limit_form_body)])
async def update_form(form_id: str, req: FormDraftUpdateInput, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _ok(_forms(current_user).update_draft(form_id, req.model_dump(exclude_unset=True, exclude_none=True)))


@router.post("/api/v2/forms/{form_id}/publish")
async def publish_form(form_id: str, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _ok(_forms(current_user).publish(form_id))


@router.post("/api/v2/forms/{form_id}/close")
async def close_form(form_id: str, current_user: CurrentUser = Depends(get_current_v2_user)):
    return _ok(_forms(current_user).close(form_id))


def _public_response(data: Any, *, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": 0, "message": "ok", "data": data},
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "X-Robots-Tag": "noindex, nofollow",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/public/forms/{token}")
async def get_public_form(token: str):
    return _public_response(get_public_form_v2(token))


@router.post("/api/public/forms/{token}/submissions", dependencies=[Depends(_limit_form_body)])
async def submit_public_form(token: str, req: PublicSubmissionInput, request: Request):
    address = request.client.host if request.client else "unknown"
    data = submit_public_form_v2(
        token,
        req.model_dump(),
        client_address=address,
        user_agent=request.headers.get("user-agent", "")[:512],
    )
    return _public_response(data)
