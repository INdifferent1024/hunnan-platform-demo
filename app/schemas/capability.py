from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import AuditMixin, ContactItem, ExistingResult, MetricItem, Undertaking


class CapabilityCreateIn(BaseModel):
    title: str = Field(min_length=4, max_length=150)
    discipline_codes: list[str] = Field(min_length=1, max_length=3, description="交叉编码，最多三个")
    capability_desc: str = Field(min_length=10, max_length=3000)
    metrics: list[MetricItem] = Field(min_length=2, description="至少两条可量化指标")
    existing_results: list[ExistingResult] = Field(min_length=1, description="专利/论文/样机/软件/产品")
    undertaking: Undertaking = Field(default_factory=Undertaking)
    equipment: str = Field(default="", max_length=2000)
    contact: list[ContactItem] = Field(min_length=1, max_length=10)
    keywords: str = Field(default="", max_length=300)
    submit: bool = Field(default=True, description="true 提交审核，false 存草稿")


class CapabilityUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=150)
    discipline_codes: list[str] | None = Field(default=None, min_length=1, max_length=3)
    capability_desc: str | None = Field(default=None, min_length=10, max_length=3000)
    metrics: list[MetricItem] | None = Field(default=None, min_length=2)
    existing_results: list[ExistingResult] | None = Field(default=None, min_length=1)
    undertaking: Undertaking | None = None
    equipment: str | None = Field(default=None, max_length=2000)
    contact: list[ContactItem] | None = Field(default=None, min_length=1, max_length=10)
    keywords: str | None = Field(default=None, max_length=300)
    submit: bool | None = None


class CapabilityOut(AuditMixin):
    model_config = ConfigDict(from_attributes=True)

    id: int
    team_id: int
    team_name: str = ""
    school: str = ""
    college: str = ""
    leader: str = ""
    title: str
    discipline_codes: list[str] = Field(default_factory=list)
    industry_codes: list[str] = Field(default_factory=list)
    capability_desc: str
    metrics: list[MetricItem] = Field(default_factory=list)
    existing_results: list[ExistingResult] = Field(default_factory=list)
    undertaking: dict = Field(default_factory=dict)
    equipment: str = ""
    contact: list[ContactItem] = Field(default_factory=list)
    contact_visible: bool = False
    keywords: str = ""
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AuditIn(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)
