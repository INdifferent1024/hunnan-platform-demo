from __future__ import annotations

from pydantic import BaseModel, Field


class CountItem(BaseModel):
    name: str
    value: int


class ConversionOut(BaseModel):
    dispatched_teams: int = 0
    claimed_teams: int = 0
    signed_teams: int = 0
    dispatch_to_claim_rate: float = 0.0
    claim_to_sign_rate: float = 0.0
    claim_to_sign_by_demand_rate: float = 0.0


class OverviewOut(BaseModel):
    users_total: int = 0
    enterprises_total: int = 0
    teams_total: int = 0
    capabilities_total: int = 0
    demands_total: int = 0
    achievements_total: int = 0
    dispatches_total: int = 0
    dockings_total: int = 0
    ai_pool_count: int = 0
    pending_audit: dict[str, int] = Field(default_factory=dict)
    demands_by_status: dict[str, int] = Field(default_factory=dict)
    dispatches_by_status: dict[str, int] = Field(default_factory=dict)
    dispatches_by_channel: dict[str, int] = Field(default_factory=dict)
    dockings_by_status: dict[str, int] = Field(default_factory=dict)
    conversion: ConversionOut = Field(default_factory=ConversionOut)
    top_disciplines: list[CountItem] = Field(default_factory=list)
