from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MatchNode(BaseModel):
    id: str
    entity_id: int
    kind: Literal["enterprise", "demand", "achievement"]
    title: str
    summary: str = ""
    organization: str = ""
    industry: str = ""
    disciplines: list[str] = Field(default_factory=list)


class MatchEvidence(BaseModel):
    discipline: int
    industry: int
    text: int
    shared_discipline: list[str] = Field(default_factory=list)
    shared_code: list[str] = Field(default_factory=list)
    industry_relation: Literal["same", "related", "none"]
    shared_bigrams: int
    demand_id: str | None = None


class MatchEdge(BaseModel):
    id: str
    source: str
    target: str
    kind: Literal["ownership", "enterprise_match", "project_similarity"]
    score: int | None = None
    evidence: MatchEvidence | None = None


class MatchNetwork(BaseModel):
    nodes: list[MatchNode]
    edges: list[MatchEdge]
    weights: dict[str, int]
    minimum_score: int
    computed_at: datetime
    sample_limited: bool
