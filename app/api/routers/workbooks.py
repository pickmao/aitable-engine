"""Optional workbook HTTP adapter. Existing v2 table endpoints are independent."""
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.auth import CurrentUser, get_current_v2_user
from app.services import workbooks
from app.services.excel_import_limits_v2 import MAX_EXCEL_IMPORT_BYTES

router = APIRouter(prefix="/api/v2/workbooks", tags=["workbooks"])


class RenameWorkbook(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.get("")
def catalog(workspaceId: str, user: CurrentUser = Depends(get_current_v2_user)):
    enabled = workbooks.enabled(workspaceId)
    return {"enabled": enabled, "workbooks": workbooks.list_workbooks(workspaceId, user.user_id) if enabled else []}


@router.get("/{workbook_id}")
def detail(workbook_id: str, user: CurrentUser = Depends(get_current_v2_user)):
    return workbooks.get_workbook(workbook_id, user.user_id)


@router.patch("/{workbook_id}")
def rename(workbook_id: str, body: RenameWorkbook, user: CurrentUser = Depends(get_current_v2_user)):
    return workbooks.rename(workbook_id, user.user_id, body.name)


@router.get("/{workbook_id}/compatibility")
def compatibility(workbook_id: str, user: CurrentUser = Depends(get_current_v2_user)):
    return workbooks.compatibility(workbook_id, user.user_id)


@router.post("/{workbook_id}/export.xlsx")
def export(workbook_id: str, file: UploadFile, user: CurrentUser = Depends(get_current_v2_user)):
    content = file.file.read(MAX_EXCEL_IMPORT_BYTES + 1)
    if len(content) > MAX_EXCEL_IMPORT_BYTES:
        raise HTTPException(413, "原文件超过导入限制")
    data = workbooks.export_template(workbook_id, user.user_id, content)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="workbook.xlsx"', "Cache-Control": "no-store"})
