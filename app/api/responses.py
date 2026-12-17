from fastapi.responses import JSONResponse

from app.capabilities.result_serialization import serialize_table_command_result


def v2_response(result, *, ok_message: str = "success", default_error_code: int = 1):
    """Serialize one capability result into the public v2 API envelope."""
    response = serialize_table_command_result(result)
    if result.ok:
        return {"code": 0, "message": ok_message, "data": response}

    error = result.error or {}
    status_code = int(error.get("statusCode", 400))
    if result.type == "conflict":
        return {"code": 0, "message": ok_message, "data": response}
    if status_code in (401, 403):
        return JSONResponse(
            status_code=status_code,
            content={"code": default_error_code, "message": result.content, "data": response},
        )
    return {"code": default_error_code, "message": result.content, "data": response}
