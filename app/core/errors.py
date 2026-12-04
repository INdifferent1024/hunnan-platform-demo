from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


class BusinessError(Exception):
    """业务异常：统一返回 {code, message, details}，避免把内部堆栈暴露给前端。"""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


async def business_error_handler(_: Request, exc: BusinessError) -> JSONResponse:
    body: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.details is not None:
        body["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content=body)


class ErrorCode:
    """错误码集中管理，便于前端做针对性提示。"""

    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    PHONE_EXISTS = "PHONE_EXISTS"
    SMS_TOO_FREQUENT = "SMS_TOO_FREQUENT"
    SMS_CODE_INVALID = "SMS_CODE_INVALID"
    SMS_CODE_EXPIRED = "SMS_CODE_EXPIRED"
    LOGIN_FAILED = "LOGIN_FAILED"
    ACCOUNT_DISABLED = "ACCOUNT_DISABLED"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    VERIFICATION_REQUIRED = "VERIFICATION_REQUIRED"
    CODE_INVALID = "CODE_INVALID"
    CODE_DUPLICATED = "CODE_DUPLICATED"
    DEMAND_LOSS_NOT_QUANTIFIED = "DEMAND_LOSS_NOT_QUANTIFIED"
    DEMAND_GOALS_NOT_QUANTIFIED = "DEMAND_GOALS_NOT_QUANTIFIED"
    DEMAND_TARGET_REQUIRED = "DEMAND_TARGET_REQUIRED"
    CAPABILITY_METRICS_INVALID = "CAPABILITY_METRICS_INVALID"
    CAPABILITY_METRICS_VAGUE = "CAPABILITY_METRICS_VAGUE"
    AUDIT_STATE_INVALID = "AUDIT_STATE_INVALID"
    DEMAND_STATE_INVALID = "DEMAND_STATE_INVALID"
    DISPATCH_STATE_INVALID = "DISPATCH_STATE_INVALID"
    DISPATCH_NOT_YOURS = "DISPATCH_NOT_YOURS"
    DOCKING_STATE_INVALID = "DOCKING_STATE_INVALID"
    DOCKING_FORBIDDEN = "DOCKING_FORBIDDEN"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    FILE_TYPE_NOT_ALLOWED = "FILE_TYPE_NOT_ALLOWED"
    STORAGE_ERROR = "STORAGE_ERROR"
