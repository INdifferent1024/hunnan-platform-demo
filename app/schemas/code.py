from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    dimension: str
    parent_code: str = ""
    discipline_code: str = ""
    industry_code: str = ""
    keywords: list[str] = Field(default_factory=list)
    description: str = ""
    sort_order: int = 0
    is_active: bool = True


class CodeCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=1, max_length=100)
    dimension: str = Field(pattern="^(discipline|industry|cross)$")
    parent_code: str = Field(default="", max_length=50)
    discipline_code: str = Field(default="", max_length=50)
    industry_code: str = Field(default="", max_length=50)
    keywords: list[str] = Field(default_factory=list, max_length=50)
    description: str = Field(default="", max_length=300)
    sort_order: int = 0


class CodeUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    keywords: list[str] | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=300)
    sort_order: int | None = None
    is_active: bool | None = None


class CodeTreeNode(CodeOut):
    children: list["CodeTreeNode"] = Field(default_factory=list)


class CodeTreeOut(BaseModel):
    disciplines: list[CodeTreeNode] = Field(default_factory=list)
    industries: list[CodeTreeNode] = Field(default_factory=list)
    crosses: list[CodeOut] = Field(default_factory=list)


class ResolveCodeIn(BaseModel):
    discipline_codes: list[str] = Field(min_length=1, max_length=3)
    industry_code: str = Field(min_length=1, max_length=50)


class ResolveCodeOut(BaseModel):
    cross_codes: list[CodeOut]
    missing: list[str] = Field(default_factory=list)


class AutoTagIn(BaseModel):
    text: str = Field(min_length=2, max_length=5000)
    industry_code: str = Field(default="", max_length=50)


class AutoTagItem(BaseModel):
    code: str
    name: str
    hits: list[str] = Field(default_factory=list)


class AutoTagOut(BaseModel):
    discipline_codes: list[AutoTagItem] = Field(default_factory=list)
    cross_codes: list[CodeOut] = Field(default_factory=list)
