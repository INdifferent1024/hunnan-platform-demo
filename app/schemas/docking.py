from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import DEMAND_STATUS_LABELS, DOCKING_STATUS_LABELS


class DockingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demand_id: int
    demand_title: str = ""
    demand_status: str = ""
    team_id: int
    team_name: str = ""
    school: str = ""
    enterprise_id: int
    enterprise_name: str = ""
    dispatch_id: int | None = None
    status: str
    contact_exchanged: bool = False
    last_action: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @computed_field
    @property
    def status_label(self) -> str:
        return DOCKING_STATUS_LABELS.get(self.status, self.status)

    @computed_field
    @property
    def demand_status_label(self) -> str:
        return DEMAND_STATUS_LABELS.get(self.demand_status, self.demand_status)


class TransitionIn(BaseModel):
    to_status: str = Field(pattern="^(claimed|negotiating|signed|completed)$")
    note: str = Field(default="", max_length=500)


class DockingLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_status: str
    to_status: str
    action: str
    note: str
    operator_id: int | None = None
    created_at: datetime


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=3000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    docking_id: int
    sender_id: int
    sender_name: str = ""
    content: str
    created_at: datetime


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    docking_id: int
    uploader_id: int
    filename: str
    url: str
    size: int
    content_type: str
    created_at: datetime


class AppointmentIn(BaseModel):
    scheduled_at: datetime
    place: str = Field(default="", max_length=200)
    mode: str = Field(default="线下", max_length=20)
    note: str = Field(default="", max_length=500)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    docking_id: int
    proposer_id: int
    scheduled_at: datetime
    place: str
    mode: str
    status: str
    note: str
    created_at: datetime | None = None


class DockingDetailOut(DockingOut):
    logs: list[DockingLogOut] = Field(default_factory=list)
    messages: list[MessageOut] = Field(default_factory=list)
    files: list[FileOut] = Field(default_factory=list)
    appointments: list[AppointmentOut] = Field(default_factory=list)
