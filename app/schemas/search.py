from __future__ import annotations

from pydantic import BaseModel, Field


class SearchItemOut(BaseModel):
    type: str
    id: int
    title: str
    summary: str = ""
    org_name: str = ""
    category: str = ""
    score: float = 0.0
    url: str = ""
    tags: list[str] = Field(default_factory=list)
