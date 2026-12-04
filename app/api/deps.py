from __future__ import annotations

from typing import Callable

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, ErrorCode
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import Enterprise, Role, Team, User, VerificationStatus

bearer_scheme = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise BusinessError(ErrorCode.UNAUTHORIZED, "请先登录", 401)
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload.get("sub", 0))
    except (jwt.PyJWTError, ValueError):
        raise BusinessError(ErrorCode.UNAUTHORIZED, "登录状态已失效，请重新登录", 401)
    user = db.get(User, user_id)
    if not user:
        raise BusinessError(ErrorCode.UNAUTHORIZED, "账号不存在", 401)
    if not user.is_active:
        raise BusinessError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用，请联系科技园", 403)
    return user


def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
        user = db.get(User, int(payload.get("sub", 0)))
        return user if user and user.is_active else None
    except (jwt.PyJWTError, ValueError):
        return None


def require_roles(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise BusinessError(ErrorCode.FORBIDDEN, "当前账号无权执行该操作", 403)
        return user

    return dependency


require_admin = require_roles(Role.ADMIN)
require_enterprise = require_roles(Role.ENTERPRISE)
require_team = require_roles(Role.TEAM)


def get_current_enterprise(
    user: User = Depends(require_enterprise), db: Session = Depends(get_db)
) -> Enterprise:
    enterprise = db.query(Enterprise).filter(Enterprise.user_id == user.id).first()
    if not enterprise:
        raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善企业信息", 403)
    return enterprise


def get_verified_enterprise(
    enterprise: Enterprise = Depends(get_current_enterprise),
) -> Enterprise:
    if enterprise.user.verification_status != VerificationStatus.VERIFIED.value:
        raise BusinessError(
            ErrorCode.VERIFICATION_REQUIRED,
            "企业尚未通过认证，认证通过后才能发布需求；可在个人中心提交信用代码认证",
            403,
        )
    return enterprise


def get_current_team(user: User = Depends(require_team), db: Session = Depends(get_db)) -> Team:
    team = db.query(Team).filter(Team.user_id == user.id).first()
    if not team:
        raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善团队信息", 403)
    return team


def get_verified_team(team: Team = Depends(get_current_team)) -> Team:
    if team.user.verification_status != VerificationStatus.VERIFIED.value:
        raise BusinessError(
            ErrorCode.VERIFICATION_REQUIRED,
            "团队尚未通过高校机构认证，认证通过后才能发布能力卡与认领需求",
            403,
        )
    return team


# 语义化别名：路由里读起来更接近业务
require_verified_enterprise = get_verified_enterprise
require_verified_team = get_verified_team


class Pagination:
    def __init__(self, page: int = 1, page_size: int = 20) -> None:
        self.page = max(1, page)
        self.page_size = min(100, max(1, page_size))
        self.offset = (self.page - 1) * self.page_size
