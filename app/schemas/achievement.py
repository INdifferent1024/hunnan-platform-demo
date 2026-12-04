from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import AuditMixin


class AchievementCreateIn(BaseModel):
    title: str = Field(min_length=4, max_length=150)
    summary: str = Field(default="", max_length=300)
    content_json: dict = Field(default_factory=dict)
    type: str = Field(default="软件", pattern="^(专利|论文|样机|软件|产品|学生创业产品)$", description="专利/论文/样机/软件/产品/学生创业产品")
    discipline_codes: list[str] = Field(min_length=1, max_length=10)
    industry_code: str = Field(default="", max_length=50)
    tech_status: str = Field(default="可转化", max_length=30)
    ip_owner: str = Field(default="", max_length=200)
    cover_url: str = Field(default="", max_length=500)
    keywords: str = Field(default="", max_length=300)
    submit: bool = True


class AchievementUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=150)
    summary: str | None = Field(default=None, max_length=300)
    content_json: dict | None = None
    type: str | None = Field(default=None, pattern="^(专利|论文|样机|软件|产品|学生创业产品)$")
    discipline_codes: list[str] | None = Field(default=None, min_length=1, max_length=10)
    industry_code: str | None = Field(default=None, max_length=50)
    tech_status: str | None = Field(default=None, max_length=30)
    ip_owner: str | None = Field(default=None, max_length=200)
    cover_url: str | None = Field(default=None, max_length=500)
    keywords: str | None = Field(default=None, max_length=300)
    submit: bool | None = None


class AchievementOut(AuditMixin):
    model_config = ConfigDict(from_attributes=True)

    id: int
    team_id: int
    team_name: str = ""
    school: str = ""
    college: str = ""
    title: str
    summary: str = ""
    content_json: dict = Field(default_factory=dict)
    type: str = "软件"
    discipline_codes: list[str] = Field(default_factory=list)
    discipline_names: list[str] = Field(default_factory=list)
    industry_code: str = ""
    industry_name: str = ""
    tech_status: str = ""
    ip_owner: str = ""
    cover_url: str = ""
    keywords: str = ""
    view_count: int = 0
    favorite_count: int = 0
    like_count: int = 0
    is_favorited: bool = False
    is_liked: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AchievementCardOut(BaseModel):
    id: int
    type: str = "achievement"
    title: str
    summary: str = ""
    cover_url: str = ""
    category: str = ""
    org_name: str = ""
    org_type: str = "校"
    budget_text: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite_count: int = 0
    like_count: int = 0
    view_count: int = 0
    status: str = "approved"
    status_label: str = "已上架"
    published_at: datetime | None = None
