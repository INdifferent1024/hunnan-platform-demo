from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    AuditStatus,
    DemandStatus,
    DispatchChannel,
    DispatchStatus,
    DockingStatus,
    PublishMode,
)
from app.models.user import Enterprise, Team, User


class Demand(Base, TimestampMixin):
    __tablename__ = "demands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enterprise_id: Mapped[int] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    summary: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    content_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    industry_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)

    problem_desc: Mapped[str] = mapped_column(String(400), nullable=False)
    current_loss: Mapped[str] = mapped_column(String(500), nullable=False)
    loss_amount: Mapped[float | None] = mapped_column(Float, nullable=True)  # 万元
    loss_hours: Mapped[float | None] = mapped_column(Float, nullable=True)   # 工时
    # [{name, value, unit, direction, note}]
    expected_goals: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # {budget_min, budget_max, budget_text, cycle_days, cycle_text, delivery_form}
    constraints: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    cooperation: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # [{label, value}]
    contact: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    publish_mode: Mapped[str] = mapped_column(
        String(20), default=PublishMode.PUBLIC.value, nullable=False
    )
    target_discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    target_team_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    status: Mapped[str] = mapped_column(
        String(30), default=DemandStatus.DRAFT.value, index=True, nullable=False
    )
    audit_status: Mapped[str] = mapped_column(
        String(20), default=AuditStatus.DRAFT.value, index=True, nullable=False
    )
    audit_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    dispatch_round: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    in_ai_pool: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    ai_pushed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, index=True, nullable=True)
    last_dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    favorite_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    enterprise: Mapped[Enterprise] = relationship()
    publisher: Mapped[User] = relationship(foreign_keys=[user_id])


class Dispatch(Base, TimestampMixin):
    __tablename__ = "dispatches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    demand_id: Mapped[int] = mapped_column(ForeignKey("demands.id", ondelete="CASCADE"), index=True, nullable=False)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True, nullable=False)
    capability_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("capability_cards.id", ondelete="SET NULL"), nullable=True
    )
    round: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), default=DispatchChannel.RULE.value, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # {discipline, industry, indicator, detail: {...}}
    score_detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=DispatchStatus.PENDING.value, index=True, nullable=False
    )
    reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    demand: Mapped[Demand] = relationship()
    team: Mapped[Team] = relationship()


class Docking(Base, TimestampMixin):
    __tablename__ = "dockings"
    __table_args__ = (UniqueConstraint("demand_id", "team_id", name="uq_docking_demand_team"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    demand_id: Mapped[int] = mapped_column(ForeignKey("demands.id", ondelete="CASCADE"), index=True, nullable=False)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True, nullable=False)
    enterprise_id: Mapped[int] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), index=True, nullable=False
    )
    dispatch_id: Mapped[int | None] = mapped_column(
        ForeignKey("dispatches.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default=DockingStatus.CLAIMED.value, index=True, nullable=False
    )
    contact_exchanged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_action: Mapped[str] = mapped_column(String(200), default="团队已认领需求", nullable=False)

    demand: Mapped[Demand] = relationship()
    team: Mapped[Team] = relationship()
    enterprise: Mapped[Enterprise] = relationship()


class DockingLog(Base):
    __tablename__ = "docking_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    docking_id: Mapped[int] = mapped_column(ForeignKey("dockings.id", ondelete="CASCADE"), index=True, nullable=False)
    from_status: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    to_status: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    note: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class DockingMessage(Base):
    __tablename__ = "docking_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    docking_id: Mapped[int] = mapped_column(ForeignKey("dockings.id", ondelete="CASCADE"), index=True, nullable=False)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class DockingFile(Base):
    __tablename__ = "docking_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    docking_id: Mapped[int] = mapped_column(ForeignKey("dockings.id", ondelete="CASCADE"), index=True, nullable=False)
    uploader_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Appointment(Base, TimestampMixin):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    docking_id: Mapped[int] = mapped_column(ForeignKey("dockings.id", ondelete="CASCADE"), index=True, nullable=False)
    proposer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    place: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="线下", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="proposed", index=True, nullable=False)
    note: Mapped[str] = mapped_column(String(500), default="", nullable=False)
