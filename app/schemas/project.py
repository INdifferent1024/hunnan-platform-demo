from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ProjectCardOut(BaseModel):
    id: int
    type: str
    title: str
    summary: str = ""
    cover_url: str = ""
    category: str = ""
    org_name: str = ""
    org_type: str = ""
    budget_text: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite_count: int = 0
    like_count: int = 0
    view_count: int = 0
    status: str = ""
    status_label: str = ""
    published_at: datetime | None = None


class ProjectDetailOut(BaseModel):
    project_type: str
    item: dict
