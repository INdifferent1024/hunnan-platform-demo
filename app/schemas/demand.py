from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import DEMAND_STATUS_LABELS
from app.schemas.common import AuditMixin, Constraints, ContactItem, MetricItem


class DemandCreateIn(BaseModel):
    title: str = Field(min_length=4, max_length=150)
    summary: str = Field(default="", max_length=300)
    content_json: dict = Field(default_factory=dict, description="编辑器画布文档：cover/hero/contacts/els/pageH")
    discipline_codes: list[str] = Field(min_length=1, max_length=10, description="学科/交叉编码，可多选")
    industry_code: str = Field(default="", max_length=50)
    problem_desc: str = Field(min_length=5, max_length=200, description="在什么工序、什么环节出的问题，200 字以内")
    current_loss: str = Field(min_length=5, max_length=500, description="必须写出钱或工时，否则审核退回")
    expected_goals: list[MetricItem] = Field(min_length=2, description="至少两条可量化指标")
    constraints: Constraints = Field(default_factory=Constraints)
    cooperation: list[str] = Field(default_factory=list, max_length=10, description="场地/数据/样件/人员/试验条件")
    publish_mode: str = Field(default="public", pattern="^(public|discipline|team)$")
    target_discipline_codes: list[str] = Field(default_factory=list, max_length=10)
    target_team_ids: list[int] = Field(default_factory=list, max_length=50)
    contact: list[ContactItem] = Field(min_length=1, max_length=10)
    submit: bool = Field(default=True, description="true 提交审核，false 存草稿")


class DemandUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=150)
    summary: str | None = Field(default=None, max_length=300)
    content_json: dict | None = None
    discipline_codes: list[str] | None = Field(default=None, min_length=1, max_length=10)
    industry_code: str | None = Field(default=None, max_length=50)
    problem_desc: str | None = Field(default=None, min_length=5, max_length=200)
    current_loss: str | None = Field(default=None, min_length=5, max_length=500)
    expected_goals: list[MetricItem] | None = Field(default=None, min_length=2)
    constraints: Constraints | None = None
    cooperation: list[str] | None = Field(default=None, max_length=10)
    publish_mode: str | None = Field(default=None, pattern="^(public|discipline|team)$")
    target_discipline_codes: list[str] | None = Field(default=None, max_length=10)
    target_team_ids: list[int] | None = Field(default=None, max_length=50)
    contact: list[ContactItem] | None = Field(default=None, min_length=1, max_length=10)
    submit: bool | None = None


class DemandAuditIn(BaseModel):
    approved: bool
    reason: str = Field(default="", max_length=500)


class DemandOut(AuditMixin):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: str = ""
    content_json: dict = Field(default_factory=dict)
    enterprise_id: int
    enterprise_name: str = ""
    enterprise_verified: bool = False
    industry_code: str = ""
    industry_name: str = ""
    discipline_codes: list[str] = Field(default_factory=list)
    discipline_names: list[str] = Field(default_factory=list)
    problem_desc: str = ""
    current_loss: str = ""
    loss_amount: float | None = None
    loss_hours: float | None = None
    expected_goals: list[MetricItem] = Field(default_factory=list)
    constraints: dict = Field(default_factory=dict)
    cooperation: list[str] = Field(default_factory=list)
    publish_mode: str = "public"
    target_discipline_codes: list[str] = Field(default_factory=list)
    target_team_ids: list[int] = Field(default_factory=list)
    contact: list[ContactItem] = Field(default_factory=list)
    contact_visible: bool = False
    status: str
    dispatch_round: int = 0
    in_ai_pool: bool = False
    published_at: datetime | None = None
    view_count: int = 0
    favorite_count: int = 0
    like_count: int = 0
    is_favorited: bool = False
    is_liked: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @computed_field
    @property
    def status_label(self) -> str:
        return DEMAND_STATUS_LABELS.get(self.status, self.status)


class DemandCardOut(BaseModel):
    id: int
    type: str = "demand"
    title: str
    summary: str = ""
    cover_url: str = ""
    category: str = ""
    org_name: str = ""
    org_type: str = "企业"
    budget_text: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite_count: int = 0
    like_count: int = 0
    view_count: int = 0
    status: str = ""
    status_label: str = ""
    in_ai_pool: bool = False
    published_at: datetime | None = None


class DemandContactOut(BaseModel):
    visible: bool
    items: list[ContactItem] = Field(default_factory=list)
    message: str = ""
