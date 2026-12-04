from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FavoriteOut(BaseModel):
    id: int
    target_type: str
    target_id: int
    title: str = ""
    subtitle: str = ""
    url: str = ""
    created_at: datetime


class FavoriteStateOut(BaseModel):
    target_type: str
    target_id: int
    favorited: bool
    favorite_count: int = 0


class LikeStateOut(BaseModel):
    target_type: str
    target_id: int
    liked: bool
    like_count: int = 0


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    title: str
    content: str
    link: str
    is_read: bool
    created_at: datetime


class UnreadCountOut(BaseModel):
    unread: int


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    url: str
    size: int
    content_type: str
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    operator_id: int
    action: str
    target_type: str
    target_id: int | None = None
    detail: dict = Field(default_factory=dict)
    created_at: datetime


class AdminUserUpdateIn(BaseModel):
    is_active: bool | None = None
    role: str | None = Field(default=None, pattern="^(admin|enterprise|team)$")
    verification_status: str | None = Field(default=None, pattern="^(unverified|pending|verified|rejected)$")
    verification_note: str | None = Field(default=None, max_length=1000)
