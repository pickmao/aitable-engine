from fastapi import APIRouter, Depends, Form, UploadFile

from app.auth import CurrentUser, get_current_v2_user
from app.services import large_imports

router = APIRouter(prefix="/api/v2/large-imports", tags=["large-imports"])


@router.get("/capabilities")
def capabilities(workspaceId: str, user: CurrentUser = Depends(get_current_v2_user)):
    return {"enabled": large_imports.enabled(user, workspaceId)}


@router.post("", status_code=202)
def submit(file: UploadFile, workspaceId: str = Form(...), user: CurrentUser = Depends(get_current_v2_user)):
    return large_imports.submit(user, workspaceId, file)


@router.get("/{jobId}")
def status(jobId: str, user: CurrentUser = Depends(get_current_v2_user)):
    return large_imports.status(user, jobId)
