from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import ROLE_LABELS, VERIFICATION_STATUS_LABELS


class EnterpriseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    credit_code: str = ""
    industry_code: str = ""
    industry_name: str = ""
    discipline_codes: list[str] = Field(default_factory=list)
    discipline_names: list[str] = Field(default_factory=list)
    scale: str = ""
    main_products: str = ""
    tech_directions: str = ""
    district: str = "浑南区"
    address: str = ""
    contact_name: str = ""
    contact_phone: str = ""
    description: str = ""
    status: str = "active"
    verified_at: datetime | None = None
    created_at: datetime | None = None


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    school: str
    college: str = ""
    leader: str = ""
    member_count: int = 1
    member_titles: str = ""
    intro: str = ""
    discipline_codes: list[str] = Field(default_factory=list)
    status: str = "active"
    verified_at: datetime | None = None
    created_at: datetime | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    name: str = ""
    gender: str = ""
    avatar_url: str = ""
    email: str = ""
    role: str
    org_name: str = ""
    org_type: str = ""
    title: str = ""
    verification_status: str = "unverified"
    verification_note: str = ""
    is_active: bool = True
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    enterprise: EnterpriseOut | None = None
    team: TeamOut | None = None

    @computed_field
    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    @computed_field
    @property
    def verification_status_label(self) -> str:
        return VERIFICATION_STATUS_LABELS.get(self.verification_status, self.verification_status)


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str = ""
    phone: str = ""
    role: str = ""
    org_name: str = ""


class UserUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=50)
    gender: str | None = Field(default=None, max_length=10)
    avatar_url: str | None = Field(default=None, max_length=500)
    email: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=50)
    org_name: str | None = Field(default=None, max_length=200)


class EnterpriseCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    credit_code: str = Field(default="", max_length=50)
    industry_code: str = Field(default="", max_length=50)
    discipline_codes: list[str] = Field(default_factory=list, max_length=10)
    scale: str = Field(default="", max_length=50)
    main_products: str = Field(default="", max_length=300)
    tech_directions: str = Field(default="", max_length=500)
    district: str = Field(default="浑南区", max_length=50)
    address: str = Field(default="", max_length=300)
    contact_name: str = Field(default="", max_length=50)
    contact_phone: str = Field(default="", max_length=30)
    description: str = Field(default="", max_length=2000)


class EnterpriseUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    credit_code: str | None = Field(default=None, max_length=50)
    industry_code: str | None = Field(default=None, max_length=50)
    discipline_codes: list[str] | None = Field(default=None, max_length=10)
    scale: str | None = Field(default=None, max_length=50)
    main_products: str | None = Field(default=None, max_length=300)
    tech_directions: str | None = Field(default=None, max_length=500)
    district: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=300)
    contact_name: str | None = Field(default=None, max_length=50)
    contact_phone: str | None = Field(default=None, max_length=30)
    description: str | None = Field(default=None, max_length=2000)


class TeamCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    school: str = Field(min_length=2, max_length=150)
    college: str = Field(default="", max_length=150)
    leader: str = Field(default="", max_length=50)
    member_count: int = Field(default=1, ge=1, le=200)
    member_titles: str = Field(default="", max_length=300)
    intro: str = Field(default="", max_length=2000)
    discipline_codes: list[str] = Field(default_factory=list, max_length=10)


class TeamUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    school: str | None = Field(default=None, min_length=2, max_length=150)
    college: str | None = Field(default=None, max_length=150)
    leader: str | None = Field(default=None, max_length=50)
    member_count: int | None = Field(default=None, ge=1, le=200)
    member_titles: str | None = Field(default=None, max_length=300)
    intro: str | None = Field(default=None, max_length=2000)
    discipline_codes: list[str] | None = Field(default=None, max_length=10)


class VerificationIn(BaseModel):
    """企业提交营业执照/信用代码，高校提交机构与负责人信息，由科技园人工审核。"""

    credit_code: str = Field(default="", max_length=50)
    license_url: str = Field(default="", max_length=500)
    school: str = Field(default="", max_length=150)
    college: str = Field(default="", max_length=150)
    note: str = Field(default="", max_length=1000)
