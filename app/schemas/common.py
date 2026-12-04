from __future__ import annotations

from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

T = TypeVar("T")


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    page_size: int = 20


class MessageOut(BaseModel):
    message: str


class ContactItem(BaseModel):
    label: str = Field(default="", max_length=30)
    value: str = Field(default="", max_length=200)


class MetricItem(BaseModel):
    """可量化指标。value 必须是数字，unit 必须有单位，direction 决定大小优劣。"""

    name: str = Field(min_length=1, max_length=60)
    value: float
    unit: str = Field(min_length=1, max_length=20)
    direction: Literal["auto", "lower", "higher", "equal"] = "auto"
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def infer_direction(self) -> "MetricItem":
        if self.direction != "auto":
            return self
        lower_keys = ("精度", "误差", "漏检", "缺陷率", "变形", "粗糙度", "响应", "延迟", "耗", "成本")
        higher_keys = ("节拍", "效率", "产能", "规模", "寿命", "速度", "强度", "准确率", "识别率", "覆盖")
        if any(key in self.name for key in lower_keys):
            self.direction = "lower"
        elif any(key in self.name for key in higher_keys):
            self.direction = "higher"
        else:
            self.direction = "equal"
        return self


class ExistingResult(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: str = Field(default="软件", max_length=30)  # 专利/论文/样机/软件/产品
    status: str = Field(default="可转化", max_length=30)  # 在研/已完成/可转化
    note: str = Field(default="", max_length=300)


class Undertaking(BaseModel):
    cycle_days_max: int | None = Field(default=None, ge=0, le=3650, description="最长可承接周期（天）")
    person_months: float | None = Field(default=None, ge=0, le=10000, description="可投入人月")
    onsite: bool | None = Field(default=None, description="是否接受驻场")
    fee_mode: str = Field(default="", max_length=100, description="收费方式")
    budget_min: float | None = Field(default=None, ge=0, description="可承接预算下限（万元）")
    budget_max: float | None = Field(default=None, ge=0, description="可承接预算上限（万元）")
    delivery_forms: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def check_budget(self) -> "Undertaking":
        if self.budget_min is not None and self.budget_max is not None and self.budget_min > self.budget_max:
            raise ValueError("budget_min 不能大于 budget_max")
        return self


class Constraints(BaseModel):
    budget_min: float | None = Field(default=None, ge=0, description="预算下限（万元）")
    budget_max: float | None = Field(default=None, ge=0, description="预算上限（万元）")
    budget_text: str = Field(default="", max_length=100)
    cycle_days: int | None = Field(default=None, ge=0, le=3650, description="期望周期（天）")
    cycle_text: str = Field(default="", max_length=100)
    delivery_form: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def check_budget(self) -> "Constraints":
        if self.budget_min is not None and self.budget_max is not None and self.budget_min > self.budget_max:
            raise ValueError("budget_min 不能大于 budget_max")
        return self


class TimeStamped(BaseModel):
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AuditMixin(BaseModel):
    audit_status: str = "draft"
    audit_reason: str = ""

    @computed_field
    @property
    def audit_status_label(self) -> str:
        from app.models.enums import AUDIT_STATUS_LABELS

        return AUDIT_STATUS_LABELS.get(self.audit_status, self.audit_status)
