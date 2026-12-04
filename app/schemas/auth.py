from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import Role
from app.schemas.user import UserOut

PHONE_PATTERN = r"^1[3-9]\d{9}$"


class SmsSendIn(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    scene: Literal["register", "login", "reset"] = "login"


class SmsSendOut(BaseModel):
    message: str
    expires_in: int
    dev_code: str | None = Field(default=None, description="仅开发模式返回，生产环境接短信网关后为空")


class RegisterIn(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    code: str = Field(min_length=4, max_length=8)
    password: str = Field(min_length=8, max_length=64)
    name: str = Field(min_length=1, max_length=50)
    role: Literal[Role.ENTERPRISE, Role.TEAM] = Role.ENTERPRISE
    email: str = Field(default="", max_length=120)

    # 企业注册
    org_name: str = Field(default="", max_length=200)
    credit_code: str = Field(default="", max_length=50)
    industry_code: str = Field(default="", max_length=50)
    discipline_codes: list[str] = Field(default_factory=list, max_length=10)
    scale: str = Field(default="", max_length=50)
    main_products: str = Field(default="", max_length=300)
    tech_directions: str = Field(default="", max_length=500)
    district: str = Field(default="浑南区", max_length=50)

    # 团队注册
    school: str = Field(default="", max_length=150)
    college: str = Field(default="", max_length=150)
    team_name: str = Field(default="", max_length=150)
    leader: str = Field(default="", max_length=50)


class LoginIn(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    password: str = Field(min_length=1, max_length=64)


class SmsLoginIn(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    code: str = Field(min_length=4, max_length=8)


class ResetPasswordIn(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    code: str = Field(min_length=4, max_length=8)
    new_password: str = Field(min_length=8, max_length=64)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=8, max_length=64)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
