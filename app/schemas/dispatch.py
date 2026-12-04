from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import DISPATCH_STATUS_LABELS


class DispatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demand_id: int
    demand_title: str = ""
    team_id: int
    team_name: str = ""
    school: str = ""
    capability_card_id: int | None = None
    round: int = 1
    channel: str = "rule"
    score: float = 0.0
    score_detail: dict = Field(default_factory=dict)
    status: str
    reason: str = ""
    sent_at: datetime
    expires_at: datetime
    responded_at: datetime | None = None

    @computed_field
    @property
    def status_label(self) -> str:
        return DISPATCH_STATUS_LABELS.get(self.status, self.status)


class TeamMatchCandidate(BaseModel):
    team_id: int
    team_name: str
    school: str
    capability_card_id: int
    capability_title: str
    score: float
    score_detail: dict = Field(default_factory=dict)


class TeamMatchPreview(BaseModel):
    demand_id: int
    demand_title: str
    weights: dict[str, int]
    candidates: list[TeamMatchCandidate]


class EnterpriseMatchCandidate(BaseModel):
    enterprise_id: int
    enterprise_name: str
    district: str
    demand_id: int
    demand_title: str
    goal_count: int
    score: float
    score_detail: dict = Field(default_factory=dict)


class EnterpriseMatchPreview(BaseModel):
    capability_card_id: int
    capability_title: str
    weights: dict[str, int]
    candidates: list[EnterpriseMatchCandidate]


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=300)


class AcceptIn(BaseModel):
    note: str = Field(default="", max_length=300)


class DispatchRunIn(BaseModel):
    demand_id: int


class DispatchRunOut(BaseModel):
    demand_id: int
    status: str
    status_label: str = ""
    round: int
    in_ai_pool: bool = False
    dispatched: int = 0
    items: list[DispatchOut] = Field(default_factory=list)
    message: str = ""


class AIPoolRunOut(BaseModel):
    demands_processed: int = 0
    dispatched: int = 0
    details: list[DispatchRunOut] = Field(default_factory=list)


class AcceptResultOut(BaseModel):
    dispatch: DispatchOut
    docking_id: int
    docking_status: str
    message: str = ""


class DeclineResultOut(BaseModel):
    advanced: bool = False
    next_round: int = 0
    created: int = 0
    message: str = ""
