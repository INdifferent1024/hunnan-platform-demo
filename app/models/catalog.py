from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import AuditStatus
from app.models.user import Team


class CodeDict(Base, TimestampMixin):
    """学科门类 × 浑南主导产业交叉编码。四类业务数据统一挂这套编码。"""

    __tablename__ = "code_dicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    dimension: Mapped[str] = mapped_column(String(20), index=True, nullable=False)  # discipline/industry/cross
    parent_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)
    discipline_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)
    industry_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)
    keywords: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class CapabilityCard(Base, TimestampMixin):
    __tablename__ = "capability_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    industry_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    capability_desc: Mapped[str] = mapped_column(Text, nullable=False)
    # [{name, value, unit, direction, note}]
    metrics: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # [{name, type, status, note}]
    existing_results: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # {cycle_days_max, person_months, onsite, fee_mode, budget_min, budget_max, delivery_forms}
    undertaking: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    equipment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # [{label, value}]
    contact: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    keywords: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    audit_status: Mapped[str] = mapped_column(
        String(20), default=AuditStatus.DRAFT.value, index=True, nullable=False
    )
    audit_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    team: Mapped[Team] = relationship()


class Achievement(Base, TimestampMixin):
    __tablename__ = "achievements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    content_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    type: Mapped[str] = mapped_column(String(30), default="软件", index=True, nullable=False)
    discipline_codes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    industry_code: Mapped[str] = mapped_column(String(50), default="", index=True, nullable=False)
    tech_status: Mapped[str] = mapped_column(String(30), default="可转化", nullable=False)
    ip_owner: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    cover_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    keywords: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    audit_status: Mapped[str] = mapped_column(
        String(20), default=AuditStatus.DRAFT.value, index=True, nullable=False
    )
    audit_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    favorite_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    team: Mapped[Team] = relationship()
